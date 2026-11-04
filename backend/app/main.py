"""FastAPI 主应用。只绑定127.0.0.1；生产模式托管前端构建产物。

启动：python -m uvicorn app.main:app --host 127.0.0.1 --port 8787（由启动工具.cmd封装）
"""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import paths
from .adapter import test_connection
from .db import get_db, utc_now
from .dictionary import load_dictionary, load_manifest, load_prompt, load_schema
from .explanations import load_explanations
from .export import create_export
from .render import create_image_export
from .importer import import_reviews, review_overview
from .logging_setup import get_logger
from .mockdata import load_mock_drafts
from .pairing import scan_pairs
from .review import (ConflictError, ValidationFailed, batch_status, get_review,
                     init_working_copy, save_review)
from .runner import run_manager
from .security import credentials, redact, registry

logger = get_logger()
# 加载 工具程序/.env（键为空即为演示/离线模式；.env 已在 .gitignore 中）
load_dotenv(paths.TOOL_DIR / ".env", override=False)
app = FastAPI(title="样本界面视觉预识别与人工复核工具", docs_url=None, redoc_url=None)


@app.middleware("http")
async def local_origin_only(request: Request, call_next):
    from urllib.parse import urlsplit
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse(status_code=403, content={"detail": "不允许其他网页操作本地工具"})
    if request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse(status_code=403, content={"detail": "不允许跨站访问"})
    return await call_next(request)

DEFAULT_CONFIG: dict[str, Any] = {
    "clean_dir": str(paths.DEFAULT_CLEAN_DIR),
    "boundary_dir": str(paths.DEFAULT_BOUNDARY_DIR),
    "model": paths.DEFAULT_MODEL,
    "base_url": paths.DEFAULT_BASE_URL,
    "temperature": 0.0,
    "max_tokens": 16384,
    "timeout_sec": 180,
    "max_requests_per_run": 10,
    "concurrency": 1,
    "pipeline_mode": "single",
    "preprocess": {"mode": "original", "long_edge": 2560},
}

CONFIG_ALLOWED = set(DEFAULT_CONFIG) | {"reviewer", "last_sample_id"}


def _review_batch(row: dict) -> dict:
    return {"batch_id": row["batch_id"], "label": row["label"],
            "sample_ids": json.loads(row["sample_ids_json"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "stage_counts":__import__('app.review_stages',fromlist=['counts']).counts([
                get_db().query_one('SELECT review_stage FROM review_revision WHERE sample_id=?',(sid,)) or {'review_stage':'unreviewed'}
                for sid in json.loads(row['sample_ids_json'])])}


@app.get("/api/review-batches")
def api_review_batches():
    db = get_db()
    rows = db.query("SELECT * FROM review_batch ORDER BY created_at DESC")
    active = db.get_config().get("active_review_batch_id")
    if active not in {r["batch_id"] for r in rows}:
        active = None
    return {"items": [_review_batch(r) for r in rows], "active_batch_id": active}


@app.post("/api/review-batches")
async def api_create_review_batch(request: Request):
    body = await request.json()
    ids = body.get("sample_ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)) or not all(isinstance(x, str) for x in ids):
        err(422, "请选择不重复的样本")
    rows = get_db().query("SELECT sample_id FROM sample WHERE in_manifest=1")
    allowed = {r["sample_id"] for r in rows}
    if not set(ids) <= allowed:
        err(422, "批次中包含未列入正式清单的样本")
    batch_id = "B" + utc_now()[:10].replace("-", "") + "-" + uuid.uuid4().hex[:6].upper()
    label = str(body.get("label") or "")[:60].strip() or f"复核批次 {batch_id}"
    now = utc_now()
    db = get_db()
    db.execute("INSERT INTO review_batch VALUES(?,?,?,?,?)", (batch_id, label, json.dumps(ids, ensure_ascii=False), now, now))
    db.set_config({"active_review_batch_id": batch_id})
    return _review_batch(db.query_one("SELECT * FROM review_batch WHERE batch_id=?", (batch_id,)))


@app.post("/api/review-batches/activate")
async def api_activate_review_batch(request: Request):
    body = await request.json()
    batch_id = body.get("batch_id") if isinstance(body, dict) else None
    if batch_id is not None and not get_db().query_one("SELECT batch_id FROM review_batch WHERE batch_id=?", (batch_id,)):
        err(404, "批次不存在")
    get_db().set_config({"active_review_batch_id": batch_id})
    return {"active_batch_id": batch_id}


@app.delete("/api/review-batches/{batch_id}")
def api_delete_review_batch(batch_id: str):
    db=get_db()
    with db.transaction():
        row=db.query_one('SELECT * FROM review_batch WHERE batch_id=?',(batch_id,))
        if not row:err(404,'批次不存在')
        # Only the assignment is removed. Preserve its snapshot in the audit trail;
        # sample data, revisions, run history and original responses are untouched.
        db.audit('review_batch_deleted',{'batch':_review_batch(row)})
        db.execute('DELETE FROM review_batch WHERE batch_id=?',(batch_id,))
        if db.get_config().get('active_review_batch_id')==batch_id:
            db.set_config({'active_review_batch_id':None})
    return {'deleted':True}


def get_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(get_db().get_config())
    # 图片目录：相对路径按工具目录解析；失效路径回退默认（保证拷贝到别的电脑仍可用）
    for key, dflt in (("clean_dir", paths.DEFAULT_CLEAN_DIR),
                      ("boundary_dir", paths.DEFAULT_BOUNDARY_DIR)):
        raw = cfg.get(key)
        p = Path(raw) if raw else dflt
        if not p.is_absolute():
            p = paths.TOOL_DIR / p
        if not p.exists() and dflt.exists():
            p = dflt
        cfg[key] = str(p)
    return cfg


def err(status: int, detail: str):
    raise HTTPException(status_code=status, detail=detail)


# ---------- 项目与配置 ----------

@app.get("/api/project")
def api_project():
    dictionary = load_dictionary()
    _, schema_sha = load_schema()
    _, prompt_sha = load_prompt()
    manifest = load_manifest()
    return {
        "project_name": "样本界面视觉预识别与人工复核工具",
        "dictionary": {"version": dictionary.version, "sha256": dictionary.sha256,
                       "object_count": len(dictionary.objects),
                       "type_count": len(dictionary.types),
                       "attribute_count": len(dictionary.attributes),
                       "rv_count": len(dictionary.rv),
                       "path": str(paths.DICTIONARY_PATH)},
        "schema": {"id": "huizhou-visual-response-v2", "sha256": schema_sha,
                   "path": str(paths.SCHEMA_PATH)},
        "prompt": {"version": dictionary.manifest['prompt_version'], "sha256": prompt_sha, "path": str(paths.PROMPT_PATH)},
        "manifest": ({"available": True, "version": manifest.get("manifest_version"),
                      "sha256": manifest.get("_sha256"),
                      "active_count": manifest.get("active_count"),
                      "path": str(paths.MANIFEST_PATH)} if manifest
                     else {"available": False}),
        "config": get_config(),
        "credentials": credentials.status(),
        "results_dir": str(paths.RESULTS_DIR),
        "db_path": str(paths.DB_PATH),
        "last_run_id": (get_db().query_one("SELECT run_id FROM run ORDER BY created_at DESC LIMIT 1") or {}).get("run_id"),
    }


@app.post("/api/config")
async def api_set_config(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        err(400, "配置必须是对象")
    updates = {k: v for k, v in body.items() if k in CONFIG_ALLOWED}
    # 防御：任何疑似密钥字段一律丢弃
    updates = {k: v for k, v in updates.items() if "key" not in k.lower() or k == "key_source"}
    # 图片目录入库时转为相对工具目录路径（可整体拷贝分发）
    for k in ("clean_dir", "boundary_dir"):
        if k in updates and updates[k]:
            updates[k] = paths.to_stored(Path(str(updates[k])))
    get_db().set_config(updates)
    get_db().audit("config_save", {"keys": sorted(updates)})
    return get_config()


@app.post("/api/config/credentials")
async def api_credentials(request: Request):
    body = await request.json()
    key = body.get("api_key")
    try:
        credentials.set_ui_key(key if isinstance(key, str) else None, remember=body.get("remember") is True)
    except OSError as e:
        err(400, str(e))
    status = credentials.status()
    get_db().audit("credentials_set", {"configured": status["configured"], "source": status["source"]})
    return status


@app.post("/api/config/test-connection")
async def api_test_connection(request: Request):
    body = await request.json()
    if body.get("confirm") is not True:
        err(400, "连接测试会发起一次最小收费请求；请确认后重试（confirm=true）")
    key, source = credentials.resolve()
    if not key:
        err(400, "未配置API Key，未发起请求")
    cfg = get_config()
    r = test_connection(key, cfg["base_url"], cfg["model"], int(cfg.get("timeout_sec") or 60))
    get_db().audit("test_connection", {"ok": r.ok, "error_class": r.error_class,
                                       "base_url": cfg["base_url"], "model": cfg["model"],
                                       "key_source": source})
    if r.ok:
        return {"ok": True, "model": r.response_model, "latency_ms": r.latency_ms}
    return {"ok": False, "error_class": r.error_class, "detail": r.error_detail}


# ---------- 配对扫描与字典 ----------

@app.get("/api/pairs")
def api_saved_pairs():
    """Read the saved catalogue without rehashing hundreds of image files."""
    import hashlib
    import re
    db = get_db()
    rows = db.query("SELECT p.*, s.scene_id,s.building_name,s.in_manifest,s.run_state, "
                    "COALESCE(r.review_stage, 'unreviewed') AS review_stage "
                    "FROM image_pair p JOIN sample s USING(sample_id) "
                    "LEFT JOIN review_revision r USING(sample_id)")
    cfg = get_config()
    roots = [Path(cfg[k]).resolve() for k in ("clean_dir", "boundary_dir")]
    pairs, errors = [], []
    for row in rows:
        clean, boundary = paths.from_stored(row["clean_path"]), paths.from_stored(row["boundary_path"])
        if clean.parent.resolve() != roots[0] or boundary.parent.resolve() != roots[1]:
            continue
        if not clean.is_file() or not boundary.is_file():
            errors.append({"sample_id": row["sample_id"], "kind": "missing_clean" if not clean.is_file() else "missing_boundary",
                           "detail": "已登记图片已移动或缺失，请重新扫描", "files": []})
            continue
        cid = f"img_{hashlib.sha1(row['clean_path'].encode()).hexdigest()[:12]}_c"
        bid = f"img_{hashlib.sha1(row['boundary_path'].encode()).hexdigest()[:12]}_b"
        registry.register(cid, clean)
        registry.register(bid, boundary)
        latest = db.query_one("SELECT version_id,run_id FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1", (row["sample_id"],))
        pairs.append({**row, "clean_image_id": cid, "boundary_image_id": bid,
                      "clean_size": [row["clean_width"], row["clean_height"]],
                      "boundary_size": [row["boundary_width"], row["boundary_height"]],
                      "in_manifest": bool(row["in_manifest"]), "status": "paired",
                      "latest_version_id": latest["version_id"] if latest else None,
                      "latest_run_id": latest["run_id"] if latest else None})
    pairs.sort(key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p["sample_id"])])
    return {"pairs": pairs, "errors": errors, "total_pairs": len(pairs), "scanned_at": None}

@app.post("/api/pairs/scan")
async def api_scan(request: Request):
    body = await request.json() if request.headers.get("content-length") else {}
    cfg = get_config()
    clean_dir = Path(body.get("clean_dir") or cfg["clean_dir"])
    boundary_dir = Path(body.get("boundary_dir") or cfg["boundary_dir"])
    result = scan_pairs(clean_dir, boundary_dir)
    # 附带运行状态
    db = get_db()
    for p in result["pairs"]:
        s = db.query_one("SELECT run_state FROM sample WHERE sample_id=?", (p["sample_id"],))
        p["run_state"] = (s or {}).get("run_state", "none")
        r=db.query_one('SELECT review_stage FROM review_revision WHERE sample_id=?',(p['sample_id'],))
        p['review_stage']=r['review_stage'] if r else 'unreviewed'
        v = db.query_one("SELECT version_id, run_id FROM response_version WHERE sample_id=?"
                         " ORDER BY version_id DESC", (p["sample_id"],))
        p["latest_version_id"] = v["version_id"] if v else None
        p["latest_run_id"] = v["run_id"] if v else None
    return result


@app.get("/api/dictionary-suggestions")
def api_dictionary_suggestions():
    """Researcher-facing queue, including saved drafts; never modifies the dictionary."""
    dictionary = load_dictionary()
    result = []
    for row in get_db().query("SELECT * FROM review_revision ORDER BY sample_id"):
        items = json.loads(row["items_json"])
        for index, obj in enumerate(items.get("objects", []), 1):
            note = obj.get("type_note", "")
            if obj.get("deleted") or not isinstance(note, str) or not note.strip():
                continue
            result.append({"sample_id": row["sample_id"], "instance_id": obj["instance_id"],
                           "object_no": index, "observed_name": obj.get("observed_name", ""),
                           "o_id": dictionary.types.get(obj.get("primary_t_id"),{}).get("o_id"),
                           "o_name": dictionary.types.get(obj.get("primary_t_id"),{}).get("name", ""),
                           "type_note": note, "reviewer": row["reviewer"] or "",
                           "revision": row["revision"], "draft": bool(row["draft"]),
                           "updated_at": row["updated_at"]})
    return result


@app.get("/api/dictionary")
def api_dictionary(pack_id: str | None = None):
    d = load_dictionary(pack_id)
    explanations = load_explanations()
    if any(explanations['entries'].get(t['id'], {}).get('name') != t['name'] for t in [*d.attributes.values(), *d.rv.values()]):
        err(409, '说明与该冻结包的编号名称不一致，不能混用')
    return {"version": d.version, "dictionary_version":d.version, "sha256": d.sha256, "rules": d.raw.get("rules", []),
            "objects": d.raw.get("objects", []), "types": d.raw.get("types", []),
            "attributes": d.raw.get("attributes", []),
            "relations_visual": d.raw.get("relations_visual", []), "compatible_t": d.compatible, "pack_sha256": d.pack_sha256,
            "explanations": explanations}


@app.get('/api/explanations')
def api_explanations():
    return load_explanations()


# ---------- 样本与图片 ----------

def _sample_detail(sample_id: str) -> dict:
    db = get_db()
    pair = db.query_one("SELECT * FROM image_pair WHERE sample_id=?", (sample_id,))
    srow = db.query_one("SELECT * FROM sample WHERE sample_id=?", (sample_id,))
    if not pair and not srow:
        err(404, f"样本不存在或未扫描：{sample_id}")
    pair_out = None
    if pair:
        import hashlib
        clean_id = f"img_{hashlib.sha1(pair['clean_path'].encode()).hexdigest()[:12]}_c"
        boundary_id = f"img_{hashlib.sha1(pair['boundary_path'].encode()).hexdigest()[:12]}_b"
        registry.register(clean_id, paths.from_stored(pair["clean_path"]))
        registry.register(boundary_id, paths.from_stored(pair["boundary_path"]))
        pair_out = {"sample_id": sample_id, "clean_image_id": clean_id,
                    "boundary_image_id": boundary_id,
                    "clean_path": pair["clean_path"], "boundary_path": pair["boundary_path"],
                    "clean_size": [pair["clean_width"], pair["clean_height"]],
                    "boundary_size": [pair["boundary_width"], pair["boundary_height"]],
                    "clean_sha256": pair["clean_sha256"], "boundary_sha256": pair["boundary_sha256"],
                    "in_manifest": bool((srow or {}).get("in_manifest")),
                    "scene_id": (srow or {}).get("scene_id"),
                    "building_name": (srow or {}).get("building_name")}
    v = db.query_one("SELECT * FROM response_version WHERE sample_id=? ORDER BY version_id DESC",
                     (sample_id,))
    latest = None
    if v:
        from .document import project
        latest = {"version_id": v["version_id"], "run_id": v["run_id"],
                  "created_at": v["created_at"], "is_mock": bool(v["is_mock"]),
                  "request": json.loads(v["request_json"]),
                  "response_meta": json.loads(v["response_meta_json"]),
                  "validation": json.loads(v["validation_json"]),
                  "model_response": project(json.loads(v["model_response_json"]), load_dictionary(json.loads(v["request_json"]).get("pack_id")))}
    return {"sample_id": sample_id, "pair": pair_out, "latest_response": latest,
            "review": get_review(sample_id),
            "run_state": (srow or {}).get("run_state", "none")}


@app.get("/api/samples/{sample_id}")
def api_sample(sample_id: str):
    return _sample_detail(sample_id)


@app.get('/api/samples/{sample_id}/versions')
def api_versions(sample_id: str):
    return get_db().query('SELECT version_id,run_id,created_at,is_mock FROM response_version WHERE sample_id=? ORDER BY version_id DESC',(sample_id,))


@app.get('/api/samples/{sample_id}/versions/{version_id}/raw')
def api_raw_version(sample_id: str, version_id: int):
    row=get_db().query_one('SELECT * FROM response_version WHERE sample_id=? AND version_id=?',(sample_id,version_id))
    if not row:err(404,'结果不存在')
    if row['raw_file']:
        fp=paths.from_stored(row['raw_file'])
        if fp.is_file():
            result={'original':json.loads(fp.read_text('utf-8')),'raw_sha256':row['raw_sha256']}
            local=json.loads(row['request_json']).get('local_revalidation')
            if local:result.update(local_revalidation=local,current_validation=json.loads(row['validation_json']))
            return result
    return {'original':json.loads(row['model_response_json']),'note':'团队导入或人工来源，无本机供应商原响应'}


@app.post('/api/samples/{sample_id}/review/switch-source')
async def api_switch_review_source(sample_id: str, request: Request):
    body=await request.json();db=get_db()
    with db.transaction():
        current=get_review(sample_id)
        if int(body.get('revision',-1)) != (current['revision'] if current else 0):err(409,'人工工作已更新，请刷新')
        row=db.query_one('SELECT * FROM response_version WHERE sample_id=? AND version_id=?',(sample_id,body.get('version_id')))
        if not row:err(404,'来源版本不存在')
        candidate=json.loads(row['model_response_json'])
        if not json.loads(row['validation_json']).get('schema_ok'):err(422,'该响应结构异常，不能初始化复核')
        if current:db.execute('UPDATE review_revision SET source_version_id=? WHERE sample_id=?',(row['version_id'],sample_id))
        save_review(sample_id,{'revision':current['revision'] if current else 0,'source_version_id':row['version_id'],'items':init_working_copy(sample_id,candidate),'draft':True,'sample_review_status':'pending','status_reason':'明确切换模型来源；原人工修订保留在历史'})
        db.audit('review_source_switch',{'source_version_id':row['version_id']},sample_id=sample_id)
    return _sample_detail(sample_id)


@app.get('/api/samples/{sample_id}/review/history')
def api_review_history(sample_id: str):
    return get_db().query('SELECT history_id,revision,source_version_id,payload_json,created_at FROM review_history WHERE sample_id=? ORDER BY history_id DESC',(sample_id,))


@app.get("/api/images/{image_id}")
def api_image(image_id: str):
    p = registry.get(image_id)
    if not p or not p.exists():
        err(404, "图片未登记或不存在（本接口不提供任意文件下载）")
    return FileResponse(str(p), media_type="image/png")


# ---------- 运行队列 ----------

@app.post("/api/runs")
async def api_create_run(request: Request):
    body = await request.json()
    sample_ids = body.get("sample_ids") or []
    if not sample_ids:
        err(422, "未选择样本")
    try:
        cfg=get_config()
        if body.get('expected_model') and body['expected_model']!=cfg['model']:
            err(409,'模型设置已变化，请重新确认后开始')
        return run_manager.create_run(list(sample_ids), cfg, body.get("note") or "")
    except PermissionError as e:
        err(400, str(e))
    except ValueError as e:
        err(422, str(e))


@app.get("/api/runs/{run_id}")
def api_run(run_id: str):
    db = get_db()
    run = db.query_one("SELECT * FROM run WHERE run_id=?", (run_id,))
    if not run:
        err(404, "运行不存在")
    items = db.query("SELECT sample_id,status,attempts,error,version_id,stage,stage_started_at FROM run_item"
                     " WHERE run_id=? ORDER BY rowid", (run_id,))
    done = sum(1 for i in items if i["status"] == "done")
    failed = sum(1 for i in items if i["status"] == "failed")
    return {"run_id": run_id, "status": run["status"], "created_at": run["created_at"],
            "params": json.loads(run["params_json"]), "items": items,
            "progress": {"total": len(items), "done": done, "failed": failed,
                         "attention": sum(i["status"] == "attention" for i in items),
                         "skipped": sum(i["status"] == "skipped" for i in items)}}


@app.get("/api/runs/{run_id}/events")
def api_run_events(run_id: str, last_id: int = 0):
    if not get_db().query_one("SELECT run_id FROM run WHERE run_id=?", (run_id,)):
        err(404, "运行不存在")
    q = run_manager.subscribe(run_id)

    def stream():
        try:
            for e in run_manager.events_since(run_id, last_id):
                yield f"id: {e['id']}\nevent: {e['event']}\ndata: {json.dumps(e['data'], ensure_ascii=False)}\n\n"
            while True:
                try:
                    e = q.get(timeout=15)
                    yield f"id: {e['id']}\nevent: {e['event']}\ndata: {json.dumps(e['data'], ensure_ascii=False)}\n\n"
                except queue.Empty:
                    yield ": keep-alive\n\n"
        finally:
            run_manager.unsubscribe(run_id, q)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/runs/{run_id}/pause")
def api_pause(run_id: str):
    try:
        run_manager.pause(run_id)
    except ValueError as e:
        err(409, str(e))
    return {"ok": True, "note": "将在当前请求完成后暂停"}


@app.post("/api/runs/{run_id}/resume")
def api_resume(run_id: str):
    try:run_manager.resume(run_id)
    except ValueError as exc:err(409,str(exc))
    return {"ok": True}


@app.post("/api/runs/{run_id}/cancel")
def api_cancel(run_id: str):
    run_manager.cancel(run_id)
    return {"ok": True, "note": "已停止发送剩余请求；已到达供应商的请求不可撤销、费用不可退回"}


@app.post("/api/runs/{run_id}/retry")
async def api_retry(run_id: str, request: Request):
    body = await request.json()
    try:
        return run_manager.retry_item(run_id, body.get("sample_id") or "")
    except ValueError as e:
        err(400, str(e))


# ---------- 复核 ----------

@app.post("/api/samples/{sample_id}/validate")
async def api_validate_work(sample_id: str, request: Request):
    from .review import validate_review
    body = await request.json()
    return validate_review(body, sample_id, load_dictionary(body.get('provenance',{}).get('review_pack_id') or body.get('provenance',{}).get('pack_id')),preview=True)

@app.get("/api/samples/{sample_id}/review")
def api_get_review(sample_id: str):
    r = get_review(sample_id)
    if not r:
        # 前端可以 latest_response 初始化；这里给出空态
        detail = _sample_detail(sample_id)
        if detail["latest_response"]:
            return {"revision": 0, "initialized_from": detail["latest_response"]["version_id"],
                    "items": init_working_copy(sample_id, detail["latest_response"]["model_response"]),
                    "sample_review_status": "pending", "status_reason": "", "reviewer": "",
                    "draft": False, "source_version_id": detail["latest_response"]["version_id"]}
        err(404, "尚无复核数据，也无模型结果可初始化")
    return r


@app.put("/api/samples/{sample_id}/review")
async def api_put_review(sample_id: str, request: Request):
    body = await request.json()
    try:
        return save_review(sample_id, body)
    except ConflictError as e:
        return JSONResponse(status_code=409,
                            content={"detail": str(e), "current_revision": e.current_revision})
    except ValidationFailed as e:
        return JSONResponse(status_code=422, content={"detail": "；".join(e.errors), "errors": e.errors})
    except ValueError as e:
        err(400, str(e))


@app.post("/api/samples/{sample_id}/review/batch-status")
async def api_batch_status(sample_id: str, request: Request):
    body = await request.json()
    try:
        return batch_status(sample_id, body)
    except ConflictError as e:
        return JSONResponse(status_code=409,
                            content={"detail": str(e), "current_revision": e.current_revision})
    except ValidationFailed as e:
        return JSONResponse(status_code=422, content={"detail": "；".join(e.errors), "errors": e.errors})
    except (ValueError, LookupError) as e:
        err(400, str(e))


# ---------- 团队协作：导入复核结果 / 复核情况总览 ----------

@app.post("/api/imports/review")
async def api_import_review(request: Request):
    body = await request.json()
    if isinstance(body, dict) and "review_items" in body:
        envelopes, force = [body], False
    elif isinstance(body, dict):
        envelopes, force = body.get("envelopes") or [], bool(body.get("force"))
    elif isinstance(body, list):
        envelopes, force = body, False
    else:
        err(400, "请求体必须是 {envelopes:[...]} 或单个复核JSON")
    if not envelopes:
        err(422, "没有可导入的复核JSON")
    result = import_reviews(envelopes, force=force)
    return result


@app.get("/api/reviews/overview")
def api_review_overview(request:Request):
    from .overview_access import authorized
    if not authorized(request.headers.get('x-team-overview-token')):err(401,'请先解锁成员进度')
    return JSONResponse(review_overview(),headers={'Cache-Control':'no-store'})


@app.post('/api/reviews/overview/unlock')
async def api_unlock_overview(request:Request):
    from .overview_access import unlock
    body=await request.json()
    token=unlock(body.get('password') if isinstance(body,dict) else None)
    if not token:err(401,'密码不正确')
    return JSONResponse({'token':token},headers={'Cache-Control':'no-store'})


@app.post('/api/reviews/overview/lock')
def api_lock_overview(request:Request):
    from .overview_access import revoke
    revoke(request.headers.get('x-team-overview-token'))
    return {'locked':True}


# ---------- 导出与日志 ----------

def _require_export_access(request: Request):
    from .overview_access import authorized
    if not authorized(request.headers.get('x-team-overview-token')):
        err(401,'请先解锁导出')


@app.post("/api/exports")
async def api_export(request: Request):
    body = await request.json()
    sample_ids = body.get("sample_ids") or []
    version = body.get("version") or "raw"
    formats = body.get("formats") or ["json"]
    # Members can still return the working JSON of an existing assignment.
    # create_export validates both the batch ID and its fixed sample membership.
    team_handoff = bool(body.get('review_batch_id')) and version == 'working' and formats == ['json']
    if not team_handoff:
        _require_export_access(request)
    if version not in ("raw", "reviewed", "working"):
        err(400, "version必须为raw、reviewed或working")
    if not sample_ids:
        err(422, "未选择样本")
    try:
        return create_export(list(sample_ids), version, list(formats), review_batch_id=body.get('review_batch_id'), include_model_seeds=bool(body.get('include_model_seeds')))
    except ValueError as e:
        err(422, str(e))


@app.post("/api/exports/review-notes")
def api_export_review_notes(request: Request):
    _require_export_access(request)
    from .review_notes import export_review_notes
    return export_review_notes()


@app.post("/api/exports/images")
async def api_export_images(request: Request):
    """批量导出标注图片：底图 + 可勾选的标注元素（对象框/标签/包络/边界线/关系线）。"""
    _require_export_access(request)
    body = await request.json()
    sample_ids = body.get("sample_ids") or []
    if not sample_ids:
        err(422, "未选择样本")
    base = body.get("base") or "clean"
    version = body.get("version") or "reviewed"
    options = {
        "boxes": bool(body.get("boxes", True)),
        "labels": bool(body.get("labels", True)),
        "envelopes": bool(body.get("envelopes", False)),
        "boundary_lines": bool(body.get("boundary_lines", False)),
        "relations": bool(body.get("relations", False)),
    }
    relation_id = body.get("relation_id")
    if relation_id is not None:
        if not isinstance(relation_id, str) or not relation_id.strip() or len(sample_ids) != 1:
            err(422, "聚焦关系仅适用于单个样本，且需提供有效关系编号")
        options["relation_id"] = relation_id.strip()
    try:
        output_dir = body.get("output_dir")
        if output_dir is not None and (not isinstance(output_dir, str) or not output_dir.strip()):
            err(422, "导出目录无效")
        try:
            output_root = Path(output_dir).expanduser().resolve() if output_dir else None
        except (OSError, ValueError) as exc:
            err(422, f"导出目录无效：{exc}")
        if output_root is not None and not output_root.is_dir():
            err(422, "导出目录不存在，请重新选择")
        return create_image_export(list(sample_ids), base, version, options, output_root)
    except (ValueError, OSError) as e:
        err(422, str(e))


_IMAGE_EXPORT_ID = re.compile(r"export_img_\d{8}_\d{6}_[0-9a-f]{4}\Z")


def _image_export_result(export_id: str) -> dict | None:
    """Resolve files from the current tool location, including after folder copying."""
    if not _IMAGE_EXPORT_ID.fullmatch(export_id):
        return None
    directory = paths.EXPORTS_DIR / export_id
    if not directory.is_dir():
        row = get_db().query_one("SELECT files_json FROM export_record WHERE export_id=? AND version LIKE 'images/%'", (export_id,))
        if row:
            stored = json.loads(row["files_json"])
            if stored:
                candidate = Path(stored[0]).parent
                if candidate.name == export_id:
                    directory = candidate
    manifest = directory / "image_export_manifest.json"
    if not directory.is_dir() or not manifest.is_file():
        return None
    try:
        metadata = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if metadata.get("export_id") != export_id:
        return None
    files = [str(path) for path in sorted(directory.glob("*.png")) if path.is_file()]
    return {"export_id": export_id, "dir": str(directory.resolve()),
            "files": files, "skipped": metadata.get("skipped") or []}


@app.get("/api/exports/images/latest")
def api_latest_image_export(request: Request):
    _require_export_access(request)
    rows = get_db().query(
        "SELECT export_id FROM export_record WHERE version LIKE 'images/%' "
        "ORDER BY created_at DESC LIMIT 50")
    for row in rows:
        result = _image_export_result(row["export_id"])
        if result:
            return result
    return None


@app.post("/api/exports/images/{export_id}/open")
def api_open_image_export(export_id: str, request: Request):
    _require_export_access(request)
    result = _image_export_result(export_id)
    if not result:
        err(404, "图片导出目录不存在")
    if os.name != "nt":
        err(501, "当前系统不支持自动打开目录，请复制显示的路径")
    try:
        os.startfile(result["dir"])
    except OSError as exc:
        logger.warning("无法打开图片导出目录：%s", exc)
        err(500, "无法打开文件夹，请使用显示的完整路径")
    return {"ok": True, "dir": result["dir"]}


@app.get("/api/logs")
def api_logs(sample_id: str | None = None, run_id: str | None = None,
             page: int = 1, page_size: int = 50):
    db = get_db()
    where, params = [], []
    if sample_id:
        where.append("sample_id=?")
        params.append(sample_id)
    if run_id:
        where.append("run_id=?")
        params.append(run_id)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.query_one(f"SELECT COUNT(*) c FROM audit_event{w}", tuple(params))["c"]
    rows = db.query(f"SELECT * FROM audit_event{w} ORDER BY event_id DESC LIMIT ? OFFSET ?",
                    tuple(params) + (page_size, (page - 1) * page_size))
    for row in rows:
        row.update(time=row["created_at"], action=row["kind"], detail=row["detail_json"])
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


# ---------- mock演示 ----------

@app.post("/api/mock/load")
def api_mock_load():
    err(410, "旧字典演示记录已停用；请使用新版离线构造测试，不导入旧编号")
    try:
        return load_mock_drafts()
    except FileNotFoundError as e:
        err(404, str(e))


# ---------- 原生目录对话框 ----------

@app.post("/api/dialog/pick-directory")
def api_pick_directory():
    if os.name != "nt":
        err(501, "目录选择器仅支持 Windows")
    # 系统 Python 可能未安装 tkinter；调用 Windows 自带的 WinForms 目录选择器。
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner=New-Object System.Windows.Forms.Form; "
        "$owner.TopMost=$true; $owner.ShowInTaskbar=$false; $owner.Opacity=0; $owner.Show(); "
        "$dialog=New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$dialog.Description='选择图片导出目录'; "
        "if($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) "
        "{[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        "[Console]::Write($dialog.SelectedPath)}; $owner.Close()"
    )
    try:
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", script],
                              capture_output=True, text=True, encoding="utf-8", timeout=120,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("目录选择器不可用：%s", exc)
        err(503, "无法打开系统目录选择器，请手动输入路径")
    if proc.returncode != 0:
        logger.warning("目录选择器失败：%s", proc.stderr[-500:])
        err(503, "无法打开系统目录选择器，请手动输入路径")
    return {"path": proc.stdout.strip() or None}


# ---------- 前端静态文件（生产模式；frozen 模式从捆绑目录读取） ----------

_frontend_dist = paths.frontend_dist()
if _frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.error("未处理异常：%s %s", type(exc).__name__, redact(exc))
    return JSONResponse(status_code=500, content={"detail": f"服务器内部错误（{type(exc).__name__}）"})

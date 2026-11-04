"""运行队列：断点续跑、缓存键、暂停/恢复/取消、SSE事件、原始响应不可覆盖。

- 只在用户点击开始后发请求；默认并发1。
- 缓存键 = 双图SHA256 + 字典SHA + 提示词SHA + 模型 + BaseURL + 参数。任一变化即新版本。
- 自动恢复只载入结果，不自动续发付费请求。
- raw_response 落盘为不可覆盖文件并记SHA256。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import paths
from .adapter import SELFCHECK_TEXT, build_messages, request_with_retry
from .db import get_db, utc_now
from .dictionary import load_dictionary, load_prompt, load_schema, verify_pack, sha256_file
from .logging_setup import get_logger
from .preprocess import prepare_pair
from .assessment import assess, PIPELINE_VERSION
from .repair import repair_model_output, NORMALIZER_VERSION
from .compact_policy import apply_policy
from .security import credentials

logger = get_logger()
AUTHORIZED_MODEL = 'qwen3.7-plus'


def require_authorized_model(model):
    if model != AUTHORIZED_MODEL:
        raise ValueError(f'当前只授权{AUTHORIZED_MODEL}；任务模型为{model}，已阻止付费请求。请用当前模型新建任务，勿重试旧模型批次。')


def compute_cache_key(sample_id: str, clean_sha: str, boundary_sha: str, cfg: dict) -> str:
    _, prompt_sha = load_prompt()
    dictionary = load_dictionary()
    payload = {
        "pipeline_version": PIPELINE_VERSION,
        "pack_sha256": dictionary.pack_sha256,
        "pipeline_mode": cfg.get("pipeline_mode", "single"),
        "schema_sha256": load_schema()[1],
        "sample_id": sample_id,
        "clean_sha256": clean_sha,
        "boundary_sha256": boundary_sha,
        "dictionary_sha256": dictionary.sha256,
        "prompt_sha256": prompt_sha,
        "model": cfg.get("model"),
        "base_url": cfg.get("base_url"),
        "temperature": cfg.get("temperature"),
        "max_tokens": cfg.get("max_tokens"),
        "preprocess": cfg.get("preprocess"),
        "selfcheck_sha256": hashlib.sha256(SELFCHECK_TEXT.encode()).hexdigest()[:16],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def find_cache_hit(sample_id: str, cache_key: str, require_valid: bool = False) -> dict | None:
    """复用同缓存键下可复核的结果（含需纠正项），避免为字段纠错重复收费。"""
    db = get_db()
    row = db.query_one(
        "SELECT * FROM response_version WHERE sample_id=? AND cache_key=? ORDER BY version_id DESC",
        (sample_id, cache_key))
    if not row:
        return None
    try:
        validation = json.loads(row["validation_json"])
    except Exception:
        return None
    if not (validation.get("ok") or validation.get("usable")):
        return None
    if require_valid and not validation.get("ok"):
        return None
    return row


class RunManager:
    """单进程队列管理。浏览器关闭后状态存于SQLite，重开不自动续发。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._control: dict[str, str] = {}          # run_id -> pause|cancel
        self._events: dict[str, list[dict]] = {}    # run_id -> [{id,event,data}]
        self._subscribers: dict[str, list[queue.Queue]] = {}
        self._worker: threading.Thread | None = None
        self._pending: queue.Queue[str] = queue.Queue()

    # ---- 事件 ----
    def _emit(self, run_id: str, event: str, data: dict) -> None:
        with self._lock:
            seq = len(self._events.setdefault(run_id, [])) + 1
            item = {"id": seq, "event": event, "data": data}
            self._events[run_id].append(item)
            subs = list(self._subscribers.get(run_id, []))
        for q in subs:
            q.put(item)

    def events_since(self, run_id: str, last_id: int = 0) -> list[dict]:
        with self._lock:
            return [e for e in self._events.get(run_id, []) if e["id"] > last_id]

    def subscribe(self, run_id: str) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subscribers.setdefault(run_id, []).append(q)
        return q

    def unsubscribe(self, run_id: str, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers.get(run_id, []):
                self._subscribers[run_id].remove(q)

    # ---- 控制 ----
    def pause(self, run_id: str) -> None:
        run = get_db().query_one("SELECT status FROM run WHERE run_id=?", (run_id,))
        if not run or run["status"] not in ("queued", "running"):
            raise ValueError("仅排队中或运行中的任务可以暂停")
        with self._lock:
            self._control[run_id] = "pause"
        self._emit(run_id, "run_paused", {"run_id": run_id})

    def resume(self, run_id: str) -> None:
        run=get_db().query_one('SELECT params_json,status FROM run WHERE run_id=?',(run_id,))
        if not run or run['status']!='paused':raise ValueError('仅已暂停任务可以恢复')
        require_authorized_model(json.loads(run['params_json']).get('model'))
        with self._lock:
            self._control.pop(run_id, None)
        db = get_db()
        db.execute("UPDATE run SET status='running' WHERE run_id=?", (run_id,))
        self._pending.put(run_id)
        self._ensure_worker()

    def cancel(self, run_id: str) -> None:
        with self._lock:
            self._control[run_id] = "cancel"
        db = get_db()
        for item in db.query("SELECT sample_id FROM run_item WHERE run_id=? AND status='queued'", (run_id,)):
            sid = item["sample_id"]
            prior = db.query_one("SELECT validation_json FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1", (sid,))
            review = db.query_one("SELECT sample_review_status,draft FROM review_revision WHERE sample_id=?", (sid,))
            state = "none" if not prior else "done" if json.loads(prior["validation_json"]).get("ok") else "attention"
            if review and not review["draft"] and review["sample_review_status"] in ("confirmed", "modified_confirmed"):
                state = "reviewed"
            db.execute("UPDATE sample SET run_state=? WHERE sample_id=? AND run_state='queued'", (state, sid))
        db.execute("UPDATE run_item SET status='skipped',error='已取消，未发送' WHERE run_id=? AND status='queued'", (run_id,))
        db.execute("UPDATE run SET status='cancelled', finished_at=? WHERE run_id=?", (utc_now(), run_id))
        self._emit(run_id, "run_cancelled",
                   {"run_id": run_id,
                    "note": "已停止发送剩余请求；已到达供应商的请求不可撤销、费用不可退回"})

    def _control_state(self, run_id: str) -> str | None:
        with self._lock:
            return self._control.get(run_id)

    # ---- 创建与执行 ----
    def create_run(self, sample_ids: list[str], cfg: dict, note: str = "") -> dict:
        require_authorized_model(cfg.get('model'))
        db = get_db()
        if not isinstance(cfg.get("max_requests_per_run", 10), int) or not 1 <= cfg.get("max_requests_per_run", 10) <= 500:
            raise ValueError("本轮最大请求数必须为 1–500 的整数")
        sample_ids = list(dict.fromkeys(sample_ids))
        key, source = credentials.resolve()
        if not key:
            raise PermissionError("未配置API Key，未创建运行、未发起任何请求")
        if cfg.get("pipeline_mode", "single")=="two_step" and cfg.get("max_requests_per_run",10)<2: raise ValueError("两步识别的基础调用数上限至少为2")
        verify_pack()
        if cfg.get("pipeline_mode", "single") not in ("single", "two_step"): raise ValueError("未知识别模式")
        run_id = "run_" + time.strftime("%Y%m%d_%H%M%S", time.gmtime()) + "_" + uuid.uuid4().hex[:4]
        params_snapshot = {
            "model": cfg.get("model"), "base_url": cfg.get("base_url"),
            "temperature": cfg.get("temperature"), "max_tokens": cfg.get("max_tokens"),
            "timeout_sec": cfg.get("timeout_sec"), "preprocess": cfg.get("preprocess"),
            "max_requests_per_run": cfg.get("max_requests_per_run", 10),
            "concurrency": 1, "key_source": source,
            "pack_id": load_dictionary().version, "pack_sha256": load_dictionary().pack_sha256,
            "explanation_version": load_dictionary().manifest.get('explanation_version'),
            "pipeline_mode": cfg.get("pipeline_mode", "single"),
        }
        db.execute("INSERT INTO run(run_id,status,params_json,created_at,note) VALUES(?,?,?,?,?)",
                   (run_id, "queued", json.dumps(params_snapshot, ensure_ascii=False), utc_now(), note))
        queued, skipped = 0, []
        max_req = max(1, int(cfg.get("max_requests_per_run") or 10) // (2 if cfg.get("pipeline_mode", "single")=="two_step" else 1))
        for sid in sample_ids[:max_req]:
            busy = db.query_one("SELECT 1 FROM run_item WHERE sample_id=? AND status IN ('queued','running')", (sid,))
            if busy:
                skipped.append({"sample_id": sid, "reason": "已在队列中，不重复提交"})
                continue
            pair = db.query_one("SELECT * FROM image_pair WHERE sample_id=?", (sid,))
            if not pair:
                skipped.append({"sample_id": sid, "reason": "无配对图片，请先扫描"})
                continue
            if not db.query_one('SELECT 1 FROM sample WHERE sample_id=? AND in_manifest=1',(sid,)):
                skipped.append({'sample_id':sid,'reason':'不在正式清单'});continue
            if (pair['clean_width'],pair['clean_height'])!=(pair['boundary_width'],pair['boundary_height']):
                skipped.append({'sample_id':sid,'reason':'双图尺寸不一致'});continue
            ck = compute_cache_key(sid, pair["clean_sha256"], pair["boundary_sha256"], cfg)
            if find_cache_hit(sid, ck):
                logger.info("样本%s：缓存命中，复用既有结果，不发请求", sid)
                skipped.append({"sample_id": sid, "reason": "cache_hit：输入未变化，已复用既有结果，不重复收费"})
                db.execute("INSERT INTO run_item(run_id,sample_id,status,attempts,cache_key) VALUES(?,?,?,?,?)",
                           (run_id, sid, "skipped", 0, ck))
                continue
            db.execute("INSERT INTO run_item(run_id,sample_id,status,attempts,cache_key) VALUES(?,?,?,?,?)",
                       (run_id, sid, "queued", 0, ck))
            db.execute("UPDATE sample SET run_state='queued', updated_at=? WHERE sample_id=?",
                       (utc_now(), sid))
            queued += 1
        for sid in sample_ids[max_req:]:
            skipped.append({"sample_id": sid, "reason": f"超过本轮最大请求数{max_req}"})
        db.audit("run_create", {"run_id": run_id, "queued": queued, "skipped": len(skipped),
                                "params": params_snapshot}, run_id=run_id)
        logger.info("创建运行%s：入队%d个，跳过%d个（模型%s）",
                    run_id, queued, len(skipped), cfg.get("model"))
        if queued:
            self._pending.put(run_id)
            self._ensure_worker()
        else:
            db.execute("UPDATE run SET status='done', finished_at=? WHERE run_id=?", (utc_now(), run_id))
        return {"run_id": run_id, "queued": queued, "skipped": skipped}

    def retry_item(self, run_id: str, sample_id: str) -> dict:
        db = get_db()
        run=db.query_one('SELECT params_json FROM run WHERE run_id=?',(run_id,))
        if not run:raise ValueError('运行不存在')
        require_authorized_model(json.loads(run['params_json']).get('model'))
        item = db.query_one("SELECT * FROM run_item WHERE run_id=? AND sample_id=?", (run_id, sample_id))
        if not item or item["status"] != "failed":
            raise ValueError("仅允许失败项单独重试")
        with self._lock:
            self._control.pop(run_id, None)
        db.execute("UPDATE run_item SET status='queued', error=NULL WHERE run_id=? AND sample_id=?",
                   (run_id, sample_id))
        db.execute("UPDATE run SET status='queued', finished_at=NULL WHERE run_id=?", (run_id,))
        self._pending.put(run_id)
        self._ensure_worker()
        return {"ok": True}

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            self._worker = threading.Thread(target=self._work_loop, daemon=True)
            self._worker.start()

    def _work_loop(self) -> None:
        while True:
            try:
                run_id = self._pending.get(timeout=2)
            except queue.Empty:
                return
            try:
                self._execute_run(run_id)
            except Exception as e:  # 队列级兜底，不泄漏密钥
                logger.exception("运行%s异常：%s", run_id, type(e).__name__)
                get_db().execute("UPDATE run SET status='failed', finished_at=? WHERE run_id=?",
                                 (utc_now(), run_id))

    def _execute_run(self, run_id: str) -> None:
        db = get_db()
        run = db.query_one("SELECT * FROM run WHERE run_id=?", (run_id,))
        if not run or run["status"] in ("cancelled",):
            return
        db.execute("UPDATE run SET status='running' WHERE run_id=?", (run_id,))
        params = json.loads(run["params_json"])
        items = db.query("SELECT * FROM run_item WHERE run_id=? AND status IN ('queued','failed') ORDER BY rowid",
                         (run_id,))
        for item in items:
            state = self._control_state(run_id)
            if state == "cancel":
                db.execute("UPDATE run_item SET status='skipped', error='已取消' WHERE run_id=? AND sample_id=? AND status='queued'",
                           (run_id, item["sample_id"]))
                continue
            if state == "pause":
                db.execute("UPDATE run SET status='paused' WHERE run_id=?", (run_id,))
                return  # resume 时重新入队由 resume->ensure_worker 处理
            if item["status"] != "queued":
                continue
            self._process_item(run_id, item, params)
        # 全部结束
        remaining = db.query_one(
            "SELECT COUNT(*) c FROM run_item WHERE run_id=? AND status='queued'", (run_id,))["c"]
        if remaining == 0 and self._control_state(run_id) != "cancel":
            failed = db.query_one(
                "SELECT COUNT(*) c FROM run_item WHERE run_id=? AND status='failed'", (run_id,))["c"]
            db.execute("UPDATE run SET status=?, finished_at=? WHERE run_id=?",
                       ("failed" if failed and failed == db.query_one(
                           "SELECT COUNT(*) c FROM run_item WHERE run_id=? AND status!='skipped'",
                           (run_id,))["c"] else "done", utc_now(), run_id))
            logger.info("运行%s结束：失败%d个", run_id, failed)
            self._emit(run_id, "run_done", {"run_id": run_id, "failed": failed})

    def _process_item(self, run_id: str, item: dict, params: dict) -> None:
        db = get_db()
        sid = item["sample_id"]
        try:require_authorized_model(params.get('model'))
        except ValueError as exc:
            self.cancel(run_id)
            db.audit('blocked_unapproved_model',{'model':params.get('model'),'reason':str(exc)},run_id=run_id,sample_id=sid)
            return
        db.execute("UPDATE run_item SET status='running', attempts=attempts+1 WHERE run_id=? AND sample_id=?",
                   (run_id, sid))
        db.execute("UPDATE sample SET run_state='running', updated_at=? WHERE sample_id=?",
                   (utc_now(), sid))
        self._emit(run_id, "item_start", {"sample_id": sid})
        self._set_stage(run_id, sid, 'preparing')
        pair = db.query_one("SELECT * FROM image_pair WHERE sample_id=?", (sid,))
        key, source = credentials.resolve()
        if not key:
            self._fail_item(run_id, sid, "未配置API Key（来源已失效），已停止队列")
            self.cancel(run_id)
            return
        try:
            pp = params.get("preprocess") or {"mode": "original", "long_edge": 2560}
            # image_pair stores paths relative to TOOL_DIR after the 2.2 migration.
            # Resolve both current and legacy absolute paths through one entry point.
            pre_c, pre_b = prepare_pair(paths.from_stored(pair["clean_path"]),
                                        paths.from_stored(pair["boundary_path"]),
                                        mode=pp.get("mode", "original"),
                                        long_edge=int(pp.get("long_edge") or 2560))
            import base64
            dictionary=load_dictionary(params['pack_id'])
            verify_pack(params['pack_id'])
            if dictionary.pack_sha256!=params['pack_sha256']:raise ValueError('批次规则包发生变化')
            for kind in ('clean','boundary'):
                if sha256_file(paths.from_stored(pair[kind+'_path']))!=pair[kind+'_sha256']:
                    raise ValueError('原图片已变化，请重新扫描后创建新批次')
            req_meta = {
                "pack_id": dictionary.version, "pack_sha256": dictionary.pack_sha256,
                "schema_version": dictionary.manifest['schema_version'], "prompt_version": dictionary.manifest['prompt_version'],
                "explanation_version": dictionary.manifest.get('explanation_version'),
                "pipeline_version": PIPELINE_VERSION, "pipeline_mode": params.get('pipeline_mode','single'),
                "normalizer_version": NORMALIZER_VERSION,
                "clean_sha256": pair['clean_sha256'], "boundary_sha256": pair['boundary_sha256'],
                "sent_clean_sha256": hashlib.sha256(base64.b64decode(pre_c.data_url.split(',',1)[1])).hexdigest(),
                "sent_boundary_sha256": hashlib.sha256(base64.b64decode(pre_b.data_url.split(',',1)[1])).hexdigest(),
                "model": params.get("model"), "base_url": params.get("base_url"),
                "temperature": params.get("temperature"), "max_tokens": params.get("max_tokens"),
                "timeout_sec": params.get("timeout_sec"),
                "preprocess": {"clean": pre_c.params, "boundary": pre_b.params,
                               "orig_sizes": {"clean": list(pre_c.orig_size), "boundary": list(pre_b.orig_size)},
                               "sent_sizes": {"clean": list(pre_c.sent_size), "boundary": list(pre_b.sent_size)}},
                "prompt_sha256": dictionary.manifest["files"]["prompt.txt"],
                "selfcheck_sha256": hashlib.sha256(SELFCHECK_TEXT.encode()).hexdigest(),
                "dictionary_sha256": dictionary.sha256,
                "schema_sha256": dictionary.schema_sha256,
                "key_source": source,
            }
            t0 = time.monotonic()
            logger.info("样本%s：发起请求（模型%s）", sid, params.get("model"))
            def invoke(stage, upstream=None):
                nonlocal req_meta
                self._set_stage(run_id, sid, stage)
                req_meta={**req_meta,'stage':stage,'upstream_sha256':hashlib.sha256(json.dumps(upstream,ensure_ascii=False,sort_keys=True).encode()).hexdigest() if upstream else None}
                messages=build_messages(sid,pre_c.data_url,pre_b.data_url,params['pack_id'],stage,upstream)
                return request_with_retry(key,params['base_url'],params['model'],messages,
                    float(params.get('temperature') or 0),int(params.get('max_tokens') or 16384),int(params.get('timeout_sec') or 180))
            if params.get('pipeline_mode','single')=='two_step':
                cached=find_cache_hit(sid,item['cache_key']+':instances',require_valid=True)
                if cached:
                    upstream=json.loads(cached['model_response_json'])
                    db.execute('UPDATE run_item SET version_id=? WHERE run_id=? AND sample_id=?',(cached['version_id'],run_id,sid))
                    logger.info('样本%s：复用已通过的实例阶段版本%d，仅继续关系阶段',sid,cached['version_id'])
                else:
                    first=invoke('instances')
                    upstream,first_report=assess(first.data,sid,truncated=first.finish_reason=='length',dictionary=dictionary)
                    if first.ok and first_report['ok'] and upstream.get('relations'):
                        first_report['ok']=False;first_report['semantic_errors'].append('实例阶段不应提前输出关系')
                    first_id=self._save_version(sid,run_id,item['cache_key']+':instances',req_meta,first,first_report,first.latency_ms,working_data=upstream)
                    db.execute('UPDATE run_item SET version_id=? WHERE run_id=? AND sample_id=?',(first_id,run_id,sid))
                    problems=first_report['schema_errors']+first_report['semantic_errors']
                    logger.info('样本%s：实例阶段版本%d，请求%s，finish=%s，耗时%dms，tokens=%s，规范化%d项，校验%s%s',
                        sid,first_id,'成功' if first.ok else '失败',first.finish_reason,first.latency_ms,
                        (first.usage or {}).get('total_tokens'),len(first_report['repairs']),
                        '通过' if first_report['ok'] else '未通过','：'+'；'.join(problems[:3]) if problems else '')
                    if not first.ok or not first_report['ok']:
                        self._fail_item(run_id,sid,'实例阶段未通过：'+(first.error_detail or '；'.join(problems[:3]) or '请检查实例字段与双图配对'))
                        if first.error_class in ('auth_401','auth_403','billing'):self.cancel(run_id)
                        return
                if self._control_state(run_id) in ('pause','cancel'):
                    paused=self._control_state(run_id)=='pause'
                    db.execute("UPDATE run_item SET status=? WHERE run_id=? AND sample_id=?",('queued' if paused else 'skipped',run_id,sid))
                    db.execute("UPDATE sample SET run_state='attention' WHERE sample_id=?",(sid,))
                    if paused:db.execute("UPDATE run SET status='paused' WHERE run_id=?",(run_id,))
                    return
                result=invoke('relations',upstream)
                if result.ok:
                    # Compare the same canonical empty-text convention; keep raw data intact.
                    comparable,_=repair_model_output(result.data)
                    comparable,_,_=apply_policy(comparable,dictionary)
                    for collection,field in (('objects','instance_id'),('context_evidence','evidence_id')):
                        rows=comparable.get(collection,[]) if isinstance(comparable,dict) else []
                        lookup={x.get(field):x for x in rows if isinstance(x,dict)}
                        if any(lookup.get(x[field])!=x for x in upstream[collection]):
                            result.ok=False;result.error_class='upstream_conflict';result.error_detail='关系阶段改写了已有实例/语境；保留第一步，请人工检查原响应';break
            else:
                result=invoke('combined')
            latency = int((time.monotonic() - t0) * 1000)
            if result.ok:
                usage = result.usage or {}
                logger.info(
                    "样本%s：最终请求成功，累计处理%dms，tokens(prompt=%s, completion=%s)，request_id=%s",
                    sid, latency, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                    result.request_id)
            else:
                logger.warning("样本%s：请求失败 %s：%s", sid, result.error_class, result.error_detail)
            if result.error_class in ("auth_401", "auth_403", "billing"):
                # 认证失败立即停队列
                self._fail_item(run_id, sid, result.error_detail or "认证失败")
                db.audit("auth_failed_stop_queue", {"run_id": run_id}, run_id=run_id, sample_id=sid)
                self.cancel(run_id)
                self._emit(run_id, "run_cancelled",
                           {"run_id": run_id, "note": "认证失败，已停止剩余队列；未自动更换模型、地域或Key"})
                return
            if not result.ok:
                if result.raw_text:
                    _, bad_report = assess(result.data, sid, truncated=result.finish_reason == "length")
                    bad_report['ok']=False
                    bad_report['semantic_errors'].append(result.error_detail or '请求/阶段异常')
                    req_meta['stage']=req_meta.get('stage','unknown')+'_failed'
                    self._save_version(sid, run_id, item["cache_key"], req_meta, result, bad_report, latency)
                self._fail_item(run_id, sid, f"{result.error_class}: {result.error_detail}")
                return
            # 自动修复模型的常见无歧义偏差（坐标1000→999等），修复项记录在案
            self._set_stage(run_id, sid, 'validating')
            repaired_data, validation = assess(result.data, sid,
                                                truncated=(result.finish_reason == "length"),dictionary=dictionary)
            outcome = "done" if validation["ok"] else "attention" if validation["usable"] else "failed"
            version_id = self._save_version(
                sid, run_id, item["cache_key"], req_meta, result, validation, latency,
                working_data=repaired_data)
            if validation["ok"]:
                logger.info("样本%s：校验通过（警告%d条），版本%d", sid,
                            len(validation["semantic_warnings"]), version_id)
            else:
                logger.warning(
                    "样本%s：校验未通过，结果已保留为版本%d。具体问题：%s", sid, version_id,
                    "；".join((validation["schema_errors"]+validation["semantic_errors"])[:5]))
            db.execute("UPDATE run_item SET status=?, version_id=?, error=? WHERE run_id=? AND sample_id=?",
                       (outcome, version_id,
                        None if validation["ok"] else ("结果已返回，可人工纠正：" if validation['usable'] else "响应结构异常：")+'；'.join((validation['schema_errors']+validation['semantic_errors'])[:2]),
                        run_id, sid))
            db.execute("UPDATE sample SET run_state=?, updated_at=? WHERE sample_id=?",
                       (outcome, utc_now(), sid))
            db.audit("item_done", {"version_id": version_id, "validation_ok": validation["ok"],
                                   "retries": result.retries, "latency_ms": latency},
                     run_id=run_id, sample_id=sid)
            self._emit(run_id, "item_done" if validation["usable"] else "item_failed",
                       {"sample_id": sid, "version_id": version_id,
                        "validation_ok": validation["ok"],
                        "semantic_errors": validation["semantic_errors"][:5]})
        except PermissionError as e:
            self._fail_item(run_id, sid, str(e))
        except Exception as e:
            logger.exception("样本%s：本地处理失败（%s）", sid, type(e).__name__)
            self._fail_item(run_id, sid, f"{type(e).__name__}（已脱敏）")

    def _set_stage(self, run_id: str, sid: str, stage: str) -> None:
        started = utc_now()
        get_db().execute('UPDATE run_item SET stage=?,stage_started_at=? WHERE run_id=? AND sample_id=?',
                         (stage, started, run_id, sid))
        self._emit(run_id, 'item_stage', {'sample_id': sid, 'stage': stage, 'stage_started_at': started})

    def _fail_item(self, run_id: str, sid: str, error: str) -> None:
        db = get_db()
        db.execute("UPDATE run_item SET status='failed', error=? WHERE run_id=? AND sample_id=?",
                   (error, run_id, sid))
        db.execute("UPDATE sample SET run_state='failed', updated_at=? WHERE sample_id=?",
                   (utc_now(), sid))
        db.audit("item_failed", {"error": error}, run_id=run_id, sample_id=sid)
        self._emit(run_id, "item_failed", {"sample_id": sid, "error": error})

    def _save_version(self, sid: str, run_id: str, cache_key: str, req_meta: dict,
                      result, validation: dict, latency_ms: int,
                      working_data: dict | None = None) -> int:
        """保存不可覆盖的raw响应文件 + response_version行。

        raw文件永远保存模型原始输出；库内 model_response_json 保存修复后的工作副本
        （未修复时与原始一致）。"""
        db = get_db()
        response_meta = {
            "model": result.response_model, "request_id": result.request_id,
            "usage": result.usage, "finish_reason": result.finish_reason,
            "latency_ms": latency_ms, "retries": result.retries,
            "request_latency_ms": result.latency_ms,
            "attempts": result.attempts_detail,
        }
        envelope = {
            "metadata": {"producer": "样本界面视觉预识别与人工复核工具",
                         "created_at_utc": utc_now(), "sample_id": sid, "run_id": run_id,
                         "request": req_meta, "response": response_meta},
            "raw_text": result.raw_text,
            "model_response": result.data,
            "validation_report": validation,
        }
        run_dir = paths.RUNS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        # 不可覆盖：同名加序号
        base = run_dir / f"{sid}.raw.json"
        fp, n = base, 1
        while fp.exists():
            fp = run_dir / f"{sid}.raw.{n}.json"
            n += 1
        text = json.dumps(envelope, ensure_ascii=False, indent=1)
        fp.write_bytes(text.encode("utf-8"))
        raw_sha = hashlib.sha256(text.encode()).hexdigest()
        cur = db.execute(
            "INSERT INTO response_version(sample_id,run_id,is_mock,cache_key,request_json,"
            "response_meta_json,model_response_json,validation_json,raw_file,raw_sha256,created_at)"
            " VALUES(?,?,0,?,?,?,?,?,?,?,?)",
            (sid, run_id, cache_key, json.dumps(req_meta, ensure_ascii=False),
             json.dumps(response_meta, ensure_ascii=False),
             json.dumps(working_data if working_data is not None else result.data,
                        ensure_ascii=False),
             json.dumps(validation, ensure_ascii=False), paths.to_stored(fp), raw_sha, utc_now()))
        return int(cur.lastrowid)


run_manager = RunManager()


def recover_interrupted_runs():
    """Startup only: preserve queue, never reissue an uncertain paid request."""
    db = get_db()
    for row in db.query("SELECT run_id FROM run WHERE status IN ('queued','running','paused')"):
        rid = row["run_id"]
        for item in db.query("SELECT sample_id FROM run_item WHERE run_id=? AND status='running'", (rid,)):
            db.execute("UPDATE sample SET run_state='failed' WHERE sample_id=?", (item["sample_id"],))
        db.execute("UPDATE run_item SET status='failed',error='上次进程中断，供应商费用和结果未知；未自动重发' WHERE run_id=? AND status='running'", (rid,))
        db.execute("UPDATE run SET status='paused' WHERE run_id=?", (rid,))
        db.audit("recover_paused", {"run_id": rid, "automatic_requests": 0}, run_id=rid)

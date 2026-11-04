"""mock演示模式：载入资料包3份Codex试编码草稿。

- 草稿中的人工字段（review_status、traditional_reference_id等）显式剥离到复核层，
  不拿整个试编码对象当模型schema合法输入。
- 生成 is_mock=true 的response_version，界面醒目标注“示例／非Qwen实测／待人工复核”。
- 这份草稿不是金标准；真实试验时不把样本答案加入请求。
"""
from __future__ import annotations

import json
from typing import Any

from . import paths
from .db import get_db, utc_now
from .dictionary import load_dictionary, load_prompt, load_schema
from .review import init_working_copy
from .validate import validate_response

DRAFT_HUMAN_FIELDS = {"review_status", "traditional_reference_id"}


def _strip_draft(obj: dict) -> dict:
    return {k: v for k, v in obj.items() if k not in DRAFT_HUMAN_FIELDS}


def load_mock_drafts() -> dict:
    if not paths.MOCK_DRAFT_PATH.exists():
        raise FileNotFoundError(f"找不到试编码草稿：{paths.MOCK_DRAFT_PATH}")
    raw = json.loads(paths.MOCK_DRAFT_PATH.read_text(encoding="utf-8"))
    db = get_db()
    loaded = []
    for sample in raw.get("samples", []):
        sid = sample["sample_id"]
        model_response = {
            "sample_id": sid,
            "roi_notes": sample.get("roi_notes", ""),
            "objects": [_strip_draft(o) for o in sample.get("objects", [])],
            "relations": [_strip_draft(r) for r in sample.get("relations", [])],
            "issues": list(sample.get("issues", [])),
        }
        validation = validate_response(model_response, sid)
        req_meta = {"model": "mock（Codex草稿，非Qwen实测）", "base_url": None,
                    "temperature": None, "max_tokens": None,
                    "preprocess": None, "prompt_sha256": load_prompt()[1],
                    "dictionary_sha256": load_dictionary().sha256,
                    "schema_sha256": load_schema()[1], "key_source": None}
        resp_meta = {"model": None, "request_id": None, "usage": None,
                     "finish_reason": None, "latency_ms": 0, "retries": 0}
        db.execute(
            "INSERT INTO response_version(sample_id,run_id,is_mock,cache_key,request_json,"
            "response_meta_json,model_response_json,validation_json,raw_file,raw_sha256,created_at)"
            " VALUES(?,NULL,1,NULL,?,?,?,?,NULL,NULL,?)",
            (sid, json.dumps(req_meta, ensure_ascii=False),
             json.dumps(resp_meta, ensure_ascii=False),
             json.dumps(model_response, ensure_ascii=False),
             json.dumps(validation, ensure_ascii=False), utc_now()))
        # 初始化复核工作副本（全部待人工复核；不因草稿自称而自动通过）
        version_id = db.query_one(
            "SELECT version_id FROM response_version WHERE sample_id=? ORDER BY version_id DESC",
            (sid,))["version_id"]
        existing = db.query_one("SELECT sample_id FROM review_revision WHERE sample_id=?", (sid,))
        if not existing:
            items = init_working_copy(sid, model_response)
            db.execute(
                "INSERT INTO review_revision(sample_id,revision,reviewer,sample_review_status,"
                "status_reason,draft,items_json,source_version_id,updated_at)"
                " VALUES(?,1,'','pending','示例草稿，待人工复核',0,?,?,?)",
                (sid, json.dumps(items, ensure_ascii=False), version_id, utc_now()))
        db.execute("INSERT OR IGNORE INTO sample(sample_id,in_manifest,run_state,updated_at)"
                   " VALUES(?,0,'none',?)", (sid, utc_now()))
        db.execute("UPDATE sample SET run_state='done', updated_at=? WHERE sample_id=?",
                   (utc_now(), sid))
        db.audit("mock_load", {"sample_id": sid, "note": "示例／非Qwen实测／待人工复核"}, sample_id=sid)
        loaded.append(sid)
    return {"loaded": loaded}

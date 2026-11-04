"""人工复核：工作副本初始化、乐观锁保存、审计、批量状态。

- 复核层与模型层分离：人工字段（item_review_status/origin/deleted/physical_object_id）
  只存在于 review_revision，不塞入 additionalProperties=false 的模型对象。
- 保存时做完整 schema+语义验证；非法记录可另存草稿，不可导出为已复核正式包。
- 关键修改（删项/归类改变/关系参与者改变）必须填原因。
"""
from __future__ import annotations

import json
from typing import Any

from .db import get_db, utc_now
from .validate import validate_response
from .document import canonical, project
from .dictionary import load_dictionary

RESEARCH_FIELDS = {"analysis_role", "reference_note", "reference_basis"}
HUMAN_FIELDS_OBJ = {"item_review_status", "deleted", "origin", "physical_object_id", "short_name", "type_note"} | RESEARCH_FIELDS
# waypoints：关系连线的手动拐点（纯界面辅助，2.2 起），校验前剥离
HUMAN_FIELDS_REL = {"item_review_status", "deleted", "origin", "waypoints", "human_judgment"} | RESEARCH_FIELDS
HUMAN_RELATION_POLICY = 'human-rv-existence-20261022-v1'

SAMPLE_STATUSES = {"pending", "confirmed", "modified_confirmed", "need_more_images", "rejected"}
ITEM_STATUSES = SAMPLE_STATUSES

KEY_OPS = {"delete", "reclassify", "participants"}


def validate_research_fields(items: dict) -> list[str]:
    errors = []
    for group in ("objects", "relations"):
        for item in items.get(group, []):
            target = item.get("instance_id") or item.get("relation_instance_id")
            if item.get('item_review_status','pending') not in SAMPLE_STATUSES: errors.append(f'{target}: 非法人工复核状态')
            for a in item.get('attributes',[]):
                if a.get('item_review_status','pending') not in SAMPLE_STATUSES:errors.append(f'{target}: 非法属性复核状态')
            if "analysis_role" in item and item["analysis_role"] not in {
                "undecided", "comparison_candidate", "context", "excluded"}:
                errors.append(f"{target}: 非法研究用途")
            for key in ("short_name", "type_note", "reference_note", "reference_basis"):
                if key in item and not isinstance(item[key], str):
                    errors.append(f"{target}: {key} 必须为文字")
            if 'human_judgment' in item:
                decision=item['human_judgment']
                if group!='relations' or not isinstance(decision,dict) or decision.get('policy')!=HUMAN_RELATION_POLICY or decision.get('scope')!='relation_exists' or not isinstance(decision.get('decision_id'),str) or not decision.get('decision_id'):
                    errors.append(f'{target}: 人工关系判断来源无效')
    return errors


def strip_model_view(items: dict[str, Any]) -> dict[str, Any]:
    """从复核工作文档剥离人工字段，得到待验证的模型schema视图。"""
    def clean_obj(o: dict) -> dict:
        return {k: v for k, v in o.items() if k not in HUMAN_FIELDS_OBJ}

    def clean_rel(r: dict) -> dict:
        return {k: v for k, v in r.items() if k not in HUMAN_FIELDS_REL}

    view = canonical(items)
    result = {k: view.get(k) for k in load_dictionary().schema['properties']}
    result['objects']=[clean_obj(o) for o in view.get('objects',[]) if not o.get('deleted') and o.get('item_review_status')!='rejected']
    result['relations']=[clean_rel(r) for r in view.get('relations',[]) if not r.get('deleted') and r.get('item_review_status')!='rejected']
    for owner in result['objects']+result['relations']:
        owner['attributes']=[{k:v for k,v in a.items() if k not in ('item_review_status','attribute_id','deleted')} for a in owner.get('attributes',[]) if not a.get('deleted') and a.get('item_review_status')!='rejected']
    return result



def init_working_copy(sample_id: str, model_response: dict) -> dict[str, Any]:
    """以模型结果初始化复核工作副本：所有记录默认待人工复核。"""
    objects = []
    for o in model_response.get("objects", []):
        objects.append({**o, "item_review_status": "pending", "deleted": False,
                        "origin": "model", "physical_object_id": None})
    relations = []
    for r in model_response.get("relations", []):
        relations.append({**r, "item_review_status": "pending", "deleted": False,
                          "origin": "model"})
    for owner in objects+relations:
        for a in owner.get('attributes',[]): a['item_review_status']='pending'
    return project({**model_response,"sample_id":sample_id,"roi_polygons":[],"objects":objects,"relations":relations})


def validate_review(items, sample_id, dictionary=None, preview=False):
    """Human existence judgments override visual-rule gates, never broken references.

    The model path remains strict. Counts, branch evidence and order are not
    invented by confirmation; unresolved machine checks stay in the report.
    """
    eligible=set()
    for relation in items.get('relations',[]):
        marker=relation.get('human_judgment')
        confirmed=relation.get('item_review_status') in ('confirmed','modified_confirmed')
        if not relation.get('deleted') and relation.get('status')=='observed' and isinstance(marker,dict) and marker.get('policy')==HUMAN_RELATION_POLICY and marker.get('scope')=='relation_exists' and isinstance(marker.get('decision_id'),str) and marker['decision_id'] and (confirmed or preview):
            eligible.add(relation['relation_instance_id'])
    report=validate_response(strip_model_view(items),sample_id,dictionary,human_relations=eligible)
    report['review_policy_version']=HUMAN_RELATION_POLICY
    report['human_confirmed_relations']=sorted(eligible)
    return report


def get_review(sample_id: str) -> dict | None:
    row = get_db().query_one("SELECT * FROM review_revision WHERE sample_id=?", (sample_id,))
    if not row:
        return None
    return {"review_stage":row["review_stage"],"first_reviewed_by":row["first_reviewed_by"],"first_reviewed_at":row["first_reviewed_at"],"second_reviewed_by":row["second_reviewed_by"],"second_reviewed_at":row["second_reviewed_at"],"revision": row["revision"], "updated_at": row["updated_at"],
            "reviewer": row["reviewer"] or "",
            "sample_review_status": row["sample_review_status"],
            "status_reason": row["status_reason"] or "",
            "draft": bool(row["draft"]),
            "source": row["source"] if "source" in row.keys() else "local",
            "source_version_id": row["source_version_id"],
            "items": project(json.loads(row["items_json"]), load_dictionary(json.loads(row["items_json"]).get("provenance",{}).get("review_pack_id") or json.loads(row["items_json"]).get("provenance",{}).get("pack_id")))}


def _validate_changes(changes: list[dict]) -> list[str]:
    errs = []
    for ch in changes or []:
        if ch.get("op") in KEY_OPS and not (ch.get("reason") or "").strip():
            errs.append(f"关键修改（{ch.get('op')}:{ch.get('target')}）必须填写原因")
    return errs


def save_review(sample_id: str, payload: dict) -> dict:
    with get_db().transaction():
        return _save_review(sample_id, payload)


def _save_review(sample_id: str, payload: dict) -> dict:
    db = get_db()
    current = db.query_one("SELECT * FROM review_revision WHERE sample_id=?", (sample_id,))
    cur_rev = current["revision"] if current else 0
    req_rev = int(payload.get("revision", -1))
    if req_rev != cur_rev:
        raise ConflictError(f"版本冲突：您基于revision {req_rev}编辑，服务端已为revision {cur_rev}。请刷新后重试。",
                            current_revision=cur_rev)
    items = payload.get("items")
    if not isinstance(items, dict):
        raise ValueError("items必须是复核工作文档对象")
    if "status_reason" in payload and not isinstance(payload["status_reason"], str):
        raise ValueError("随手记必须为文字")
    items["sample_id"] = sample_id
    old_items = canonical(json.loads(current["items_json"])) if current else None
    auxiliary_only = False
    if old_items is not None and payload.get("draft") and not payload.get("review_action") and payload.get("source") != "imported":
        incoming = canonical(items)
        previous_objects = old_items.get("objects", [])
        incoming_objects = incoming.get("objects", [])
        previous_by_id = {obj["instance_id"]: obj for obj in previous_objects}
        incoming_by_id = {obj["instance_id"]: obj for obj in incoming_objects}
        auxiliary_only = (
            (previous_objects != incoming_objects or payload.get("status_reason", current["status_reason"]) != current["status_reason"])
            and len(previous_objects) == len(incoming_objects) == len(previous_by_id) == len(incoming_by_id)
            and previous_by_id == incoming_by_id
            and {k: v for k, v in old_items.items() if k not in ("objects", "provenance")}
            == {k: v for k, v in incoming.items() if k not in ("objects", "provenance")}
        )
        if auxiliary_only:
            payload = dict(payload, reviewer=current["reviewer"], source=current["source"],
                           sample_review_status=current["sample_review_status"],
                           status_reason=payload.get("status_reason", current["status_reason"]), draft=bool(current["draft"]))
    from .review_stages import normalize_items, required_role_errors
    second=payload.get('review_action')=='second_review'
    if second:
        items=normalize_items(items,payload.get('reviewer') or '', 'researcher_final')
        payload=dict(payload, draft=False, sample_review_status='confirmed')
    status = payload.get("sample_review_status", "pending")
    if status not in SAMPLE_STATUSES:
        raise ValueError(f"非法样本复核状态：{status}")
    change_errors = _validate_changes(payload.get("changes") or [])
    if change_errors:
        raise ValidationFailed(change_errors)

    metadata_errors = validate_research_fields(items)
    if metadata_errors:
        raise ValidationFailed(metadata_errors)
    model_view = strip_model_view(items)
    source_id=payload.get('source_version_id') or (current or {}).get('source_version_id')
    if current and source_id != current['source_version_id']:
        raise ConflictError('当前人工工作绑定另一模型版本，不能自动覆盖；请明确切换新分支',cur_rev)
    source=db.query_one('SELECT * FROM response_version WHERE version_id=? AND sample_id=?',(source_id,sample_id)) if source_id else None
    if source_id and not source: raise ValueError('复核来源模型版本不存在')
    provenance=json.loads(source['request_json']) if source else {'pack_id':load_dictionary().version}
    if source and (provenance.get('stage')=='instances' or provenance.get('stage','').endswith('_failed')) and status in ('confirmed','modified_confirmed') and not auxiliary_only:
        raise ValidationFailed(['两步识别仅完成实例阶段，关系阶段尚未完成；不能确认整样本'])
    source_dictionary=load_dictionary(provenance.get('pack_id'))
    provenance['pack_id']=source_dictionary.version
    provenance['pack_sha256']=source_dictionary.pack_sha256
    review_pack=payload.get('review_pack_id') or items.get('provenance',{}).get('review_pack_id')
    dictionary=load_dictionary(review_pack) if review_pack else source_dictionary
    if review_pack:
        provenance['review_pack_id']=dictionary.version
        provenance['review_pack_sha256']=dictionary.pack_sha256
        provenance['review_interface']='compact-v4'

    pair=db.query_one('SELECT clean_sha256,boundary_sha256 FROM image_pair WHERE sample_id=?',(sample_id,))
    if pair:
        for k in ('clean_sha256','boundary_sha256'):
            if provenance.get(k) and provenance[k]!=pair[k]: raise ValueError('图片已变化，不能继承此来源复核')
            provenance[k]=pair[k]
    items=canonical(items)
    items['provenance'] = old_items['provenance'] if auxiliary_only and 'provenance' in old_items else provenance
    if second:
        role_errors=required_role_errors(items,dictionary)
        if role_errors:raise ValidationFailed(role_errors)
    validation = validate_review(items, sample_id, dictionary)
    if validation['human_confirmed_relations'] and not auxiliary_only:
        provenance['review_policy_version']=HUMAN_RELATION_POLICY
        for relation in items.get('relations',[]):
            if relation['relation_instance_id'] not in validation['human_confirmed_relations']:continue
            marker=relation['human_judgment']
            marker.setdefault('confirmed_at',utc_now())
            marker.setdefault('reviewer',payload.get('reviewer') or '')
            marker['rule_warnings']=[e for e in validation['human_rule_exceptions'] if e['owner']==relation['relation_instance_id']]
    draft = bool(payload.get("draft"))
    if not validation["ok"] and not draft and not auxiliary_only:
        raise ValidationFailed(
            ["记录未通过验证，不能保存为正式复核版本；可改存草稿："]
            + validation["schema_errors"] + validation["semantic_errors"])
    if validation["ok"] and not draft and not auxiliary_only and status in ("confirmed", "modified_confirmed"):
        unreviewed = [o["instance_id"] for o in items.get("objects", [])
                      if not o.get("deleted") and o.get("item_review_status") not in ("confirmed","modified_confirmed","rejected")]
        unreviewed += [r["relation_instance_id"] for r in items.get("relations", [])
                       if not r.get("deleted") and r.get("item_review_status") not in ("confirmed","modified_confirmed","rejected")]
        unreviewed += [f"{o.get('instance_id') or o.get('relation_instance_id')}:{a['a_id']}" for o in items.get('objects',[])+items.get('relations',[]) if not o.get('deleted') and o.get('item_review_status')!='rejected' for a in o.get('attributes',[]) if not a.get('deleted') and a.get('item_review_status','pending') not in ('confirmed','modified_confirmed','rejected')]
        unreviewed += [r['relation_instance_id'] for r in items.get('relations',[]) if not r.get('deleted') and r.get('item_review_status')!='rejected' and r.get('status')!='observed']
        if unreviewed:
            raise ValidationFailed(
                [f"仍有{len(unreviewed)}个对象或关系待复核（如{unreviewed[:3]}），不能整样本标为已确认；"
                 "请逐项确认、补证或不采用"])

    new_rev = cur_rev + 1
    db.execute(
        "INSERT INTO review_revision(sample_id,revision,reviewer,sample_review_status,status_reason,"
        "draft,items_json,source_version_id,source,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(sample_id) DO UPDATE SET revision=excluded.revision,"
        " reviewer=excluded.reviewer, sample_review_status=excluded.sample_review_status,"
        " status_reason=excluded.status_reason, draft=excluded.draft,"
        " items_json=excluded.items_json, source_version_id=excluded.source_version_id,"
        " source=excluded.source, updated_at=excluded.updated_at",
        (sample_id, new_rev, payload.get("reviewer") or "", status,
         payload.get("status_reason") or "", 1 if draft else 0,
         json.dumps(items, ensure_ascii=False), source_id,
         payload.get("source") or "local", utc_now()))
    # Imports can only complete the first review. A changed final record needs
    # another explicit final click; unchanged autosaves do not downgrade it.
    changed = old_items != canonical(items) or (current and (current['sample_review_status'] != status or bool(current['draft']) != draft))
    if auxiliary_only:
        stage = current["review_stage"]
    else:
        stage = 'second_reviewed' if second else ('first_reviewed' if payload.get('source') == 'imported' or changed or not current else current['review_stage'])
    first_by=(current or {}).get('first_reviewed_by') or ((current or {}).get('reviewer') or payload.get('reviewer') or '')
    first_at=(current or {}).get('first_reviewed_at') or ((current or {}).get('updated_at') or utc_now())
    db.execute("UPDATE review_revision SET review_stage=?,first_reviewed_by=?,first_reviewed_at=?,second_reviewed_by=?,second_reviewed_at=? WHERE sample_id=?",
        (stage,first_by,first_at,(payload.get('reviewer') or '') if second else (current or {}).get('second_reviewed_by',''),utc_now() if second else (current or {}).get('second_reviewed_at',''),sample_id))
    if not auxiliary_only:
        db.execute("UPDATE sample SET run_state=?, updated_at=? WHERE sample_id=?",
                   ("reviewed" if not draft and status in ("confirmed", "modified_confirmed") else "done",
                    utc_now(), sample_id))
    db.execute('INSERT INTO review_history(sample_id,revision,source_version_id,payload_json,created_at) VALUES(?,?,?,?,?)',
        (sample_id,new_rev,source_id,json.dumps({'items':items,'sample_review_status':status,'status_reason':payload.get('status_reason') or '', 'draft':draft,'review_stage':stage},ensure_ascii=False),utc_now()))
    for ch in payload.get("changes") or []:
        db.audit("review_edit", ch, sample_id=sample_id, actor=payload.get("reviewer") or None)
    db.audit("review_save", {"revision": new_rev, "status": status, "draft": draft,
                             "validation_ok": validation["ok"], "review_stage":stage,
                             "review_policy_version":HUMAN_RELATION_POLICY,
                             "human_confirmed_relations":validation['human_confirmed_relations']},
             sample_id=sample_id, actor=payload.get("reviewer") or None)
    return get_review(sample_id)


def batch_status(sample_id: str, payload: dict) -> dict:
    """批量确认：只作用于明确列出的实例ID，保留审核人与时间。"""
    review = get_review(sample_id)
    if not review:
        raise LookupError("尚无复核版本")
    if payload.get("revision") != review["revision"]:
        raise ConflictError("版本冲突，请保留当前修改并重新打开最新版本", review["revision"])
    ids = set((payload.get("scope") or {}).get("instance_ids") or [])
    if not ids:
        raise ValueError("批量确认必须明确作用范围（instance_ids）")
    status = payload.get("status")
    if status not in ITEM_STATUSES:
        raise ValueError(f"非法状态：{status}")
    items = review["items"]
    touched = 0
    for coll in ("objects", "relations"):
        key = "instance_id" if coll == "objects" else "relation_instance_id"
        for it in items.get(coll, []):
            if it.get(key) in ids:
                it["item_review_status"] = status
                touched += 1
    return save_review(sample_id, {
        "revision": review["revision"], "reviewer": payload.get("reviewer") or "",
        "sample_review_status": review["sample_review_status"],
        "status_reason": review["status_reason"], "draft": review["draft"],
        "items": items, "source_version_id": review.get("source_version_id"),
        "changes": [{"op": "status", "target": sorted(ids), "field": "item_review_status",
                     "before": "pending等", "after": status,
                     "reason": payload.get("reason") or "批量状态"}],
        "allow_incomplete_items": True,
    }) | {"touched": touched}


class ConflictError(Exception):
    def __init__(self, msg: str, current_revision: int) -> None:
        super().__init__(msg)
        self.current_revision = current_revision


class ValidationFailed(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("；".join(errors))
        self.errors = errors

"""团队协作：导入「已复核导出 JSON」+ 复核情况总览。

导入规则：
- 只接受工具「导出已复核 JSON」的 envelope（metadata.sample_id + review_items）。
- 导入前完整跑 schema+语义校验；不通过则跳过并给出原因。
- 本地已有不同内容的复核记录时报告冲突，force=True 才覆盖（覆盖写为新修订并记审计）。
- 导入来源标记 source='imported'，便于总览区分本机/团队记录。
"""
from __future__ import annotations

import json
import re
from typing import Any

from .db import get_db, utc_now
from .review import SAMPLE_STATUSES, strip_model_view, validate_research_fields, validate_review
from .validate import validate_response


def _norm_envelope(env: Any) -> dict | None:
    if not isinstance(env, dict):
        return None
    meta = env.get("metadata")
    if not isinstance(meta, dict):
        return None
    items = env.get("review_items")
    if not isinstance(items, dict):
        return None
    sid = meta.get("sample_id") or items.get("sample_id")
    if not sid:
        return None
    return {
        "sample_id": str(sid),
        "items": items,
        "reviewer": str(meta.get("reviewer") or ""),
        "status": meta.get("sample_review_status") or "pending",
        "status_reason": str(meta.get("status_reason") or ""),
        "updated_at": str(meta.get("updated_at") or ""),
    }


def import_reviews(envelopes: list[Any], force: bool = False) -> dict:
    from .dictionary import load_dictionary, verify_pack
    from .review import save_review, ConflictError, ValidationFailed
    from .document import canonical
    import hashlib
    db=get_db(); imported=[]; skipped=[]; conflicts=[]
    # Multiple teammates may return the same sample. No file-order precedence,
    # including force mode: the caller must first select one explicit candidate.
    from collections import Counter
    counts=Counter(e['sample_id'] for raw in envelopes if (e:=_norm_envelope(raw)))
    duplicate_ids={sid for sid,count in counts.items() if count>1}
    skipped.extend({'sample_id':sid,'reason':'同一样本有多份导入文件，请先选择一份'} for sid in sorted(duplicate_ids))
    for raw in envelopes:
        e=_norm_envelope(raw)
        if not e:
            skipped.append({'sample_id':None,'reason':'不是新版复核/团队交接JSON'});continue
        sid=e['sample_id'];meta=raw.get('metadata',{});prov=meta.get('provenance',{})
        if not e['reviewer']:
            e['reviewer']=(db.query_one('SELECT reviewer FROM review_revision WHERE sample_id=?',(sid,)) or {}).get('reviewer') or ''
        if sid in duplicate_ids:continue
        try:
            if not isinstance(prov,dict):raise ValueError('来源元信息无效')
            if meta.get('schema_version')!='huizhou-visual-response-v2':raise ValueError('拒绝旧版或未标版本的结果')
            d=load_dictionary(prov.get('pack_id'));verify_pack(d.version)
            if prov.get('pack_sha256')!=d.pack_sha256:raise ValueError('冻结规则包哈希不一致')
            pair=db.query_one('SELECT * FROM image_pair WHERE sample_id=?',(sid,))
            if not pair:raise ValueError('本地无该样本双图，请先扫描')
            if any(prov.get(k)!=pair[k] for k in ('clean_sha256','boundary_sha256')):raise ValueError('双图哈希不同，拒绝合并')
            review_d=load_dictionary(prov.get('review_pack_id')) if prov.get('review_pack_id') else d
            if prov.get('review_pack_id') and prov.get('review_pack_sha256')!=review_d.pack_sha256:raise ValueError('复核规则包哈希不一致')
            from .review_stages import normalize_items
            items=normalize_items(canonical(e['items']),e['reviewer'],'team_receipt');items['sample_id']=sid
            checked=validate_review(items,sid,review_d)
            draft=meta['draft'] if isinstance(meta.get('draft'),bool) else meta.get('export_version')=='working'
            if not checked['schema_ok']:raise ValueError('记录未通过校验：'+'；'.join((checked['schema_errors']+checked['semantic_errors'])[:3]))
            errors=validate_research_fields(items)
            if errors:raise ValueError('；'.join(errors))
            draft=not checked['ok']
            e['status']='confirmed'
            source_model=raw.get('source_model')
            if source_model is not None and not validate_response(source_model,sid,d)['schema_ok']:raise ValueError('所附来源结果结构无效')
            with db.transaction():
                cur=db.query_one('SELECT * FROM review_revision WHERE sample_id=?',(sid,))
                if cur:
                    existing=canonical(json.loads(cur['items_json']));incoming=canonical(items)
                    existing.pop('provenance',None);incoming.pop('provenance',None)
                    for doc in (existing,incoming):
                        for relation in doc.get('relations',[]):relation.pop('human_judgment',None)
                    same_note = 'status_reason' not in meta or (cur['status_reason'] or '') == e['status_reason']
                    if existing==incoming and same_note and cur['review_stage'] in ('first_reviewed','second_reviewed'):
                        skipped.append({'sample_id':sid,'reason':'与本地相同'});continue
                    if not force:
                        conflicts.append({'sample_id':sid,'reason':'本地已有不同工作，需明确处理冲突','local_reviewer':cur['reviewer'] or '', 'local_updated_at':cur['updated_at'],'imported_reviewer':e['reviewer'],'imported_updated_at':e['updated_at']});continue
                # Content identity, not another machine's integer version_id, binds the source.
                source_document=source_model if source_model is not None else strip_model_view(items)
                source_body=json.dumps(source_document,ensure_ascii=False,sort_keys=True)
                source_checked=validate_response(source_document,sid,d)
                source_hash=hashlib.sha256(source_body.encode()).hexdigest()
                source=db.query_one('SELECT version_id FROM response_version WHERE sample_id=? AND cache_key=?',(sid,'import:'+source_hash))
                if not source:
                    vid=db.execute('INSERT INTO response_version(sample_id,is_mock,cache_key,request_json,response_meta_json,model_response_json,validation_json,created_at) VALUES(?,0,?,?,?,?,?,?)',
                       (sid,'import:'+source_hash,json.dumps(prov,ensure_ascii=False),json.dumps({'origin':'team_import','source_content_sha256':source_hash}),source_body,json.dumps(source_checked,ensure_ascii=False),utc_now())).lastrowid
                else:vid=source['version_id']
                if cur:db.execute('UPDATE review_revision SET source_version_id=? WHERE sample_id=?',(vid,sid)) # explicit source switch; revision stays monotonic
                result=save_review(sid,dict(revision=cur['revision'] if cur else 0,items=items,reviewer=e['reviewer'],sample_review_status=e['status'],status_reason=e['status_reason'] if 'status_reason' in meta else ((cur or {}).get('status_reason') or ''),draft=draft,source_version_id=vid,source='imported'))
                assignment=meta.get('review_assignment')
                assignment_ref={k:assignment.get(k) for k in ('batch_id','label')} if isinstance(assignment,dict) else None
                db.audit('review_import',{'force':force,'source_content_sha256':source_hash,'review_assignment':assignment_ref},sample_id=sid)
            imported.append({'sample_id':sid,'revision':result['revision'],'reviewer':e['reviewer'],'sample_review_status':e['status']})
        except (ValueError,TypeError,KeyError,ValidationFailed,ConflictError) as ex:
            skipped.append({'sample_id':sid,'reason':str(ex)})
    return {'imported':imported,'skipped':skipped,'conflicts':conflicts}


def review_overview() -> dict:
    """谁复核了哪些样本：全样本 × 复核记录，含复核人汇总。"""
    db = get_db()
    rows = db.query(
        "SELECT s.sample_id, s.scene_id, s.building_name, s.in_manifest, s.run_state,"
        " r.revision, r.reviewer, r.sample_review_status, r.draft, r.updated_at, r.source, r.review_stage, r.first_reviewed_by"
        " FROM sample s LEFT JOIN review_revision r USING(sample_id)")
    for r in rows:
        r["review_stage"]=r.get("review_stage") or "unreviewed"
        r["in_manifest"] = bool(r["in_manifest"])
        r["draft"] = bool(r["draft"]) if r["draft"] is not None else None
        if r.get("source") is None:
            r["source"] = None
    rows.sort(key=lambda r: [int(x) if x.isdigit() else x
                             for x in re.split(r"(\d+)", r["sample_id"])])
    stats: dict[str, int] = {}
    completed: dict[str,int] = {}
    for r in rows:
        if r.get("reviewer"):
            stats[r["reviewer"]] = stats.get(r["reviewer"], 0) + 1
            if not r.get('draft') and r.get('sample_review_status') in ('confirmed','modified_confirmed'):
                completed[r['reviewer']]=completed.get(r['reviewer'],0)+1
    from .review_stages import counts
    return {"rows": rows, "stage_counts":counts([r for r in rows if r["in_manifest"]]),
            "reviewer_stats": [{"reviewer": k, "count": v, "completed_count":completed.get(k,0), **counts([r for r in rows if r.get("reviewer")==k])}
                               for k, v in sorted(stats.items(), key=lambda kv: (-kv[1], kv[0]))]}

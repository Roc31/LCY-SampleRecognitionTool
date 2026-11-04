"""通用导出：JSON（envelope）+ UTF-8 CSV 分表 + XLSX 多表。

- CSV按对象/属性/关系/关系参与者/疑点/样本元数据分表，参与者一行一个并保留order。
- XLSX内容相同，主表加短名称、复核状态；不把长JSON塞进唯一列。
- 所有导出带schema_version、字典hash、样本清单hash、run/review版本。
- CSV公式注入转义只在导出展示层处理，原始JSON保持真实文字。
- API Key 永不进入导出内容。
"""
from __future__ import annotations

import csv
import json
import time
import uuid
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from .db import get_db, utc_now
from .dictionary import load_dictionary, load_manifest, load_schema
from .paths import EXPORTS_DIR, ensure_results_dirs

SCHEMA_VERSION = "huizhou-visual-response-v2"


def _csv_safe(v: Any) -> Any:
    """导出展示层公式注入转义；原始JSON不动。"""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _collect(sample_ids: list[str], version: str, include_model_seeds: bool = False) -> tuple[list[dict], list[dict]]:
    """按版本取数据。raw=最新模型版本；reviewed=非草稿复核版本。"""
    db = get_db()
    bundles, skipped = [], []
    for sid in sample_ids:
        if version == "raw":
            row = db.query_one(
                "SELECT * FROM response_version WHERE sample_id=? ORDER BY version_id DESC", (sid,))
            if not row:
                skipped.append({"sample_id": sid, "reason": "无模型识别版本"})
                continue
            bundles.append({"sample_id": sid, "kind": "raw",
                            "data": json.loads(row["model_response_json"]),
                            "validation": json.loads(row["validation_json"]),
                            "version_ref": f"response_version:{row['version_id']}",
                            "run_id": row["run_id"], "is_mock": bool(row["is_mock"]),
                            "review_status": None})
        else:
            row = db.query_one("SELECT * FROM review_revision WHERE sample_id=?", (sid,))
            if not row:
                if version=='working' and include_model_seeds:
                    source=db.query_one('SELECT * FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1',(sid,))
                    if source and json.loads(source['validation_json']).get('schema_ok'):
                        from .review import init_working_copy
                        import copy
                        body=json.loads(source['model_response_json']);prov=json.loads(source['request_json'])
                        prov['review_pack_id']=load_dictionary().version;prov['review_pack_sha256']=load_dictionary().pack_sha256
                        items=init_working_copy(sid,copy.deepcopy(body));items['provenance']=prov
                        bundles.append({'sample_id':sid,'kind':'working','data':items,'validation':None,
                          'version_ref':f"response_version:{source['version_id']}:pending_seed",'run_id':source['run_id'],
                          'is_mock':bool(source['is_mock']),'review_status':'pending','reviewer':'','status_reason':'待人工复核的模型识别工作副本',
                          'review_updated_at':'','provenance':prov,'source_model':body,'draft':True,'review_origin':'model_seed'})
                        continue
                skipped.append({"sample_id": sid, "reason": "无复核版本"})
                continue
            if version == "reviewed" and row["draft"]:
                skipped.append({"sample_id": sid, "reason": "复核版本为草稿，不可导出为已复核正式包"})
                continue
            if version == "reviewed" and row["sample_review_status"] not in ("confirmed", "modified_confirmed"):
                skipped.append({"sample_id": sid, "reason": "样本尚未确认，不进入已复核正式包"})
                continue
            from .review import validate_review
            reviewed_items = json.loads(row["items_json"])
            checked = validate_review(reviewed_items, sid, load_dictionary(reviewed_items.get('provenance',{}).get('review_pack_id') or reviewed_items.get('provenance',{}).get('pack_id')))
            if version == "reviewed" and (not checked["ok"] or any(x.get("item_review_status") == "pending"
                    for group in ("objects", "relations") for x in reviewed_items.get(group, []) if not x.get("deleted"))):
                skipped.append({"sample_id": sid, "reason": "仍有校验问题或待复核项，不能正式导出"})
                continue
            source = db.query_one("SELECT is_mock FROM response_version WHERE version_id=?", (row["source_version_id"],))
            bundles.append({"sample_id": sid, "kind": version,
                            "data": json.loads(row["items_json"]),
                            "validation": checked,
                            "version_ref": f"review_revision:{row['revision']}",
                            "run_id": None, "is_mock": bool((source or {}).get("is_mock", False)),
                            "review_status": row["sample_review_status"],
                            "reviewer": row["reviewer"] or "",
                            "status_reason": row["status_reason"] or "",
                            "review_updated_at": row["updated_at"]})
    for b in bundles:
        if b.get('review_origin')=='model_seed':continue
        if b['kind']=='raw':
            source=db.query_one('SELECT request_json,model_response_json FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1',(b['sample_id'],))
        else:
            review=db.query_one('SELECT source_version_id FROM review_revision WHERE sample_id=?',(b['sample_id'],))
            source=db.query_one('SELECT request_json,model_response_json FROM response_version WHERE version_id=?',(review['source_version_id'],)) if review and review['source_version_id'] else None
        b['provenance']=(json.loads(source['request_json']) if source else {}) | b['data'].get('provenance',{})
        b['source_model']=json.loads(source['model_response_json']) if source else None
        b['review_stage']=(db.query_one('SELECT review_stage FROM review_revision WHERE sample_id=?',(b['sample_id'],)) or {}).get('review_stage','unreviewed')
        b['draft']= bool((db.query_one('SELECT draft FROM review_revision WHERE sample_id=?',(b['sample_id'],)) or {}).get('draft')) if b['kind']!='raw' else False
    return bundles, skipped


def _rows(bundles):
    tables={k:[] for k in _HEADERS}
    for b in bundles:
        sid=b['sample_id'];data=b['data'] or {};ref=b['version_ref'];d=load_dictionary(b['provenance'].get('review_pack_id') or b['provenance'].get('pack_id'))
        for o in data.get('objects',[]):
            if o.get('deleted'):continue
            tid=o.get('primary_t_id');t=d.types.get(tid,{})
            tables['instances'].append([sid,o['instance_id'],o.get('observed_name'),tid,t.get('name'),t.get('o_id'),';'.join(d.identities(tid)[1:]),o.get('granularity'),o.get('boundary_scope'),o.get('extent_note'),json.dumps(o.get('regions')),o.get('parent_instance_id'),o.get('evidence'),o.get('review_reason'),o.get('item_review_status','pending'),ref, ';'.join(o.get('candidate_t_ids',[])),o.get('boundary_uncertain'),o.get('material_appearance_note'),o.get('observation_status'),o.get('boundary_scope')!='out_context'])
            col=o.get('collection',{})
            tables['collections'].append([sid,o['instance_id'],col.get('count'),col.get('lower_bound'),col.get('unit'),col.get('evidence'),';'.join(col.get('member_ids',[]))])
            for a in o.get('attributes',[]):
                tables['attributes'].append([sid,o['instance_id'],'',a['a_id'],d.attributes.get(a['a_id'],{}).get('name'),a.get('value'),a.get('observation_status'),a.get('evidence'),a.get('item_review_status','pending'),'typical' if a['a_id'] in d.typical_attributes(tid) else 'unlisted',ref])
        for r in data.get('relations',[]):
            if r.get('deleted'):continue
            judgment=r.get('human_judgment',{})
            tables['relations'].append([sid,r['relation_instance_id'],r['rv_id'],d.rv.get(r['rv_id'],{}).get('name'),r.get('branch'),r.get('statement'),r.get('status'),r.get('evidence'),r.get('review_reason'),r.get('item_review_status','pending'),ref,judgment.get('policy'),judgment.get('scope'),json.dumps(judgment.get('rule_warnings',[]),ensure_ascii=False)])
            for role in r.get('roles',[]):
                tables['roles'].append([sid,r['relation_instance_id'],role['role_id'],'','','',';'.join(role['context_evidence_ids']),role['evidence'],ref])
                for m in role['members']:
                    tables['roles'].append([sid,r['relation_instance_id'],role['role_id'],m['instance_id'],m['order'],m['evidence'],'',role['evidence'],ref])
            for x in r.get('checks',[]):tables['conditions'].append([sid,r['relation_instance_id'],x['key'],x['state'],x['evidence'],ref])
            for n,g in enumerate(r.get('correspondences',[]),1):tables['correspondences'].append([sid,r['relation_instance_id'],n,';'.join(g['from_instance_ids']),';'.join(g['to_instance_ids']),g['evidence'],ref])
            for a in r.get('attributes',[]):tables['attributes'].append([sid,'',r['relation_instance_id'],a['a_id'],d.attributes.get(a['a_id'],{}).get('name'),a.get('value'),a.get('observation_status'),a.get('evidence'),a.get('item_review_status','pending'),'not_applicable',ref])
        for e in data.get('context_evidence',[]):tables['context_evidence'].append([sid,e['evidence_id'],e['description'],e['position'],e['boundary_scope'],json.dumps(e['regions']),ref])
        for i,x in enumerate(data.get('issues',[]),1):tables['issues'].append([sid,i,x,ref])
        tables['sample_meta'].append([sid,b['kind'],ref,b['run_id'],b['review_status'],data.get('pair_check'),b['provenance'].get('pack_id'),b['provenance'].get('pack_sha256'),b['provenance'].get('clean_sha256'),b['provenance'].get('boundary_sha256'),b['draft'],b.get('review_stage','unreviewed')])
    return tables

_HEADERS={
 'instances':['sample_id','instance_id','observed_name','primary_t_id','t_name','primary_o_directory','compatible_t_ids','granularity','boundary_scope','extent_note','regions_0_999','parent_instance_id','evidence','review_reason','item_review_status','version_ref','candidate_t_ids','boundary_uncertain','material_appearance_note','observation_status','included_in_target_composition'],
 'collections':['sample_id','instance_id','count','lower_bound','unit','evidence','member_ids'],
 'attributes':['sample_id','instance_id','relation_instance_id','a_id','a_name','note_or_count','observation_status','evidence','item_review_status','baseline_match','version_ref'],
 'relations':['sample_id','relation_instance_id','rv_id','rv_name','branch','statement','status','evidence','review_reason','item_review_status','version_ref','human_judgment_policy','human_judgment_scope','human_rule_warnings'],
 'roles':['sample_id','relation_instance_id','role_id','instance_id','order','member_evidence','context_evidence_ids','role_evidence','version_ref'],
 'conditions':['sample_id','relation_instance_id','check','state','evidence','version_ref'],
 'correspondences':['sample_id','relation_instance_id','group','from_instance_ids','to_instance_ids','evidence','version_ref'],
 'context_evidence':['sample_id','evidence_id','description','position','boundary_scope','regions_0_999','version_ref'],
 'issues':['sample_id','seq','issue','version_ref'],
 'sample_meta':['sample_id','kind','version_ref','run_id','review_status','pair_check','pack_id','pack_sha256','clean_sha256','boundary_sha256','draft','review_stage']}


def create_export(sample_ids: list[str], version: str, formats: list[str], review_batch_id: str | None = None, include_model_seeds: bool = False) -> dict:
    ensure_results_dirs()
    db = get_db()
    assignment = None
    if review_batch_id is not None:
        if not isinstance(review_batch_id,str):
            raise ValueError('分工批次编号无效')
        batch = db.query_one('SELECT * FROM review_batch WHERE batch_id=?',(review_batch_id,))
        if not batch:
            raise ValueError('分工批次不存在')
        assigned_ids = json.loads(batch['sample_ids_json'])
        if not set(sample_ids) <= set(assigned_ids):
            raise ValueError('导出样本不属于所选分工批次')
        assignment = {'batch_id':batch['batch_id'], 'label':batch['label'], 'sample_ids':assigned_ids,
                      'created_at':batch['created_at']}
    if include_model_seeds and (version!='working' or not review_batch_id):
        raise ValueError('模型待核副本仅用于分工交接包')
    bundles, skipped = _collect(sample_ids, version, include_model_seeds=include_model_seeds)
    if not bundles:
        raise ValueError("所选样本没有可导出的" + ("模型识别" if version == "raw" else "已复核") + "数据")
    export_id = "export_" + time.strftime("%Y%m%d_%H%M%S", time.gmtime()) + "_" + uuid.uuid4().hex[:4]
    out_dir = EXPORTS_DIR / export_id
    out_dir.mkdir(parents=True, exist_ok=False)

    manifest = load_manifest()
    dictionary = load_dictionary()
    _, schema_sha = load_schema()
    files: list[str] = []
    from .explanations import write_reference_bundle
    reference = write_reference_bundle(out_dir, {pid for b in bundles for pid in [b['provenance'].get('pack_id') or dictionary.version,b['provenance'].get('review_pack_id') or dictionary.version]})
    files.extend(reference['files'])

    common_meta = {
        "export_id": export_id, "created_at_utc": utc_now(),
        "producer": "样本界面视觉预识别与人工复核工具",
        "export_version": version, "schema_version": SCHEMA_VERSION,
        "review_schema_version": "3.1",
        "schema_sha256": schema_sha,
        "dictionary_version": dictionary.version, "dictionary_sha256": dictionary.sha256,
        "manifest_sha256": manifest.get("_sha256") if manifest else None,
        "sample_count": len(bundles),
        "reference_help": {k:v for k,v in reference.items() if k != 'files'},
        "review_assignment": assignment,
    }

    if "json" in formats:
        json_dir = out_dir / "json"
        json_dir.mkdir()
        for b in bundles:
            source_dictionary = load_dictionary(b['provenance'].get('pack_id'))
            envelope = {
                "metadata": {**common_meta, "sample_id": b["sample_id"],
                             "version_ref": b["version_ref"], "run_id": b["run_id"],
                             "dictionary_version":b['provenance'].get('pack_id'),
                             "dictionary_sha256":source_dictionary.sha256,
                             "schema_sha256":source_dictionary.schema_sha256,
                             "pack_sha256":b['provenance'].get('pack_sha256'),
                             "is_mock": b["is_mock"],
                             "sample_review_status": b["review_status"], "review_stage":b.get("review_stage","unreviewed"),
                             "reviewer": b.get("reviewer", ""),
                             "status_reason": b.get("status_reason", ""),
                             "updated_at": b.get("review_updated_at", ""), "draft": b['draft'],
                             "review_origin": b.get('review_origin','human_review' if b['kind']!='raw' else 'model'),
                             "provenance": b['provenance'],
                             "review_policy_version":b['provenance'].get('review_policy_version')},
                ("model_response" if b["kind"] == "raw" else "review_items"): b["data"],
                "source_model": b["source_model"],
                "validation_report": b["validation"],
            }
            fp = json_dir / f"{b['sample_id']}.json"
            fp.write_text(json.dumps(envelope, ensure_ascii=False, indent=1), encoding="utf-8")
            files.append(str(fp))

    rows = _rows(bundles)
    if "csv" in formats:
        csv_dir = out_dir / "csv"
        csv_dir.mkdir()
        for name, table in rows.items():
            fp = csv_dir / f"{name}.csv"
            with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(_HEADERS[name])
                for row in table:
                    w.writerow([_csv_safe(c) for c in row])
            files.append(str(fp))

    if "xlsx" in formats:
        wb = Workbook()
        first = True
        for name, table in rows.items():
            ws = wb.active if first else wb.create_sheet()
            first = False
            ws.title = name[:31]
            ws.append(_HEADERS[name])
            for row in table:
                ws.append([_csv_safe(c) for c in row])
        fp = out_dir / "export.xlsx"
        wb.save(fp)
        files.append(str(fp))

    manifest_fp = out_dir / "export_manifest.json"
    manifest_fp.write_text(json.dumps(
        {**common_meta, "files": files, "skipped": skipped,
         "samples": [{"sample_id": b["sample_id"], "version_ref": b["version_ref"],
                      "kind": b["kind"], "is_mock": b["is_mock"]} for b in bundles]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    files.append(str(manifest_fp))

    db.execute("INSERT INTO export_record(export_id,version,formats_json,files_json,created_at)"
               " VALUES(?,?,?,?,?)",
               (export_id, version, json.dumps(formats), json.dumps(files, ensure_ascii=False), utc_now()))
    db.audit("export", {"export_id": export_id, "version": version, "formats": formats,
                        "samples": len(bundles), "skipped": len(skipped)})
    return {"export_id": export_id, "dir": str(out_dir), "files": files,
            "skipped": skipped, "manifest": str(manifest_fp)}

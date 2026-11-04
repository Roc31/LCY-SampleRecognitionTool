"""File-only AI correction exchange. No credentials, network calls or human confirmation.

Source results are immutable. Import is a dry run unless explicitly applied; it
appends a version only after source, images, pack and current-version checks.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path

from . import paths
from .assessment import assess
from .db import get_db, utc_now
from .dictionary import load_dictionary, verify_pack, sha256_file
from .repair import NORMALIZER_VERSION

EXCHANGE_VERSION = 'external-ai-review-v1'


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _sha(value):
    return hashlib.sha256(_dump(value).encode('utf-8')).hexdigest()


def _source(row):
    req = json.loads(row['request_json'])
    return dict(sample_id=row['sample_id'], version_id=row['version_id'],
                result_sha256=_sha(json.loads(row['model_response_json'])),
                raw_sha256=row['raw_sha256'], pack_id=req['pack_id'],
                pack_sha256=req['pack_sha256'],
                clean_sha256=req['clean_sha256'], boundary_sha256=req['boundary_sha256'])


def export_candidate(version_id: int, destination: Path) -> dict:
    db = get_db()
    row = db.query_one('SELECT * FROM response_version WHERE version_id=?', (version_id,))
    if not row:
        raise ValueError('来源版本不存在')
    source = _source(row)
    _check_source(source)
    folder, _ = verify_pack(source['pack_id'])
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    pair = db.query_one('SELECT * FROM image_pair WHERE sample_id=?', (row['sample_id'],))
    for kind in ('clean', 'boundary'):
        original = paths.from_stored(pair[kind + '_path'])
        shutil.copy2(original, destination / (kind + original.suffix))
    shutil.copytree(folder, destination / 'rules')
    result = json.loads(row['model_response_json'])
    doc = dict(exchange_version=EXCHANGE_VERSION, source=source,
               reviewer=dict(kind='external_ai', platform='', model='', note=''),
               correction_reason='', result=result)
    (destination / 'candidate.json').write_text(json.dumps(doc, ensure_ascii=False, indent=2), 'utf-8')
    (destination / 'diagnostics.json').write_text(row['validation_json'], 'utf-8')
    return dict(sample_id=row['sample_id'], version_id=version_id, directory=str(destination))


def _check_source(source):
    db = get_db()
    row = db.query_one('SELECT * FROM response_version WHERE version_id=?', (source.get('version_id'),))
    if not row or source != _source(row):
        raise ValueError('来源版本或哈希不一致')
    latest = db.query_one('SELECT version_id FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1', (row['sample_id'],))
    if latest['version_id'] != row['version_id']:
        raise ValueError('已有更新结果，拒绝把旧候选设为当前来源')
    if db.query_one("SELECT 1 FROM run_item WHERE sample_id=? AND status IN ('queued','running')", (row['sample_id'],)):
        raise ValueError('样本正在排队或运行')
    dictionary = load_dictionary(source['pack_id'])
    verify_pack(source['pack_id'])
    if source['pack_sha256'] != dictionary.pack_sha256:
        raise ValueError('冻结规则包哈希不一致')
    if sha256_file(paths.from_stored(row['raw_file'])) != source['raw_sha256']:
        raise ValueError('来源原响应文件已变更')
    pair = db.query_one('SELECT * FROM image_pair WHERE sample_id=?', (row['sample_id'],))
    if not pair:
        raise ValueError('图片登记缺失')
    for kind in ('clean', 'boundary'):
        if pair[kind + '_sha256'] != source[kind + '_sha256'] or sha256_file(paths.from_stored(pair[kind + '_path'])) != source[kind + '_sha256']:
            raise ValueError('双图与来源版本不一致')
    return row, dictionary


def import_candidate(candidate_file: Path, apply: bool = False) -> dict:
    candidate_file = Path(candidate_file)
    doc = json.loads(candidate_file.read_text('utf-8-sig'))
    if doc.get('exchange_version') != EXCHANGE_VERSION:
        raise ValueError('不是外部AI纠正格式；不能使用人工团队交接包冒充AI候选')
    reviewer = doc.get('reviewer', {})
    if reviewer.get('kind') != 'external_ai' or not all(isinstance(reviewer.get(k), str) and reviewer[k].strip() for k in ('platform', 'model')):
        raise ValueError('须填写外部Agent平台与模型（来源自报，不冒充供应商验证）')
    if not isinstance(doc.get('correction_reason'), str) or not doc['correction_reason'].strip():
        raise ValueError('须说明修改内容与可见依据')
    row, dictionary = _check_source(doc['source'])
    result = doc.get('result')
    if isinstance(result, dict):
        for key, identity in (('objects','instance_id'),('relations','relation_instance_id')):
            records = result.get(key)
            if isinstance(records,list) and all(isinstance(x,dict) and isinstance(x.get(identity),str) for x in records):
                ids = [x[identity] for x in records]
                if len(ids) != len(set(ids)):
                    raise ValueError('外部文件含重复实例编号，须先纠正，不能猜测合并')
    working, report = assess(doc.get('result'), row['sample_id'], dictionary=dictionary)
    report['semantic_errors'].append('外部AI纠正候选，尚未人工确认')
    report.update(ok=False, outcome='attention' if report['usable'] else 'failed')
    changed = _sha(json.loads(row['model_response_json'])) != _sha(working)
    preview = dict(sample_id=row['sample_id'], source_version_id=row['version_id'],
                   changed=changed, validation=report, additional_model_requests=0, applied=False)
    if not apply:
        return preview
    if not report['usable']:
        raise ValueError('结构校验未通过；只输出诊断，未写库')
    if not changed:
        raise ValueError('内容没有变化，未重复追加版本')
    db = get_db()
    token = uuid.uuid4().hex
    backup = paths.RESULTS_DIR / 'backups' / ('before_external_' + token + '.sqlite')
    db.backup_to(backup)
    timestamp = utc_now()
    provenance = dict(source=doc['source'], reviewer=reviewer,
                      correction_reason=doc['correction_reason'],
                      candidate_sha256=_sha(doc), created_at=timestamp,
                      identity_verification='self_reported', additional_model_requests=0)
    request = {**json.loads(row['request_json']), 'stage':'external_review',
               'external_ai_review':provenance, 'normalizer_version':NORMALIZER_VERSION}
    # A file supplied by another Agent is not a completion from our API adapter.
    meta = dict(model=reviewer['model'], request_id=None, usage=None,
                finish_reason='external_file', latency_ms=0, external_ai_review=provenance)
    raw = paths.RESULTS_DIR / 'external_reviews' / (token + '.json')
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps(dict(external_input=doc, model_response=working), ensure_ascii=False, indent=2), 'utf-8')
    try:
        with db.transaction():
            _check_source(doc['source'])
            version = db.execute(
                'INSERT INTO response_version(sample_id,run_id,is_mock,cache_key,request_json,response_meta_json,model_response_json,validation_json,raw_file,raw_sha256,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (row['sample_id'], row['run_id'], row['is_mock'], 'external:' + _sha(doc),
                 _dump(request), _dump(meta), _dump(working), _dump(report),
                 paths.to_stored(raw), sha256_file(raw), timestamp)).lastrowid
            human = db.query_one('SELECT 1 FROM review_revision WHERE sample_id=?', (row['sample_id'],))
            if not human:
                db.execute("UPDATE sample SET run_state='attention',updated_at=? WHERE sample_id=?", (timestamp,row['sample_id']))
                # The completion row remains immutable; its task points to the
                # newly usable candidate, so progress no longer says failed.
                if row['run_id']:
                    db.execute("UPDATE run_item SET status='attention',version_id=?,error=?,stage='external_review' WHERE run_id=? AND sample_id=? AND version_id=?",
                               (version,'已导入外部AI纠正候选，待人工复核',row['run_id'],row['sample_id'],row['version_id']))
            db.audit('external_ai_candidate_import', dict(**provenance, version_id=version,
                     human_records_unchanged=True, backup=paths.to_stored(backup)), sample_id=row['sample_id'])
    except Exception:
        raw.unlink(missing_ok=True)
        raise
    return {**preview, 'applied':True, 'version_id':version,
            'human_work_preserved':bool(human), 'backup':str(backup)}

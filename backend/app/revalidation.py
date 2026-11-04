"""离线重新校验已付费原响应；只追加本地派生版本，不请求模型。"""
from __future__ import annotations

import json
import time
import uuid
from . import paths
from .assessment import assess
from .db import get_db, utc_now
from .dictionary import load_dictionary, verify_pack, sha256_file
from .repair import NORMALIZER_VERSION


def revalidate_version(version_id: int, apply: bool = False) -> dict:
    db = get_db()
    row = db.query_one('SELECT * FROM response_version WHERE version_id=?', (version_id,))
    if not row:
        raise ValueError('响应版本不存在')
    sid = row['sample_id']
    request = json.loads(row['request_json'])
    if request.get('local_revalidation'):
        raise ValueError('请指定供应商原响应版本，不重复派生本地版本')
    stage = request.get('stage')
    if stage not in ('instances', 'relations', 'combined'):
        raise ValueError('该阶段包含请求或上下游异常，不能仅靠重新校验恢复')
    dictionary = load_dictionary(request.get('pack_id'))
    verify_pack(dictionary.version)
    if request.get('pack_sha256') != dictionary.pack_sha256:
        raise ValueError('来源规则包哈希不一致')
    original = paths.from_stored(row['raw_file'])
    if not original.is_file() or sha256_file(original) != row['raw_sha256']:
        raise ValueError('原响应文件缺失或哈希不一致')
    envelope = json.loads(original.read_text('utf-8'))
    meta = json.loads(row['response_meta_json'])
    if meta.get('finish_reason') != 'stop':
        raise ValueError('原响应未正常结束；不把截断或未知请求恢复为完整结果')
    working, report = assess(envelope['model_response'], sid, dictionary=dictionary)
    if stage == 'instances' and isinstance(working, dict) and working.get('relations'):
        report['ok'] = False
        report['semantic_errors'].append('实例阶段不应提前输出关系')
    preview = dict(sample_id=sid, source_version_id=version_id, stage=stage,
                   object_count=len(working.get('objects', [])) if isinstance(working, dict) else 0,
                   relation_count=len(working.get('relations', [])) if isinstance(working, dict) else 0,
                   validation=report, additional_model_requests=0, applied=False)
    if not apply:
        return preview
    if not report['usable']:
        raise ValueError('结构仍不安全或样本/编号异常，未写库；请先预览诊断')
    latest = db.query_one('SELECT * FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1', (sid,))
    recovery = json.loads(latest['request_json']).get('local_revalidation', {}) if latest else {}
    if recovery.get('source_version_id') == version_id and recovery.get('normalizer_version') == NORMALIZER_VERSION:
        return {**preview, 'applied': True, 'version_id': latest['version_id'], 'already_applied': True}

    def check_current():
        newest = db.query_one('SELECT version_id FROM response_version WHERE sample_id=? ORDER BY version_id DESC LIMIT 1', (sid,))
        if not newest or newest['version_id'] != version_id:
            raise ValueError('已有更新的响应，拒绝把旧来源改成当前结果')
        if db.query_one("SELECT 1 FROM run_item WHERE sample_id=? AND status IN ('queued','running')", (sid,)):
            raise ValueError('样本正在排队或运行，请完成或停止后再离线恢复')
        pair = db.query_one('SELECT * FROM image_pair WHERE sample_id=?', (sid,))
        if not pair:
            raise ValueError('缺少图片登记')
        for kind in ('clean', 'boundary'):
            if request.get(kind + '_sha256') != pair[kind + '_sha256']:
                raise ValueError('当前登记图片与原响应不一致')
            if sha256_file(paths.from_stored(pair[kind + '_path'])) != pair[kind + '_sha256']:
                raise ValueError('图片文件已变更，请先核对来源')

    check_current()
    backup = paths.RESULTS_DIR / 'backups' / ('before_revalidation_' + time.strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6] + '.sqlite')
    db.backup_to(backup)
    timestamp = utc_now()
    local = dict(source_version_id=version_id, normalizer_version=NORMALIZER_VERSION,
                 created_at=timestamp, additional_model_requests=0)
    req = {**request, 'normalizer_version': NORMALIZER_VERSION, 'local_revalidation': local}
    # This row is local processing, not another paid completion; original usage stays at the source.
    response_meta = dict(model=meta.get('model'), request_id=None, usage=None,
                         finish_reason=meta['finish_reason'], latency_ms=0, retries=0,
                         local_revalidation=local, source_request_id=meta.get('request_id'))
    with db.transaction():
        check_current()
        version = db.execute(
            'INSERT INTO response_version(sample_id,run_id,is_mock,cache_key,request_json,response_meta_json,'
            'model_response_json,validation_json,raw_file,raw_sha256,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (sid, row['run_id'], row['is_mock'], row['cache_key'], json.dumps(req, ensure_ascii=False),
             json.dumps(response_meta, ensure_ascii=False), json.dumps(working, ensure_ascii=False),
             json.dumps(report, ensure_ascii=False), row['raw_file'], row['raw_sha256'], timestamp)).lastrowid
        human = db.query_one('SELECT * FROM review_revision WHERE sample_id=?', (sid,))
        incomplete = stage == 'instances'
        state = 'attention' if incomplete or not report['ok'] else 'done'
        if not human:
            db.execute('UPDATE sample SET run_state=?,updated_at=? WHERE sample_id=?',
                       (state, timestamp, sid))
        if row['run_id']:
            note = ('实例阶段已离线恢复；关系尚未识别，点击重试沿用原两步配置' if incomplete else
                    '结果已离线恢复，可人工纠正：'+'；'.join(report['semantic_errors'][:2]) if not report['ok'] else None)
            db.execute('UPDATE run_item SET version_id=?,status=?,error=?,stage=? WHERE run_id=? AND sample_id=?',
                       (version, 'failed' if incomplete else state, note, stage, row['run_id'], sid))
            if not incomplete and not db.query_one("SELECT 1 FROM run_item WHERE run_id=? AND status IN ('queued','running','failed')", (row['run_id'],)):
                db.execute("UPDATE run SET status='done' WHERE run_id=? AND status='failed'", (row['run_id'],))
        db.audit('response_local_revalidation', {**local, 'version_id': version,
                 'backup': paths.to_stored(backup), 'repair_count': len(report['repairs']),
                 'human_records_unchanged': True}, sample_id=sid, run_id=row['run_id'])
    return {**preview, 'applied': True, 'version_id': version, 'backup': str(backup)}

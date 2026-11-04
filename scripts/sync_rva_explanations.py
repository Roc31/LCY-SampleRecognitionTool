"""从研究者确认JSON生成独立说明及新冻结包；不访问工作台库、结果库或模型。"""
import argparse
import copy
import datetime
import hashlib
import json
import shutil
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode('utf-8'))


def generate(source, pack_id='otarv-20261018-r1', base_id='otarv-20261016-r2', activate=False):
    source = Path(source)
    help_bytes = source.read_bytes()
    plain = json.loads(help_bytes.decode('utf-8-sig'))
    entries = {x['id']: x for x in plain['entries']}
    if len(entries) != 85 or len(plain['entries']) != 85:
        raise ValueError('说明必须恰为85个不重复R/V/A二级项')
    for value in (pack_id, base_id, plain['explanationVersion']):
        if Path(value).name != value or value in ('.', '..'):
            raise ValueError('非法版本编号')
    base = TOOL/'rules/packs'/base_id
    manifest = json.loads((base/'manifest.json').read_text('utf-8'))
    for filename, expected in manifest['files'].items():
        if Path(filename).name != filename or sha(base/filename) != expected:
            raise ValueError('原冻结包校验失败：'+filename)
    dictionary = json.loads((base/'dictionary.json').read_text('utf-8'))
    terms = dictionary['attributes'] + dictionary['relations_visual']
    if set(entries) != {t['id'] for t in terms}:
        raise ValueError('说明与现行R/V/A编号不一致')
    for term in terms:
        entry = entries[term['id']]
        if entry['name'] != term['name'] or not entry['plainDescription'].strip() or not entry['traditionalBackground'].strip():
            raise ValueError('名称或说明不完整：'+term['id'])
    if '不测柱间宽度' not in entries['A3-1']['plainDescription'] or '三面' not in entries['A10-3']['plainDescription']:
        raise ValueError('研究者两项口径未在来源中落实')
    target = TOOL/'rules/packs'/pack_id
    if target.exists():
        raise ValueError('新冻结包已存在，禁止覆盖；请先核对或另设版本')
    help_dir = TOOL/'rules/help'/plain['explanationVersion']
    if help_dir.exists() and (help_dir/'explanations.json').read_bytes() != help_bytes:
        raise ValueError('同一说明版本已有不同内容，禁止覆盖')
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    target.mkdir(parents=True)
    updated = copy.deepcopy(dictionary)
    updated['dictionary_version'] = pack_id
    updated['visual_explanation_version'] = plain['explanationVersion']
    for term in updated['attributes']:
        term['definition'] = entries[term['id']]['plainDescription']
    for term in updated['relations_visual']:
        term['plainDescription'] = entries[term['id']]['plainDescription']
    write_json(target/'dictionary.json', updated)
    for name in ('output.schema.json', 'policy.json', 'source_snapshot.json'):
        shutil.copyfile(base/name, target/name)
    prompt = (base/'prompt.txt').read_text('utf-8')
    prompt += '''\n视觉释义补充（rva-plain-20261018）：A的definition与R/V的plainDescription用于解释当前编号的视觉含义；R/V仍必须逐项满足角色、数量、次序、分支和图像证据规则，不能用通俗释义代替成立校验。传统背景不是本样本事实，不能由词义推出真实材料、功能、文化动机或转译质量。
A3-1仅识别横向几开间、几跨柱间，只数可见横向分隔；不测柱间宽度，不判断间隔相等。成组与近似等距归A3-4，不能混写成A3-1。
A10-3保留“四水内聚坡面”编号名称，统一包含围绕天井的多面屋面向院内倾落，常见四面、局部三面。不能据此补出未见坡面或实际排水性能，不新增A10-5。
'''
    (target/'prompt.txt').write_bytes(prompt.encode('utf-8'))
    (target/'explanations.json').write_bytes(help_bytes)
    metadata = {**manifest, 'pack_id': pack_id, 'generated_at': timestamp,
                'base_pack_id': base_id, 'base_pack_sha256': sha(base/'manifest.json'),
                'explanation_version': plain['explanationVersion'], 'explanation_sha256': sha(source),
                'prompt_version': 'visual-v2-rva-20261018',
                'change_scope': '57 A视觉定义与28 R/V通俗视觉释义；角色/Schema/政策保留',
                'files': {p.name: sha(p) for p in sorted(target.iterdir()) if p.is_file()}}
    write_json(target/'manifest.json', metadata)
    if not help_dir.exists():
        help_dir.mkdir(parents=True)
        (help_dir/'explanations.json').write_bytes(help_bytes)
        write_json(help_dir/'manifest.json', dict(explanation_version=plain['explanationVersion'],
                   explanation_sha256=sha(source), entry_count=85, generated_at=timestamp,
                   source_schema=plain['schema'], dictionary_source_version=plain['dictionaryVersion']))
    if activate:
        write_json(TOOL/'rules/active_help.json', dict(explanation_version=plain['explanationVersion'], manifest_sha256=sha(help_dir/'manifest.json')))
        write_json(TOOL/'rules/active_pack.json', dict(pack_id=pack_id))
    return dict(pack_id=pack_id, pack_sha256=sha(target/'manifest.json'), explanation_version=plain['explanationVersion'], explanation_sha256=sha(source), activated=activate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(json.loads((TOOL/'project_paths.json').read_text('utf-8-sig'))['research_root'])/'研究文档/参照字典/现行/RVA通俗说明_现行.json')
    parser.add_argument('--pack-id', default='otarv-20261018-r1')
    parser.add_argument('--activate', action='store_true')
    args = parser.parse_args()
    print(json.dumps(generate(args.source, args.pack_id, activate=args.activate), ensure_ascii=False, indent=2))

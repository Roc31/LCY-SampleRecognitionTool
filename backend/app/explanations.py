"""独立人工说明层；来自随工具携带的确认版JSON，不连接工作台或模型。"""
from __future__ import annotations
import html
import json
import shutil
from pathlib import Path
from . import paths
from .dictionary import sha256_file, load_dictionary, verify_pack

ATTRIBUTE_RECORDING_RULE = '只记录当前图像可见的外观、形态或可数数量，并写图像依据；未见、不确定或不适用时值为空。传统典型表未列仅提示，不自动证明转译变化。'


def load_explanations(version: str | None = None) -> dict:
    expected_manifest = None
    if version is None:
        active = json.loads((paths.TOOL_DIR/'rules/active_help.json').read_text('utf-8'))
        version = active['explanation_version']
        expected_manifest = active['manifest_sha256']
    if Path(version).name != version or version in ('.', '..'):
        raise ValueError('非法说明版本')
    folder = paths.TOOL_DIR/'rules/help'/version
    if expected_manifest and sha256_file(folder/'manifest.json') != expected_manifest:
        raise ValueError('人工说明清单哈希不一致，请恢复对应版本')
    manifest = json.loads((folder/'manifest.json').read_text('utf-8'))
    if manifest['explanation_version'] != version or sha256_file(folder/'explanations.json') != manifest['explanation_sha256']:
        raise ValueError('人工说明文件哈希或版本不一致')
    data = json.loads((folder/'explanations.json').read_text('utf-8-sig'))
    entries = {x['id']: x for x in data['entries']}
    expected_count=manifest.get('entry_count',85)
    if data['explanationVersion'] != version or len(entries) != expected_count or len(data['entries']) != expected_count:
        raise ValueError('人工说明编号或版本不完整')
    return dict(version=version, sha256=manifest['explanation_sha256'], entries=entries,
                attributeRecordingRule=ATTRIBUTE_RECORDING_RULE)


def rule_html(term, dictionary):
    esc = lambda x: html.escape(str(x))
    paragraphs = list(dict.fromkeys(x for x in (term.get('definition'), term.get('boundary'), term.get('condition'), term.get('exclude')) if x))
    body = ''.join('<p>'+esc(x)+'</p>' for x in paragraphs)
    if term['id'].startswith(('A','T')):
        return body+'<p>'+esc(ATTRIBUTE_RECORDING_RULE)+'</p>'
    body += '<ul>'
    for role in term['roles']:
        names = '、'.join(dictionary.types.get(t,{}).get('name',t)+' '+t for t in role['participants'])
        body += '<li>'+esc(f"{role['role'].strip()}：实例/成员{role['min_count']}～{role['max_count'] if role['max_count'] is not None else '不限'}；{role['encoding_state']}；显式编码至少{role['coding_min_count']}，证据至少{role['evidence_min_count']}。候选：{names}")+'</li>'
    body += '</ul><p>分支：'+esc('、'.join(term['branches_allowed']))+'</p><ul>'
    body += ''.join('<li>'+esc(c['label'])+'</li>' for c in term['checks'])+'</ul>'
    return body


def offline_html(help_data, dictionary):
    esc = lambda x: html.escape(str(x))
    cards = []
    for key, entry in help_data['entries'].items():
        term = dictionary.attributes.get(key) or dictionary.rv.get(key) or dictionary.types.get(key)
        if not term: continue
        cards.append(f'<article data-search="{esc(key+" "+entry["name"])}"><h2>{esc(key)} · {esc(entry["name"])}</h2><p class="plain">{esc(entry["plainDescription"])}</p><details><summary>传统理据与背景</summary><p>{esc(entry["traditionalBackground"])}</p></details><details><summary>完整规则</summary>{rule_html(term,dictionary)}</details></article>')
    return '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>R/V/A通俗说明</title>
<style>body{font:16px/1.75 "Microsoft YaHei",sans-serif;background:#f4f7f5;color:#18352e;margin:0}main{max-width:950px;margin:36px auto;padding:0 24px}header{position:sticky;top:0;background:#f4f7f5;padding:14px 0}h1{font-size:24px;margin:0}input{box-sizing:border-box;width:100%;padding:12px;font:inherit;border:1px solid #b8cdc4;border-radius:8px}article{background:white;border:1px solid #d7e2dc;border-radius:10px;padding:22px;margin:18px 0}h2{font-size:19px;margin:0}.plain{font-size:17px}details{border-top:1px solid #e0e9e4;padding:9px 0}summary{cursor:pointer;font-weight:bold}footer{color:#51675e}li{margin:8px 0}</style><main><header><h1>R / V / A 通俗说明</h1><p>''' + esc(help_data['version'])+' · 规则包 '+esc(dictionary.version)+''' · 离线资料</p><input aria-label="搜索编号或名称" placeholder="输入编号或名称筛选"></header>'''+''.join(cards)+'''<footer>说明用于帮助理解；样本事实须有图像依据，模型完成不等于人工确认。本资料不连接任何服务。</footer></main><script>document.querySelector('input').addEventListener('input',function(){const q=this.value.trim().toLowerCase();document.querySelectorAll('article').forEach(a=>a.hidden=!a.dataset.search.toLowerCase().includes(q))});</script></html>'''


def write_reference_bundle(out_dir: Path, pack_ids: set[str]) -> dict:
    """每个团队导出随附JSON、可直接双击的HTML及所需冻结规则，不携带运行数据。"""
    help_data = load_explanations()
    active = load_dictionary()
    folder = Path(out_dir)/'reference'
    folder.mkdir()
    original = paths.TOOL_DIR/'rules/help'/help_data['version']/'explanations.json'
    shutil.copyfile(original, folder/'RVA通俗说明.json')
    (folder/'RVA说明.html').write_bytes(offline_html(help_data, active).encode('utf-8'))
    for pack_id in sorted(pack_ids | {active.version}):
        source, manifest = verify_pack(pack_id)
        target = folder/'rule_packs'/pack_id
        target.mkdir(parents=True)
        for filename in [*manifest['files'], 'manifest.json']:
            shutil.copyfile(source/filename, target/filename)
    files = {p.relative_to(folder).as_posix(): sha256_file(p) for p in sorted(folder.rglob('*')) if p.is_file()}
    metadata = dict(version=help_data['version'], sha256=help_data['sha256'],
                    purpose='本次导出随附参考说明，不追认历史复核已使用此说明',
                    rule_packs=sorted(pack_ids | {active.version}), files=files)
    (folder/'reference_manifest.json').write_bytes((json.dumps(metadata,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
    return dict(version=help_data['version'], sha256=help_data['sha256'], offline_file='reference/RVA说明.html',
                files=[str(p) for p in sorted(folder.rglob('*')) if p.is_file()])

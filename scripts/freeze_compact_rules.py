"""Build a NEW frozen pack from the current read-only reference export; never overwrite packs."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, sqlite3

ROOT=Path(__file__).resolve().parents[1]
PACK='otarv-20261019-compact-r1'
sha=lambda b:hashlib.sha256(b).hexdigest()

def build():
    rules=ROOT/'rules';parent_id=json.loads((rules/'active_pack.json').read_text('utf-8'))['pack_id']
    parent=rules/'packs'/parent_id;dest=rules/'packs'/PACK
    if dest.exists():raise SystemExit('Frozen pack already exists; choose a new ID.')
    config=json.loads((ROOT/'project_paths.json').read_text('utf-8-sig'))
    reference=Path(config['research_root'])/'研究文档/参照字典/现行'
    data=json.loads((reference/'参照结构_2026-10-19-T载体关联精简_导出.json').read_text('utf-8-sig'))
    explanations=json.loads((reference/'RVA通俗说明_现行.json').read_text('utf-8-sig'))
    connection=sqlite3.connect((ROOT.parent/'LCY传统要素参照工作台/data/workbench.sqlite').as_uri()+'?mode=ro',uri=True)
    connection.row_factory=sqlite3.Row;connection.execute('PRAGMA query_only=ON');connection.execute('BEGIN')
    version=dict(connection.execute('SELECT * FROM ref_versions WHERE active=1').fetchone())
    assert version['version']==data['version']
    key=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True)
    for table in ['ref_terms','ref_memberships','ref_structures','ref_links','ref_explanations']:
        rows=[dict(r) for r in connection.execute('SELECT * FROM '+table+' WHERE version=?'+(" AND status!='撤回'" if table=='ref_links' else ''),(data['version'],))]
        assert sorted(map(key,rows))==sorted(map(key,data['tables'][table])),table
    connection.close()
    tables=data['tables'];terms=[t for t in tables['ref_terms'] if not json.loads(t['raw']).get('navigation')]
    counts={layer:sum(t['layer']==layer for t in terms) for layer in 'OTRVA'}
    assert counts=={'O':18,'T':91,'R':18,'V':10,'A':58},counts
    links=tables['ref_links'];assert len(links)==713 and all(l['kind']=='direct' and l['source'].startswith('T') for l in links)
    old=json.loads((parent/'dictionary.json').read_text('utf-8-sig'));previous={r['id']:r for r in old['relations_visual']}
    by_help={e['id']:e for e in explanations['entries']}
    def term(t):return {k:t[k] for k in ('id','name','definition','boundary','source','parent_id')}|{'aliases':[]}
    types=[]
    for t in terms:
        if t['layer']!='T':continue
        ms=[m for m in tables['ref_memberships'] if m['t_id']==t['id']]
        types.append(term(t)|{'o_id':next(m['o_id'] for m in ms if m['is_primary']),
          'secondary_o_ids':[m['o_id'] for m in ms if not m['is_primary']],
          'rule':t['boundary'],'typical_a_ids':[l['target'] for l in links if l['source']==t['id'] and l['target'].startswith('A')]})
    structures={r['id']:json.loads(r['raw']) for r in tables['ref_structures']}
    rv=[]
    for t in terms:
        if t['layer'] not in ('R','V'):continue
        r=structures[t['id']];r['checks']=previous[t['id']]['checks'];r['branches_allowed']=previous[t['id']]['branches_allowed']
        if t['id']=='R2-5':
            r['source_condition']=r['condition'];r['condition']=previous[t['id']]['condition']
            r['roles'][1]['encoding_state']=previous[t['id']]['roles'][1]['encoding_state']
        if t['id']=='R1-2':r['roles'][1]['coding_min_count']=1
        rv.append(term(t)|r|{'plainDescription':by_help[t['id']]['plainDescription']})
    dictionary={**old,'dictionary_version':PACK,'source_version':data['version'],
      'objects':[term(t) for t in terms if t['layer']=='O'],'types':types,
      'attributes':[term(t)|{'definition':by_help[t['id']]['plainDescription']} for t in terms if t['layer']=='A'],
      'relations_visual':rv,'links':links,'memberships':tables['ref_memberships'],
      'rules':['O仅作查找目录，T对应图中实例；R/V/A仅用具体二级项。','仅保留T→R/V/A；停用跨层与辨义边不用于推导。','全局开放A58；典型候选不自动生成事实。']}
    policy=json.loads((parent/'policy.json').read_text('utf-8-sig'))
    policy.update(policy_version='compact-20261019-r1',core_instance_budget={'min':6,'max':12,'on_violation':'attention_not_truncate'},
      single_building_no_fragmentation=True,language_policy={'banned':['仿徽派','仿古','假古董','假徽派','伪徽派','正宗徽派','地道徽派','徽派味','符号堆砌','生搬硬套'],
        'no_reference_names':['现代玻璃幕墙','现代钢构','现代金属框'],'on_violation':'neutral_working_copy_keep_raw'},
      human_review_ui='compact-v4',researcher_source='2026-10-19研究者明确要求双模式、四项要素编辑与三项关系复核、6至12核心实例及反切碎约束')
    prompt=(parent/'prompt.txt').read_text('utf-8').replace('T87','T91').replace('A57','A58')
    prompt=prompt.replace('R→V/A、V→A只帮助理解，不能沿网络制造样本事实。','仅有T→R/V/A典型候选；不恢复RVA跨层或辨义边，不沿网络制造样本事实。')
    wording=(ROOT.parent/'04_工具开发与接口/复核Demo_总览简判版_20261019/识别措辞约束_草案.md').read_text('utf-8')
    wording=wording.split('```text\n',1)[1].split('```',1)[0]
    prompt+='\n研究者2026-10-19强约束（覆盖先前相冲突的泛化操作建议）：\n'+wording+'''
额外禁用“仿古”“假古董”。名称以位置＋可见对象命名；不得用风格俗称给建筑下定性。
现代无传统对应的对象（例如入口现代玻璃幕墙、现代钢构、现代金属框）primary_t_id=null，保留客观实际名称。不能为填T把幕墙硬写成传统墙面，不能仅因看见玻璃便把所有窗判成无传统参照。
一栋建筑即使立面高低退台，仍只允许一个建筑整体T09实例，绝不把左右中墙段拆成多栋T09来凑R2-3。单栋错落优先用不同T39屋面或T30/T34墙顶实例表达R2-1。R2-3必须确有至少三栋独立建筑；证据不足不报成立。
同一立面连续同质T29墙面合并一项；成排同款窗合并为一个集合实例；保留真实集合成员依据。不把同一实体的整体/局部重复算成多个核心对象。
每张样本总实例含必要语境严格以6～12个核心实例为目标，上限12，优先显著、可定位且研究相关的对象。不要逐瓦逐线拆分，不为满足下限凭空补对象；画面可证实的内容确实少于6时如实返回并在issues说明。R/V按可见证据识别，不为数量指标制造参与者。
A3数量属性可不记录；看不清就省略，不要求全属性填满。A3-1只数横向开间/柱跨，不测宽度或等距；A10-3包含四面或局部三面向天井内倾，无A10-5。新T88～T91及A6-7按现行字典定义。
'''
    files={'dictionary.json':dictionary,'policy.json':policy,
      'source_snapshot.json':data,'output.schema.json':json.loads((parent/'output.schema.json').read_text('utf-8-sig')),'explanations.json':explanations}
    dest.mkdir(parents=True)
    for filename,body in files.items():(dest/filename).write_text(json.dumps(body,ensure_ascii=False,indent=2)+'\n','utf-8')
    (dest/'prompt.txt').write_text(prompt,'utf-8')
    help_id=explanations['explanationVersion'];help_dir=rules/'help'/help_id;help_dir.mkdir(exist_ok=False)
    (help_dir/'explanations.json').write_text(json.dumps(explanations,ensure_ascii=False,indent=2)+'\n','utf-8')
    help_manifest={'explanation_version':help_id,'entry_count':len(by_help),'ids':sorted(by_help),'explanation_sha256':sha((help_dir/'explanations.json').read_bytes()),'generated_at':datetime.now(timezone.utc).isoformat()}
    (help_dir/'manifest.json').write_text(json.dumps(help_manifest,ensure_ascii=False,indent=2)+'\n','utf-8')
    manifest={'pack_id':PACK,'parent_pack':parent_id,'source_version':data['version'],'source_sha256':data['sourceSha256'],
      'generated_at':datetime.now(timezone.utc).isoformat(),'schema_version':'huizhou-visual-response-v2','prompt_version':'visual-compact-20261019-r1','pipeline_version':'4.0-compact',
      'explanation_version':help_id,'counts':counts,'files':{p.name:sha(p.read_bytes()) for p in sorted(dest.iterdir()) if p.is_file()}}
    (dest/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n','utf-8')
    (rules/'active_pack.json').write_text(json.dumps({'pack_id':PACK})+'\n','utf-8')
    (rules/'active_help.json').write_text(json.dumps({'explanation_version':help_id,'manifest_sha256':sha((help_dir/'manifest.json').read_bytes())})+'\n','utf-8')
    print(json.dumps({'pack':PACK,'counts':counts,'help':len(by_help),'links':len(links)},ensure_ascii=False))

if __name__=='__main__':build()

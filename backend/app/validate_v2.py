"""结构硬检查、视觉成立证据检查、传统典型池软提示；不替人判断图像真伪。"""
from collections import Counter
from jsonschema import Draft202012Validator
from .dictionary import load_dictionary

def validate_response(data, expected_sample_id, dictionary=None, truncated=False, human_relations=None):
    d=dictionary or load_dictionary()
    out=dict(ok=False,schema_ok=True,schema_errors=[],semantic_errors=[],semantic_warnings=[],diagnostics=[],truncated=bool(truncated),human_rule_exceptions=[])
    human_relations=set(human_relations or ())
    def issue(text, owner='', warning=False, code='rule_evidence'):
        message=f'{owner}: {text}' if owner else text
        out['semantic_warnings' if warning else 'semantic_errors'].append(message)
        out['diagnostics'].append(dict(owner=owner,code=code,message=text,severity='warning' if warning else 'error'))
    errors=list(Draft202012Validator(d.schema).iter_errors(data))
    out['schema_errors']=['/'.join(map(str,e.absolute_path))+': '+e.message for e in errors]
    if truncated:out['schema_errors'].append('响应被截断，不能作为完整识别结果')
    out['schema_ok']=not out['schema_errors']
    if not out['schema_ok']:return out
    if data['sample_id']!=expected_sample_id:issue('样本编号与请求不一致',code='sample_mismatch')
    if data['pair_check']!='matched':issue('双图配对或目标范围待核；先核对两图',code='pair_uncertain')
    objects={}
    for o in data['objects']:
        iid=o['instance_id']
        if not iid or iid in objects:issue('实例ID为空或重复',iid,code='duplicate_id')
        objects[iid]=o
    evidence={}
    for e in data['context_evidence']:
        if not e['evidence_id'] or e['evidence_id'] in evidence:issue('语境证据ID为空或重复')
        evidence[e['evidence_id']]=e
        if not e['description'].strip() or not e['position'].strip():issue('语境证据需要描述与可定位位置',e['evidence_id'])
    def boxes(owner, regions):
        for b in regions:
            if not (b[0]<b[2] and b[1]<b[3]):issue('定位框退化或顺序错误',owner)
    def attrs(owner, entries, tid=None):
        seen=set()
        for a in entries:
            aid=a['a_id']
            if aid not in d.attributes:issue(f'属性{aid}不是具体A二级项',owner)
            if aid in seen:issue(f'属性{aid}重复',owner)
            seen.add(aid)
            if a['observation_status']!='OBS' and a['value'] is not None:issue(f'{aid}未知/未见时值必须为空',owner)
            if a['observation_status']=='OBS' and not a['evidence'].strip():issue(f'{aid}缺少可见依据',owner)
            if tid and aid not in d.typical_attributes(tid):issue(f'{aid}传统典型表未列，请核对（不等于转译变化）',owner,True,'baseline_unlisted')
    for iid,o in objects.items():
        tid=o['primary_t_id']
        if tid is not None and tid not in d.types:issue(f'主要类别{tid}不在T词表',iid)
        if not tid:issue('暂未归类；保留实际名称和候选依据',iid,True,'unclassified')
        if any(t not in d.types for t in o['candidate_t_ids']):issue('候选须为具体T，不是O目录',iid)
        if len(o['candidate_t_ids'])!=len(set(o['candidate_t_ids'])):issue('候选T重复',iid)
        if not o['regions']:issue('显式实例需要粗定位框',iid)
        boxes(iid,o['regions']);attrs(iid,o['attributes'],tid)
        if not o['observed_name'].strip() or not o['evidence'].strip():issue('需要实际名称与观察依据',iid)
        if o['boundary_uncertain']:issue('边界身份待核',iid)
        p=o['parent_instance_id']
        if p is not None and (p not in objects or p==iid):issue('整体实例引用不存在或指向自身',iid)
        chain=set(); cursor=iid
        while cursor in objects and objects[cursor]['parent_instance_id']:
            if cursor in chain:issue('整体/局部包含关系成环',iid);break
            chain.add(cursor);cursor=objects[cursor]['parent_instance_id']
        col=o['collection'];members=col['member_ids']
        if len(members)!=len(set(members)) or iid in members or any(m not in objects for m in members):issue('集合成员重复、自引或缺失',iid)
        if col['count'] is not None and (col['count']<len(members) or (col['lower_bound'] or 0)>col['count']):issue('集合精确数量小于成员数或数量下限',iid)
        if o['granularity']=='collection' and (col['count'] is not None or col['lower_bound'] is not None or members) and (not col['evidence'].strip() or not col['unit'].strip()):issue('集合数量需计数单位与成员依据',iid)
        if tid in ('T31','T32','T33','T67') and not o['extent_note'].strip():issue('细类兼容泛称时须说明整墙/局部座头或单根梁/整体范围',iid)
    for e in evidence.values():boxes(e['evidence_id'],e['regions'])
    def count(members, allow_collection=False, buildings=False):
        ids={m['instance_id'] for m in members if m['instance_id'] in objects}
        # Counting a collection and its named members never adds both quantities.
        contained={x for i in ids for x in objects[i]['collection']['member_ids']}
        contained|={i for i in ids if objects[i]['parent_instance_id'] in ids}
        total=0
        for i in ids-contained:
            o=objects[i];col=o['collection']
            if allow_collection and o['granularity']=='collection':
                unit=col['unit'].strip().lower()
                if buildings and unit not in ('栋','建筑','建筑成员','building','buildings'):continue
                if not col['evidence'].strip():continue
                n=col['count'] if col['count'] is not None else col['lower_bound']
                total+=max(n or 0,len(col['member_ids']))
            else:total+=1
        return total
    seen=set()
    for r in data['relations']:
        rid=r['relation_instance_id'];rv=r['rv_id'];rule=d.rv.get(rv)
        if not rid or rid in seen:issue('关系ID为空或重复',rid)
        seen.add(rid)
        if not rule:issue('未知R/V或使用了一级目录',rid);continue
        candidate=r['status']=='candidate'
        def required(text,code='rule_evidence'):
            manual=rid in human_relations
            issue(text,rid,candidate or manual,code)
            if manual:out['human_rule_exceptions'].append(dict(owner=rid,code=code,message=text))
        roles={}
        for role in r['roles']:
            if role['role_id'] in roles:issue('角色槽重复',rid)
            roles[role['role_id']]=role
        defs={x['id']:x for x in rule['roles']}
        if set(roles)!=set(defs):issue('角色槽须与规则完整对应，不能增加/遗漏槽位',rid)
        branch=r['branch']
        if branch not in rule['branches_allowed']:issue('缺少或错误的规则分支',rid)
        all_ids=[]
        for key,role in roles.items():
            spec=defs.get(key)
            if not spec:continue
            ms=role['members'];ids=[m['instance_id'] for m in ms];all_ids+=ids
            if len(ids)!=len(set(ids)):issue(f'{spec["role"]}同实例重复加入',rid)
            if any(i not in objects for i in ids):issue('角色引用不存在/已删除的实例',rid)
            for m in ms:
                o=objects.get(m['instance_id'])
                if not o:continue
                if not set(d.identities(o['primary_t_id'])) & set(spec['participants']):
                    issue(f'{spec["role"]}：{m["instance_id"]}传统候选池未列，请核对角色功能',rid,True,'out_of_pool_participant')
            refs=role['context_evidence_ids']
            if any(e not in evidence for e in refs):issue('语境证据引用缺失',rid)
            ev=bool(role['evidence'].strip()) and (bool(ms) or any(e in evidence for e in refs))
            minimum=spec.get('coding_min_count',0)
            if spec.get('explicit_required'): minimum=max(minimum,spec['min_count'])
            ev_required=spec.get('evidence_required',False)
            if rv=='R2-5' and key.endswith(':s2'):
                minimum=0;ev_required=branch=='interrupted_by_node'
                if branch=='continuous' and (ms or refs):required('纯连续分支的打断节点应为空')
            n=count(ms,rv in ('R2-3','R2-4'),rv=='R2-3')
            if rv=='R2-3':
                for i in ids:
                    obj=objects.get(i)
                    if obj and obj['granularity']=='collection' and obj['collection']['unit'].strip().lower() not in ('栋','建筑','建筑成员','building','buildings'):
                        required(f"{i}的计数单位“{obj['collection']['unit']}”不能直接证明独立建筑成员；须核对是否为至少3栋/建筑成员，不能把同一建筑的体量、墙段或屋面按栋计数",'building_count_unverified')
            if rv=='R2-4' and branch=='rhythm':minimum=3
            if rv=='R2-5' and key.endswith(':s1') and branch=='interrupted_by_gap':
                n=count(ms,True);minimum=2
            if rv=='R1-2' and key.endswith(':s2') and len(set(ids))+len(set(refs))<2:
                required('两个不同高度面均须有可定位证据；至少一个实例，另一处可用未建框语境证据')
            if rv=='R2-5' and branch=='interrupted_by_gap' and key.endswith(':s1'):
                if any(objects[i]['granularity']=='collection' and objects[i]['collection']['unit'].strip().lower() not in ('段','墙段','载体段','segment','segments') for i in ids if i in objects):required('缺口中断集合须以载体段计数，不能借用其他单位')
            if n<minimum:required(f'{spec["role"]}至少{minimum}个有效实例/成员，当前{n}')
            if spec.get('max_count') is not None and n>spec['max_count']:required(f'{spec["role"]}超过最大数量')
            if (ev_required or ms or refs) and not ev:required(f'{spec["role"]}缺少可定位角色证据')
            if rv=='R4-4':
                orders=[m['order'] for m in ms]
                if set(orders)!=set(range(1,len(ms)+1)) or len(orders)!=len(set(orders)):required('连续序列需要唯一且连续的order=1..k')
                if any(not m['evidence'].strip() for m in ms):required('每个序列节点需要可观察次序依据')
        if not any(objects.get(i,{}).get('boundary_scope') in ('in_target','spanning') and not objects.get(i,{}).get('boundary_uncertain') for i in all_ids):required('缺少界内目标或跨界目标锚点')
        required_checks={x['key'] for x in rule['checks']}
        checks={x['key']:x for x in r['checks']}
        if len(checks)!=len(r['checks']):issue('成立条件检查项重复',rid)
        for key in required_checks:
            x=checks.get(key)
            if not x or x['state']!='yes' or not x['evidence'].strip():required('成立证据缺失/不满足：'+next(x['label'] for x in rule['checks'] if x['key']==key))
        if not r['evidence'].strip():required('关系缺少整体可见依据')
        for group in r['correspondences']:
            if not group['from_instance_ids'] or not group['to_instance_ids'] or any(i not in all_ids for i in group['from_instance_ids']+group['to_instance_ids']):issue('对应分组必须引用本关系角色中的实例',rid)
            if not group['evidence'].strip():required('对应分组需要图像依据')
        attrs(rid,r['attributes'])
    out['ok']=out['schema_ok'] and not out['semantic_errors']
    return out

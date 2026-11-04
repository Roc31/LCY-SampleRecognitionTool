"""New-pack postprocessing. Preserve provider raw; never trim unknown objects to meet a quota."""
from copy import deepcopy
import json
from jsonschema import Draft202012Validator

def apply_policy(data,dictionary):
    policy=getattr(dictionary,'policy',{})
    if not policy.get('single_building_no_fragmentation') or not isinstance(data,dict):return data,[],[]
    if not Draft202012Validator(dictionary.schema).is_valid(data):return data,[],[]
    d=deepcopy(data);repairs=[];problems=[]
    replacements={'现代仿徽派风格':'现代建筑','仿徽派建筑群主体':'现代建筑主体','仿徽派建筑群':'现代建筑群','仿徽派':'现代建筑','仿古':'现代建筑','假古董':'现代建筑','假徽派':'现代建筑','伪徽派':'现代建筑'}
    banned=policy['language_policy']['banned']
    def walk(x,path=''):
        if isinstance(x,dict):
            for k,v in x.items():
                if isinstance(v,str) and any(w in v for w in banned):
                    before=v
                    for a,b in replacements.items():v=v.replace(a,b)
                    x[k]=v
                    repairs.append(f'{path}/{k}: 中性用语规范化（原响应保留）')
                    if any(w in v for w in banned):problems.append('仍有不符合学术中性表达的措辞，需复核')
                else:walk(v,path+'/'+k)
        elif isinstance(x,list):
            for i,v in enumerate(x):walk(v,path+'/'+str(i))
    walk(d)
    rows=d.get('objects',[])
    if not isinstance(rows,list) or not all(isinstance(o,dict) for o in rows):return d,repairs,problems
    for o in rows:
        if any(w in o.get('observed_name','') for w in policy['language_policy']['no_reference_names']) and o.get('primary_t_id'):
            o['primary_t_id']=None;o['candidate_t_ids']=[];o['review_reason']='按研究者规则记录为现代/非传统要素'
            repairs.append(f"{o.get('instance_id')}: 明确命名的现代无传统参照对象保留开放归类")
    # Only exact equality permits automatic deduplication. Similar/overlapping boxes can be distinct entities.
    by_key={};mapping={};kept=[]
    for o in rows:
        key=json.dumps([o.get('primary_t_id'),o.get('regions'),o.get('observed_name')],ensure_ascii=False,sort_keys=True)
        if o.get('regions') and key in by_key:
            target=by_key[key];mapping[o.get('instance_id')]=target.get('instance_id')
            ids={a.get('a_id') for a in target.get('attributes',[])}
            for a in o.get('attributes',[]):
                if a.get('a_id') not in ids:target.setdefault('attributes',[]).append(a);ids.add(a.get('a_id'))
            repairs.append(f"{o.get('instance_id')}: 与{target.get('instance_id')}同名同类且定位完全相同，合并重复记录")
        else:by_key[key]=o;kept.append(o)
    def mapped(ids):return list(dict.fromkeys(mapping.get(i,i) for i in ids))
    if mapping:
        d['objects']=kept
        for o in kept:
            o['parent_instance_id']=mapping.get(o.get('parent_instance_id'),o.get('parent_instance_id'))
            if o['parent_instance_id']==o.get('instance_id'):o['parent_instance_id']=None
            if isinstance(o.get('collection'),dict):o['collection']['member_ids']=[i for i in mapped(o['collection'].get('member_ids',[])) if i!=o.get('instance_id')]
        for r in d.get('relations',[]):
            for role in r.get('roles',[]):
                seen=set();members=[]
                for m in role.get('members',[]):
                    m['instance_id']=mapping.get(m['instance_id'],m['instance_id'])
                    if m['instance_id'] not in seen:members.append(m);seen.add(m['instance_id'])
                role['members']=members
            for c in r.get('correspondences',[]):
                for k in ('from_instance_ids','to_instance_ids'):c[k]=mapped(c[k])
    n=len(kept);budget=policy['core_instance_budget']
    if n>budget['max']:problems.append(f'核心实例数为{n}，需按6～12个精简核对；未裁切或补造记录')
    elif n<budget['min']:repairs.append(f'可证实实例只有{n}个，低于6～12目标；保留少量结果，不补造对象')
    fragmented=[o for o in kept if o.get('primary_t_id')=='T09' and o.get('parent_instance_id') and any(w in o.get('observed_name','') for w in ('左侧','右侧','中部','附属','体量'))]
    if len(fragmented)>1:problems.append('疑似将同一建筑的左右体块拆成多个T09；需核对独立建筑身份，不能用于凑群体簇聚')
    return d,repairs,list(dict.fromkeys(problems))

"""新版规范记录与仅供画布/旧布局使用的投影。投影不是第二份识别事实。"""
from copy import deepcopy
from .dictionary import load_dictionary

OBJ_VIEW = {'o_id','type_ids','candidate_o_ids','scope','mapping_status','compatible_t_ids','o_memberships','baseline_attributes'}
REL_VIEW = {'participants','context_dependency'}

def canonical(items):
    d = deepcopy(items)
    d.pop('roi_polygons', None)
    for o in d.get('objects', []):
        for k in OBJ_VIEW: o.pop(k, None)
    for r in d.get('relations', []):
        for k in REL_VIEW: r.pop(k, None)
    return d

def project(items, dictionary=None):
    if not isinstance(items,dict):return deepcopy(items)
    d = deepcopy(items)
    dictionary = dictionary or load_dictionary()
    by_id={o['instance_id']:o for o in d.get('objects',[]) if not o.get('deleted')}
    for o in d.get('objects',[]):
        tid=o.get('primary_t_id'); t=dictionary.types.get(tid,{})
        o['compatible_t_ids']=dictionary.identities(tid)[1:]
        o['type_ids']=dictionary.identities(tid)
        o['o_id']=t.get('o_id')
        o['o_memberships']=([t['o_id']]+t.get('secondary_o_ids',[])) if t else []
        o['candidate_o_ids']=[]
        o['scope']={'in_target':'within','spanning':'partial','out_context':'uncertain'}.get(o.get('boundary_scope'),'uncertain')
        o['mapping_status']='classified' if tid else 'unresolved'
        typical=dictionary.typical_attributes(tid)
        o['baseline_attributes']={a['a_id']:('typical' if a['a_id'] in typical else 'unlisted') for a in o.get('attributes',[])}
    for r in d.get('relations',[]):
        r['participants']=list(dict.fromkeys(m['instance_id'] for role in r.get('roles',[]) for m in (sorted(role.get('members',[]),key=lambda x:x.get('order') or 99999) if r.get('rv_id')=='R4-4' else role.get('members',[]))))
        r['context_dependency']=any(by_id.get(i,{}).get('boundary_scope')=='out_context' for i in r['participants']) or any(
            e.get('boundary_scope')=='out_context' and e.get('evidence_id') in {i for role in r.get('roles',[]) for i in role.get('context_evidence_ids',[])} for e in d.get('context_evidence',[]))
    return d

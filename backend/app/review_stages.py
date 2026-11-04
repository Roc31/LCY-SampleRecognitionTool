"""Review stages are independent of model success and per-item editor states."""
import copy,uuid
from .db import utc_now

STAGES=('unreviewed','first_reviewed','second_reviewed')
def active(item):return not item.get('deleted') and item.get('item_review_status')!='rejected'

def normalize_items(items, actor='', origin='team_receipt'):
    result=copy.deepcopy(items)
    for group in ('objects','relations'):
        for item in result.get(group,[]):
            if not active(item):continue
            item['item_review_status']='confirmed'
            if origin=='researcher_final' and not item.get('evidence','').strip():
                item['evidence']='研究者终审核对当前画面：'+(item.get('observed_name') or item.get('statement') or '')
            for attr in item.get('attributes',[]):
                if active(attr):
                    attr['item_review_status']='confirmed'
                    if origin=='researcher_final' and not attr.get('evidence','').strip():attr['evidence']='研究者终审核对当前画面的该项属性'
            if group=='relations':
                item['status']='observed'
                marker=item.get('human_judgment')
                if not isinstance(marker,dict) or marker.get('policy')!='human-rv-existence-20261022-v1':
                    item['human_judgment']={'policy':'human-rv-existence-20261022-v1','scope':'relation_exists','decision_id':'stage_'+uuid.uuid4().hex,'confirmed_at':utc_now(),'reviewer':actor,'confirmation_origin':origin}
    return result

def required_role_errors(items,dictionary):
    errors=[]
    for r in items.get('relations',[]):
        if not active(r):continue
        rule=dictionary.rv.get(r.get('rv_id'))
        if not rule:continue # canonical validator reports unknown codes
        roles={x.get('role_id'):x for x in r.get('roles',[])}
        for spec in rule['roles']:
            if spec.get('explicit_required') or spec.get('coding_min_count',0)>0:
                role=roles.get(spec['id'],{})
                if not role.get('members'):
                    errors.append(f"{r.get('relation_instance_id')}（{rule['name']}）：请选择{spec['role'].strip()}")
    return errors

def counts(rows):
    result={k:0 for k in STAGES}
    for row in rows:result[row.get('review_stage') or 'unreviewed']+=1
    return result

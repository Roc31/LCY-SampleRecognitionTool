"""Offline relation-review regressions; isolated DB, no model calls or real edits."""
import argparse, copy, json, os, sqlite3, sys, tempfile
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--tool-root',type=Path,default=Path(__file__).resolve().parents[1])
args=parser.parse_args()
temporary=Path(tempfile.mkdtemp(prefix='lcy_relation_checks_',dir=os.environ.get('LCY_TEST_TMP')))
os.environ['SAMPLE_TOOL_RESULTS_DIR']=str(temporary)
sys.path.insert(0,str(args.tool_root/'backend'))
from app.dictionary import load_dictionary,verify_pack
from app.validate import validate_response
from app.db import get_db
from app.review import save_review,ValidationFailed,get_review

d=load_dictionary();verify_pack(d.version)
SID='test_relation'
def obj(i='a',group=None,unit='个'):
    return dict(instance_id=i,observed_name='构造测试单元'+i,primary_t_id=None,candidate_t_ids=[],
        boundary_scope='in_target',boundary_uncertain=False,extent_note='构造测试框内范围',
        collection=dict(count=None,lower_bound=group,unit=unit if group is not None else '',evidence='人工测试：框内可辨成员' if group is not None else '',member_ids=[]),
        parent_instance_id=None,material_appearance_note='',granularity='collection' if group is not None else 'single',
        regions=[[10,10,900,900]],observation_status='OBS',evidence='构造测试图像依据',attributes=[],review_reason='测试现代参与者')

def rel(rv,bindings,branch=None):
    rule=d.rv[rv]
    return dict(relation_instance_id='r',rv_id=rv,branch=branch or rule['branches_allowed'][0],
        roles=[dict(role_id=s['id'],members=[dict(instance_id=x,order=None,evidence='构造测试参与依据') for x in bindings.get(s['id'],[])],context_evidence_ids=[],evidence='构造测试角色依据' if bindings.get(s['id']) else '') for s in rule['roles']],
        checks=[dict(key=s['key'],state='yes',evidence='构造测试成立依据') for s in rule['checks']],correspondences=[],statement='构造测试关系',status='observed',evidence='构造测试可见依据',attributes=[],review_reason='')

def doc(objects,relation,context=None):
    return dict(sample_id=SID,pair_check='matched',roi_notes='',objects=objects,relations=[relation],context_evidence=context or [],issues=[])

cases=[]
def check(name,data,expected):
    report=validate_response(data,SID,d)
    assert report['schema_ok'],(name,report['schema_errors'])
    assert report['ok']==expected,(name,report['semantic_errors'])
    cases.append({'name':name,'passed':True,'expected_valid':expected})

check('one uncounted facade is not two repeating members',doc([obj()],rel('R2-4',{'R2-4:s1':['a']})),False)
check('one box with two members supports repetition',doc([obj(group=2,unit='块')],rel('R2-4',{'R2-4:s1':['a']})),True)
check('two members do not satisfy rhythm',doc([obj(group=2)],rel('R2-4',{'R2-4:s1':['a']},'rhythm')),False)
check('three members can support rhythm',doc([obj(group=3)],rel('R2-4',{'R2-4:s1':['a']},'rhythm')),True)
check('two separate objects support repetition',doc([obj('a'),obj('b')],rel('R2-4',{'R2-4:s1':['a','b']})),True)
check('same instance cannot be added twice',doc([obj()],rel('R2-4',{'R2-4:s1':['a','a']})),False)
unknown=obj();unknown['granularity']='collection'
check('enabling collection does not invent members',doc([unknown],rel('R2-4',{'R2-4:s1':['a']})),False)
a=obj(group=2);b=obj('b');b['parent_instance_id']='a';a['collection']['member_ids']=['b']
check('collection and child are not double counted',doc([a,b],rel('R2-4',{'R2-4:s1':['a','b']},'rhythm')),False)
check('continuous one carrier no node',doc([obj()],rel('R2-5',{'R2-5:s1':['a']},'continuous')),True)
check('continuous branch cannot also include node',doc([obj('a'),obj('b')],rel('R2-5',{'R2-5:s1':['a'],'R2-5:s2':['b']},'continuous')),False)
check('node branch carrier and visible node',doc([obj('a'),obj('b')],rel('R2-5',{'R2-5:s1':['a'],'R2-5:s2':['b']},'interrupted_by_node')),True)
check('node branch requires node evidence',doc([obj()],rel('R2-5',{'R2-5:s1':['a']},'interrupted_by_node')),False)
context=dict(evidence_id='ctx',description='构造测试入口切断后接续',position='画面中部',boundary_scope='in_target',regions=[])
r=rel('R2-5',{'R2-5:s1':['a']},'interrupted_by_node');r['roles'][1].update(context_evidence_ids=['ctx'],evidence='画面中部入口切断后接续')
check('node can use evidence without another box',doc([obj()],r,[context]),True)
check('gap requires two segments',doc([obj()],rel('R2-5',{'R2-5:s1':['a']},'interrupted_by_gap')),False)
check('gap supports two separate segment boxes',doc([obj('a'),obj('b')],rel('R2-5',{'R2-5:s1':['a','b']},'interrupted_by_gap')),True)
check('gap supports one box with two segments',doc([obj(group=2,unit='段')],rel('R2-5',{'R2-5:s1':['a']},'interrupted_by_gap')),True)
check('gap cannot borrow unrelated quantity unit',doc([obj(group=2,unit='块')],rel('R2-5',{'R2-5:s1':['a']},'interrupted_by_gap')),False)
check('one building is not a cluster',doc([obj()],rel('R2-3',{'R2-3:s1':['a']})),False)
check('three metal panels are not three buildings',doc([obj(group=3,unit='块')],rel('R2-3',{'R2-3:s1':['a']})),False)
check('three independently evidenced buildings',doc([obj(group=3,unit='栋')],rel('R2-3',{'R2-3:s1':['a']})),True)
check('pure blank ground without figure',doc([obj()],rel('V1-1',{'V1-1:s1':['a']})),True)
check('dark edging only needs linear carrier',doc([obj()],rel('V1-2',{'V1-2:s1':['a']})),True)
r=rel('R4-4',{'R4-4:s1':['a','b','c']})
check('unordered same-frame objects are not a sequence',doc([obj('a'),obj('b'),obj('c')],r),False)
for i,m in enumerate(r['roles'][0]['members'],1):m['order']=i
check('explicit ordered sequence',doc([obj('a'),obj('b'),obj('c')],r),True)

# Draft/confirmed round trip uses an isolated DB and the same save function.
db=get_db();db.execute('INSERT INTO sample(sample_id,in_manifest) VALUES(?,1)',(SID,))
bad=doc([obj()],rel('R2-4',{'R2-4:s1':['a']}));bad['relations'][0]['status']='candidate'
for item in bad['objects']+bad['relations']:item.update(item_review_status='pending',deleted=False,origin='human')
first=save_review(SID,dict(revision=0,items=bad,reviewer='离线测试',sample_review_status='pending',draft=True))
assert first['draft'] and first['items']['relations'][0]['status']=='candidate'
try:
    save_review(SID,dict(revision=first['revision'],items=bad,reviewer='离线测试',sample_review_status='confirmed',draft=False))
    raise AssertionError('invalid draft promoted')
except ValidationFailed:pass
assert get_review(SID)['revision']==first['revision']
good=doc([obj(group=2,unit='块')],rel('R2-4',{'R2-4:s1':['a']}))
for item in good['objects']+good['relations']:item.update(item_review_status='confirmed',deleted=False,origin='human')
saved=save_review(SID,dict(revision=first['revision'],items=good,reviewer='离线测试',sample_review_status='confirmed',draft=False))
assert not saved['draft'] and saved['items']['objects'][0]['collection']['lower_bound']==2
assert saved['items']['relations'][0]['branch']=='repeat'
cases.extend([{'name':'draft persists without confirmation','passed':True},{'name':'invalid promotion rejected and revision preserved','passed':True},{'name':'member count and branch survive formal save/read','passed':True}])
print(json.dumps({'passed':len(cases),'cases':cases,'model_calls':0,'isolated_results':str(temporary),'frozen_pack':d.version,'pack_sha256':d.pack_sha256},ensure_ascii=False,indent=2))

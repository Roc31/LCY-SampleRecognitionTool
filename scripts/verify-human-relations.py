"""Offline human-judgment/save/export/import regressions. No model calls."""
import argparse,copy,json,os,sys,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--tool-root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--patch-root',type=Path);a=p.parse_args()
out=Path(tempfile.mkdtemp(prefix='human_relation_test_',dir=os.environ.get('LCY_TEST_TMP')))
os.environ['SAMPLE_TOOL_RESULTS_DIR']=str(out)
sys.path.insert(0,str(a.tool_root/'backend'))
import app
if a.patch_root:app.__path__.insert(0,str(a.patch_root/'backend/app'))
from app.dictionary import load_dictionary,verify_pack
from app.review import validate_review,strip_model_view,save_review,ValidationFailed,HUMAN_RELATION_POLICY
from app.validate import validate_response
from app.db import get_db,reset_db_for_tests,utc_now
from app.export import create_export
from app.importer import import_reviews
d=load_dictionary();verify_pack(d.version);sid='s40_u1_a';checks=[]
def obj():return dict(instance_id='a',observed_name='测试穿孔铝板整体',primary_t_id=None,candidate_t_ids=[],boundary_scope='in_target',boundary_uncertain=False,extent_note='测试框',collection=dict(count=None,lower_bound=None,unit='',evidence='',member_ids=[]),parent_instance_id=None,material_appearance_note='',granularity='single',regions=[[0,0,900,900]],observation_status='OBS',evidence='隔离测试对象',attributes=[],review_reason='',item_review_status='confirmed',deleted=False,origin='human')
def body(rv='R2-4',human=True,status='confirmed'):
 rule=d.rv[rv]
 r=dict(relation_instance_id='r',rv_id=rv,branch=rule['branches_allowed'][0],roles=[dict(role_id=s['id'],members=[dict(instance_id='a',order=None,evidence='')] if n==0 else [],context_evidence_ids=[],evidence='') for n,s in enumerate(rule['roles'])],checks=[dict(key=c['key'],state='uncertain',evidence='') for c in rule['checks']],correspondences=[],statement='人工确认测试关系',status='observed',evidence='人工明确确认关系存在',attributes=[],review_reason='',item_review_status=status,origin='human',deleted=False)
 if human:r['human_judgment']=dict(policy=HUMAN_RELATION_POLICY,scope='relation_exists',decision_id='test-decision-1')
 return dict(sample_id=sid,pair_check='matched',roi_notes='',objects=[obj()],relations=[r],context_evidence=[],issues=[])
def check(name,ok):
 assert ok,name
 checks.append(name)

doc=body()
strict=validate_response(strip_model_view(doc),sid,d)
check('machine rules still reject uncounted single box',not strict['ok'])
manual=validate_review(doc,sid,d)
check('explicit manual relation accepted without count form',manual['ok'])
check('unresolved machine rules retained as warnings',bool(manual['human_rule_exceptions']))
pending=body(status='pending')
check('pending record not automatically confirmed',not validate_review(pending,sid,d)['ok'])
check('explicit click can preview manual judgment',validate_review(pending,sid,d,preview=True)['ok'])
check('missing manual marker remains strict',not validate_review(body(human=False),sid,d)['ok'])
bad=body();bad['relations'][0]['roles'][0]['members'][0]['instance_id']='missing'
check('missing instance reference still blocked',not validate_review(bad,sid,d)['ok'])
bad=body();bad['relations'][0]['roles'][0]['members']*=2
check('duplicate role reference still blocked',not validate_review(bad,sid,d)['ok'])
bad=body('R2-5');bad['relations'][0]['roles']=bad['relations'][0]['roles'][:1]
check('corrupt role structure still blocked',not validate_review(bad,sid,d)['ok'])
bad=body();bad['relations'][0]['rv_id']='R99-9'
check('unknown dictionary ID still blocked',not validate_review(bad,sid,d)['ok'])
bad=body();bad['objects'][0]['regions']=[[800,0,5,900]]
check('invalid box still blocked',not validate_review(bad,sid,d)['ok'])
bad=body();bad['pair_check']='mismatch'
check('wrong image pair still blocked',not validate_review(bad,sid,d)['ok'])
check('continuity/interruption accepted without extra forms',validate_review(body('R2-5'),sid,d)['ok'])
check('unordered sequence is a human judgment, not invented order',validate_review(body('R4-4'),sid,d)['ok'])

prov=dict(pack_id=d.version,pack_sha256=d.pack_sha256,clean_sha256='clean-test-hash',boundary_sha256='boundary-test-hash')
def seed(db):
 db.execute('INSERT INTO sample(sample_id,in_manifest) VALUES(?,1)',(sid,))
 db.execute('INSERT INTO image_pair(sample_id,clean_path,boundary_path,clean_sha256,boundary_sha256) VALUES(?,?,?,?,?)',(sid,'test-clean.png','test-boundary.png',prov['clean_sha256'],prov['boundary_sha256']))
db=get_db();seed(db)
raw=strip_model_view(body(human=False))
vid=db.execute('INSERT INTO response_version(sample_id,is_mock,request_json,response_meta_json,model_response_json,validation_json,created_at) VALUES(?,0,?,?,?,?,?)',(sid,json.dumps(prov),'{}',json.dumps(raw,ensure_ascii=False),json.dumps(strict),utc_now())).lastrowid
saved=save_review(sid,dict(revision=0,items=doc,reviewer='隔离测试',sample_review_status='confirmed',draft=False,source_version_id=vid))
check('formal save accepts manual confirmed relation',saved['sample_review_status']=='confirmed' and not saved['draft'])
check('unknown quantity preserved, not fabricated',saved['items']['objects'][0]['collection']['lower_bound'] is None)
check('unverified checks preserved, not all filled yes',all(c['state']=='uncertain' for c in saved['items']['relations'][0]['checks']))
marker=saved['items']['relations'][0]['human_judgment']
check('human scope policy and warnings persisted',marker['scope']=='relation_exists' and bool(marker['rule_warnings']) and bool(marker['confirmed_at']))
result=create_export([sid],'reviewed',['json','csv'])
envelope=json.loads((Path(result['dir'])/'json'/f'{sid}.json').read_text('utf-8'))
check('formal export includes manually confirmed item',envelope['metadata']['sample_review_status']=='confirmed' and not envelope['metadata']['draft'])
check('human-review export declares schema 3.1',envelope['metadata']['review_schema_version']=='3.1')
check('JSON carries machine warning report',bool(envelope['validation_report']['human_rule_exceptions']))
import csv
with (Path(result['dir'])/'csv/relations.csv').open(encoding='utf-8-sig',newline='') as f:csv_rows=list(csv.DictReader(f))
check('CSV carries human judgment scope',csv_rows[0]['human_judgment_scope']=='relation_exists' and bool(csv_rows[0]['human_rule_warnings']))

target=reset_db_for_tests(out/'recipient.sqlite');seed(target)
# working containers may contain formally submitted samples; explicit draft=false wins.
envelope['metadata']['export_version']='working'
result=import_reviews([envelope])
check('team working export imports without renewed rule gate',len(result['imported'])==1 and not result['skipped'] and not result['conflicts'])
row=target.query_one('select * from review_revision where sample_id=?',(sid,))
check('working container preserves explicit formal status',row['sample_review_status']=='confirmed' and row['draft']==0)
check('team return preserves human policy/warnings',bool(json.loads(row['items_json'])['relations'][0]['human_judgment']['rule_warnings']))
source_record=target.query_one('select validation_json from response_version where version_id=?',(row['source_version_id'],))
check('human acceptance is not reported as machine validation success',not json.loads(source_record['validation_json'])['ok'])
again=import_reviews([envelope])
check('identical return is skipped, not duplicated',len(again['skipped'])==1 and not again['imported'])
different=copy.deepcopy(envelope);different['review_items']['objects'][0]['observed_name']='不同成员的修改'
conflict=import_reviews([different])
check('different local work still triggers conflict',len(conflict['conflicts'])==1 and not conflict['imported'])
target=reset_db_for_tests(out/'draft_recipient.sqlite');seed(target)
draft=copy.deepcopy(envelope);draft['metadata'].update(draft=True,sample_review_status='pending')
res=import_reviews([draft])
check('explicit draft remains draft after return',len(res['imported'])==1 and target.query_one('select draft from review_revision where sample_id=?',(sid,))['draft']==1)
print(json.dumps(dict(passed=len(checks),checks=checks,model_calls=0,isolated_results=str(out),policy=HUMAN_RELATION_POLICY),ensure_ascii=False,indent=2))

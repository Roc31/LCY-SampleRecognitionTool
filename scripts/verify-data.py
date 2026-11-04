"""Read-only local consistency check. No HTTP requests or model calls."""
from pathlib import Path
import sys,sqlite3,json
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.dictionary import load_dictionary,verify_pack
from app.validate import validate_response
c=sqlite3.connect((ROOT/'data/project.sqlite').as_uri()+'?mode=ro',uri=True)
c.row_factory=sqlite3.Row
assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
n=0
for r in c.execute('select r.* from response_version r join (select sample_id,max(version_id) v from response_version group by sample_id) s on r.version_id=s.v'):
    req=json.loads(r['request_json']);d=load_dictionary(req['pack_id']);verify_pack(d.version)
    rep=validate_response(json.loads(r['model_response_json']),r['sample_id'],d)
    assert rep['schema_ok'] and not rep['semantic_errors'],(r['sample_id'],rep)
    n+=1
print(json.dumps({'samples_checked':n,'integrity':'ok','model_calls':0},ensure_ascii=False))

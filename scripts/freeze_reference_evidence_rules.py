"""New prompt-only semantic policy fork. Never edits a frozen parent or model history."""
import hashlib,json,shutil
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PACK='otarv-20261019-reference-evidence-r1'
PROMPT_ADDITION='''
【第3条 T归类补充：“同名不等于传统转译”反强靠铁律】
通用现代构件严禁仅因名词相同而套用传统T。现代建筑都有门、窗、台阶、铺地和绿化；只有该部位具有明确、可见、可逐项说明的传统形制或构造表现，才可填对应primary_t_id。参照实例包括具有传统形制的石质门框、月洞/券门、高墙小窗、花格漏窗、如意形石踏步、传统石板或卵石拼花铺地、造园置石盆景。石质/金属质只指可见外观，不确认真实材料；传统形式可共享，不据此声称徽州独有或已证实转译来源。
对应T编号必须查字典：T47门洞、T52窗、T73铺地与楼面表层、T74踏步与台阶、T82庭院植物与盆景。名称相同、用途相同、词表中恰有这一名称，都不是充分依据。
情况A：无传统特征且无核心关系贡献，直接忽略不建实例框。普通现代混凝土/花岗岩外观的无特征台阶、普通市政花坛/树池绿化、现代展览架、栏杆墩、配电箱、普通平铺广场砖等，若不承担可证实的核心传统空间或构景关系，不为它们建框，不为达到6个实例的下限而补入。
情况B：没有传统形制，但参与本样本核心界面关系，保留为现代/非传统要素，primary_t_id必须为null、candidate_t_ids为空，写客观实际名称与可见依据。完全现代形制的大面积玻璃窗、铝合金/玻璃门、现代金属格栅幕墙，即使作为虚部参与R3-3界面实虚开口分布，或作为点缀参与V1-1大面留白，也不能因为叫“窗”就填T52、叫“门”就填T47。关系需要的实例继续保留，角色功能、数量、证据要求照常检查。
门窗含玻璃本身不能证明有或无传统形制，应核对实际形态。若传统特征被遮挡或看不清，primary_t_id=null并记录具体不确定原因，不强行归类。自然环境、整体空间及界外语境仍按既定边界规则记录，此条不把山水等必要语境一并删去。
'''

def build():
    rules=ROOT/'rules';parent_id=json.loads((rules/'active_pack.json').read_text('utf-8'))['pack_id']
    parent=rules/'packs'/parent_id;dest=rules/'packs'/PACK
    if dest.exists():raise SystemExit('Frozen pack exists; never overwrite')
    previous=json.loads((parent/'manifest.json').read_text('utf-8'))
    for name,digest in previous['files'].items():
        assert hashlib.sha256((parent/name).read_bytes()).hexdigest()==digest,name
    shutil.copytree(parent,dest)
    dictionary=json.loads((dest/'dictionary.json').read_text('utf-8'))
    dictionary['dictionary_version']=PACK
    dictionary['rules'].append('通用现代构件不能仅凭同名归传统T；无关系贡献可省略，必要现代参与者保留null归类。')
    (dest/'dictionary.json').write_text(json.dumps(dictionary,ensure_ascii=False,indent=2)+'\n','utf-8')
    policy=json.loads((dest/'policy.json').read_text('utf-8'))
    policy.update(policy_version='reference-evidence-20261019-r1',human_review_ui='compact-v4.1',
      anti_forced_reference={'same_name_is_not_evidence':True,'unrelated_generic_objects':'omit_in_model_output',
                            'modern_relation_participants':'primary_t_id=null','automatic_historical_reclassification':False})
    (dest/'policy.json').write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n','utf-8')
    prompt=(parent/'prompt.txt').read_text('utf-8');lines=prompt.splitlines(keepends=True)
    assert lines[2].startswith('O18')
    lines.insert(3,PROMPT_ADDITION+'\n')
    (dest/'prompt.txt').write_text(''.join(lines),'utf-8')
    manifest={**previous,'pack_id':PACK,'parent_pack':parent_id,'parent_pack_sha256':hashlib.sha256((parent/'manifest.json').read_bytes()).hexdigest(),
      'generated_at':datetime.now(timezone.utc).isoformat(),'prompt_version':'visual-reference-evidence-20261019-r1','pipeline_version':'4.1-reference-evidence',
      'change_reason':'研究者要求：同名不等于传统转译；普通现代构件无贡献省略，有关系贡献保留现代开放归类。',
      'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dest.iterdir()) if p.is_file() and p.name!='manifest.json'}}
    (dest/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n','utf-8')
    (rules/'active_pack.json').write_text(json.dumps({'pack_id':PACK})+'\n','utf-8')
    print(json.dumps({'pack':PACK,'parent':parent_id,'prompt_version':manifest['prompt_version'],'unchanged_schema':manifest['files']['output.schema.json']==previous['files']['output.schema.json']},ensure_ascii=False))

if __name__=='__main__':build()

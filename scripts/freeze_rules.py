"""从只读工作台快照编制识别器冻结包。不会写工作台，不读取照片或密钥。"""
from pathlib import Path
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'LCY传统要素参照工作台/data/workbench.sqlite'
PACK_ID = 'otarv-20261016-r2'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def obj(properties, required=None):
    return {'type':'object', 'properties':properties, 'required':required or list(properties), 'additionalProperties':False}

def arr(items): return {'type':'array', 'items':items}
S={'type':'string'}
N={'type':['integer','null'],'minimum':0}
def enum(*values): return {'enum':list(values)}

def build():
    c=sqlite3.connect(SOURCE.as_uri()+'?mode=ro',uri=True); c.row_factory=sqlite3.Row
    c.execute('PRAGMA query_only=ON'); c.execute('BEGIN')
    version=dict(c.execute('SELECT * FROM ref_versions WHERE active=1').fetchone())
    tables={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} WHERE version=?', (version['version'],))]
            for t in ('ref_terms','ref_memberships','ref_links','ref_structures')}
    c.close()
    terms=tables['ref_terms']; memberships=tables['ref_memberships']
    links=[r for r in tables['ref_links'] if r['status']!='撤回']
    concrete=[r for r in terms if not json.loads(r['raw']).get('navigation')]
    assert {x:sum(t['layer']==x for t in concrete) for x in 'OTRVA'}==dict(O=18,T=87,R=18,V=10,A=57)
    rules=[json.loads(r['raw']) for r in tables['ref_structures']]
    # These executable checks supplement, never replace, the original full condition.
    checks={
      'R1-1':[('terrain_contact','可见坡面/台地高差及建筑或基座承接关系')],
      'R1-2':[('two_heights','可定位两个不同高度的立足面/平台'),('connection','踏步或台阶连接两高度，至少一个台面/空间显式编码')],
      'R1-3':[('water_contact','水体与目标直接邻接或跨水，非远处同框')],
      'R1-4':[('drain_connection','可见屋面/檐口与院地导水相接，不推测隐藏排水')],
      'R2-1':[('overlap','至少两个不同实例有高低或前后叠置证据')],
      'R2-2':[('wall_roof','同时看清墙顶高出屋面及其交接')],
      'R2-3':[('building_members','至少三栋建筑成员的可数/数量下限及簇聚依据')],
      'R2-4':[('arrangement','同类成员沿明确方向排列，节律须有等距/交替依据')],
      'R2-5':[('extension','可见同一界面的延展方向及连续或打断接续，非遮挡/裁切')],
      'R3-1':[('enclosure','边界实际界定同一空间范围')],
      'R3-2':[('separation','可见分隔构件及隔而不断/半敞空间关系')],
      'R3-3':[('solid_void','实部与虚部同属所观察建筑界面且开口位置可见')],
      'R3-4':[('open_closed','开敞与封闭空间有可观察邻接/转换依据')],
      'R4-1':[('turn','路径来向、去向及转角证据，不由透视猜路线')],
      'R4-2':[('baseline_offset','可见基准墙面/街巷与斜切或凹退关系')],
      'R4-3':[('width_change','真实宽窄突变和相邻连接，排除透视近大远小')],
      'R4-4':[('sequence','每节点有顺序号和近远/可达次序的可见依据')],
      'R4-5':[('orientation','可见主体朝向轴线及对应对象的对位或偏转，不推断意图')],
      'V1-1':[('blank_field','显著连续低信息密度底，可无点缀，非零碎白墙角')],
      'V1-2':[('dark_line','载体形成清楚连续深色勾边，非孤立单瓦')],
      'V1-3':[('texture','可见肌理疏密/繁简组织及对比依据')],
      'V2-1':[('light_shadow','光井亮部与檐下暗部的可见分布')],
      'V2-2':[('projected_light','可见通道明暗冷暖或花格投射光斑')],
      'V2-3':[('reflection','水面上真实可见且能对应被映景物的倒影证据')],
      'V3-1':[('background','目标前景与山水林木背景的视线层次及衬托')],
      'V3-2':[('framing','框口与后景形成可见取景关系，非任意框形')],
      'V3-3':[('through_holes','可见贯通孔隙'),('through_view','孔隙中可见后景透视，具体后景类型可未知')],
      'V3-4':[('partial_view','前景遮挡后仍能看到后景，或明确内外远眺视线')],
    }
    for r in rules:
        r['checks']=[{'key':k,'label':v} for k,v in checks[r['id']]]
        r['branches_allowed']= {'R2-4':['repeat','rhythm'],'R2-5':['continuous','interrupted_by_node','interrupted_by_gap']}.get(r['id'],['default'])
        if r['id']=='R2-5':
            r['source_condition']=r['condition']
            r['condition']='连续：载体≥1，所观察延展路径无打断。节点中断：载体≥1且打断节点证据≥1，须见延伸—打断—接续。缺口中断：同一延展路径上同类载体≥2段且间隙/接续可见，不要求传统节点。树木遮挡、画面裁切及任意两墙不成立。节点可由可定位语境证据记录，非强制另框。'
            r['roles'][0]['original']='连续载体：连续与节点分支≥1；缺口分支至少2段同类载体，可记集合内部段数依据。'
            r['roles'][1]['original']='打断节点：纯连续为0；节点中断须见≥1；缺口中断可为0。可用可定位语境证据。'
            r['roles'][1]['encoding_state']='节点分支语境必见·编码可选；其他分支可为0'
            r['implementation_revision']='研究者2026-10-16本对话澄清：节点或同向双段两条中断证据；保留原文追溯'
        if r['id']=='R1-2': r['roles'][1]['coding_min_count']=1
    compatible={'T31':'T30','T32':'T30','T33':'T30','T48':'T47','T49':'T47','T53':'T52','T54':'T52','T55':'T52','T67':'T66'}
    def term(t):
        return {k:t[k] for k in ('id','name','definition','boundary','source','parent_id')} | {'aliases':[]}
    objects=[term(t) for t in concrete if t['layer']=='O'] # directory only; UI projection name retained
    types=[]
    for t in concrete:
        if t['layer']!='T':continue
        ms=[m for m in memberships if m['t_id']==t['id']]
        types.append(term(t)|{'o_id':next(m['o_id'] for m in ms if m['is_primary']),
                             'secondary_o_ids':[m['o_id'] for m in ms if not m['is_primary']],
                             'rule':t['boundary'], 'typical_a_ids':[l['target'] for l in links if l['source']==t['id'] and l['target'].startswith('A')]})
    rv=[term(t)|next(r for r in rules if r['id']==t['id']) for t in concrete if t['layer'] in ('R','V')]
    dictionary={'dictionary_version':PACK_ID,'source_version':version['version'],'objects':objects,'types':types,
        'attributes':[term(t) for t in concrete if t['layer']=='A'],'relations_visual':rv,
        'compatible_t':compatible,'compatibility_notes':{'T67':'仅检索和候选兼容；单根月梁不代表整套梁架。'},
        'links':links,'memberships':memberships,
        'rules':['O只作目录；T是实例类别；RVA仅二级项用于记录。','典型关联不是现代事实，不沿网络补齐关系。','全局开放A57，跨池只提示，关系成立证据不能省略。']}
    box={'type':'array','items':{'type':'integer','minimum':0,'maximum':999},'minItems':4,'maxItems':4}
    collection=obj({'count':N,'lower_bound':N,'unit':S,'evidence':S,'member_ids':arr(S)})
    attr=obj({'a_id':S,'value':{'type':['string','number','null']},'observation_status':enum('OBS','NV','UNK','NA'),'evidence':S})
    instance=obj({'instance_id':S,'observed_name':S,'primary_t_id':{'type':['string','null']},
        'candidate_t_ids':arr(S),'granularity':enum('single','collection','spatial_envelope'),
        'boundary_scope':enum('in_target','spanning','out_context'),'boundary_uncertain':{'type':'boolean'},
        'extent_note':S,'regions':arr(box),'observation_status':enum('OBS','NV','UNK','NA'),
        'evidence':S,'attributes':arr(attr),'collection':collection,'parent_instance_id':{'type':['string','null']},
        'material_appearance_note':S,'review_reason':S})
    evidence=obj({'evidence_id':S,'description':S,'position':S,'boundary_scope':enum('in_target','spanning','out_context'), 'regions':arr(box)})
    binding=obj({'instance_id':S,'order':{'type':['integer','null'],'minimum':1},'evidence':S})
    role=obj({'role_id':S,'members':arr(binding),'context_evidence_ids':arr(S),'evidence':S})
    check=obj({'key':S,'state':enum('yes','no','uncertain'),'evidence':S})
    rel=obj({'relation_instance_id':S,'rv_id':S,'branch':S,'roles':arr(role),'statement':S,'status':enum('observed','candidate'),
        'evidence':S,'checks':arr(check),'attributes':arr(attr),'review_reason':S,
        'correspondences':arr(obj({'from_instance_ids':arr(S),'to_instance_ids':arr(S),'evidence':S}))})
    schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'huizhou-visual-response-v2',
      **obj({'sample_id':S,'roi_notes':S,'pair_check':enum('matched','uncertain','mismatch'),
         'objects':arr(instance),'relations':arr(rel),'context_evidence':arr(evidence),'issues':arr(S)})}
    prompt='''你是建筑学视觉预识别助手。研究现代建筑图像中的可见事实，供人工复核，不评分、不推断设计师意图、真实材料、隐蔽构造或性能。
双图必须是同一样本同一视点：图1判断形态颜色肌理；图2黄色边界/覆盖只确定目标范围，绝不当建筑颜色。配对或范围不清标pair_check=uncertain/mismatch，不编造目标。
O18只组织目录，T87才是实例主要类别。一个物体只建一个本样本唯一实例ID，最具体且有图像证据才填primary_t_id，不确定可为空并记候选、实际名称、原因。程序推导泛称兼容与O挂接，不重复建框。局部座头不代表整墙、月梁不代表整体梁架，注明extent_note；整体/局部记录parent_instance_id避免重复计数。不把所有格栅叫槅扇，不凭曲线猜月梁，不凭斜线猜山墙。
A57二级项自身是具体属性；value仅实际观察说明或可数数字，不是另一层典型值分类。全局可选且必须有视觉依据。未列典型组合允许记录，不能自动叫非转译、属性变化或质量高低。字典外外观用material_appearance_note，真实材质不可从照片确认。
regions使用图1整幅0..999整数xyxy粗框，不是分割、面积或眼动AOI。不要求每瓦/每根花格一框。集合说明count或lower_bound、unit及数量依据，成员框与集合不重复统计。
boundary_scope=in_target界内目标/spanning实际跨界目标/out_context界外语境。不能只凭粗框跨黄线就判spanning。仅为支撑目标R/V编码界外对象；每条关系必须含至少一个界内或跨界目标锚点；无关界外物不建。语境必见编码可选角色可以用context_evidence的描述、位置、可选框表达；显式必编需实例；画面真可选可为空。
每条R/V独立ID，按冻结规则的role_id分槽，members引用instance_id，别用扁平participants替代，不把M:N拆成全部两两线。逐个输出规则checks，写具体画面依据，不可复制定义冒充证据；不足标candidate并写原因。顺序、方向、角色最小最大数、成员数量与编码义务分开满足。顺序order仅在可观察时填写；R4-4必须逐节点1..k且有次序依据。correspondences只记看得见的对应分组，不假定全连接。
V1-1纯留白可无点缀；V1-2只有线性载体一槽；V3-3须有真实贯通和透视，后景具体对象可未知；V2-3须实际可见倒影，只有水与建筑不够。R1-2须两个高度证据，至少一个台面/空间另有实例，不强迫两个台面框。R2-3至少3栋建筑，群体框不是一栋；R2-4重复≥2、节律≥3且方向有序，可用集合内成员。R2-5 continuous=载体≥1无打断；interrupted_by_node=载体与节点且延伸—打断—接续；interrupted_by_gap=同路线上≥2段同类载体及间隙/接续，不能把遮挡/裁切或任意两墙当中断。
跨池类别允许作候选，但角色功能/数量/可见证据义务不因此豁免。R→V/A、V→A只帮助理解，不能沿网络制造样本事实。只输出符合当前Schema的JSON，不输出人工确认状态、版本号、哈希或评分。
'''
    policy={'policy_version':'researcher-20261016-r1','compatible_t':compatible,
      'compatibility_scope':'same instance; partial evidence never implies whole; T67→T66 retrieval compatibility',
      'attribute_pool':'globally_open','role_pool':'soft_warning','unlisted_means_translation':False,
      'boundary_scopes':['in_target','spanning','out_context'],'outside_excluded_from_target_counts':True,
      'r2_5':'continuous / interrupted_by_node / interrupted_by_gap',
      'researcher_source':'本对话2026-10-16研究者提出并接受修正后授权实施；工作台不回写'}
    files={'dictionary.json':dictionary,'output.schema.json':schema,'policy.json':policy,
           'source_snapshot.json':{'version':version,'tables':tables}}
    folder=ROOT/'rules/packs'/PACK_ID
    if folder.exists():raise SystemExit('冻结包已存在；禁止覆盖，请新建pack id')
    folder.mkdir(parents=True)
    for name,body in files.items():(folder/name).write_text(json.dumps(body,ensure_ascii=False,indent=2)+'\n','utf-8')
    (folder/'prompt.txt').write_text(prompt,'utf-8')
    manifest={'pack_id':PACK_ID,'source_version':version['version'],'source_sha256':version.get('source_sha'),
      'generated_at':datetime.now(timezone.utc).isoformat(),'schema_version':'huizhou-visual-response-v2',
      'prompt_version':'visual-v2-r1','pipeline_version':'3.0-roles',
      'files':{p.name:digest(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()}}
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n','utf-8')
    (ROOT/'rules/active_pack.json').write_text(json.dumps({'pack_id':PACK_ID},ensure_ascii=False)+'\n','utf-8')
    print(PACK_ID, len(types),len(rv),len(links))

if __name__=='__main__':build()

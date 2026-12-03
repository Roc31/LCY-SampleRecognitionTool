import {useStore} from './store';
import {api} from './api';
import {newInstance} from './document';
import {makeObjectCopy} from './elementCopy';
import type {ReviewItems,WorkObject,WorkRelation} from './types';
import {friendlyRelationIssues} from './relationReview';

export const neutralName=(s:string)=>s.replace(/现代仿徽派风格/g,'现代建筑').replace(/仿徽派建筑群主体/g,'现代建筑主体').replace(/仿徽派建筑群/g,'现代建筑群').replace(/仿徽派|假徽派|伪徽派|仿古|假古董/g,'现代建筑');
export const reviewed=(x:WorkObject|WorkRelation)=>['confirmed','modified_confirmed'].includes(x.item_review_status);
export function editObject(id:string,patch:Partial<WorkObject>){useStore.getState().mutateDoc(d=>{const o=d.objects.find(o=>o.instance_id===id)!;Object.assign(o,patch);o.item_review_status='pending'}, {op:patch.primary_t_id!==undefined?'reclassify':'edit',target:id,field:Object.keys(patch).join(','),before:null,after:patch,reason:'人工修改可见内容'});}
const classOrder = new Intl.Collator('en', {numeric: true});
const nameOrder = new Intl.Collator('zh-CN', {numeric: true});

export function sortObjectsByType() {
  const state = useStore.getState();
  if (!state.workDoc || state.openingSample || !state.dictionary) return;
  const objects = state.workDoc.objects;
  const compare = (a: WorkObject, b: WorkObject) => {
    const group = Number(a.primary_t_id == null) - Number(b.primary_t_id == null);
    if (group) return group;
    if (a.primary_t_id != null && b.primary_t_id != null) {
      const category = classOrder.compare(a.o_id || '\uffff', b.o_id || '\uffff');
      const type = classOrder.compare(a.primary_t_id, b.primary_t_id);
      if (category || type) return category || type;
    }
    const name = nameOrder.compare(a.observed_name, b.observed_name);
    const leftA = a.regions[0]?.[0] ?? Infinity;
    const leftB = b.regions[0]?.[0] ?? Infinity;
    return name || (leftA === leftB ? 0 : leftA - leftB);
  };
  const sorted = [...objects.filter(o => !o.deleted).sort(compare), ...objects.filter(o => o.deleted)];
  if (sorted.every((o, index) => o === objects[index])) return;
  const ids = sorted.map(o => o.instance_id);
  state.mutateDoc(doc => {
    const byId = new Map(doc.objects.map(o => [o.instance_id, o]));
    doc.objects = ids.map(id => byId.get(id)!);
  }, {
    op: 'edit', target: state.workDoc.sample_id, field: 'object_order',
    before: objects.map(o => o.instance_id), after: ids, reason: '人工按同类重排要素',
  });
}

export function toggleRequiredObject(id: string) {
  const state = useStore.getState();
  const object = state.workDoc?.objects.find(o => o.instance_id === id && !o.deleted);
  if (!object || state.openingSample) return;
  const role = object.analysis_role === 'comparison_candidate' ? 'undecided' : 'comparison_candidate';
  state.mutateDoc(doc => {
    doc.objects.find(o => o.instance_id === id)!.analysis_role = role;
  }, {
    op: 'edit', target: id, field: 'analysis_role', before: object.analysis_role ?? 'undecided',
    after: role, reason: role === 'comparison_candidate' ? '人工标为必评要素' : '人工取消必评星标',
  });
}

export function candidateTypeIds(o: Pick<WorkObject, 'candidate_t_ids' | 'primary_t_id'>): string[] {
  return [...new Set(o.candidate_t_ids ?? [])].filter(id => id !== o.primary_t_id);
}

export function objectLabel(o: WorkObject): string {
  const term = useStore.getState().dictionary?.types.find(t => t.id === o.primary_t_id);
  const primary = o.primary_t_id ? [term?.name, o.primary_t_id].filter(Boolean).join(' ') : '现代/非传统要素';
  const candidates = candidateTypeIds(o);
  return candidates.length ? `${primary} (+${candidates.join(', ')})` : primary;
}
export function relationSentence(r:WorkRelation,doc:ReviewItems){const names=r.roles.map(s=>s.members.map(m=>neutralName(doc.objects.find(o=>o.instance_id===m.instance_id)?.observed_name||'未命名要素')).join('、')||(s.context_evidence_ids.map(id=>neutralName(doc.context_evidence.find(e=>e.evidence_id===id)?.description||'画面说明')).join('、')||'未选要素')),a=names[0],b=names[1];const clauses:Record<string,string>={
 'V1-1':`${a}作留白底${r.roles[1]?.members.length?`，${b}作点缀`:''}`,'V1-2':`${a}形成深色勾边`,'V1-3':`${a}与${b}形成疏密繁简对比`,
 'V3-1':`${a}与后方${b}形成背景映衬`,'V3-4':`${a}部分遮挡${b}`,'R2-1':`${a}呈高低错叠与前后层叠`,'R2-2':`${a}与${b}形成山墙屋面交接`,
 'R2-3':`${a}形成建筑簇群，邻接${b}`,'R2-4':r.origin==='human'||r.human_judgment?`${a}的重复／节律关系`:`${a}形成${r.branch==='rhythm'?'节律':'重复排列'}`,
 'R2-5':r.origin==='human'||r.human_judgment?`${a}的界面连续／局部中断关系`:r.branch==='continuous'?`${a}连续延伸`:r.branch==='interrupted_by_node'?`${a}被${b}局部打断`:`${a}同向断开后接续`,
 'R3-3':`${a}为实，${b}为虚`,'R4-4':r.roles.flatMap(s=>[...s.members].sort((a,b)=>(a.order??999)-(b.order??999)).map(m=>`${m.order??'?'}. ${neutralName(doc.objects.find(o=>o.instance_id===m.instance_id)?.observed_name||'未指定')}`)).join(' → '),'R1-2':`${a}衔接${b}的高差`};return clauses[r.rv_id]||neutralName(r.statement)||r.roles.map((_role,i)=>`${useStore.getState().dictionary?.relations_visual.find(x=>x.id===r.rv_id)?.roles[i]?.role.trim()||'参与者'}：${names[i]}`).join('；')}
export function removeRecord(id:string,kind:'object'|'relation'){
 const s=useStore.getState();s.mutateDoc(d=>{if(kind==='relation'){d.relations.find(r=>r.relation_instance_id===id)!.deleted=true;return}const o=d.objects.find(o=>o.instance_id===id)!;o.deleted=true;o.item_review_status='rejected';for(const x of d.objects){x.collection.member_ids=x.collection.member_ids.filter(i=>i!==id);if(x.parent_instance_id===id)x.parent_instance_id=null}for(const r of d.relations){if(!r.roles.some(s=>s.members.some(m=>m.instance_id===id)))continue;for(const role of r.roles)role.members=role.members.filter(m=>m.instance_id!==id);r.correspondences=r.correspondences.map(c=>({...c,from_instance_ids:c.from_instance_ids.filter(i=>i!==id),to_instance_ids:c.to_instance_ids.filter(i=>i!==id)})).filter(c=>c.from_instance_ids.length&&c.to_instance_ids.length);r.status='candidate';r.item_review_status='pending'}}, {op:'delete',target:id,field:'deleted',before:false,after:true,reason:'人工删除复核项'});
}
export function deleteSelectedElement():boolean{
 const s=useStore.getState();
 if(s.appMode!=='review'||s.cardsTab!=='objects'||s.openingSample||!s.workDoc||!s.selectedInstanceId)return false;
 const objects=s.workDoc.objects.filter(o=>!o.deleted),index=objects.findIndex(o=>o.instance_id===s.selectedInstanceId);
 if(index<0)return false;
 removeRecord(s.selectedInstanceId,'object');
 if(!useStore.getState().workDoc?.objects.find(o=>o.instance_id===s.selectedInstanceId)?.deleted)return false;
 s.setSelectedInstance(objects[index+1]?.instance_id||objects[index-1]?.instance_id||null);
 return true;
}
export function addRelation(rv:string){const s=useStore.getState();if(!s.workDoc||s.openingSample)return;const rule=s.dictionary!.relations_visual.find(r=>r.id===rv)!;const id='human_rel_'+Date.now().toString(36);s.mutateDoc(d=>d.relations.push({relation_instance_id:id,rv_id:rv,roles:rule.roles.map(role=>({role_id:role.id,members:[],context_evidence_ids:[],evidence:''})),branch:rule.branches_allowed[0],checks:rule.checks.map(c=>({key:c.key,state:'uncertain',evidence:''})),correspondences:[],participants:[],statement:'',status:'candidate',evidence:'',attributes:[],review_reason:'',item_review_status:'pending',deleted:false,origin:'human'}),{op:'add',target:id,field:'relation',before:null,after:rv,reason:'人工补漏'});s.setSelectedRelation(id);}
export function setRelationBranch(id:string,branch:string){const s=useStore.getState(),r=s.workDoc?.relations.find(x=>x.relation_instance_id===id),rule=s.dictionary?.relations_visual.find(x=>x.id===r?.rv_id);if(!r||!rule?.branches_allowed.includes(branch))return;
 s.mutateDoc(d=>{const rel=d.relations.find(x=>x.relation_instance_id===id)!;rel.branch=branch;rel.status='candidate';rel.item_review_status='pending';rel.evidence='';rel.checks.forEach(c=>{c.state='uncertain';c.evidence=''});rel.roles.forEach(role=>{role.evidence='';role.members.forEach(m=>m.evidence='')})},
 {op:'edit',target:id,field:'branch',before:r.branch,after:branch,reason:'人工选择关系的具体情况'});
}
export function addObjectBox(box:[number,number,number,number]){const s=useStore.getState(),id='human_'+Date.now().toString(36);s.mutateDoc(d=>{const o=newInstance(id);o.observed_name='新增要素';o.regions=[box];o.evidence='人工在当前样本框选的可见对象';d.objects.push(o)},{op:'add',target:id,field:'object',before:null,after:box,reason:'人工补漏框选'});s.setCardsTab('objects');s.setSelectedInstance(id);s.setToolMode('select');}

let elementClipboard:{sampleId:string;source:WorkObject;token:string}|null=null;
export function clearElementClipboard(){elementClipboard=null;}
export function elementClipboardToken(){return elementClipboard?.token||'';}
export function copySelectedElement():boolean{
 const s=useStore.getState(),source=s.workDoc?.objects.find(o=>o.instance_id===s.selectedInstanceId&&!o.deleted);
 if(s.appMode!=='review'||s.cardsTab!=='objects'||s.openingSample||!s.currentSampleId||!source?.regions.length)return false;
 elementClipboard={sampleId:s.currentSampleId,source:structuredClone(source),token:'LCY要素:'+crypto.randomUUID()};
 s.toast('要素已复制，可在当前或其他样本按 Ctrl+V 粘贴');return true;
}
function insertElementCopy(source:WorkObject, sourceSampleId:string):boolean{
 const s=useStore.getState();
 if(!s.workDoc||!s.currentSampleId||s.openingSample||s.appMode!=='review')return false;
 const id='human_copy_'+crypto.randomUUID();
 let copy:WorkObject;
 try{copy=makeObjectCopy(source,s.workDoc.objects,id);}catch(e){s.toast((e as Error).message,'error');return false;}
 s.mutateDoc(d => d.objects.push(copy), {
   op: 'add', target: id, field: 'object', before: null,
   after: {copied_from: source.instance_id, copied_from_sample_id: sourceSampleId, object: copy},
   reason: sourceSampleId === s.currentSampleId ? '人工复制要素' : '人工跨样本粘贴要素',
 });
 if(!useStore.getState().workDoc?.objects.some(o=>o.instance_id===id))return false;
 s.setSelectedInstance(id);s.setToolMode('select');return true;
}
export function duplicateElement(id:string):boolean{
 const s=useStore.getState(),source=s.workDoc?.objects.find(o=>o.instance_id===id&&!o.deleted);
 return !!source && !!s.currentSampleId && insertElementCopy(source, s.currentSampleId);
}
export function pasteElement(token?:string):boolean{
 const s=useStore.getState();if(!elementClipboard||s.appMode!=='review'||s.openingSample)return false;
 if(token!==undefined&&token!==elementClipboard.token)return false;
 return insertElementCopy(elementClipboard.source, elementClipboard.sampleId);
}

export function setRoleMember(relationId:string,roleId:string,instanceId:string,include:boolean){
 const s=useStore.getState(),r=s.workDoc?.relations.find(r=>r.relation_instance_id===relationId&&!r.deleted),role=r?.roles.find(role=>role.role_id===roleId);
 if(!r||!role||!s.workDoc?.objects.some(o=>o.instance_id===instanceId&&!o.deleted)||s.openingSample)return false;
 const before=role.members.map(m=>m.instance_id);
 if(before.includes(instanceId)===include){s.previewRelationInstance(instanceId);return true;}
 s.mutateDoc(d=>{const rel=d.relations.find(r=>r.relation_instance_id===relationId)!,binding=rel.roles.find(role=>role.role_id===roleId)!;
   binding.members=binding.members.filter(m=>m.instance_id!==instanceId);
   if(include)binding.members.push({instance_id:instanceId,order:null,evidence:''});
   rel.correspondences=[];rel.status='candidate';rel.item_review_status='pending';rel.checks.forEach(c=>c.state='uncertain');
 },{op:'participants',target:relationId,field:roleId,before,after:include?[...before,instanceId]:before.filter(id=>id!==instanceId),reason:include?'人工指定关系参与要素':'人工移除关系参与要素'});
 s.previewRelationInstance(instanceId);
 return !!useStore.getState().workDoc?.relations.find(r=>r.relation_instance_id===relationId)?.roles.find(r=>r.role_id===roleId)?.members.some(m=>m.instance_id===instanceId)===include;
}
export function conciseIssue(errors:string[]){return errors[0]?.replace(/^[\w-]+:\s*/,'')||'请补充当前条目的信息';}
export async function confirmRecord(id:string,kind:'object'|'relation',forceModified=false,undoKey?:string,onInvalid?:(issues:string[])=>void):Promise<boolean>{
 let s=useStore.getState();if(!s.workDoc)return false;const previous=kind==='object'?s.workDoc.objects.find(o=>o.instance_id===id)!:s.workDoc.relations.find(r=>r.relation_instance_id===id)!;
 if(kind==='object'&&(!(previous as WorkObject).observed_name.trim()||!(previous as WorkObject).regions.length)){s.toast('请填写名称并框出位置');return false}
 // Explicit relation judgment is authoritative for existence. Do not invent
 // counts, order, branches or per-condition evidence to make the machine pass.
 s.mutateDoc(d=>{
   if(kind==='object'){
     const o=d.objects.find(x=>x.instance_id===id)!;o.evidence||='人工对照当前图像确认：'+o.observed_name;o.extent_note||='当前定位框所指范围';o.review_reason||=o.primary_t_id?'':'人工选择现代/非传统要素';o.boundary_uncertain=false;
     for(const a of o.attributes){a.observation_status='OBS';a.value??=s.dictionary?.attributes.find(x=>x.id===a.a_id)?.name||a.a_id;a.evidence||='人工对照当前图像选定的可见属性'}
   }else{
     const r=d.relations.find(x=>x.relation_instance_id===id)!;
     r.human_judgment={policy:'human-rv-existence-20261022-v1',scope:'relation_exists',decision_id:'decision_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2)};
     r.statement=relationSentence(r,d);r.status='observed';r.evidence||='人工对照当前画面确认本条关系成立';
   }
 },{op:'edit',target:id,field:'human_assertion',before:null,after:'明确核对',reason:'复核者点击正确/成立'},undoKey);
 s=useStore.getState();const sampleId=s.currentSampleId,checkedDoc=s.workDoc;const check=await api.validateWork(sampleId!,checkedDoc!);if(useStore.getState().currentSampleId!==sampleId||useStore.getState().workDoc!==checkedDoc){useStore.getState().toast('内容已变化，请重新核对当前项');return false;}
 const relation=kind==='relation'?checkedDoc!.relations.find(r=>r.relation_instance_id===id):undefined;
 const relevant=new Set([id,...(relation?.roles.flatMap(role=>role.members.map(m=>m.instance_id))||[])]);
 const errors=[...check.schema_errors,...check.semantic_errors.filter(e=>[...relevant].some(key=>e.startsWith(key+':'))||/双图|样本编号/.test(e))];
 if(errors.length){
   const issues=relation?friendlyRelationIssues(errors,relation,checkedDoc!):errors;
   if(relation)s.mutateDoc(d=>{const r=d.relations.find(x=>x.relation_instance_id===id)!;r.status='candidate';r.item_review_status='pending';delete r.human_judgment},
     {op:'edit',target:id,field:'status',before:'observed',after:'candidate',reason:'人工尝试确认后校验未满足，保留待核'});
   onInvalid?.(issues);s.toast(conciseIssue(issues),'error');return false;
 }
 const nextStatus=forceModified||s.pendingChanges.some(c=>c.target===id&&c.field!=='human_assertion')?'modified_confirmed':'confirmed';
 s.mutateDoc(d=>{const x=kind==='object'?d.objects.find(o=>o.instance_id===id)!:d.relations.find(r=>r.relation_instance_id===id)!;x.item_review_status=nextStatus;for(const a of x.attributes)a.item_review_status=x.item_review_status},{op:'status',target:id,field:'item_review_status',before:previous.item_review_status,after:nextStatus,reason:'人工明确确认此项'},undoKey);return true;
}

/** An explicit human reclassification; preserve instance/attributes/role references. */
export async function convertToModern(id:string):Promise<boolean>{
 const s=useStore.getState(),o=s.workDoc?.objects.find(o=>o.instance_id===id&&!o.deleted);
 if(!o||!o.primary_t_id||s.openingSample)return false;
 const undoKey='modern_'+id+'_'+Date.now();
 s.mutateDoc(d=>{const x=d.objects.find(o=>o.instance_id===id)!;x.primary_t_id=null;x.candidate_t_ids=[];x.review_reason='人工确认：现代/非传统要素，无明确传统形制对应';x.item_review_status='pending'},
  {op:'reclassify',target:id,field:'primary_t_id',before:o.primary_t_id,after:null,reason:'复核者点击转为现代要素'},undoKey);
 if(useStore.getState().workDoc?.objects.find(x=>x.instance_id===id)?.primary_t_id!==null)return false;
 return confirmRecord(id,'object',true,undoKey);
}

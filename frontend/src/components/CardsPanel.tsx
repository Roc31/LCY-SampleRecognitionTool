import {DelayedTooltip} from './DelayedTooltip';
import {useEffect,useRef,useState} from 'react';
import {useStore} from '../store';
import {addRelation,candidateTypeIds,confirmRecord,convertToModern,duplicateElement,editObject,neutralName,objectLabel,relationSentence,removeRecord,reviewed,setRoleMember,sortObjectsByType,toggleRequiredObject} from '../reviewActions';
import type {ReviewItems,WorkObject,WorkRelation} from '../types';
export const ITEM_STATUS_TEXT={pending:'待复核',confirmed:'已复核',modified_confirmed:'修改后确认',need_more_images:'待补图',rejected:'不采用'};

function Help({id,extra=[]}:{id:string;extra?:string[]}){const d=useStore(s=>s.dictionary);return <details className="word-help"><summary>？ 词条说明</summary><div className="help-popover">{[id,...extra].filter(Boolean).map(key=>{const entry=d?.explanations.entries[key],term=d?.types.find(t=>t.id===key)||d?.attributes.find(t=>t.id===key)||d?.relations_visual.find(t=>t.id===key);return <section key={key}><strong>{term?.name} {key}</strong><p>{entry?.plainDescription||term?.definition}</p>{term?.boundary&&<p>{term.boundary}</p>}{entry?.traditionalBackground&&<details><summary>传统背景</summary><p>{entry.traditionalBackground}</p></details>}{term&&'condition' in term&&<details><summary>完整规则</summary><p>{term.condition}</p></details>}</section>})}</div></details>}

function ObjectFields({o}: {o: WorkObject}) {
 const dictionary = useStore(s => s.dictionary);
 const [adding, setAdding] = useState(false), [group, setGroup] = useState('all');
 const [addingCandidate, setAddingCandidate] = useState(false);
 const types = dictionary?.types ?? [];
 const attrs = dictionary?.attributes ?? [];
 const groups = [...new Set(attrs.map(a => a.id.split('-')[0]))];
 const candidates = candidateTypeIds(o);
 const availableTypes = types.filter(t => t.id !== o.primary_t_id && !candidates.includes(t.id));
 const changePrimary = (primaryTypeId: string | null) => {
   editObject(o.instance_id, {
     primary_t_id: primaryTypeId,
     candidate_t_ids: primaryTypeId ? candidateTypeIds({...o, primary_t_id: primaryTypeId}) : [],
     review_reason: primaryTypeId ? '' : '人工选择现代/非传统要素',
   });
   setAddingCandidate(false);
 };
 return <div className="compact-form">
 <label>传统参照归类（主 T）
   <select aria-label="传统参照归类" value={o.primary_t_id ?? ''} onChange={e => changePrimary(e.target.value || null)}>
     <option value="">现代/非传统要素</option>
     {types.map(t => <option key={t.id} value={t.id}>{t.id} {t.name}</option>)}
   </select>
 </label>
 <button type="button" className="modern-option" onClick={() => changePrimary(null)}>现代/非传统要素</button>
 <div>兼有/复合要素 T</div>
 <div className="attribute-pills" role="group" aria-label="兼有/复合要素 T">
   {candidates.map(id => <span className="attribute-pill" key={id}>
     {id} {types.find(t => t.id === id)?.name}
     <button type="button" aria-label={`移除兼有要素 ${id}`}
       onClick={() => editObject(o.instance_id, {candidate_t_ids: candidates.filter(t => t !== id)})}>×</button>
   </span>)}
   <button type="button" className="add-pill" disabled={!o.primary_t_id || !availableTypes.length}
     title={o.primary_t_id ? undefined : '请先选择主 T'}
     aria-expanded={addingCandidate} onClick={() => setAddingCandidate(!addingCandidate)}>＋ 添加兼有要素 T</button>
 </div>
 {addingCandidate && o.primary_t_id && availableTypes.length > 0 && <div className="attribute-picker">
   <select aria-label="选择兼有要素 T" value="" onChange={e => {
     const id = e.target.value;
     if (!availableTypes.some(t => t.id === id)) return;
     editObject(o.instance_id, {candidate_t_ids: [...candidates, id]});
     setAddingCandidate(false);
   }}>
     <option value="">选择兼有要素 T</option>
     {availableTypes.map(t => <option key={t.id} value={t.id}>{t.id} {t.name}</option>)}
   </select>
 </div>}
 <label>画面实际名称<input aria-label="画面实际名称" value={o.observed_name} onChange={e=>editObject(o.instance_id,{observed_name:e.target.value})}/></label>
 <fieldset className="boundary-pills"><legend>边界位置</legend><button aria-pressed={o.boundary_scope!=='out_context'} onClick={()=>editObject(o.instance_id,{boundary_scope:'in_target',boundary_uncertain:false})}>界内目标</button><button aria-pressed={o.boundary_scope==='out_context'} onClick={()=>editObject(o.instance_id,{boundary_scope:'out_context',boundary_uncertain:false})}>界外语境</button></fieldset>
 <label>可见属性</label><div className="attribute-pills">{o.attributes.map(a=><span className="attribute-pill" key={a.a_id}>{a.a_id} {attrs.find(x=>x.id===a.a_id)?.name}<button aria-label={`移除属性 ${a.a_id}`} onClick={()=>editObject(o.instance_id,{attributes:o.attributes.filter(x=>x.a_id!==a.a_id)})}>×</button></span>)}<button className="add-pill" onClick={()=>setAdding(!adding)}>＋ 添加属性</button></div>
 {adding&&<div className="attribute-picker"><select aria-label="属性分类" value={group} onChange={e=>setGroup(e.target.value)}><option value="all">全部属性</option>{groups.map(g=><option key={g} value={g}>{g}</option>)}</select><select aria-label="选择属性" value="" onChange={e=>{const id=e.target.value;if(!id)return;editObject(o.instance_id,{attributes:[...o.attributes,{a_id:id,value:attrs.find(a=>a.id===id)?.name||id,observation_status:'OBS',evidence:'人工在当前图像选择的可见属性',item_review_status:'pending'}]});setAdding(false)}}><option value="">选择可见特征</option>{attrs.filter(a=>(group==='all'||a.id.startsWith(group+'-'))&&!o.attributes.some(x=>x.a_id===a.id)).map(a=><option key={a.id} value={a.id}>{a.id} {a.name}</option>)}</select></div>}
 </div>}

const DRAG_TYPE='application/x-lcy-element';
function RelationFields({r}:{r:WorkRelation}){
 const s=useStore(),rule=s.dictionary?.relations_visual.find(x=>x.id===r.rv_id),objects=s.workDoc?.objects.filter(o=>!o.deleted)||[];
 const [over,setOver]=useState<string|null>(null);
 const drop=(e:React.DragEvent,roleId:string)=>{
   e.preventDefault();setOver(null);
   try{const value=JSON.parse(e.dataTransfer.getData(DRAG_TYPE));
     if(value.sampleId!==s.currentSampleId||typeof value.instanceId!=='string')return;
     setRoleMember(r.relation_instance_id,roleId,value.instanceId,true);
   }catch{/* Ignore foreign drag payloads. */}
 };
 return <div className="relation-members role-containers">{rule?.roles.map(spec=>{
   const role=r.roles.find(x=>x.role_id===spec.id),active=s.relationPickTarget?.relationId===r.relation_instance_id&&s.relationPickTarget.roleId===spec.id;
   return <section key={spec.id} className={`role-container ${active?'picking':''} ${over===spec.id?'drop-over':''}`} data-role-id={spec.id}
     onDragOver={e=>{if(e.dataTransfer.types.includes(DRAG_TYPE)){e.preventDefault();e.dataTransfer.dropEffect='copy';setOver(spec.id)}}}
     onDragLeave={e=>{if(!(e.relatedTarget instanceof Node)||!e.currentTarget.contains(e.relatedTarget))setOver(null)}} onDrop={e=>drop(e,spec.id)}>
     <div className="role-heading"><strong>{spec.role.trim()}</strong><span>{role?.members.length||0}</span>
       <button className={active?'active':''} onClick={()=>s.setRelationPickTarget(active?null:{relationId:r.relation_instance_id,roleId:spec.id})}>{active?'结束点选':'＋ 选要素'}</button></div>
     <div className="role-members">{role?.members.map(m=>{
       const o=objects.find(o=>o.instance_id===m.instance_id);
       return <div className="participant-chip" key={m.instance_id} data-participant-id={m.instance_id}>
         <button className={s.selectedInstanceId===m.instance_id?'located':''} onClick={()=>s.previewRelationInstance(m.instance_id)}>
           <b>{String(objects.findIndex(o=>o.instance_id===m.instance_id)+1).padStart(2,'0')}</b><DelayedTooltip text={o?`${objectLabel(o)} · ${neutralName(o.observed_name)}`:m.instance_id}>{neutralName(o?.observed_name||m.instance_id)}</DelayedTooltip></button>
         {r.rv_id==='R4-4'&&<input className="sequence-input" aria-label={`${o?.observed_name||m.instance_id}顺序号`} type="number" min={1} value={m.order??''}
           onChange={e=>s.mutateDoc(d=>{const rel=d.relations.find(x=>x.relation_instance_id===r.relation_instance_id)!,binding=rel.roles.find(x=>x.role_id===spec.id)!;
             binding.members.find(x=>x.instance_id===m.instance_id)!.order=e.target.value?Number(e.target.value):null;rel.item_review_status='pending';rel.status='candidate';
             rel.checks.forEach(c=>c.state='uncertain');
           },{op:'edit',target:r.relation_instance_id,field:'order',before:m.order,after:e.target.value?Number(e.target.value):null,reason:'人工调整可观察序列顺序'})}/>}
         <button className="remove-participant" aria-label={`移除 ${m.instance_id} 的${spec.role.trim()}身份`} onClick={()=>setRoleMember(r.relation_instance_id,spec.id,m.instance_id,false)}>×</button>
       </div>;
     })}
     {role?.context_evidence_ids.map(id=>{const evidence=s.workDoc?.context_evidence.find(x=>x.evidence_id===id);return <span className="context-chip" key={id}>{evidence?.description||'画面语境'}</span>})}
     {!role?.members.length&&!role?.context_evidence_ids.length&&<button className="empty-role" onClick={()=>s.setRelationPickTarget({relationId:r.relation_instance_id,roleId:spec.id})}>＋ 添加参与要素</button>}
     </div>
   </section>;
 })}</div>;
}

export function CardsPanel(){
 const s=useStore(),doc=s.workDoc,[editingObject,setEditingObject]=useState<string|null>(null),[busy,setBusy]=useState(false),[add,setAdd]=useState(false);
 const [problems,setProblems]=useState<{id:string;issues:string[];doc:ReviewItems|null}|null>(null);
 const objectScroll=useRef<HTMLDivElement>(null),relationScroll=useRef<HTMLDivElement>(null);
 const objects=doc?.objects.filter(o=>!o.deleted)||[],relations=doc?.relations.filter(r=>!r.deleted)||[];
 const selected=s.cardsTab==='objects'?s.selectedInstanceId:s.selectedRelationId;
 const picking=s.relationPickTarget,role=picking?relations.find(r=>r.relation_instance_id===picking.relationId)?.roles.find(r=>r.role_id===picking.roleId):null;
 useEffect(()=>{setEditingObject(null);setAdd(false)},[s.currentSampleId]);
 useEffect(()=>{
   if(s.selectedInstanceId?.startsWith('human_')&&s.cardsTab==='objects')setEditingObject(s.selectedInstanceId);
   const ref=s.cardsTab==='objects'?objectScroll:relationScroll;
   const timer=setTimeout(()=>ref.current?.querySelector('[data-active=true]')?.scrollIntoView({block:'nearest',behavior:'smooth'}),30);
   return()=>clearTimeout(timer);
 },[s.selectedInstanceId,s.selectedRelationId,s.cardsTab]);
 const choose=(kind:'object'|'relation',id:string|null)=>kind==='object'?s.setSelectedInstance(id):s.setSelectedRelation(id);
 const advance=(kind:'object'|'relation',id:string)=>{
   const now=useStore.getState(),list=kind==='object'?now.workDoc?.objects.filter(x=>!x.deleted):now.workDoc?.relations.filter(x=>!x.deleted);
   const keys=list?.map(x=>'instance_id' in x?x.instance_id:x.relation_instance_id)||[],index=keys.indexOf(id);
   choose(kind,keys[index+1]||null);setEditingObject(null);
 };
 const confirm=async(kind:'object'|'relation',id:string)=>{
   if(busy||s.openingSample)return;setBusy(true);
   try{let issues:string[]=[];if(await confirmRecord(id,kind,false,undefined,items=>{issues=items})){setProblems(null);advance(kind,id)}else if(issues.length)setProblems({id,issues,doc:useStore.getState().workDoc})}catch{useStore.getState().toast('保存或校验未完成，请稍后重试','error')}finally{setBusy(false)}
 };
 const modern=async(id:string)=>{
   if(busy||s.openingSample)return;setBusy(true);
   try{if(await convertToModern(id))advance('object',id)}catch{useStore.getState().toast('转换未完成，请稍后重试','error')}finally{setBusy(false)}
 };
 useEffect(()=>{const key=(e:KeyboardEvent)=>{
   if(e.code!=='Space'||(e.target as HTMLElement).closest('input,textarea,select,button,summary,[role=dialog]')||useStore.getState().appMode!=='review'||!selected)return;
   e.preventDefault();void confirm(s.cardsTab==='objects'?'object':'relation',selected);
 };window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)});
 const remove=(kind:'object'|'relation',id:string)=>{
   const keys=(kind==='object'?objects:relations).map(x=>'instance_id' in x?x.instance_id:x.relation_instance_id),index=keys.indexOf(id);
   removeRecord(id,kind);
   if(kind==='object'&&s.cardsTab==='relations'){if(id===s.selectedInstanceId)s.previewRelationInstance(null);}
   else if(id===(kind==='object'?s.selectedInstanceId:s.selectedRelationId))choose(kind,keys[index+1]||keys[index-1]||null);
 };
 const focus=(kind:'objects'|'relations')=>{
   if(kind==='objects')s.setSelectedInstance(s.selectedInstanceId||objects[0]?.instance_id||null);
   else s.setSelectedRelation(s.selectedRelationId||relations[0]?.relation_instance_id||null);
 };
 return <aside className={`review-records side-by-side-records focus-${s.cardsTab}`} aria-label="要素与关系复核" aria-busy={s.openingSample}>
   <section className="record-section objects-section" aria-label="要素清单">
     <div className="section-heading"><button className={s.cardsTab==='objects'?'active':''} onClick={()=>focus('objects')}>要素 ({objects.length})</button>
       <button type="button" className="sort-objects" disabled={!objects.length || !s.dictionary || s.openingSample}
         onClick={sortObjectsByType}>⇅ 同类排序</button>
     </div>
     <div className="record-scroll" ref={objectScroll}>
       {!s.detail?.latest_response&&!s.detail?.review?<div className="empty-records">尚未识别</div>:objects.map((o,index)=>{
         const active=s.cardsTab==='objects'&&s.selectedInstanceId===o.instance_id,preview=s.selectedInstanceId===o.instance_id,editing=editingObject===o.instance_id;
         const assigned=!!role?.members.some(m=>m.instance_id===o.instance_id);
         return <article key={o.instance_id} className={`inline-record ${active?'expanded':''} ${preview?'previewed':''}`} data-record-id={o.instance_id} data-active={active} data-preview={preview}>
           <div className="record-heading"><button className="record-select" aria-expanded={active}
             draggable onDragStart={e=>{e.dataTransfer.setData(DRAG_TYPE,JSON.stringify({sampleId:s.currentSampleId,instanceId:o.instance_id}));e.dataTransfer.effectAllowed='copy';if(s.cardsTab==='relations')s.previewRelationInstance(o.instance_id)}} onClick={()=>{
             if(s.cardsTab==='relations'&&s.selectedRelationId)s.previewRelationInstance(o.instance_id);
             else s.setSelectedInstance(active?null:o.instance_id);
           }}><i className={`state-dot ${reviewed(o)?'done':''}`} aria-label={reviewed(o)?'已复核':'待复核'}/>
             <span className="element-number">{String(index+1).padStart(2,'0')}</span><DelayedTooltip className="record-title-text" text={`${objectLabel(o)} · ${neutralName(o.observed_name)}`}><strong>{objectLabel(o)}</strong>{!active&&<span className="record-inline-name">{neutralName(o.observed_name)}</span>}</DelayedTooltip></button>
             {picking&&<button className="join-role" aria-label={`将 ${o.instance_id} 加入所选角色`} disabled={assigned} onClick={()=>setRoleMember(picking.relationId,picking.roleId,o.instance_id,true)}>{assigned?'✓':'＋'}</button>}
             <button type="button" className="required-object"
               aria-pressed={o.analysis_role === 'comparison_candidate'}
               aria-label={`必评 ${o.observed_name || o.instance_id}`}
               title="切换此要素是否单独必评" disabled={s.openingSample || s.lockedIds.has(o.instance_id)}
               onClick={() => toggleRequiredObject(o.instance_id)}>
               {o.analysis_role === 'comparison_candidate' ? '★ 必评' : '☆ 必评'}
             </button>
             <button className="icon-button" aria-label={`删除 ${o.instance_id}`} title="删除此项" onClick={()=>remove('object',o.instance_id)}>🗑</button>
           </div>
           {active&&<div className="inline-body"><div className="card-description"><p>{neutralName(o.observed_name)}</p>{(o.primary_t_id||o.attributes[0]?.a_id)&&<Help id={(o.primary_t_id||o.attributes[0]?.a_id)!} extra={o.attributes.map(a=>a.a_id).filter(a=>a!==(o.primary_t_id||o.attributes[0]?.a_id))}/>}</div>
             {editing?<ObjectFields o={o}/>:<div className="attribute-pills">{o.attributes.map(a=><span className="attribute-pill" key={a.a_id}>{a.a_id} {s.dictionary?.attributes.find(t=>t.id===a.a_id)?.name}<button aria-label={`移除属性 ${a.a_id}`} onClick={()=>editObject(o.instance_id,{attributes:o.attributes.filter(x=>x.a_id!==a.a_id)})}>×</button></span>)}</div>}
             <div className="decision-actions"><button className="primary" disabled={busy||s.openingSample} onClick={()=>void confirm('object',o.instance_id)}>✓ 正确，下一条<kbd>Space</kbd></button><button onClick={()=>setEditingObject(editing?null:o.instance_id)}>{editing?'收起修改':'修改 / 有问题'}</button></div>
             <button className="copy-element" disabled={busy||s.openingSample||!o.regions.length} title="复制归类、属性和定位框（Ctrl+C / Ctrl+V）" onClick={()=>duplicateElement(o.instance_id)}>复制要素</button>
             {o.primary_t_id!==null&&<button className="quick-modern" disabled={busy||s.openingSample} onClick={()=>void modern(o.instance_id)}>转为现代要素</button>}
             <button className="delete-text" onClick={()=>remove('object',o.instance_id)}>删除此项</button>
           </div>}
         </article>;
       })}
       {(s.detail?.latest_response||s.detail?.review)&&<div className="add-relation"><button disabled={s.openingSample} onClick={()=>s.setToolMode(s.toolMode==='draw'?'select':'draw')}>{s.toolMode==='draw'?'取消画框（在左图拖动框选）':'＋ 补一个要素框'}</button></div>}
     </div>
   </section>
   <section className="record-section relations-section" aria-label="关系与表现清单">
     <div className="section-heading"><button className={s.cardsTab==='relations'?'active':''} onClick={()=>focus('relations')}>关系与表现 ({relations.length})</button></div>
     <div className="record-scroll" ref={relationScroll}>{relations.map(r=>{
       const active=s.cardsTab==='relations'&&s.selectedRelationId===r.relation_instance_id;
       return <article key={r.relation_instance_id} className={`inline-record ${active?'expanded':''}`} data-record-id={r.relation_instance_id} data-active={active}>
         <div className="record-heading"><button className="record-select" aria-expanded={active} onClick={()=>s.setSelectedRelation(active?null:r.relation_instance_id)}><i className={`state-dot ${reviewed(r)?'done':''}`} aria-label={reviewed(r)?'已复核':'待复核'}/><DelayedTooltip className="record-title-text" text={`${s.dictionary?.relations_visual.find(t=>t.id===r.rv_id)?.name||r.rv_id} ${r.rv_id} · ${relationSentence(r,doc!)}`}><strong>{s.dictionary?.relations_visual.find(t=>t.id===r.rv_id)?.name||r.rv_id} {r.rv_id}</strong>{!active&&<span className="record-inline-name">{relationSentence(r,doc!)}</span>}</DelayedTooltip></button><button className="icon-button" aria-label={`删除 ${r.relation_instance_id}`} onClick={()=>remove('relation',r.relation_instance_id)}>🗑</button></div>
         {active&&<div className="inline-body"><div className="card-description"><p>{relationSentence(r,doc!)}</p><Help id={r.rv_id}/></div><RelationFields r={r}/>
           {problems?.id===r.relation_instance_id&&problems.doc===doc&&<div className="relation-issues" role="alert"><strong>记录需要修正</strong><ul>{problems.issues.map((issue,i)=><li key={i}>{issue}</li>)}</ul><button onClick={()=>void s.saveReview(true)}>暂存待核</button></div>}
           <div className="decision-actions"><button className="primary" disabled={busy||s.openingSample} onClick={()=>void confirm('relation',r.relation_instance_id)}>✓ 成立，下一条<kbd>Space</kbd></button><button onClick={()=>{
             const first=r.roles[0];if(!first)return;s.setRelationPickTarget(picking?null:{relationId:r.relation_instance_id,roleId:first.role_id});
           }}>{picking?'结束点选':'修改参与者'}</button></div><button className="delete-text" onClick={()=>remove('relation',r.relation_instance_id)}>✕ 不成立 / 删除</button>
         </div>}
       </article>;
     })}
       {(s.detail?.latest_response||s.detail?.review)&&<div className="add-relation"><button disabled={s.openingSample} onClick={()=>setAdd(!add)}>＋ 补一条关系与表现</button>{add&&<select disabled={s.openingSample} aria-label="补充关系类型" value="" onChange={e=>{if(e.target.value){addRelation(e.target.value);setAdd(false)}}}><option value="">选择关系</option>{s.dictionary?.relations_visual.map(r=><option key={r.id} value={r.id}>{r.id} {r.name}</option>)}</select>}</div>}
     </div>
   </section>
 </aside>;
}

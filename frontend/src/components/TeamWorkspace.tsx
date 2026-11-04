import {useEffect,useMemo,useState} from 'react';
import {useStore} from '../store';
import {api} from '../api';
import type {ReviewBatch} from '../types';
import {ImportReviewsDialog} from './ImportReviewsDialog';
import {OverviewAccess} from './OverviewAccess';

export function TeamWorkspace(){
  const s=useStore(),[start,setStart]=useState('1'),[end,setEnd]=useState('35'),[owner,setOwner]=useState('');
  const [name,setName]=useState(s.reviewer),[creating,setCreating]=useState(false),[busy,setBusy]=useState<string|null>(null),[refresh,setRefresh]=useState(0);
  const [exported,setExported]=useState<{batchId:string;result:Awaited<ReturnType<typeof api.exportResults>>}|null>(null);
  useEffect(()=>setName(s.reviewer),[s.reviewer]);
  const ordered=useMemo(()=>s.samples.filter(p=>p.in_manifest).sort((a,b)=>a.sample_id.localeCompare(b.sample_id,'en',{numeric:true})),[s.samples]);
  const create=async(e:React.FormEvent)=>{
    e.preventDefault();const a=Number(start),b=Number(end);
    if(!Number.isInteger(a)||!Number.isInteger(b)||a<1||b>ordered.length||a>b){s.toast('请检查样本序号范围','error');return;}
    if(!owner.trim()){s.toast('请填写负责人名称','error');return;}
    const ids=ordered.slice(a-1,b).map(p=>p.sample_id),overlap=s.reviewBatches.filter(batch=>batch.sample_ids.some(id=>ids.includes(id)));
    if(overlap.length&&!window.confirm(`与“${overlap.map(b=>b.label).join('、')}”有重叠，仍创建这项分工？`))return;
    setCreating(true);
    try{if(await s.createReviewBatch(ids,`${owner.trim()} · ${String(a).padStart(3,'0')}–${String(b).padStart(3,'0')}`)){setOwner('');s.toast('分工已创建','success');}}finally{setCreating(false);}
  };
  const enter=async(batch:ReviewBatch)=>{
    setBusy(batch.batch_id);
    try{
      await s.activateReviewBatch(batch.batch_id);
      if(useStore.getState().activeBatchId!==batch.batch_id)return;
      const id=batch.sample_ids.find(id=>s.samples.find(p=>p.sample_id===id)?.review_stage!=='second_reviewed')||batch.sample_ids[0];
      if(id)await useStore.getState().openSample(id);
      useStore.getState().setAppMode('review');
    }finally{setBusy(null);}
  };
  const exportBatch=async(batch:ReviewBatch)=>{
    setBusy(batch.batch_id);setExported(null);
    try{
      if(useStore.getState().dirty&&!(await useStore.getState().saveReview(true,true)))return;
      const result=await api.exportResults(batch.sample_ids,'working',['json'],batch.batch_id,true);
      setExported({batchId:batch.batch_id,result});
    }catch(e){s.toast(`导出失败：${(e as Error).message}`,'error');}finally{setBusy(null);}
  };
  const remove=async(batch:ReviewBatch)=>{
    if(!window.confirm(`删除“${batch.label}”批次？样本和复核结果会保留。`))return;
    setBusy(batch.batch_id);
    try{if(await s.deleteReviewBatch(batch.batch_id)){if(exported?.batchId===batch.batch_id)setExported(null);s.toast('批次已删除','success');}}finally{setBusy(null);}
  };
  return <main className="team-workspace" aria-label="团队分工与回收">
    <section className="team-column team-allocate" aria-labelledby="team-step-one"><h2 id="team-step-one">分配与导出任务包</h2>
      <div className="team-card signature-row"><label htmlFor="team-signature">姓名</label><input id="team-signature" value={name} onChange={e=>setName(e.target.value)}/>
        <button disabled={!name.trim()||name.trim()===s.reviewer} onClick={async()=>{if(await s.setReviewer(name.trim()))s.toast('署名已保存','success')}}>保存</button></div>
      <details className="team-card assignment-disclosure"><summary>新建分工</summary><form className="new-assignment" onSubmit={e=>void create(e)}><div className="assignment-range"><span>样本序号范围</span><input aria-label="起始序号" type="number" min="1" max={ordered.length} required value={start} onChange={e=>setStart(e.target.value)}/><span>—</span><input aria-label="结束序号" type="number" min="1" max={ordered.length} required value={end} onChange={e=>setEnd(e.target.value)}/></div>
        <label>负责人名称<input aria-label="负责人名称" required maxLength={36} value={owner} onChange={e=>setOwner(e.target.value)}/></label>
        <button className="primary" type="submit" disabled={creating}>{creating?'创建中…':'创建分工批次'}</button></form></details>
      <section className="team-card assignment-list"><h3>已有分工批次</h3>{s.reviewBatches.length===0?<div className="team-empty">尚无分工批次</div>:s.reviewBatches.map(batch=><article key={batch.batch_id} className={`assignment-row ${s.activeBatchId===batch.batch_id?'current':''}`} data-team-batch={batch.batch_id}>
        <div className="assignment-name"><strong>{batch.label}</strong><span>未复核 {batch.sample_ids.filter(id=>!s.samples.find(p=>p.sample_id===id)?.review_stage||s.samples.find(p=>p.sample_id===id)?.review_stage==='unreviewed').length} · 一次复核 {batch.sample_ids.filter(id=>s.samples.find(p=>p.sample_id===id)?.review_stage==='first_reviewed').length} · 二次复核 {batch.sample_ids.filter(id=>s.samples.find(p=>p.sample_id===id)?.review_stage==='second_reviewed').length}</span></div>
        <div className="assignment-actions"><button className="primary" disabled={!!busy} onClick={()=>void enter(batch)}>进入复核</button><button disabled={!!busy} onClick={()=>void exportBatch(batch)}>{busy===batch.batch_id?'处理中…':'导出交接包 (JSON)'}</button><button className="subtle-delete" disabled={!!busy} onClick={()=>void remove(batch)}>删除批次</button></div>
        {exported?.batchId===batch.batch_id&&<div className="team-export-result" role="status"><strong>已导出 {exported.result.files.filter(f=>/[\\/]json[\\/]/.test(f)).length} 份样本 JSON</strong><code>{exported.result.dir}</code><button onClick={()=>void navigator.clipboard.writeText(exported.result.dir).then(()=>s.toast('已复制目录','success')).catch(()=>s.toast('请选中路径手动复制'))}>复制目录</button>{exported.result.skipped.length>0&&<ul className="export-skips">{exported.result.skipped.map((x,i)=><li key={i}>{String((x as {sample_id?:string}).sample_id)} · {String((x as {reason?:string}).reason)}</li>)}</ul>}</div>}
      </article>)}</section>
    </section>
    <section className="team-column team-recover" aria-labelledby="team-step-two"><h2 id="team-step-two">回收合并与总览</h2>
      <ImportReviewsDialog embedded onImported={()=>setRefresh(n=>n+1)}/><OverviewAccess refreshKey={refresh}/>
    </section>
  </main>;
}

import {STAGE_LABEL} from '../reviewNavigation';
import {useEffect,useMemo,useState} from 'react';
import {api} from '../api';
import {useStore} from '../store';
import type {ReviewOverview} from '../types';

export function ReviewOverviewDialog({onClose,embedded=false,refreshKey=0,accessToken,onLock}:{onClose?:()=>void;embedded?:boolean;refreshKey?:number;accessToken:string;onLock?:()=>void}){
 const toast=useStore(s=>s.toast),[data,setData]=useState<ReviewOverview|null>(null),[loading,setLoading]=useState(true),[reviewer,setReviewer]=useState(''),[status,setStatus]=useState(''),[refresh,setRefresh]=useState(0);
 useEffect(()=>{let alive=true;setLoading(true);void api.getReviewOverview(accessToken).then(d=>{if(alive)setData(d)}).catch(e=>{if(!alive)return;if(e.status===401)onLock?.();else toast(`加载总览失败：${(e as Error).message}`,'error')}).finally(()=>{if(alive)setLoading(false)});return()=>{alive=false}},[refreshKey,refresh,accessToken]);
 const completed=(r:ReviewOverview['rows'][number])=>r.review_stage==='second_reviewed';
 const rows=useMemo(()=>data?.rows.filter(r=>(!reviewer||r.reviewer===reviewer)&&(!status||r.review_stage===status))||[],[data,reviewer,status]);
 const label=(r:ReviewOverview['rows'][number])=>STAGE_LABEL[r.review_stage||'unreviewed'];
 const body=<section className={embedded?'team-card overview-inline':'modal overview-modal'} onClick={e=>e.stopPropagation()}><div className="dialog-heading"><h3>各成员复核进度</h3><div><button onClick={()=>setRefresh(n=>n+1)}>刷新</button>{onLock&&<button onClick={onLock}>收起并锁定</button>}{!embedded&&<button onClick={onClose}>关闭</button>}</div></div>
  <div className="reviewer-stats">{data?.reviewer_stats.map(x=><button className={reviewer===x.reviewer?'active':''} key={x.reviewer} onClick={()=>setReviewer(reviewer===x.reviewer?'':x.reviewer)}>{x.reviewer} · 未核 {x.unreviewed} / 一核 {x.first_reviewed} / 二核 {x.second_reviewed}</button>)}</div>
  <div className="overview-filters"><select aria-label="按复核人筛选" value={reviewer} onChange={e=>setReviewer(e.target.value)}><option value="">全部成员</option>{data?.reviewer_stats.map(x=><option key={x.reviewer} value={x.reviewer}>{x.reviewer}</option>)}</select><select aria-label="按复核状态筛选" value={status} onChange={e=>setStatus(e.target.value)}><option value="">全部状态</option><option value="unreviewed">未复核</option><option value="first_reviewed">一次复核</option><option value="second_reviewed">二次复核</option></select></div>
  <div className="overview-scroll">{loading?<div className="team-empty">加载中…</div>:<table><thead><tr><th>样本</th><th>复核人</th><th>状态</th><th>更新时间</th></tr></thead><tbody>{rows.map(r=><tr key={r.sample_id}><td title={r.building_name}>{r.sample_id}</td><td>{r.reviewer||'—'}</td><td><span className={completed(r)?'completed-label':''}>{label(r)}</span></td><td>{r.updated_at?new Date(r.updated_at).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'—'}</td></tr>)}</tbody></table>}</div>
 </section>;
 return embedded?body:<div className="modal-mask" onClick={onClose}>{body}</div>;
}

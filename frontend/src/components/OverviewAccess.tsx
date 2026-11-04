import {useEffect,useState} from 'react';
import {api} from '../api';
import {ReviewOverviewDialog} from './ReviewOverviewDialog';

export function OverviewAccess({refreshKey}:{refreshKey:number}){
 const [token,setToken]=useState(''),[expanded,setExpanded]=useState(false),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 useEffect(()=>()=>{if(token)void api.lockReviewOverview(token).catch(()=>undefined)},[token]);
 const lock=()=>{setToken('');setExpanded(false);setPassword('');setError('')};
 const unlock=async(e:React.FormEvent)=>{
   e.preventDefault();setBusy(true);setError('');
   try{const result=await api.unlockReviewOverview(password);setPassword('');setToken(result.token)}
   catch(e){setError((e as Error).message||'暂时无法解锁')}
   finally{setBusy(false)}
 };
 if(token)return <ReviewOverviewDialog embedded refreshKey={refreshKey} accessToken={token} onLock={lock}/>;
 return <section className="team-card overview-locked"><div className="dialog-heading"><h3>各成员复核进度</h3><button onClick={()=>{setExpanded(!expanded);setError('');setPassword('')}}>{expanded?'收起':'查看'}</button></div>
   {expanded&&<form className="overview-unlock" onSubmit={e=>void unlock(e)}><input type="password" aria-label="进度查看密码" autoComplete="off" required value={password} onChange={e=>setPassword(e.target.value)} autoFocus/><button className="primary" disabled={busy}>{busy?'解锁中…':'解锁'}</button>{error&&<span role="alert">{error}</span>}</form>}
 </section>;
}

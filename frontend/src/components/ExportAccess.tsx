import {useEffect,useRef,useState,type ReactNode} from 'react';
import {api} from '../api';

export function ExportAccess({token,onTokenChange,children}:{token:string;onTokenChange:(token:string)=>void;children:ReactNode}){
 const [expanded,setExpanded]=useState(false),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const requestId=useRef(0);
 useEffect(()=>()=>{requestId.current++},[]);
 useEffect(()=>()=>{if(token)void api.lockReviewOverview(token).catch(()=>undefined)},[token]);
 const toggle=()=>{
  requestId.current++;setBusy(false);setError('');setPassword('');
  if(expanded)onTokenChange('');
  setExpanded(!expanded);
 };
 const unlock=async(e:React.FormEvent)=>{
  e.preventDefault();const ticket=++requestId.current;setBusy(true);setError('');
  try{
   const result=await api.unlockReviewOverview(password);
   if(ticket!==requestId.current){void api.lockReviewOverview(result.token).catch(()=>undefined);return}
   setPassword('');onTokenChange(result.token);
  }catch(e){if(ticket===requestId.current)setError((e as Error).message||'暂时无法解锁')}
  finally{if(ticket===requestId.current)setBusy(false)}
 };
 return <details className="export-disclosure" open={expanded}>
  <summary onClick={e=>{e.preventDefault();toggle()}}>导出</summary>
  {expanded&&(token?children:<form className="overview-unlock" onSubmit={e=>void unlock(e)}>
   <input type="password" aria-label="导出密码" autoComplete="off" required value={password} onChange={e=>setPassword(e.target.value)} autoFocus/>
   <button className="primary" disabled={busy}>{busy?'解锁中…':'解锁'}</button>{error&&<span role="alert">{error}</span>}
  </form>)}
 </details>;
}

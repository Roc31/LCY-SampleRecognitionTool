import {prepareClose} from './prepareClose';
import {useEffect} from 'react';
import {useStore} from './store';
import {TopBar} from './components/TopBar';
import {SampleList} from './components/SampleList';
import {Viewer} from './components/Viewer';
import {CardsPanel} from './components/CardsPanel';
import {ManagementSamples} from './components/ManagementSamples';
import {ManagementTools} from './components/ManagementTools';
import {RunPanel} from './components/RunPanel';
import {PairErrors} from './components/PairErrors';
import {ResponseHistory} from './components/ResponseHistory';
import {TeamWorkspace} from './components/TeamWorkspace';
import {handleElementClipboardEvent,handleElementDeleteKey} from './elementShortcuts';

export default function App(){
 const mode=useStore(s=>s.appMode),dirty=useStore(s=>s.dirty),saving=useStore(s=>s.saving),doc=useStore(s=>s.workDoc),note=useStore(s=>s.statusReason),toasts=useStore(s=>s.toasts);
 useEffect(()=>{(window as any).lcyPrepareClose=()=>prepareClose(useStore);return()=>{delete (window as any).lcyPrepareClose}},[]);
 useEffect(()=>{void (async()=>{await useStore.getState().loadProject();await useStore.getState().loadDictionary();await useStore.getState().restoreSession()})();},[]);
 useEffect(()=>{if(!dirty||saving)return;const t=setTimeout(()=>void useStore.getState().saveReview(true,true),900);return()=>clearTimeout(t)},[dirty,saving,doc,note]);
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(handleElementDeleteKey(e))return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();void useStore.getState().saveReview(true);return}if((e.target as HTMLElement).closest('input,textarea,select,[contenteditable=true]'))return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='y'){e.preventDefault();useStore.getState().redo()}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?useStore.getState().redo():useStore.getState().undo()}};
 const clipboard=(e:ClipboardEvent)=>{handleElementClipboardEvent(e)};
 const leave=(e:BeforeUnloadEvent)=>{if(useStore.getState().dirty){e.preventDefault();e.returnValue=''}};
 window.addEventListener('keydown',key);window.addEventListener('copy',clipboard);window.addEventListener('paste',clipboard);window.addEventListener('beforeunload',leave);const t=setInterval(()=>{const s=useStore.getState();if(s.runId&&s.runInfo&&['queued','running','paused'].includes(s.runInfo.status))void s.refreshRun()},4000);
 return()=>{clearInterval(t);window.removeEventListener('keydown',key);window.removeEventListener('copy',clipboard);window.removeEventListener('paste',clipboard);window.removeEventListener('beforeunload',leave)}},[]);
 return <div className={`app-shell mode-${mode}`}><TopBar/>{mode==='review'?<main className="review-layout"><SampleList/><Viewer/><CardsPanel/></main>:mode==='team'?<TeamWorkspace/>:<main className="management-page"><ManagementTools/><div className="management-grid"><ManagementSamples/><div className="management-details"><PairErrors/><RunPanel/><ResponseHistory/></div></div></main>}<div className="toast-area" role="status">{toasts.map(t=><button key={t.id} className={`toast toast-${t.kind}`} onClick={()=>useStore.getState().dismissToast(t.id)}>{t.text}</button>)}</div></div>
}

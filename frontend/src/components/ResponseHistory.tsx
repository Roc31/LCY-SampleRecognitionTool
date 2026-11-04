import {useState} from 'react';
import {useStore} from '../store';
export function ResponseHistory(){
 const s=useStore();const [versions,setVersions]=useState<{version_id:number;created_at:string}[]>([]);const [raw,setRaw]=useState('');
 const id=s.currentSampleId;if(!id)return null;
 const source=s.detail?.review?.source_version_id;const latest=s.detail?.latest_response?.version_id;
 const load=async()=>{const r=await fetch(`/api/samples/${encodeURIComponent(id)}/versions`);if(r.ok)setVersions(await r.json());};
 return <details className="context-panel" onToggle={e=>{if(e.currentTarget.open)void load();}}><summary>模型来源与原响应{source&&source!==latest?' · 人工工作保留原来源':''}</summary>
 <p>当前人工来源：{source??'尚未保存'}；最新模型版本：{latest??'无'}。重新运行不会自动替换人工修改。</p>
 {s.detail?.latest_response?.request.stage==='instances'&&<p className="warn-text">两步识别仅完成实例阶段，关系阶段尚未完成。</p>}
 {versions.map(v=><div className="form-row" key={v.version_id}><span>v{v.version_id} · {v.created_at}</span><button onClick={async()=>{const r=await fetch(`/api/samples/${encodeURIComponent(id)}/versions/${v.version_id}/raw`);setRaw(JSON.stringify(await r.json(),null,2));}}>查看原响应</button><button disabled={s.dirty} onClick={async()=>{
 if(!window.confirm('从此模型版本新建待核工作，当前人工修订将保留在历史记录中。继续？'))return;
 const r=await fetch(`/api/samples/${encodeURIComponent(id)}/review/switch-source`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:v.version_id,revision:s.revision})});
 if(!r.ok){s.toast('切换失败，请刷新检查版本','error');return;}useStore.setState({detail:null});await useStore.getState().openSample(id);
 }}>从此版本复核</button></div>)}
 {raw&&<><button onClick={()=>setRaw('')}>收起原响应</button><pre className="json-view">{raw}</pre></>}
 </details>;
}

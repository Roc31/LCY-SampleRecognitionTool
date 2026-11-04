import {useStore} from '../store';

/** 说明层独立于样本事实；当前帮助不冒充旧批次曾收到的模型输入。 */
export function TermHelp({termId}:{termId:string}) {
 const dictionary=useStore(s=>s.dictionary);
 const explanations=dictionary?.explanations;
 const entry=explanations?.entries[termId];
 if(!entry)return null;
 const attribute=dictionary?.attributes.find(x=>x.id===termId);
 const relation=dictionary?.relations_visual.find(x=>x.id===termId);
 const formal=[...new Set([attribute?.definition,attribute?.boundary,relation?.definition,relation?.boundary,relation?.condition,relation?.exclude].filter((x):x is string=>!!x&&x!==entry.plainDescription))];
 return <div key={termId} className="term-help" data-term-id={termId} data-explanation-version={explanations.version}>
  <p className="term-help-description">{entry.plainDescription}</p>
  <details><summary>传统理据与背景</summary><p>{entry.traditionalBackground}</p></details>
  <details><summary>完整规则</summary>
   {formal.map((x,i)=><p key={i}>{x}</p>)}
   {attribute&&<p>{explanations.attributeRecordingRule}</p>}
   {relation&&<>
    <p>{relation.semantic_mode}</p>
    <ul>{relation.roles.map(role=><li key={role.id}><b>{role.role.trim()}</b>：实例／成员 {role.min_count}～{role.max_count??'不限'}；{role.encoding_state}；显式编码至少 {role.coding_min_count}，证据至少 {role.evidence_min_count}。</li>)}</ul>
    <p>分支：{relation.branches_allowed.map(x=>({default:'默认',repeat:'重复',rhythm:'节律',continuous:'连续',interrupted_by_node:'节点打断',interrupted_by_gap:'缺口打断'}[x]??x)).join('、')}</p>
    <ul>{relation.checks.map(c=><li key={c.key}>{c.label}</li>)}</ul>
   </>}
   <p className="term-help-version">说明 {explanations.version} · 成立规则 {dictionary?.dictionary_version}</p>
  </details>
 </div>;
}

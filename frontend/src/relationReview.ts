import type {ReviewItems,WorkObject,WorkRelation} from './types';

export const BRANCH_LABELS:Record<string,string>={repeat:'重复排列（至少2个）',rhythm:'节律排列（至少3个）',continuous:'连续延伸',interrupted_by_node:'被节点局部打断',interrupted_by_gap:'同向断开后接续'};
export const allowsMemberCount=(r:WorkRelation,roleId:string)=>r.rv_id==='R2-4'||r.rv_id==='R2-3'||(r.rv_id==='R2-5'&&r.branch==='interrupted_by_gap'&&roleId.endsWith(':s1'));
export const defaultMemberUnit=(r:WorkRelation)=>r.rv_id==='R2-3'?'栋':r.rv_id==='R2-5'?'段':'个';

// Quantities are only entered explicitly by the reviewer. Enabling a group never
// invents its member count, and each named child is counted once by the backend.
export function memberCountPatch(o:WorkObject,r:WorkRelation,value:number|null,unit:string):Partial<WorkObject>{
 const count=value!==null&&Number.isInteger(value)&&value>=1?value:null;
 return {granularity:'collection',collection:{...o.collection,count:null,lower_bound:count,unit,
   evidence:count===null?'':`人工核对当前定位框：至少${count}${unit}${r.rv_id==='R2-3'?'独立建筑成员':'可辨成员'}`}};
}

export function friendlyRelationIssues(errors:string[],r:WorkRelation,doc:ReviewItems):string[]{
 return [...new Set(errors.map(raw=>{
   let text=raw.replace(/^[\w-]+:\s*/, '');
   const quantity=text.match(/^(.+?)至少\s*(\d+)个有效实例\/成员，当前\s*(\d+)/);
   if(quantity){const [,role,min,current]=quantity;
     return `${role.trim()}至少${min}个，目前记录${current}个${allowsMemberCount(r,r.roles.find(s=>s.members.length)?.role_id||'')?'；可以补选要素，或填写一框内的成员数':''}`;
   }
   if(text.includes('纯连续分支的打断节点'))return '当前选的是“连续延伸”；请移除打断节点，或切换为“被节点局部打断”';
   if(text.includes('缺口中断集合须以载体段计数'))return '同向断开后接续，需要按“段”记录载体，不能按板块或建筑数代替';
   if(text.includes('缺少或错误的规则分支'))return '请选择本条关系的具体情况';
   if(text.includes('缺少可定位角色证据'))return text.replace('缺少可定位角色证据','还没有参与要素或可定位的画面说明');
   for(const o of doc.objects){if(raw.startsWith(o.instance_id+':'))text=`${o.observed_name}：${text}`;}
   return text;
 }))];
}

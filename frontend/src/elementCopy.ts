import {newInstance} from './document';
import {unionRegions} from './coords';
import type {Region,WorkObject} from './types';

/** Keep a copy inside the photograph and away from every identical visible box. */
export function offsetCopyRegions(regions:Region[],objects:WorkObject[]):Region[]{
  const bounds=unionRegions(regions);
  if(!bounds)throw new Error('请先为要素画框');
  const occupied=objects.filter(o=>!o.deleted).map(o=>unionRegions(o.regions));
  const available=(boxes:Region[])=>{
    const box=unionRegions(boxes)!;
    return !occupied.some(b=>b&&b.every((v,i)=>Math.abs(v-box[i])<.5));
  };
  const clamp=(n:number,low:number,high:number)=>Math.max(low,Math.min(high,n));
  for(let step=1;step<=55;step++){
    for(const [x,y] of [[1,1],[-1,-1],[1,-1],[-1,1],[1,0],[0,1],[-1,0],[0,-1]]){
      const dx=clamp(x*18*step,-bounds[0],999-bounds[2]);
      const dy=clamp(y*18*step,-bounds[1],999-bounds[3]);
      if(Math.abs(dx)<.5&&Math.abs(dy)<.5)continue;
      const boxes=regions.map(b=>[b[0]+dx,b[1]+dy,b[2]+dx,b[3]+dy] as Region);
      if(available(boxes))return boxes;
    }
  }
  // A full-image box cannot translate: inset it slightly rather than cross the edge.
  for(let inset=9;inset<=180;inset+=9){
    const scale=(999-2*inset)/999;
    const boxes=regions.map(b=>b.map(v=>inset+v*scale) as Region);
    if(available(boxes))return boxes;
  }
  throw new Error('请先移动已有框，再复制要素');
}

/** Copy visual classification, never membership, physical identity or confirmation. */
export function makeObjectCopy(source:WorkObject,objects:WorkObject[],id:string):WorkObject{
  const copy=newInstance(id);
  const base=source.observed_name.trim().replace(/（副本\d*）$/,'')||'要素';
  let serial=1;
  const names=new Set(objects.filter(o=>!o.deleted).map(o=>o.observed_name));
  do{copy.observed_name=`${base}（副本${serial===1?'':serial}）`;serial++;}while(names.has(copy.observed_name));
  copy.primary_t_id=source.primary_t_id;
  copy.candidate_t_ids=[...(source.candidate_t_ids ?? [])];
  copy.boundary_scope=source.boundary_scope;
  copy.boundary_uncertain=source.boundary_uncertain;
  copy.observation_status=source.observation_status;
  copy.material_appearance_note=source.material_appearance_note;
  copy.extent_note=source.extent_note ?? '';
  copy.regions=offsetCopyRegions(source.regions,objects);
  copy.attributes=source.attributes.filter(a=>a.item_review_status!=='rejected').map(a=>({
    ...structuredClone(a),evidence:'',item_review_status:'pending',
  }));
  return copy;
}

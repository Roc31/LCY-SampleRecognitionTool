import type {Region} from './types';
export type ViewTransform={scale:number;x:number;y:number};
export const INITIAL_VIEW:ViewTransform={scale:1,x:0,y:0};
export const MIN_ZOOM=.25,MAX_ZOOM=16;
export function clampView(view:ViewTransform,viewport:{w:number;h:number},content:{w:number;h:number}):ViewTransform{
 const scale=Math.max(MIN_ZOOM,Math.min(MAX_ZOOM,view.scale));
 const limitX=Math.max(0,(content.w*scale-viewport.w)/2),limitY=Math.max(0,(content.h*scale-viewport.h)/2);
 return {scale,x:Math.max(-limitX,Math.min(limitX,view.x)),y:Math.max(-limitY,Math.min(limitY,view.y))};
}
export function zoomViewAt(view:ViewTransform,scale:number,point:{x:number;y:number},viewport:{w:number;h:number},content:{w:number;h:number}):ViewTransform{
 const next=Math.max(MIN_ZOOM,Math.min(MAX_ZOOM,scale)),ratio=next/view.scale;
 return clampView({scale:next,x:point.x-(point.x-view.x)*ratio,y:point.y-(point.y-view.y)*ratio},viewport,content);
}
export function wheelZoom(scale:number,delta:number,mode:number,pageHeight:number){
 const pixels=delta*(mode===1?16:mode===2?pageHeight:1);
 return Math.max(MIN_ZOOM,Math.min(MAX_ZOOM,scale*Math.exp(-Math.max(-300,Math.min(300,pixels))*.002)));
}
export function canCommitBox(box:Region,pixelWidth:number,pixelHeight:number){
 return box[2]>box[0]&&box[3]>box[1]&&(box[2]-box[0])/999*pixelWidth>=3&&(box[3]-box[1])/999*pixelHeight>=3;
}
export function viewFromWheel(e:Pick<WheelEvent,'ctrlKey'|'deltaY'|'deltaMode'|'clientX'|'clientY'|'preventDefault'>,view:ViewTransform,rect:{left:number;top:number;width:number;height:number},viewport:{w:number;h:number},content:{w:number;h:number},enabled:boolean):ViewTransform|null{
 if(!e.ctrlKey)return null;
 e.preventDefault();if(!enabled)return null;
 return zoomViewAt(view,wheelZoom(view.scale,e.deltaY,e.deltaMode,viewport.h),{x:e.clientX-rect.left-rect.width/2,y:e.clientY-rect.top-rect.height/2},viewport,content);
}

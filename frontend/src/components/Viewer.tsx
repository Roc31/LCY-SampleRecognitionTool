import {ReviewNote} from './ReviewNote';
import {useEffect, useRef, useState} from 'react';
import {useStore} from '../store';
import {api} from '../api';
import {colorForOId, normToPx, pxToNorm, unionRegions} from '../coords';
import {addObjectBox, neutralName, setRoleMember} from '../reviewActions';
import type {Region} from '../types';
import {canCommitBox,clampView,INITIAL_VIEW,viewFromWheel,zoomViewAt} from '../viewerZoom';
import type {ViewTransform} from '../viewerZoom';

const roleColors = ['#2C6DAD', '#BA6B24', '#805AA8', '#338376'];
type Drag = {kind:'draw'|'resize'|'move'; id?:string; corner?:number; start:[number,number]; box:Region; key:string};

export function Viewer() {
  const s = useStore(), drag = useRef<Drag|null>(null);
  const [preview, setPreview] = useState<Region|null>(null);
  const previewRef=useRef<Region|null>(null);
  const [view,setView]=useState<ViewTransform>({...INITIAL_VIEW}),viewRef=useRef<ViewTransform>({...INITIAL_VIEW});
  const pan=useRef<{start:[number,number];view:ViewTransform}|null>(null),[panning,setPanning]=useState(false);
  const pair = s.detail?.pair;
  const paneRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({w:800, h:500});
  useEffect(() => {
    const el = paneRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setSize({w:el.clientWidth, h:el.clientHeight}));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const objects = s.workDoc?.objects.filter(o => !o.deleted) || [];
  const relation = s.cardsTab==='relations' ? s.workDoc?.relations.find(r => r.relation_instance_id === s.selectedRelationId && !r.deleted) : null;
  const pick=s.relationPickTarget?.relationId===relation?.relation_instance_id?s.relationPickTarget:null;
  const colorById = new Map<string,string>();
  relation?.roles.forEach((role, i) => role.members.forEach(m => {
    if (!colorById.has(m.instance_id)) colorById.set(m.instance_id, roleColors[i % roleColors.length]);
  }));
  const visible = (s.showAllBoxes || pick ? [...objects] : relation
    ? objects.filter(o => colorById.has(o.instance_id)||o.instance_id===s.selectedInstanceId)
    : objects.filter(o => o.instance_id === s.selectedInstanceId)).sort((a,b)=>{
      const area=(o:typeof a)=>{const r=unionRegions(o.regions);return r?(r[2]-r[0])*(r[3]-r[1]):0};return area(b)-area(a);
    });
  const panes = s.viewerMode === 'both' ? ['clean','boundary'] as const
    : [s.viewerMode === 'boundary' ? 'boundary' : 'clean'] as const;
  const [imageWidth, imageHeight] = pair?.clean_size || [999,999];
  const fitScale = Math.max(.001, Math.min(
    Math.max(10, size.w-36-(panes.length-1)*10) / panes.length / imageWidth,
    Math.max(10, size.h-36) / imageHeight,
  ));
  const content={w:panes.length*imageWidth*fitScale+(panes.length-1)*10,h:imageHeight*fitScale};
  const geometry=useRef({viewport:size,content});geometry.current={viewport:size,content};
  const displayScale=fitScale*view.scale;
  const updateView=(next:ViewTransform)=>{viewRef.current=next;setView(next)};
  const resetView=()=>{
    drag.current=null;pan.current=null;previewRef.current=null;setPreview(null);setPanning(false);updateView({...INITIAL_VIEW});
  };
  useEffect(()=>{resetView()},[s.currentSampleId,s.viewerMode]);
  useEffect(()=>{updateView(clampView(viewRef.current,geometry.current.viewport,geometry.current.content))},[size.w,size.h,content.w,content.h]);
  useEffect(()=>{
    const el=paneRef.current;if(!el)return;
    const wheel=(e:WheelEvent)=>{
      const now=useStore.getState();
      const rect=el.getBoundingClientRect(),{viewport,content}=geometry.current;
      const next=viewFromWheel(e,viewRef.current,rect,viewport,content,!!now.detail?.pair&&!now.openingSample&&!drag.current&&!pan.current);
      if(next)updateView(next);
    };
    el.addEventListener('wheel',wheel,{passive:false});
    return()=>el.removeEventListener('wheel',wheel);
  },[]);
  const zoomStep=(factor:number)=>{
    if(drag.current||pan.current||s.openingSample)return;
    const {viewport,content}=geometry.current;
    updateView(zoomViewAt(viewRef.current,viewRef.current.scale*factor,{x:0,y:0},viewport,content));
  };
  const startPan=(e:React.PointerEvent<HTMLDivElement>)=>{
    if(e.button!==1&&(e.button!==0||s.toolMode==='draw'||pick))return;
    if(s.openingSample||drag.current)return;
    if(e.button===1)e.preventDefault();
    const {viewport,content}=geometry.current;
    if(content.w*viewRef.current.scale<=viewport.w&&content.h*viewRef.current.scale<=viewport.h)return;
    e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);
    pan.current={start:[e.clientX,e.clientY],view:{...viewRef.current}};setPanning(true);
  };
  const movePan=(e:React.PointerEvent<HTMLDivElement>)=>{
    if(!pan.current)return;
    const {start,view}=pan.current,{viewport,content}=geometry.current;
    updateView(clampView({...view,x:view.x+e.clientX-start[0],y:view.y+e.clientY-start[1]},viewport,content));
  };
  const stopPan=()=>{pan.current=null;setPanning(false)};
  // Stored geometry stays normalized; the SVG keeps the photograph's aspect ratio.
  // Text and square handles therefore share one uniform display scale.
  const px = (x:number) => normToPx(x, imageWidth);
  const py = (y:number) => normToPx(y, imageHeight);
  const screen = (value:number) => value / displayScale;
  const point = (e:React.PointerEvent<SVGElement>):[number,number] => {
    const svg = e.currentTarget instanceof SVGSVGElement ? e.currentTarget : e.currentTarget.ownerSVGElement;
    const matrix = svg?.getScreenCTM();
    if (!svg || !matrix) return [0,0];
    const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
    const v = p.matrixTransform(matrix.inverse());
    const clamp = (n:number) => Math.max(0, Math.min(999, n));
    return [clamp(pxToNorm(v.x, imageWidth)), clamp(pxToNorm(v.y, imageHeight))];
  };
  const gesture = (e:React.PointerEvent<SVGElement>, d:Drag) => {
    if (s.openingSample||e.button!==0) return;
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget.ownerSVGElement || e.currentTarget).setPointerCapture(e.pointerId);
    drag.current = d;
  };
  const down = (e:React.PointerEvent<SVGSVGElement>) => {
    if (s.toolMode !== 'draw' || s.openingSample||e.button!==0) return;
    e.stopPropagation();
    e.preventDefault(); const p = point(e);
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = {kind:'draw', start:p, box:[...p,...p] as Region, key:'draw_'+Date.now()};
  };
  const move = (e:React.PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d) return;
    const p = point(e); let b:Region;
    if (d.kind === 'draw') {
      b = [Math.min(d.start[0],p[0]), Math.min(d.start[1],p[1]), Math.max(d.start[0],p[0]), Math.max(d.start[1],p[1])];
    } else if (d.kind === 'resize') {
      b = [...d.box];
      if (d.corner === 0 || d.corner === 3) b[0] = p[0]; else b[2] = p[0];
      if (d.corner === 0 || d.corner === 1) b[1] = p[1]; else b[3] = p[1];
      b = [Math.min(b[0],b[2]), Math.min(b[1],b[3]), Math.max(b[0],b[2]), Math.max(b[1],b[3])];
    } else {
      const dx = Math.max(-d.box[0], Math.min(999-d.box[2], p[0]-d.start[0]));
      const dy = Math.max(-d.box[1], Math.min(999-d.box[3], p[1]-d.start[1]));
      b = [d.box[0]+dx, d.box[1]+dy, d.box[2]+dx, d.box[3]+dy];
    }
    if (d.kind === 'draw') {previewRef.current=b;setPreview(b);}
    else if (b[2]-b[0] >= 1 && b[3]-b[1] >= 1) s.mutateDoc(doc => {
      const o = doc.objects.find(o => o.instance_id === d.id);
      if(!o||o.deleted)return;
      o.regions = [b]; o.item_review_status = 'pending';
    }, {op:'edit', target:d.id!, field:'regions', before:d.box, after:b, reason:'人工拖动定位框'}, d.key);
  };
  const up = () => {
    const box=previewRef.current;
    if (drag.current?.kind === 'draw' && box && canCommitBox(box,imageWidth*displayScale,imageHeight*displayScale)) addObjectBox(box);
    drag.current = null;previewRef.current=null;setPreview(null);
  };
  const cancel=()=>{drag.current=null;previewRef.current=null;setPreview(null)};

  return <section className="canvas-workspace" aria-label="样本照片">
    <div className="canvas-toolbar">
      <div className="image-modes">
        <button aria-pressed={s.viewerMode === 'clean'} onClick={() => s.setViewerMode('clean')}>原图</button>
        <button aria-pressed={s.viewerMode === 'boundary'} onClick={() => s.setViewerMode('boundary')}>研究范围黄线图</button>
        <button aria-pressed={s.viewerMode === 'both'} onClick={() => s.setViewerMode('both')}>双图并排</button>
      </div>
      <button className={s.showAllBoxes ? 'active' : ''} aria-pressed={s.showAllBoxes} onClick={() => s.setShowAllBoxes(!s.showAllBoxes)}>显示全部框</button>
      <button className={s.toolMode === 'draw' ? 'active' : ''} disabled={!s.detail?.latest_response?.validation.schema_ok && !s.detail?.review}
        onClick={() => s.setToolMode(s.toolMode === 'draw' ? 'select' : 'draw')}>{s.toolMode === 'draw' ? '取消补漏' : '＋ 补一个漏项'}</button>
    </div>
    <div ref={paneRef} className={`canvas-panes zoom-viewport ${s.viewerMode === 'both' ? 'dual' : ''} ${panning?'panning':''}`}
      onPointerDown={startPan} onPointerMove={movePan} onPointerUp={stopPan} onPointerCancel={stopPan}>
      {pair ? <div className="zoom-stage" style={{width:content.w*view.scale,height:content.h*view.scale,gap:10*view.scale,left:`calc(50% + ${view.x}px)`,top:`calc(50% + ${view.y}px)`}}>
      {panes.map(mode => <svg key={mode} viewBox={`0 0 ${imageWidth} ${imageHeight}`} preserveAspectRatio="xMidYMid meet"
        style={{width:imageWidth*displayScale, height:imageHeight*displayScale}}
        className={s.toolMode === 'draw' ? 'drawing' : ''} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel}
        aria-label={mode === 'clean' ? '原图画布' : '研究范围图画布'} role="img">
        <image href={api.imageUrl(mode === 'clean' ? pair.clean_image_id : pair.boundary_image_id)} width={imageWidth} height={imageHeight}/>
        {visible.map(o => {
          const b = unionRegions(o.regions);
          if (!b) return null;
          const selected = o.instance_id === s.selectedInstanceId;
          const t = s.dictionary?.types.find(t => t.id === o.primary_t_id);
          const primaryO = t?.o_id || null;
          const color = colorById.get(o.instance_id) || colorForOId(primaryO);
          const number=String(objects.indexOf(o)+1).padStart(2,'0');
          return <g key={o.instance_id} data-box-id={o.instance_id} data-o-id={primaryO || ''}>
            <rect x={px(b[0])} y={py(b[1])} width={px(b[2]-b[0])} height={py(b[3]-b[1])} fill="transparent"
              stroke={color} strokeWidth={selected ? 3 : 2} strokeOpacity={pick&&!selected&&!colorById.has(o.instance_id)? .65:1} vectorEffect="non-scaling-stroke"
              strokeDasharray={o.boundary_scope === 'out_context' ? '7 4' : undefined}
              onPointerDown={e => {
                if(e.button!==0)return;
                if (s.toolMode === 'draw') return;
                if(relation){e.stopPropagation();if(pick)setRoleMember(pick.relationId,pick.roleId,o.instance_id,true);else s.previewRelationInstance(o.instance_id);return;}
                s.setCardsTab('objects'); s.setSelectedInstance(o.instance_id);
                if (selected) gesture(e, {kind:'move', id:o.instance_id, start:point(e), box:b, key:'move_'+Date.now()});
                else e.stopPropagation();
              }}/>
            <text x={Math.min(imageWidth-screen(10), px(b[0])+screen(5))} y={Math.min(imageHeight-screen(5), Math.max(screen(18),py(b[1])+screen(20)))}
              fill={color} stroke="white" strokeWidth={screen(3)} paintOrder="stroke" fontWeight="600" fontSize={screen(14)}>{number} · {neutralName(o.observed_name)}</text>
            {selected && !relation && [[b[0],b[1]],[b[2],b[1]],[b[2],b[3]],[b[0],b[3]]].map(([x,y],i) =>
              <rect key={i} data-resize-corner={i} x={px(x)-screen(6)} y={py(y)-screen(6)} width={screen(12)} height={screen(12)}
                fill="white" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" className="resize-handle"
                style={{cursor:i % 2 ? 'nesw-resize' : 'nwse-resize'}}
                onPointerDown={e => gesture(e, {kind:'resize', id:o.instance_id, corner:i, start:[x,y], box:b, key:'resize_'+Date.now()})}/>
            )}
          </g>;
        })}
        {preview && <rect x={px(preview[0])} y={py(preview[1])} width={px(preview[2]-preview[0])} height={py(preview[3]-preview[1])}
          fill="#1E4D4010" stroke="#1E4D40" strokeWidth="2" vectorEffect="non-scaling-stroke"/>}
      </svg>)}
      </div> : <div className="empty-canvas">选择一个样本</div>}
      {pair&&<div className="zoom-controls" onPointerDown={e=>e.stopPropagation()} title="Ctrl＋滚轮缩放；按住鼠标中键拖动">
        <button onClick={()=>zoomStep(1/1.25)} aria-label="缩小图像" title="缩小">−</button>
        <output aria-label="图像缩放比例" aria-live="polite">{Math.round(view.scale*100)}%</output>
        <button onClick={()=>zoomStep(1.25)} aria-label="放大图像" title="放大">＋</button>
        <button onClick={resetView} title="恢复初始适配比例（100%）">复位</button>
      </div>}
    </div>
    <ReviewNote/>
  </section>;
}

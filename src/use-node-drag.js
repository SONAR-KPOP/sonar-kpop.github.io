import {useRef} from 'react';

export function nodeDragPosition(origin, start, current, width, height, margin) {
 return {
  x:Math.max(margin,Math.min(width-margin,origin.x+current.x-start.x)),
  y:Math.max(margin,Math.min(height-margin,origin.y+current.y-start.y)),
 };
}

export default function useNodeDrag({width,height,margin,moveNode}){
 const svgRef=useRef(null),active=useRef(null),suppress=useRef(null);
 const point=event=>{
  const svg=svgRef.current,matrix=svg?.getScreenCTM();
  return matrix?new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse()):null;
 };
 function startDrag(event,id,origin){
  if(event.button!==0||active.current||!origin)return;
  const start=point(event);
  if(!start)return;
  suppress.current=null;
  active.current={id,origin,start,pointerId:event.pointerId,x:event.clientX,y:event.clientY,moved:false};
  event.currentTarget.setPointerCapture(event.pointerId);
 }
 function moveDrag(event){
  const drag=active.current;
  if(!drag||drag.pointerId!==event.pointerId)return;
  if(!drag.moved&&Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<5)return;
  const current=point(event);
  if(!current)return;
  drag.moved=true;
  moveNode(drag.id,nodeDragPosition(drag.origin,drag.start,current,width,height,margin));
 }
 function endDrag(event){
  const drag=active.current;
  if(!drag||drag.pointerId!==event.pointerId)return;
  if(drag.moved)suppress.current=drag.id;
  active.current=null;
 }
 function selectNode(event,id,select){
  if(event.detail&&suppress.current===id){suppress.current=null;return;}
  select();
 }
 return {svgRef,startDrag,selectNode,svgEvents:{onPointerMove:moveDrag,onPointerUp:endDrag,onPointerCancel:endDrag,onLostPointerCapture:endDrag}};
}

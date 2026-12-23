import useNodeDrag from './use-node-drag.js';
import React,{useEffect,useMemo,useState} from 'react';
import {buildArtistRelationIndex,expandArtistRelations} from './artist-comparison.js';
import {personDirectory} from './person-directory.js';
import {uniquePeople} from './artist-insights.js';

export default function ArtistComparison({catalog,artist,onArtist}){
 const [query,setQuery]=useState(''),[depth,setDepth]=useState(2),[selectedContext,setSelectedContext]=useState(null),[edgeId,setEdgeId]=useState('');
 const groups=catalog.groups||[];
 const people=useMemo(()=>uniquePeople(personDirectory(catalog)),[catalog]);
 const index=useMemo(()=>buildArtistRelationIndex(groups,people),[groups,people]);
 const graph=useMemo(()=>expandArtistRelations(index,artist.id,depth),[index,artist.id,depth]);
 const width=980,height=760,cx=490,cy=380;
 const initialPositions=useMemo(()=>{
  const result={['group:'+artist.id]:{x:cx,y:cy}},rings=new Map();
  for(const node of graph.nodes){if(!node.distance)continue;if(!rings.has(node.distance))rings.set(node.distance,[]);rings.get(node.distance).push(node);}
  for(const [distance,nodes] of rings){
   nodes.sort((a,b)=>b.degree-a.degree||String(a.name).localeCompare(String(b.name)));
   const radius=distance*82;
   nodes.forEach((node,i)=>{const angle=2*Math.PI*i/Math.max(1,nodes.length)-Math.PI/2;result[node.key]={x:cx+radius*Math.cos(angle),y:cy+radius*.78*Math.sin(angle)};});
  }
  return result;
 },[artist.id,graph.nodes]);
 const [moved,setMoved]=useState({});
 useEffect(()=>setMoved({}),[artist.id]);
 const positions={...initialPositions,...moved};
 const drag=useNodeDrag({width,height,margin:28,moveNode:(key,point)=>setMoved(old=>({...old,[key]:point}))});
 const degree=new Map(groups.map(g=>[g.id,index.adjacency.get('group:'+g.id)?.length||0]));
 const options=groups.filter(g=>g.id===artist.id||[g.name,g.nameKo,...g.aliases||[]].some(n=>String(n||'').toLowerCase().includes(query.toLowerCase())))
  .sort((a,b)=>(degree.get(b.id)||0)-(degree.get(a.id)||0)||a.name.localeCompare(b.name));
 const groupNode=node=>node.kind==='group'&&node.artist?.artistType!=='solo';
 const edge=graph.edges.find(item=>item.id===edgeId);
 const selectNode=node=>{
  setEdgeId('');
  if(node.kind==='context'){setSelectedContext(node);return;}
  setSelectedContext(null);
  if(node.kind==='group'){onArtist(node.id);return;}
  const target=(node.groupIds||[]).find(id=>groups.find(g=>g.id===id)?.artistType==='solo')||(node.groupIds||[])[0];
  if(target)onArtist(target);
  else if(node.sourceUrl)setSelectedContext({...node,contextType:'program'});
 };
 const colors={lineage:'#3987dc',membership:'#929aa5',solo:'#cf82a8',agency:'#8b70cc',school:'#d69a36',region:'#24a58a',program:'#cf82a8'};
 return <section className="artist-comparison" aria-label="아티스트 관계망">
  <h3>아티스트 관계망</h3>
  <div className="artist-comparison-controls">
   <label>아티스트 검색<input value={query} placeholder="이름 또는 별칭" onChange={e=>setQuery(e.target.value)}/></label>
   <label>기준 아티스트<select value={artist.id} onChange={e=>{setQuery('');onArtist(e.target.value);}}>{options.map(g=><option key={g.id} value={g.id} data-no-translate>{g.name} · 관계 {degree.get(g.id)||0}</option>)}</select></label>
   <label>연결 단계<select value={depth} onChange={e=>setDepth(Number(e.target.value))}>{[1,2,3,4].map(n=><option key={n} value={n}>{n}단계</option>)}</select></label>
   <button type="button" onClick={()=>setMoved({})}>배치 초기화</button>
  </div>
  <p>그룹은 원형 노드, 개인 멤버와 솔로 아티스트는 텍스트로 표시합니다. 노드를 드래그해 배치할 수 있고, 그룹 노드를 클릭하면 해당 그룹을 중심으로 다시 탐색합니다.</p>
  <div className="artist-network-scroll">
   <svg ref={drag.svgRef} className="vi-scatter artist-network-svg" viewBox={'0 0 '+width+' '+height} role="group" aria-label="아티스트 연결 네트워크" {...drag.svgEvents}>
    {graph.edges.map(item=>{
     const a=positions[item.from],b=positions[item.to];if(!a||!b)return null;
     const name=index.nodes.get(item.from).name+' ↔ '+index.nodes.get(item.to).name;
     const select=()=>{setEdgeId(item.id);setSelectedContext(null);};
     const coords={x1:a.x,y1:a.y,x2:b.x,y2:b.y};
     return <g key={item.id} role="button" tabIndex={0} aria-label={name+' · '+item.label} className="artist-network-edge" onClick={select} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select();}}}>
      <title>{name+' · '+item.label}</title>
      <line {...coords} stroke="transparent" strokeWidth={12} vectorEffect="non-scaling-stroke"/>
      <line {...coords} stroke={colors[item.type]||'#929aa5'} strokeWidth={edgeId===item.id?5:item.type==='lineage'?3.4:2.5} vectorEffect="non-scaling-stroke" strokeDasharray={/^(전 |이전)/.test(item.label)?'7 4':item.type==='program'?'2 3':undefined} opacity=".92"/>
     </g>;
    })}
    {graph.nodes.map(node=>{const p=positions[node.key];if(!p)return null;const isGroup=groupNode(node),isCenter=node.key==='group:'+artist.id;return <g key={node.key} className={'artist-network-node '+(isGroup?'artist-network-group':node.kind==='context'?'artist-network-context':'artist-network-person')} role="button" tabIndex={0} aria-label={node.name+' · '+node.distance+'단계'} onPointerDown={e=>drag.startDrag(e,node.key,p)} onClick={e=>drag.selectNode(e,node.key,()=>selectNode(node))} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectNode(node);}}}>
      {isGroup&&<><circle cx={p.x} cy={p.y} r={isCenter?31:22} fill={isCenter?'#278d9c':node.distance===1?'#6499ca':'#8796a7'} stroke={isCenter?'#e4a153':'currentColor'} strokeWidth={isCenter?3:1}/><text x={p.x} y={p.y+(isCenter?47:37)} textAnchor="middle" fontWeight={isCenter?700:500} data-no-translate>{node.name}</text></>}
      {!isGroup&&<><rect className="artist-network-hit" x={p.x-Math.max(24,node.name.length*4)} y={p.y-15} width={Math.max(48,node.name.length*8)} height={30} fill="transparent"/><text x={p.x} y={p.y+4} textAnchor="middle" fontSize="13" data-no-translate>{node.name}</text></>}
      <title>{node.name+' · '+node.distance+'단계 · 연결 '+node.degree+'개'}</title>
     </g>;})}
   </svg>
  </div>
  <div className="artist-network-legend"><span><i className="lineage"/>그룹 활동 이력</span><span><i className="membership"/>멤버 이력</span><span><i className="solo"/>솔로 활동</span><span><i className="agency"/>전·현 소속사</span><span><i className="school"/>학교</span><span><i className="region"/>출신 지역</span><span><i className="program"/>방송·고정 콘텐츠</span></div>
  {edge&&<aside className="artist-context-detail" aria-label="관계 근거">
   <div><strong data-no-translate>{index.nodes.get(edge.from).name} ↔ {index.nodes.get(edge.to).name}</strong><button type="button" onClick={()=>setEdgeId('')} aria-label="닫기">×</button></div>
   <p>{edge.label}</p>
   <p>{edge.startDate||edge.endDate?<>{edge.startDate||'시작일 미확인'} ~ {edge.endDate||'종료일 미확인'}</>:'기간 미확인'}</p>
   {edge.sourceUrl?<a href={edge.sourceUrl} target="_blank" rel="noopener noreferrer">근거 출처 확인</a>:<p>별도 출처 미등록</p>}
  </aside>}
  {selectedContext&&<aside className="artist-context-detail" role="region" aria-label="관계 근거"><div><strong>{selectedContext.name}</strong><button type="button" onClick={()=>setSelectedContext(null)} aria-label="닫기">×</button></div><p>관계 유형: {({agency:'소속사',school:'학교',region:'출신 지역',program:'방송·고정 콘텐츠'}[selectedContext.contextType]||'관계 정보')}</p>{[...new Set([selectedContext.sourceUrl,...(selectedContext.sourceUrls||[])].filter(Boolean))].map(url=><p key={url}><a href={url} target="_blank" rel="noopener noreferrer">근거 출처 확인</a></p>)}</aside>}
  {!graph.nodes.length?<p>등록된 관계가 없습니다.</p>:<ul className="artist-relations">{graph.nodes.filter(n=>n.kind==='group'&&n.id!==artist.id).sort((a,b)=>a.distance-b.distance||b.degree-a.degree).map(n=><li key={n.id}><button onClick={()=>onArtist(n.id)} data-no-translate>{n.name}</button><small>{n.distance}단계 · 연결 {n.degree}개</small></li>)}</ul>}
 </section>;
}

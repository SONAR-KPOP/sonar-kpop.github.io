import React,{useEffect,useId,useMemo,useRef,useState} from 'react';
import {ArrowUp,ArrowDownUp,ChevronLeft,Heart,ListChecks,Search,SlidersHorizontal,Sprout,Star,X} from 'lucide-react';
import {artistCategories,artistsInDebutRange,debutYearRanges,recommendedArtists} from './lib';
import {DIRECTORY_ACTIVITY_STATES,directoryResults,isArtistSearch,legacyGroupState} from './directory';
import {ACTIVITY_META,activityView,unknownActivityReason,UNKNOWN_ACTIVITY_LABELS} from './youtube-activity';
import {officialLinksFor} from './official-links';
import {ActivityGlyph} from './ActivityIcon';
import ArtistDirectoryRow from './ArtistDirectoryRow';
import DirectoryFilters,{DEFAULT_DIRECTORY_FILTERS} from './DirectoryFilters';
import {artistInitials,INITIAL_ROWS} from './directory-shortcuts';
import PeopleDirectory,{AlphabetIndex} from './PeopleDirectory';
import {initialSections,personDirectory} from './person-directory';
import './directory-compact.css';

const TYPES=[['all','전체'],['girl','여자'],['mixed','혼성'],['duo-solo','솔로']];
const SORTS=[['az','이름 A–Z'],['debut-desc','데뷔 최신순'],['debut-asc','데뷔 오래된순']];
const EMPTY=[];
const PRESETS=[['heart','하트',Heart],['star','별',Star],['clover','새싹',Sprout]];
const RECOMMEND=['SURGE','SAILING','COASTING'];

function ActivityFilterButton({state,count,status,onChange}){
 const active=status===state;
 const label=state==='all'?'전체 상태':state==='unknown'?'상태 미확인':state==='LOST SIGNAL'?'NO SIGNAL':state;
 const activity=ACTIVITY_META[state];
 return <button type="button" className="directory-control" disabled={Boolean(activity)&&!count&&!active}
  style={activity?{'--toggle-accent':activity.color}:undefined}
  aria-pressed={active} aria-label={`${label} 활동 필터, ${count}개`}
  title={`${label} · ${count}개`} onClick={()=>onChange(active?'all':state)}>
  <span className="directory-activity-button-icon">
   {activity?<ActivityGlyph icon={activity.icon} size={17}/>:state==='unknown'?<b aria-hidden="true">?</b>:null}
   <span>{count}</span>
  </span>
  <small data-no-translate={activity?true:undefined}>{label}</small>
 </button>;
}

export default function ArtistDirectory(props){
 const [kind,setKind]=useState('groups'),[personTarget,setPersonTarget]=useState(''),[groupTarget,setGroupTarget]=useState(null);
 const people=useMemo(()=>personDirectory(props.catalog),[props.catalog]);
 const groupCatalog=useMemo(()=>props.catalog?{...props.catalog,groups:props.catalog.groups.filter(group=>group.artistType!=='solo')}:null,[props.catalog]);
 if(props.editorTitle)return <ArtistDirectoryList {...props}/>;
 const memberOpen=(groupId,name)=>{
  const normalized=value=>value.normalize('NFKC').toLowerCase();
  const person=props.catalog?.members.find(member=>member.groupId===groupId&&[member.name,...member.aliases||[]].some(alias=>normalized(alias)===normalized(name)));
  if(!person)return false;
  setKind('members');setPersonTarget(person.id);return true;
 };
 return <section className="artist-index directory-compact">
  <nav className="artist-index-tabs" aria-label="아티스트 목록 구분">{[['groups','그룹',groupCatalog?.groups.length||0],['members','개별 멤버',people.members.length],['solo','솔로 아티스트',people.solos.length]].map(([id,label,count])=>
   <button type="button" key={id} aria-pressed={kind===id} onClick={()=>{setKind(id);setPersonTarget('');}}>{label}<small>{count}</small></button>)}</nav>
  {kind==='groups'?<ArtistDirectoryList {...props} catalog={groupCatalog} compact onMemberOpen={memberOpen} focusGroup={groupTarget}/>:
   <PeopleDirectory key={kind} data={people} mode={kind} targetPerson={personTarget} channels={props.catalog?.channels||EMPTY} clock={props.clock} options={props}
    onGroup={id=>{setKind('groups');setGroupTarget({name:people.groups.get(id)?.name||id});}}/>}
 </section>;
}

function ArtistDirectoryList({catalog,clock,saved,favorites,colors,excluded,allowed,protectedGroups,
 onToggleGroup,onBulkGroups,onFavorite,onExclude,onAllow,editorTitle,initialSavedOnly=false,editorSort,onEditorSort,
 selected=EMPTY,onBulkSelection,compact=false,onMemberOpen,focusGroup}){
 const [query,setQuery]=useState(''),[type,setType]=useState('all'),[directorySort,setDirectorySort]=useState('debut-desc');
 const sort=editorSort??directorySort;
 const setSort=onEditorSort??setDirectorySort;
 const [filters,setFilters]=useState(()=>({...DEFAULT_DIRECTORY_FILTERS,savedOnly:initialSavedOnly}));
 const [expanded,setExpanded]=useState(''),[editing,setEditing]=useState(false);
 const [undo,setUndo]=useState(null),[showTop,setShowTop]=useState(false);
 const [initialOpen,setInitialOpen]=useState(false),[initial,setInitial]=useState('');
 const [editMode,setEditMode]=useState(''),[preset,setPreset]=useState('star');
 const favoriteEdit=editMode==='favorites',selectionEdit=editMode==='selection';
 const recommendationMode=favoriteEdit||selectionEdit;
 const filterDialog=useRef(null);
 const listRef=useRef(null);
 const instanceId=useId();
 const bulkId=`${instanceId}-directory-bulk`;
 const initialsId=`${instanceId}-directory-initials`;
 useEffect(()=>{
  if(editorTitle)return;
  const update=()=>setShowTop(window.scrollY>400);
  update();
  window.addEventListener('scroll',update,{passive:true});
  return()=>window.removeEventListener('scroll',update);
 },[editorTitle]);
 const groups=catalog?.groups||EMPTY,channels=catalog?.channels||EMPTY;
 const membersByGroup=useMemo(()=>{
  const byGroup=new Map();
  for(const member of catalog?.members||EMPTY){
   if(!byGroup.has(member.groupId))byGroup.set(member.groupId,[]);
   byGroup.get(member.groupId).push(member.name);
  }
  return byGroup;
 },[catalog]);
 const groupMap=useMemo(()=>new Map(groups.map(group=>[group.id,group])),[groups]);
 const savedIds=useMemo(()=>new Set(saved),[saved]);
 const selectedIds=useMemo(()=>new Set(selected),[selected]);
 const excludedIds=useMemo(()=>new Set(excluded),[excluded]);
 const lockedIds=useMemo(()=>new Set(protectedGroups),[protectedGroups]);
 const favoriteIds=useMemo(()=>Object.fromEntries(Object.entries(favorites).map(([key,ids])=>[key,new Set(ids)])),[favorites]);
 const connected=useMemo(()=>{
  const byGroup=new Map();
  for(const source of channels){
   if(!source.official||!source.platformId||source.unavailableReason)continue;
   for(const id of source.groupIds||[]){
    if(!byGroup.has(id))byGroup.set(id,[]);
    byGroup.get(id).push(source);
   }
  }
  return new Set(groups.filter(group=>officialLinksFor(group,byGroup.get(group.id)).some(link=>link.platform==='youtube')).map(group=>group.id));
 },[groups,channels]);
 const years=useMemo(()=>[['all','전체 연도'],...debutYearRanges(groups).map(({id,label})=>[id,label]),['unknown','연도 미확인']],[groups]);
 const {status,year,savedOnly,archiveOnly}=filters;
 const searchRows=useMemo(()=>directoryResults(groups,{query,type:'all',status:'all',year:'all',sort,now:clock,narrowSearch:true,memberNames:membersByGroup})
  .filter(group=>!initial||artistInitials(group).includes(initial)),[groups,query,sort,clock,initial,membersByGroup]);
 const facets=useMemo(()=>{
  const activity=new Map(searchRows.map(group=>[group.id,activityView(group,clock)?.state||'unknown']));
  const inType=(group,id)=>id==='all'||artistCategories(group).includes(id);
  const matchesStatus=(group,key)=>key==='all'||activity.get(group.id)===key&&(!recommendationMode||!RECOMMEND.includes(key)||!excludedIds.has(group.id));
  const inStatus=group=>matchesStatus(group,status);
  const isSaved=group=>savedIds.has(group.id);
  const isArchive=group=>{const state=legacyGroupState(group,clock);return Boolean(state&&state!=='long-dormant');};
  const eligible=searchRows.filter(group=>!(selectionEdit||savedOnly)||isSaved(group));
  const archiveCount=artistsInDebutRange(eligible.filter(group=>inType(group,type)&&isArchive(group)),year).length;
  const includesArchive=editorTitle||isArtistSearch(query);
  const available=eligible.filter(group=>archiveOnly?isArchive(group):includesArchive||!isArchive(group));
  const typed=available.filter(group=>inType(group,type));
  const typeRows=artistsInDebutRange(available.filter(inStatus),year);
  const yearRows=typed.filter(inStatus);
  const base=artistsInDebutRange(typed,year);
  const statusCounts={all:base.length,unknown:0,...Object.fromEntries(DIRECTORY_ACTIVITY_STATES.map(key=>[key,0]))};
  const unknownReasons={};
  for(const group of base){
   const key=activity.get(group.id);
   if(recommendationMode&&RECOMMEND.includes(key)&&excludedIds.has(group.id))continue;
   statusCounts[key]++;
   if(key==='unknown'){
    const reason=unknownActivityReason(group,clock);
    unknownReasons[reason]=(unknownReasons[reason]||0)+1;
   }
  }
  return {
   base,activity,archiveCount,unknownReasons,
   types:Object.fromEntries(TYPES.map(([id])=>[id,typeRows.filter(group=>inType(group,id)).length])),
   years:Object.fromEntries(years.map(([id])=>[id,artistsInDebutRange(yearRows,id).length])),
   statuses:statusCounts,
   saved:artistsInDebutRange(searchRows.filter(group=>isSaved(group)&&inType(group,type)&&inStatus(group)),year).length,
  };
 },[searchRows,type,status,year,savedOnly,archiveOnly,editorTitle,query,selectionEdit,recommendationMode,clock,savedIds,excludedIds,years]);
 const results=useMemo(()=>{
  const recommendationFilter=recommendationMode&&RECOMMEND.includes(status);
  const matches=status==='all'?facets.base:facets.base.filter(group=>
   (!recommendationFilter||!excludedIds.has(group.id))&&facets.activity.get(group.id)===status);
  if(!favoriteEdit)return matches;
  const pinned=favoriteIds[preset];
  return [...matches.filter(group=>pinned.has(group.id)),...matches.filter(group=>!pinned.has(group.id))];
 },[facets,status,favoriteEdit,recommendationMode,excludedIds,favoriteIds,preset]);
 const editingIds=selectionEdit?selectedIds:savedIds;
 const editedCount=results.filter(group=>editingIds.has(group.id)).length;
 const suggestions=editorTitle&&!saved.length&&!results.length?recommendedArtists(groups,saved,excluded):EMPTY;
 const updateFilters=patch=>{setExpanded('');setFilters(previous=>({...previous,...patch}));};
 const resetFilters=()=>{if(!editorTitle)setInitial('');updateFilters(DEFAULT_DIRECTORY_FILTERS);};
 const search=value=>{
  if(!isArtistSearch(query)&&isArtistSearch(value)){
   setType('all');updateFilters({year:'all',...(editorTitle?{savedOnly:false}:{})});
  }
  setExpanded('');setInitial('');setQuery(value);
 };
 const chips=[
  status!=='all'&&(editorTitle?!(recommendationMode&&RECOMMEND.includes(status)):!ACTIVITY_META[status])&&[status==='unknown'?'상태 미확인':status==='LOST SIGNAL'?'NO SIGNAL':status,()=>updateFilters({status:'all'})],
  filters.year!=='all'&&[years.find(([id])=>id===filters.year)?.[1]||filters.year,()=>updateFilters({year:'all'})],
  filters.savedOnly&&!selectionEdit&&['MY GROUPS만',()=>updateFilters({savedOnly:false})],
 ].filter(Boolean);
 const searchTag=value=>{
  setType('all');
  updateFilters(DEFAULT_DIRECTORY_FILTERS);
  search(value);
 };
 const updateResults=enabled=>{
  const ids=results.filter(group=>editingIds.has(group.id)!==enabled).map(group=>group.id);
  if(ids.length)setUndo({count:ids.length,enabled,selectionEdit,restore:(selectionEdit?onBulkSelection:onBulkGroups)(ids,enabled)});
 };
 const changeActivity=status=>{updateFilters({status});listRef.current?.scrollTo({top:0});};
 const toggleEdit=mode=>{
  setExpanded('');setUndo(null);
  if(editMode!==mode&&mode==='favorites')updateFilters({savedOnly:false});
  setEditMode(editMode===mode?'':mode);
 };
 const showFilters=event=>{
  const dialog=filterDialog.current;
  const box=event.currentTarget.getBoundingClientRect();
  dialog.style.setProperty('--directory-filter-right',`${Math.max(12,window.innerWidth-box.right)}px`);
  dialog.style.setProperty('--directory-filter-top',`${box.bottom+8}px`);
  dialog.showModal();
 };
 useEffect(()=>{if(focusGroup)searchTag(focusGroup.name);},[focusGroup]);
 const sections=compact&&sort==='az'?initialSections(results,initial):[{letter:compact?(initial||SORTS.find(([id])=>id===sort)?.[1]||'전체'):'',items:results}];
 return <section className={`artist-directory-page directory-compact${editorTitle?' directory-editor':''}${compact?' directory-name-index':''}`} aria-label={editorTitle||'전체 아티스트 목록'}>
  <header className="directory-compact-heading">
   {editorTitle?<h2>{editorTitle} <small>{saved.length}개 저장</small></h2>:<>
    <a href="#collection"><ChevronLeft size={16}/><span>영상으로</span></a>
    <h2>{compact?'전체 그룹':'전체 아티스트'} <small>{groups.length}</small></h2>
   </>}
  </header>
  <div className="directory-search">
   <label className="search"><Search size={17}/><input value={query} onChange={event=>search(event.target.value)}
    placeholder="아티스트·출신 그룹 검색" aria-label={editorTitle?'그룹 검색':'전체 아티스트 검색'}/></label>
   {query&&<button type="button" className="directory-control directory-icon" aria-label="검색 지우기" onClick={()=>search('')}><X size={16}/></button>}
  </div>
  {compact&&<AlphabetIndex value={initial} onChange={letter=>{setInitial(letter);setExpanded('');}}/>}
  <details className="directory-extra-filters" open={editorTitle?true:undefined}><summary>활동·유형·연도 필터{[status!=='all',year!=='all',savedOnly,archiveOnly,type!=='all'].filter(Boolean).length>0&&' · 적용 중'}</summary>
  <nav className="directory-type-tabs" aria-label="목록 아티스트 유형">
   {TYPES.map(([id,label])=><button type="button" key={id} aria-pressed={type===id}
    onClick={()=>{setExpanded('');setType(id);}}>{compact&&id==='duo-solo'?'듀오':label}<small className="directory-option-count">{facets.types[id]}</small></button>)}
  </nav>
  <div className="directory-shortcuts">
   {!compact&&<button type="button" className="directory-control" aria-expanded={initialOpen} aria-controls={initialsId} onClick={()=>setInitialOpen(value=>!value)}>이름 첫 글자{initial?' · '+initial:''}</button>}
   {!editorTitle&&<button type="button" className="directory-control" aria-pressed={archiveOnly}
    onClick={()=>updateFilters({archiveOnly:!archiveOnly,status:'all'})}>레거시 <small className="directory-option-count">{facets.archiveCount}</small></button>}
   {editorTitle&&<button type="button" className="directory-control" aria-pressed={favoriteEdit}
    onClick={()=>toggleEdit('favorites')}>선호그룹 편집</button>}
   {initialSavedOnly&&<button type="button" className="directory-control" aria-pressed={selectionEdit}
    onClick={()=>toggleEdit('selection')}>선택그룹 편집</button>}
  </div>
  <nav className="directory-initials" id={initialsId} aria-label="이름 첫 글자로 찾기" hidden={!initialOpen}>
   {INITIAL_ROWS.map(([label,letters],row)=><div key={label} className="directory-initial-section">
    <small>{label}</small>
    <div className="directory-initial-row" role="group" aria-label={label}>
    {(row===0?['',...letters]:letters).map(letter=><button key={letter} className="directory-control" type="button"
     aria-pressed={initial===letter} onClick={()=>{setInitial(letter);setInitialOpen(false);setSort(letter?'az':'debut-desc');setExpanded('');listRef.current?.scrollTo({top:0});}}>{letter||'전체'}</button>)}
    </div>
   </div>)}
  </nav>
  {!editorTitle&&<div className="directory-selection-toggles directory-activity-filters" role="group" aria-label="YouTube 활동 상태 필터">
   {['all',...DIRECTORY_ACTIVITY_STATES,'unknown'].map(state=>
    <ActivityFilterButton key={state} state={state} count={facets.statuses[state]} status={status} onChange={changeActivity}/>)}
  </div>}
  {!editorTitle&&<DirectoryFilters inline filters={filters} years={years} counts={facets} update={updateFilters} reset={resetFilters}/>}
  </details>
  {status==='unknown'&&<p className="directory-unknown-reasons" role="status" aria-label="활동 상태 미확인 사유">
   {Object.entries(facets.unknownReasons).map(([reason,count])=><span key={reason}>{UNKNOWN_ACTIVITY_LABELS[reason]} {count}명</span>)}
  </p>}
  {recommendationMode&&<div className="directory-favorite-panel">
   {favoriteEdit&&<div className="directory-favorite-options" aria-label="담을 선호 목록"><small>담을 곳</small>{PRESETS.map(([key,label,Icon])=>
    <button key={key} type="button" className="directory-control" aria-pressed={preset===key} onClick={()=>setPreset(key)}><Icon size={14}/>{label}<small className="directory-option-count">{favoriteIds[key].size}</small></button>)}</div>}
   <div className="directory-favorite-options"><small>추천 그룹</small>
    <div className="directory-selection-toggles directory-recommendation-toggles" role="group" aria-label="추천 그룹 활동 필터">{RECOMMEND.map(state=>
     <ActivityFilterButton key={state} state={state} count={facets.statuses[state]} status={status} onChange={changeActivity}/>)}</div>
   </div>
  </div>}
  <div className="directory-list-toolbar">
   <strong aria-live="polite">결과 {results.length}명</strong>
   <div className="directory-toolbar-actions">
    <label className="directory-control directory-sort"><ArrowDownUp size={14}/><span>정렬</span>
     <select value={sort} onChange={event=>setSort(event.target.value)} aria-label="아티스트 목록 정렬">
      {editorTitle&&<option value="default">기본순</option>}
      {SORTS.map(([id,label])=><option key={id} value={id}>{label}</option>)}
     </select>
    </label>
    {editorTitle&&<button type="button" className="directory-control" aria-haspopup="dialog" onClick={showFilters}>
     <SlidersHorizontal size={15}/>필터{chips.length>0&&<small className="directory-filter-count">{chips.length}</small>}
    </button>}
    {(editorTitle||compact)&&!selectionEdit&&<button type="button" className="directory-control" aria-expanded={editing} aria-controls={editing?bulkId:undefined}
     onClick={()=>setEditing(value=>!value)}><ListChecks size={15}/><span>일괄 작업</span></button>}
   </div>
  </div>
  {editorTitle&&chips.length>0&&<div className="directory-applied-chips" aria-label="적용된 아티스트 필터">
   {chips.map(([label,remove])=><button type="button" key={label} aria-label={`${label} 필터 해제`} onClick={remove}><span>{label}</span><X size={12}/></button>)}
   <button type="button" className="directory-chip-reset" onClick={resetFilters}>초기화</button>
  </div>}
  {(!editorTitle||editing||selectionEdit)&&(!compact||editing)&&<div className="directory-bulk-panel" id={bulkId}>
   <div className="directory-bulk-counts" aria-live="polite" aria-atomic="true">
    {selectionEdit&&<strong>전체 선택 {selectedIds.size}개</strong>}
    <small>현재 결과 {results.length}명 중 {editedCount}명 {selectionEdit?'선택':'저장'}</small>
   </div>
   <div className="directory-bulk" role="group" aria-label="현재 결과 MY GROUPS 일괄 선택">
    <button type="button" disabled={editedCount===results.length} onClick={()=>updateResults(true)}>{editorTitle&&!selectionEdit?'결과 일괄 추가':'결과 전체 선택'}</button>
    <button type="button" disabled={!editedCount} onClick={()=>updateResults(false)}>{editorTitle&&!selectionEdit?'결과 일괄 제거':'결과 전체 해제'}</button>
   </div>
  </div>}
  {undo&&<div className="index-notice" role="status">
   <span>{undo.count}개 그룹을 {undo.selectionEdit?(undo.enabled?'선택':'선택 해제'):(undo.enabled?'추가':'제거')}했습니다.</span>
   <button type="button" onClick={()=>{undo.restore?.();setUndo(null);}}>실행 취소</button>
  </div>}
  <div className="directory-rows" ref={listRef} onScroll={editorTitle?event=>setShowTop(event.currentTarget.scrollTop>220):undefined}>
   {sections.map(({letter,items})=><section className={compact?'artist-letter-section':undefined} key={letter||'all'}>
    {compact&&<header><h3>{letter==='기호'?'#':letter}</h3><button type="button" onClick={()=>document.querySelector('.artist-index')?.scrollIntoView({block:'start'})}><ArrowUp size={12}/>맨 위로</button></header>}
   {items.map(artist=><ArtistDirectoryRow key={artist.id} artist={artist} detailsId={`${instanceId}-${artist.id}`} groups={groupMap} channels={channels} clock={clock}
    compact={compact} onMemberOpen={onMemberOpen}
    saved={editingIds.has(artist.id)} selectionEdit={selectionEdit} favorites={favoriteIds} color={colors[artist.id]} locked={lockedIds.has(artist.id)}
    excluded={excluded.includes(artist.id)} allowed={allowed.includes(artist.id)} expanded={expanded===artist.id}
    registeredMembers={membersByGroup.get(artist.id)||EMPTY} connected={connected.has(artist.id)} onExpand={id=>setExpanded(current=>current===id?'':id)}
    onSave={id=>{setUndo(null);if(selectionEdit)onBulkSelection([id],!selectedIds.has(id));else onToggleGroup(id);}} onFavorite={onFavorite} onExclude={onExclude}
    onAllow={onAllow} onCareerSearch={searchTag} quickPreset={favoriteEdit?PRESETS.find(([key])=>key===preset):null}/>)}
   </section>)}
  </div>
  {!catalog?<p role="status">아티스트 목록을 불러오는 중…</p>:!results.length&&<div className="empty">
   조건에 맞는 아티스트가 없습니다.
   {editorTitle&&chips.length>0&&<button type="button" className="directory-control" onClick={resetFilters}>필터 초기화</button>}
  </div>}
  {suggestions.length>0&&<div className="directory-applied-chips" aria-label="추천 아티스트">
   {suggestions.map(artist=><button type="button" key={artist.id} onClick={()=>onToggleGroup(artist.id)}>{artist.name} 추가</button>)}
  </div>}
  {editorTitle&&<DirectoryFilters titleId={`${instanceId}-directory-filter-title`} dialogRef={filterDialog} filters={filters} years={years}
   counts={facets} selectionEdit={selectionEdit} update={updateFilters} reset={resetFilters} resultCount={results.length}/>}
  {showTop&&<button type="button" className={`directory-back-top${editorTitle?' directory-editor-top':''}`}
   onClick={()=>(editorTitle?listRef.current:window)?.scrollTo({top:0,behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'})}
   aria-label="맨 위로 가기"><ArrowUp size={17}/><span>맨 위로</span></button>}
 </section>;
}

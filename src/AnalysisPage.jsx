import React,{lazy,Suspense,useEffect,useState} from 'react';
import {BarChart3} from 'lucide-react';
import {uniquePeople,favoriteArtistIds,analysisDate} from './artist-insights';
import {personDirectory} from './person-directory';
import {localize,useLanguage,formatMessage} from './i18n';
import {ActivityHeatmap,ContentLandscape,AttributeMatrix,AgencyTreemap} from './VisualInsights';
import ArtistComparison from './ArtistComparison';
const CompanyNetwork=lazy(()=>import('./CompanyNetwork.jsx'));
import './artist-comparison.css';
import ProfileStatistics from './ProfileStatistics';
const BirthplaceMaps=lazy(()=>import('./BirthplaceMaps'));
import AnalysisArtistFilters from './AnalysisArtistFilters';
import {ANALYSIS_TABS,analysisDataFiles,analysisYearOptions,filterAnalysisArtists,normalizeAnalysisFilters,analysisFavoriteIds} from './analysis-filters';
import {ACTIVE_BROWSE_STATES,activityView} from './youtube-activity';
import './unified-artists.css';
import './analysis.css';
import {AnalysisHistoryProvider,useAnalysisChoice,useAnalysisHistory} from './analysis-history.js';
export default function AnalysisPage(props){
 const scope=props.mode==='records'?'#records':props.initialArtistId?'#analysis/'+props.initialArtistId:'#analysis';
 return <AnalysisScope key={scope} scope={scope} props={props}/>;
}
function AnalysisScope({scope,props}){
 const history=useAnalysisHistory(scope);
 return <AnalysisHistoryProvider value={history}><AnalysisContent {...props}/></AnalysisHistoryProvider>;
}
function AnalysisContent({catalog,load,favorites={},initialArtistId="",onVideo,now=Date.now()}){
 const language=useLanguage(),[data,setData]=useState({}),[failed,setFailed]=useState([]);
 const [tab,setTab]=useAnalysisChoice('tab',initialArtistId?'comparison':'activity');
 const [comparisonId,setComparisonId]=useAnalysisChoice('comparisonId',initialArtistId);
 const [filters,setFilters]=useAnalysisChoice('filters',normalizeAnalysisFilters);
 useEffect(()=>{let stopped=false;setFailed([]);Promise.allSettled(Object.entries(analysisDataFiles(tab)).map(async([key,file])=>{try{const value=await load(file);if(!stopped)setData(previous=>({...previous,[key]:value}));}catch{if(!stopped)setFailed(previous=>[...previous,key]);}}));return()=>{stopped=true;};},[load,catalog.updatedAt,tab]);
 const ids=favoriteArtistIds(catalog,analysisFavoriteIds(favorites,filters.presets)),base=filterAnalysisArtists(catalog.groups,{favoriteIds:filters.scope==='all'?null:ids,kind:filters.kind});
 const byYear=filterAnalysisArtists(base,{year:filters.year,step:filters.step}),artists=tab==='profiles'?filterAnalysisArtists(byYear,{states:filters.states,now}):base,people=uniquePeople(personDirectory(catalog));
 const stateCounts=Object.fromEntries(ACTIVE_BROWSE_STATES.map(state=>[state,byYear.filter(a=>activityView(a,now)?.state===state).length]));
 const asOf=data.activity?.asOf||catalog.contentUpdatedAt||catalog.updatedAt,date=analysisDate(asOf);
 const comparisonArtist=catalog.groups.find(group=>group.id===comparisonId)||catalog.groups.find(group=>group.contentCount>0)||catalog.groups[0];
 return localize(<section className="analysis-page unified-artists"><header className="unified-heading"><div><small>SONAR INSIGHTS</small><h2><BarChart3 size={23}/> 분석</h2></div></header><nav className="analysis-controls" aria-label="분석 화면">{ANALYSIS_TABS.map(([id,label])=><button type="button" key={id} aria-pressed={tab===id} onClick={()=>setTab(id)}>{label}</button>)}</nav>{!['comparison','companies'].includes(tab)&&<><AnalysisArtistFilters filters={filters} onChange={setFilters} profile={tab==='profiles'} years={analysisYearOptions(base,filters.step)} stateCounts={stateCounts} total={artists.length}/><p className="analysis-note">{formatMessage('집계 기준 {date} KST · 미확인 값은 —로 표시합니다.',{date:asOf?new Date(asOf).toLocaleString(language,{timeZone:'Asia/Seoul'}):'—'},language)}</p></>}
 {tab==='comparison'&&(comparisonArtist?<ArtistComparison key={comparisonArtist.id} catalog={catalog} artist={comparisonArtist} clock={now} loadData={load} onArtist={setComparisonId} onVideo={onVideo}/>:<p>등록된 아티스트가 없습니다.</p>)}
 {Object.keys(analysisDataFiles(tab)).some(key=>failed.includes(key))&&<p role="status">해당 분석 자료를 불러오지 못했습니다. 기존 자료는 유지됩니다.</p>}
 {(tab==='activity'||tab==='heatmap')&&<ActivityHeatmap data={data.activity} artists={artists} load={load} onVideo={onVideo} channels={catalog.channels}/>}
 {tab==='landscape'&&<ContentLandscape data={data.activity} artists={artists} onArtist={id=>{setComparisonId(id);setTab('comparison');}}/>}
 {tab==='matrix'&&<AttributeMatrix artists={artists} people={people} date={date} allArtists={catalog.groups}/>}
 {tab==='agencies'&&<AgencyTreemap artists={artists}/>}
 {tab==='companies'&&<Suspense fallback={<p role="status">관계망을 준비하는 중…</p>}><CompanyNetwork catalog={catalog}/></Suspense>}
 {tab==='profiles'&&<ProfileStatistics artists={artists} people={people} date={date}/>}
 {tab==='maps'&&<Suspense fallback={<p role="status">지도를 준비하는 중…</p>}><BirthplaceMaps catalog={{...catalog,groups:artists}}/></Suspense>}
 </section>,language);
}

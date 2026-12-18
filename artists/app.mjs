import {analyzeArtists,filterAndSort} from './artist-analysis.mjs';
const PUBLIC_CATALOG_URL='https://sonar-recovery-preview.sonar-websub-receiver.workers.dev/data/catalog.json';
const file=document.querySelector('#catalog'), search=document.querySelector('#search'), kind=document.querySelector('#kind'), sort=document.querySelector('#sort');
const body=document.querySelector('tbody'), status=document.querySelector('#status'); let rows=[],sourceLabel='';
const fmt=v=>v==null?'—':v, pct=v=>v==null?'—':Math.round(v*100)+'%';
function render(){const [key,direction]=sort.value.split(':');const visible=filterAndSort(rows,{query:search.value,kind:kind.value,key,direction});
 body.replaceChildren(...visible.map(r=>{const tr=document.createElement('tr');[r.name,r.kind==='group'?'그룹':'솔로',fmt(r.currentMembers),pct(r.birthDateCoverage),fmt(r.meanCurrentAge),fmt(r.debutDate),fmt(r.yearsSinceDebut)].forEach(v=>{const td=document.createElement('td');td.textContent=v;tr.append(td)});return tr}));
 status.textContent=rows.length?`전체 ${rows.length}팀 · 표시 ${visible.length}팀 · ${sourceLabel}`:'카탈로그 JSON 파일을 선택하세요.'}
async function useCatalog(data,label){if(!Array.isArray(data?.groups)||!data.groups.length)throw new Error('groups가 없거나 비어 있습니다.');rows=analyzeArtists(data);sourceLabel=label;render()}
async function loadRemoteCatalog(){status.textContent='Cloudflare 공개 카탈로그를 불러오는 중…';try{const response=await fetch(PUBLIC_CATALOG_URL,{cache:'no-store',headers:{accept:'application/json'}});
 if(!response.ok)throw new Error(`HTTP ${response.status}`);await useCatalog(await response.json(),'Cloudflare 공개 카탈로그');
 }catch(error){rows=[];sourceLabel='';status.textContent=`자동 불러오기 실패 (${error.message}). 아래에서 카탈로그 JSON을 선택하세요.`;}}
file.addEventListener('change',async()=>{try{if(!file.files[0])return;await useCatalog(JSON.parse(await file.files[0].text()),'로컬 파일')}catch(e){rows=[];sourceLabel='';status.textContent='파일 형식을 확인하세요: '+e.message}});
[search,kind,sort].forEach(x=>x.addEventListener('input',render));loadRemoteCatalog();
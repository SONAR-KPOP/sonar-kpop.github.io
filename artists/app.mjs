import {analyzeArtists,filterAndSort} from './artist-analysis.mjs';
const file=document.querySelector('#catalog'), search=document.querySelector('#search'), kind=document.querySelector('#kind'), sort=document.querySelector('#sort');
const body=document.querySelector('tbody'), status=document.querySelector('#status'); let rows=[];
const fmt=v=>v==null?'—':v, pct=v=>v==null?'—':Math.round(v*100)+'%';
function render(){const [key,direction]=sort.value.split(':');const visible=filterAndSort(rows,{query:search.value,kind:kind.value,key,direction});
 body.replaceChildren(...visible.map(r=>{const tr=document.createElement('tr');[r.name,r.kind==='group'?'그룹':'솔로',fmt(r.currentMembers),pct(r.birthDateCoverage),fmt(r.meanCurrentAge),fmt(r.debutDate),fmt(r.yearsSinceDebut)].forEach(v=>{const td=document.createElement('td');td.textContent=v;tr.append(td)});return tr}));
 status.textContent=rows.length?`전체 ${rows.length}팀 · 표시 ${visible.length}팀`:'카탈로그 JSON 파일을 선택하세요.'}
file.addEventListener('change',async()=>{try{const data=JSON.parse(await file.files[0].text());rows=analyzeArtists(data);render()}catch(e){rows=[];status.textContent='파일 형식을 확인하세요: '+e.message}});
[search,kind,sort].forEach(x=>x.addEventListener('input',render));render();
import test from 'node:test';
import assert from 'node:assert/strict';
import {personDirectory,nationalityView,legalNamesFor,personMatches} from '../src/person-directory.js';
test('owner reviewed display names and linked solo birthdays take precedence over source aliases and dump dates',()=>{
 const reviewed={verificationStatus:'manual_reviewed',savedAt:'2026-12-05T01:20:00Z'};
 const catalog={
  groups:[{id:'group',name:'Group'},{id:'solo',artistType:'solo',name:'Person',relatedMemberIds:['member'],
    personProfile:{birthDate:'--10-22',birthDatePrecision:'month-day',profileSources:{birthDate:reviewed}}}],
  members:[{id:'member',groupId:'group',name:'운영자 이름',nameKo:'옛 이름',aliases:['Old name'],
    birthDate:'2001-10-21',birthDatePrecision:'day',profileSources:{name:reviewed}}]
 };
 const samePerson=personDirectory(catalog).people.get('member');
 assert.equal(samePerson.name,'운영자 이름');
 assert.equal(samePerson.nameKo,'운영자 이름');
 assert.equal(samePerson.birthDate,'--10-22');
 assert.equal(samePerson.birthDatePrecision,'month-day');
});

test('unloaded catalog keeps all directory views empty without crashing',()=>{
 assert.equal(personDirectory(null).members.length,0);
 assert.equal(personDirectory(null).solos.length,0);
});

test('member and solo views reuse the same person without name-based merging',()=>{
 const catalog={groups:[{id:'g',name:'Group',debutYear:2010},{id:'s',name:'Solo',artistType:'solo',relatedMemberIds:['m'],relatedGroupIds:['g'],debutYear:2020},
  {id:'indie',name:'Indie',artistType:'solo'}],members:[{id:'m',name:'Same',groupId:'g',birthDate:'2000-01-02'},
  {id:'m2',name:'Same',groupId:'g',membershipHistory:[{groupId:'g',status:'former'}]}]};
 const data=personDirectory(catalog);
 assert.equal(data.members.length,2);assert.equal(data.solos.length,2);
 assert.equal(data.solos.find(p=>p.soloIds.includes('s')).personId,'m');
 assert.equal(data.solos.find(p=>p.soloIds.includes('s')).birthDate,'2000-01-02');
 assert.equal(data.solos.find(p=>p.soloIds.includes('indie')).personId,'indie');
 assert.equal(data.members.find(p=>p.personId==='m2').memberships[0].status,'former');
 assert.equal(data.solos.find(p=>p.personId==='m').soloDebuts[0].date,null);
 assert.equal(data.solos.find(p=>p.personId==='m').soloDebuts[0].year,2020);
 assert.equal(personMatches(data.members[0],'Group'),true);
});

test('dual nationality and official native names preserve language and no guesses',()=>{
 assert.deepEqual(nationalityView('JP'),{code:'JP',flag:'🇯🇵',name:'일본'});
 assert.equal(nationalityView('unknown').flag,'');
 const names=legalNamesFor({legalNames:{ja:'湊﨑紗夏',en:'Minatozaki Sana'},preferredLegalNameLanguages:['ja','en']});
 assert.deepEqual(names.map(v=>v.lang),['ja','en']);assert.equal(names[0].text,'湊﨑紗夏');
 assert.deepEqual(legalNamesFor({name:'Stage'}),[]);
});

test('sourced solo profile fills missing member fields without replacing identity or known birth date',()=>{
 const catalog={groups:[{id:'g',name:'Group'},{id:'s',name:'Solo',artistType:'solo',relatedMemberIds:['m'],
  personProfile:{id:'different',birthDate:'1999-01-01',legalNames:{ja:'公式名'},nationalities:['JP']}}],
  members:[{id:'m',name:'Stage',groupId:'g',birthDate:'2000-01-02'}]};
 const before=JSON.stringify(catalog),row=personDirectory(catalog).solos[0];
 assert.equal(row.personId,'m');assert.equal(row.id,'m');assert.equal(row.birthDate,'2000-01-02');
 assert.equal(row.legalNames.ja,'公式名');assert.deepEqual(row.nationalities,['JP']);
 assert.equal(JSON.stringify(catalog),before);
});

test('reviewed identities keep old keys, both careers and distinct namesakes',()=>{
 const groups=[{id:'first',name:'First'},{id:'second',name:'Second'},
   {id:'solo',artistType:'solo',name:'A',relatedMemberIds:['a','b'],reviewedMemberId:'a'},
   {id:'other',artistType:'solo',name:'A'}];
 const members=[{id:'b',name:'B',groupId:'second',reviewedMemberId:'a',reviewedActivity:{name:'GG',status:'former'}},
   {id:'a',name:'A',groupId:'first',reviewedMemberId:'a'}];
 const d=personDirectory({groups,members});
 assert.equal(d.members.length,1);
 assert.equal(d.people.get('a'),d.people.get('b'));
 assert.equal(d.people.get('a').personId,'a');
 assert.equal(d.solos[0],d.people.get('a'));
 assert.notEqual(d.solos[1],d.solos[0]);
 assert.ok(d.solos[0].aliases.includes('B'));
 assert.ok(d.solos[0].memberships.some(m=>m.name==='GG'));
 assert.equal(d.solos[0].memberships.length,2);
});

test('search prior identities and groups without listing them as current legal names',()=>{
 const p={name:'나',aliases:[],memberships:[],soloArtists:[],formerStageNames:['가'],formerLegalNames:['이전'],
  priorGroups:[{name:'옛그룹'}],legalNames:{und:'이전 → 현재'},legalNameHistory:[{value:'이전',status:'former'},{value:'현재'},{value:'New'}]};
 for(const q of ['가','이전','옛그룹'])assert.ok(personMatches(p,q));
 assert.deepEqual(legalNamesFor(p).map(x=>x.text),['현재','New']);
});

test('solo debut can coincide with group debut and remains a separate event',()=>{
 const debutDate='2020-01-01';
 const d=personDirectory({groups:[{id:'g',name:'G',debutDate,groupStatus:'disbanded'},
   {id:'s',name:'S',artistType:'solo',soloDebutDate:debutDate,relatedMemberIds:['m']}],
   members:[{id:'m',name:'M',groupId:'g',membershipHistory:[{groupId:'g',status:'current'}]}]});
 assert.equal(d.members[0].soloDebuts[0].date,debutDate);
 assert.equal(d.members[0].memberships[0].status,'last-known');
});

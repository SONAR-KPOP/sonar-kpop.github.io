import {test} from 'node:test';
import assert from 'node:assert/strict';
import {recentPollingEnabled,recentPollDelay,startRecentPolling} from '../src/recent-polling.js';
test('Cloudflare polling is limited to current content views',()=>{
 const base={category:'home',currentMonth:'2026-12'};
 assert.equal(recentPollingEnabled(base),true);
 for(const flag of ['directoryPage','groupsPage','analysisPage','recordsPage','birthdayPage'])assert.equal(recentPollingEnabled({...base,[flag]:true}),false);
 assert.equal(recentPollingEnabled({...base,category:'station'}),false);
 assert.equal(recentPollingEnabled({...base,archiveYear:'2025'}),false);
 assert.equal(recentPollingEnabled({...base,archiveMonth:'11'}),false);
 assert.equal(recentPollingEnabled({...base,archiveYear:'2026',archiveMonth:'12'}),true);
});
test('default one minute, recent activity 30s, idle slows and failures back off',()=>{
 const delay=(now,lastActivity=null,failures=0)=>recentPollDelay({now,startedAt:0,lastActivity,failures});
 assert.equal(delay(0),60000);
 assert.equal(delay(10000,5000),30000);
 assert.equal(delay(125000,5000),60000);
 assert.equal(delay(300000),120000);
 assert.equal(delay(900000),300000);
 assert.equal(delay(10000,5000,1),120000);
 assert.equal(delay(10000,5000,3),300000);
});
test('visibility, focus and activity do not cause duplicate requests',async()=>{
 const document=new EventTarget(),window=new EventTarget();document.visibilityState='visible';
 let time=0,seq=0,calls=0;const timers=new Map(),state={lastAttempt:null,failures:0};
 const stop=startRecentPolling({document,window,state,now:()=>time,refresh:async()=>{calls++;},setTimer:(fn,delay)=>{timers.set(++seq,{fn,at:time+delay});return seq;},clearTimer:id=>timers.delete(id)});
 const tick=async at=>{time=at;for(const [id,t] of [...timers])if(t.at<=at){timers.delete(id);await t.fn();}};
 await tick(0);assert.equal(calls,1);assert.equal([...timers.values()][0].at,60000);
 time=10000;window.dispatchEvent(new Event('pointerdown'));assert.equal([...timers.values()][0].at,30000);
 window.dispatchEvent(new Event('focus'));assert.equal(timers.size,1);
 await tick(30000);assert.equal(calls,2);
 document.visibilityState='hidden';document.dispatchEvent(new Event('visibilitychange'));assert.equal(timers.size,0);
 await tick(120000);assert.equal(calls,2);
 document.visibilityState='visible';document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'));assert.equal(timers.size,1);
 await tick(120000);assert.equal(calls,3);stop();assert.equal(timers.size,0);
});

// Public Cloudflare feed only. Static catalog and live snapshots have their own refresh policy.
export const MIN_POLL_MS=30000;
export function recentPollingEnabled({directoryPage,groupsPage,analysisPage,recordsPage,birthdayPage,category,archiveYear,archiveMonth,currentMonth}){
 if(directoryPage||groupsPage||analysisPage||recordsPage||birthdayPage||category==='station'||category==='birthdays')return false;
 if(archiveYear&&archiveYear!==currentMonth.slice(0,4))return false;
 if(archiveMonth&&archiveMonth!==currentMonth.slice(5,7))return false;
 return true;
}
export function recentPollDelay({now,startedAt,lastActivity,failures=0}){
 const idle=now-(lastActivity??startedAt);
 const normal=idle>=15*60000?300000:idle>=5*60000?120000:lastActivity!==null&&idle<120000?30000:60000;
 return Math.max(normal,failures?Math.min(300000,60000*2**Math.min(failures,3)):0);
}
export function startRecentPolling({state,document,window,refresh,now=Date.now,setTimer=setTimeout,clearTimer=clearTimeout}){
 let stopped=false,busy=false,timer=null,abort=null,lastActivity=null;
 const startedAt=now();
 const clear=()=>{if(timer!==null){clearTimer(timer);timer=null;}};
 const hidden=()=>document.visibilityState==='hidden';
 const schedule=(resume=false)=>{
  clear();
  if(stopped||busy||hidden())return;
  const t=now(),delay=recentPollDelay({now:t,startedAt,lastActivity,failures:state.failures});
  const interval=resume&&!state.failures?MIN_POLL_MS:delay;
  const wait=state.lastAttempt===null?0:Math.max(0,state.lastAttempt+interval-t);
  timer=setTimer(run,wait);
 };
 async function run(){
  timer=null;
  if(stopped||busy||hidden())return;
  busy=true;state.lastAttempt=now();abort=new AbortController();
  try{await refresh(abort.signal);if(!stopped)state.failures=0;}
  catch{if(!stopped&&!abort.signal.aborted)state.failures=Math.min(3,(state.failures||0)+1);}
  finally{busy=false;abort=null;schedule();}
 }
 const activity=()=>{if(stopped||hidden())return;const t=now();const previous=lastActivity;lastActivity=t;if(previous===null||t-previous>=1000)schedule();};
 const visibility=()=>{if(hidden()){clear();return;}schedule(true);};
 const focus=()=>{if(!hidden())schedule(true);};
 const events=['pointerdown','keydown','scroll','touchstart'];
 for(const event of events)window.addEventListener(event,activity,{passive:true,capture:true});
 document.addEventListener('visibilitychange',visibility);
 window.addEventListener('focus',focus);
 schedule(true);
 return()=>{stopped=true;clear();abort?.abort();for(const event of events)window.removeEventListener(event,activity,true);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('focus',focus);};
}

import rules from '../config/broadcast.json' with {type:'json'};
const variety=new RegExp(rules.varietyPattern,'i'),stage=new RegExp(rules.stagePattern,'i');
export function isMusicBroadcast(video){
 const title=video.title||'';
 if(!rules.channelIds.includes(video.channelId)||variety.test(title))return false;
 const firstLine=String(video.description||'').split(/\r?\n/,1)[0];
 const evidence=[title,video.programName||'',firstLine].join(' ');
 return stage.test(evidence);
}

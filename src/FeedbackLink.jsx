import React from 'react';
import {MessageSquare,ArrowUpRight} from 'lucide-react';
import settings from '../config/feedback.json';
import {localize,useLanguage} from './i18n';
const SONAR_INTAKE='sonar-feedback.sonar-websub-receiver.workers.dev';
export function feedbackUrl(value){
 try{
  const url=new URL(value);
  if(url.protocol!=='https:'||url.username||url.password)return null;
  if(url.hostname===SONAR_INTAKE&&url.pathname==='/'&&!url.port&&!url.search&&!url.hash)return url.href;
  if((url.hostname==='docs.google.com'&&url.pathname.startsWith('/forms/')&&url.pathname.endsWith('/viewform'))||url.hostname==='forms.gle')return url.href;
  return null;
 }catch{return null;}
}
export default function FeedbackLink({responseUrl=settings.responseUrl}={}){
 const language=useLanguage();
 const url=feedbackUrl(responseUrl);
 return localize(<div className="sidebar-feedback">{url?<a href={url} target="_blank" rel="noreferrer"><MessageSquare size={15}/><span>개선 의견 보내기</span><ArrowUpRight size={13}/></a>:<button type="button" disabled><MessageSquare size={15}/><span>개선 의견 · 준비 중</span></button>}<small>의견은 사이트에 공개되지 않습니다.</small></div>,language);
}

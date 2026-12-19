import {createContext,useContext,useEffect,useRef,useState} from 'react';

const AnalysisHistory=createContext(null);
export const AnalysisHistoryProvider=AnalysisHistory.Provider;
const historyKey='sonarAnalysis';

export function useAnalysisHistory(scope){
 const read=()=>globalThis.window?.history?.state?.[historyKey];
 const [values,setValues]=useState(()=>{
  const entry=read();
  return entry?.scope===scope?entry.values:{};
 });
 const saved=useRef(values);
 useEffect(()=>{
  const history=window.history;
  const restore=()=>{
   const entry=read();
   if(window.location.hash!==scope)return;
   saved.current=entry?.scope===scope?entry.values:{};
   setValues(saved.current);
  };
  history.replaceState({...history.state,[historyKey]:{scope,values:saved.current}},'');
  window.addEventListener('popstate',restore);
  return()=>window.removeEventListener('popstate',restore);
 },[scope]);
 useEffect(()=>{
  if(saved.current===values||window.location.hash!==scope)return;
  saved.current=values;
  window.history.pushState({...window.history.state,[historyKey]:{scope,values}},'');
 },[scope,values]);
 return {values,setValues};
}

export function useAnalysisChoice(key,initial){
 const history=useContext(AnalysisHistory);
 const [local,setLocal]=useState(initial);
 if(!history)return [local,setLocal];
 const defaultValue=()=>typeof initial==='function'?initial():initial;
 return [
  Object.hasOwn(history.values,key)?history.values[key]:local,
  update=>history.setValues(previous=>{
   const prior=Object.hasOwn(previous,key)?previous[key]:defaultValue();
   const next=typeof update==='function'?update(prior):update;
   return Object.is(prior,next)?previous:{...previous,[key]:next};
  }),
 ];
}

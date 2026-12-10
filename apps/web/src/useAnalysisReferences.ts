import {useEffect,useState} from 'react';
import type {OutcomeMaterial} from './WorkbenchOutcomes';
import {experimentReferences,type AnalysisReferences} from './innovationResearchLinks';

// The existing content endpoint checks the registered SHA before serving bytes.
// Only explicit experiment IDs in those source files become reading links.
export function useAnalysisReferences(pid:string,materials:OutcomeMaterial[]){
 const [state,setState]=useState<{pid:string;references:AnalysisReferences;loading:boolean;failed:number}>({pid,references:new Map(),loading:false,failed:0}),[refresh,setRefresh]=useState(0);
 const sources=materials.filter(m=>m.size_bytes<=2*1024*1024&&['application/json','text/markdown','text/plain','text/csv'].includes(m.media_type));
 const key=sources.map(m=>m.id+':'+m.sha256).sort().join(',');
 useEffect(()=>{
  const controller=new AbortController();let live=true;const queue=[...sources],references:AnalysisReferences=new Map();let failed=0;
  setState({pid,references:new Map(),loading:queue.length>0,failed:0});
  async function worker(){while(queue.length&&live&&!controller.signal.aborted){const source=queue.shift()!;try{
    const url=new URL(source.url,location.origin);if(url.origin!==location.origin||!url.pathname.startsWith('/api/'))throw Error('Invalid source URL');
    const response=await fetch(url,{signal:controller.signal,cache:'no-store'});if(!response.ok)throw Error('Source unavailable');
    const bytes=await response.arrayBuffer();if(bytes.byteLength>2*1024*1024)throw Error('Source too large');
    references.set(source.id,{sha256:source.sha256,experimentIds:experimentReferences(new TextDecoder().decode(bytes))});
   }catch{if(live)failed++;}}
  }
  const timeout=setTimeout(()=>controller.abort(),30000);
  void Promise.all([worker(),worker(),worker()]).then(()=>{clearTimeout(timeout);if(live)setState({pid,references,loading:false,failed:failed+queue.length});});
  return()=>{live=false;clearTimeout(timeout);controller.abort();};
 },[pid,key,refresh]);
 return {references:state.pid===pid?state.references:new Map() as AnalysisReferences,loading:state.pid===pid&&state.loading,failed:state.pid===pid?state.failed:0,retry:()=>setRefresh(v=>v+1)};
}

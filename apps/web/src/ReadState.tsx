import {useEffect,useRef,useState} from 'react';
import './read-state.css';

type RetryProps={onRetry:()=>void|Promise<unknown>;busy?:boolean;label?:string};

/** Read-only retry affordance. The caller owns fetching and its error state. */
export function ReadRetry({onRetry,busy=false,label='重新读取'}:RetryProps){
 const [pending,setPending]=useState(false),inFlight=useRef(false),mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 async function retry(){
  if(busy||inFlight.current)return;
  inFlight.current=true;setPending(true);
  try{await onRetry();}catch{/* The read owner retains and displays its failure. */}
  finally{inFlight.current=false;if(mounted.current)setPending(false);}
 }
 const waiting=busy||pending;
 return <button className="read-state-retry" type="button" disabled={waiting} aria-busy={waiting} onClick={()=>void retry()}>
  <svg className={waiting?'is-spinning':''} width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 7a7 7 0 0 1 11.5-1L20 9M4 15l2.4 3A7 7 0 0 0 18 17"/></svg>
  <span>{waiting?'正在重试…':label}</span>
 </button>;
}

type Props={state?:'loading'|'refreshing'|'error'|'empty';label:string;detail?:string;onRetry?:RetryProps['onRetry'];retryLabel?:string;busy?:boolean;compact?:boolean;className?:string};

/** Presentation only: never starts a read, invents progress or removes old data. */
export function ReadState({state='loading',label,detail,onRetry,retryLabel,busy=false,compact=false,className=''}:Props){
 const waiting=state==='loading'||state==='refreshing';
 return <div className={['read-state','read-state--'+state,compact?'read-state--compact':'',className].filter(Boolean).join(' ')} role={state==='error'?'alert':'status'}>
  <span className="read-state-symbol" aria-hidden="true"><svg className={waiting?'is-spinning':''} width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
   {waiting?<><circle cx="12" cy="12" r="8" className="read-state-track"/><path d="M12 4a8 8 0 0 1 8 8"/></>:state==='error'?<><circle cx="12" cy="12" r="8"/><path d="M12 7.5v5M12 16h.01"/></>:<><path d="M7 3h7l4 4v14H7zM14 3v5h4M10 12h5M10 16h5"/></>}
  </svg></span>
  <div className="read-state-copy"><p className="read-state-label">{label}</p>{detail&&detail!==label&&<p className="read-state-detail">{detail}</p>}</div>
  {onRetry&&<ReadRetry onRetry={onRetry} busy={busy||waiting} label={retryLabel}/>}
  {state==='loading'&&!compact&&<div className="read-state-skeleton" aria-hidden="true"><span/><span/><span/></div>}
 </div>;
}

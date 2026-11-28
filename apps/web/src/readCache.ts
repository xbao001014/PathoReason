// Page-session hints only: no conversation text is persisted to browser storage.
export function createReadCache({maxEntries=24,maxBytes=8*1024*1024,maxAge=10*60*1000,now=Date.now}={}){
 const entries=new Map<string,{value:unknown;bytes:number;at:number}>();let bytes=0,epoch=0;
 function remove(key:string){const old=entries.get(key);if(old){bytes-=old.bytes;entries.delete(key);}}
 function get<T>(key:string):T|undefined{const entry=entries.get(key);if(!entry)return;if(now()-entry.at>maxAge){remove(key);return;}entries.delete(key);entries.set(key,entry);return entry.value as T;}
 function set<T>(key:string,value:T,expectedEpoch=epoch){
  if(expectedEpoch!==epoch||maxEntries<1||maxBytes<1)return;
  const size=new TextEncoder().encode(JSON.stringify(value)).length;remove(key);if(size>maxBytes)return;
  while(entries.size>=maxEntries||bytes+size>maxBytes)remove(entries.keys().next().value!);
  entries.set(key,{value,bytes:size,at:now()});bytes+=size;
 }
 return {get,set,clear:()=>{epoch++;entries.clear();bytes=0;},get epoch(){return epoch;},get size(){return entries.size;},get bytes(){return bytes;}};
}

export const readSnapshots=createReadCache();
const catalogs=createReadCache({maxEntries:8,maxBytes:512*1024,maxAge:60000});
const pending=new Map<string,{epoch:number;promise:Promise<unknown>}>();
export function invalidateReadCaches(){readSnapshots.clear();catalogs.clear();pending.clear();}
export async function readCatalog<T>(key:string,load:()=>Promise<T>):Promise<T>{
 const old=catalogs.get<T>(key);if(old!==undefined)return old;
 const epoch=catalogs.epoch,existing=pending.get(key);if(existing?.epoch===epoch)return existing.promise as Promise<T>;
 const promise=load().then(value=>{catalogs.set(key,value,epoch);return value;}).finally(()=>{if(pending.get(key)?.promise===promise)pending.delete(key);});
 pending.set(key,{epoch,promise});return promise;
}
export const projectReadKey=(pid:string,suffix:string)=>'project:'+pid+':'+suffix;

// Polls share the current read. An explicit invalidation waits for it, then reads once more.
export function createReadGate<T>(read:()=>Promise<T>){
 let pending:Promise<T>|undefined;
 function poll():Promise<T>{
  if(!pending){const next=read().finally(()=>{if(pending===next)pending=undefined;});pending=next;}
  return pending;
 }
 async function request():Promise<T>{if(pending){try{await pending;}catch{}}return poll();}
 return {poll,request};
}

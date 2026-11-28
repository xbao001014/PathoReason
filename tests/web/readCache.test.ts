import assert from 'node:assert/strict';
import test from 'node:test';
import {createReadCache,readCatalog,invalidateReadCaches,createReadGate} from '../../apps/web/src/readCache.ts';

test('bounded snapshots evict the least recently used entry and expire',()=>{
 let now=0;const c=createReadCache({maxEntries:2,maxBytes:100,maxAge:10,now:()=>now});
 c.set('a',{text:'a'});c.set('b',{text:'b'});assert.deepEqual(c.get('a'),{text:'a'});c.set('c',{text:'c'});
 assert.equal(c.get('b'),undefined);assert.equal(c.size,2);now=11;assert.equal(c.get('a'),undefined);
 c.set('huge','x'.repeat(101));assert.equal(c.get('huge'),undefined);assert.ok(c.bytes<=100);
});
test('an invalidation prevents an older response from restoring deleted data',()=>{
 const c=createReadCache();const epoch=c.epoch;c.set('project:A',{title:'old'});c.clear();c.set('project:A',{title:'late'},epoch);
 assert.equal(c.get('project:A'),undefined);assert.equal(c.bytes,0);
});
test('zero-sized caches do not store or loop',()=>{const c=createReadCache({maxEntries:0});c.set('x',1);assert.equal(c.size,0);});
test('catalog reads share one request, cache success, and recover after failure or invalidation',async()=>{
 invalidateReadCaches();let calls=0,release:(value:object)=>void=()=>{};
 const load=()=>{calls++;return new Promise<object>(r=>{release=r;});};
 const a=readCatalog('test-catalog',load),b=readCatalog('test-catalog',load);assert.equal(calls,1);release({revision:1});
 assert.deepEqual(await a,await b);assert.deepEqual(await readCatalog('test-catalog',load),{revision:1});assert.equal(calls,1);
 invalidateReadCaches();await assert.rejects(readCatalog('failure',async()=>{throw Error('offline');}));
 assert.equal(await readCatalog('failure',async()=>2),2);
});

test('slow polls cannot build a backlog, while explicit refreshes get a subsequent snapshot',async()=>{
 let active=0,max=0,calls=0;const releases:Array<(value:number)=>void>=[];
 const gate=createReadGate(async()=>{calls++;active++;max=Math.max(max,active);const value=await new Promise<number>(r=>releases.push(r));active--;return value;});
 const first=gate.poll();const timers=Array.from({length:50},()=>gate.poll());
 const explicit=Array.from({length:20},()=>gate.request());assert.equal(calls,1);
 releases.shift()!(1);assert.equal(await first,1);assert.deepEqual(await Promise.all(timers),Array(50).fill(1));
 assert.equal(calls,2);releases.shift()!(2);assert.deepEqual(await Promise.all(explicit),Array(20).fill(2));assert.equal(max,1);
 let attempts=0;const failing=createReadGate(async()=>{if(++attempts===1)throw Error('offline');return 3;});
 await assert.rejects(failing.poll(),/offline/);assert.equal(await failing.request(),3);
});

import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const out=join(mkdtempSync(join(tmpdir(),'paper-digest-')),'digest.mjs');
execFileSync(resolve('apps/web/node_modules/.bin/esbuild'),['apps/web/src/fileDigest.ts','--format=esm','--outfile='+out],{stdio:'pipe'});
const {sha256Fallback,fileDigest}=await import(pathToFileURL(out));
for(const size of [0,1,3,55,56,63,64,65,1000000,20*1024*1024]){
 const bytes=Uint8Array.from({length:size},(_,i)=>(i*31+i%7)%256),expected=createHash('sha256').update(bytes).digest('hex');
 assert.equal(sha256Fallback(bytes),expected);assert.equal(await fileDigest(bytes.buffer),expected);
}
console.log('10 SHA-256 boundary/binary vectors match Node crypto, including the maximum upload size');

import assert from 'node:assert/strict';
import test from 'node:test';
import {formatBeijingTime} from '../../apps/web/src/beijingTime.ts';

test('recorded UTC and equivalent explicit offsets produce the same Beijing instant',()=>{
 for(const value of ['2026-11-28T01:02:03.456Z','2026-11-28T09:02:03+08:00','2026-11-27T20:02:03-05:00']){
  assert.equal(formatBeijingTime(value),'2026-11-28 09:02:03');
 }
});
test('midnight, year rollover and leap days retain full dates and seconds',()=>{
 assert.equal(formatBeijingTime('2026-12-31T16:00:00Z'),'2027-01-01 00:00:00');
 assert.equal(formatBeijingTime('2024-02-29T15:59:59Z'),'2024-02-29 23:59:59');
});
test('missing, ambiguous or invalid evidence is never replaced with a guessed instant',()=>{
 for(const value of [null,undefined,'','invalid','2026-11-28','2026-11-28T01:02:03','2026-02-30T01:00:00Z','2026-13-01T01:00:00Z','2026-11-28T24:00:00Z','2026-11-28T01:60:00Z','2026-11-28T01:00:00+99:00'])assert.equal(formatBeijingTime(value),null);
});

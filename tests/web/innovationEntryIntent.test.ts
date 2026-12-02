import assert from 'node:assert/strict';
import {innovationEntryIntent} from '../../apps/web/src/innovationEntryIntent.ts';
assert.deepEqual(innovationEntryIntent('开启自主研究'),{mode:'autonomous',preferences:''});
assert.deepEqual(innovationEntryIntent('开始自主研究，优先稳定性'),{mode:'autonomous',preferences:'优先稳定性'});
assert.deepEqual(innovationEntryIntent('逐个想法尝试'),{mode:'guided',preferences:''});
assert.deepEqual(innovationEntryIntent('逐个尝试：保留当前划分'),{mode:'guided',preferences:'保留当前划分'});
for(const text of ['自主研究？','开启自主研究？','逐个尝试？','继续','我想了解自主研究是什么意思','不要开启自主研究','逐个尝试还是自主研究更好？','基线完成后可以自主研究吗'])assert.equal(innovationEntryIntent(text),null);
console.log('innovation entry intents: passed');

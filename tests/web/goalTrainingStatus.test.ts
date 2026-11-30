import assert from 'node:assert/strict';
import test from 'node:test';
import {trainingWaitPresentation} from '../../apps/web/src/goalTrainingStatus.ts';

const waiting={state:'waiting',wait_for:{kind:'training_run',run_id:'train_current'}};

test('a training wait shares the current running job summary',()=>{
 for(const status of ['queued','running','waiting_resource','stopping']){
  const value=trainingWaitPresentation(waiting,{status,runId:'train_current'});
  assert.equal(value.mergeWithTraining,true);
  assert.equal(value.label,'Agent 等待训练结果');
 }
});

test('other or unknown run identities retain the Agent status',()=>{
 for(const runId of [null,'train_other']){
  assert.equal(trainingWaitPresentation(waiting,{status:'running',runId}).mergeWithTraining,false);
 }
 assert.equal(trainingWaitPresentation({state:'waiting',wait_for:{kind:'training_run'}},{status:'running',runId:'train_current'}).mergeWithTraining,false);
});

test('a replacement run with the same status is not confused with the old run',()=>{
 assert.equal(trainingWaitPresentation(waiting,{status:'running',runId:'train_current'}).mergeWithTraining,true);
 assert.equal(trainingWaitPresentation(waiting,{status:'running',runId:'train_replacement'}).mergeWithTraining,false);
});

test('completed and failed jobs retain the separate Agent continuation state',()=>{
 for(const status of ['completed','failed','stopped','cancelled','budget_exhausted']){
  const value=trainingWaitPresentation(waiting,{status,runId:'train_current'});
  assert.equal(value.mergeWithTraining,false);
  assert.equal(value.label,'Agent 待接续');
 }
});

test('pause, blockers, user decisions and active Agent work stay visible',()=>{
 for(const state of ['paused','blocked','waiting_input','budget_exhausted','cancelled','active']){
  const value=trainingWaitPresentation({...waiting,state},{status:'running',runId:'train_current'});
  assert.equal(value.mergeWithTraining,false);
  assert.equal(value.label,undefined);
 }
});

test('non-training waits and conversations without goals are not merged',()=>{
 assert.equal(trainingWaitPresentation({state:'waiting',wait_for:{kind:'business_run',run_id:'train_current'}},{status:'running',runId:'train_current'}).mergeWithTraining,false);
 assert.equal(trainingWaitPresentation(null,{status:'running',runId:'train_current'}).mergeWithTraining,false);
});

/** Present a goal's wait separately from the job that it is waiting for. */
export type TrainingSummary = {status:string;runId:string|null};
type WaitingGoal = {state:string;wait_for?:Record<string,unknown>|null};

const executing = new Set(['queued','running','waiting_resource','stopping']);
const terminal = new Set(['completed','failed','stopped','cancelled','budget_exhausted']);

export function trainingWaitPresentation(goal:WaitingGoal|null,training:TrainingSummary){
 const waitingForTraining=goal?.state==='waiting'&&goal.wait_for?.kind==='training_run';
 const sameRun=waitingForTraining&&Boolean(training.runId)&&goal.wait_for?.run_id===training.runId;
 return {
  mergeWithTraining:Boolean(sameRun&&executing.has(training.status)),
  label:waitingForTraining?(sameRun&&terminal.has(training.status)?'Agent 待接续':'Agent 等待训练结果'):undefined,
  description:waitingForTraining?(sameRun&&terminal.has(training.status)?'本轮训练已结束，Agent 待处理执行回执。':'Agent 正在等待本轮训练结果，训练由后台执行。'):undefined,
 };
}

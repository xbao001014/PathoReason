/** Author-facing descriptions of the existing five review gates. */
export const manuscriptDecisions:Record<string,{question:string;scope:string;next:string;approve:string;revise:string}>= {
 blueprint:{question:'是否按这版论文主线和图表计划起草？',scope:'本次确认写作方向、主张边界和图表安排。',next:'确认后进入初稿准备：补齐文献，按图件设计流程继续正文与图件。',approve:'确认方案，进入初稿准备',revise:'提交修改意见，重做方案'},
 draft:{question:'这版正文与图件是否可以进入审稿？',scope:'本次审阅当前初稿、引用和实际图件。',next:'确认后，Agent 检查本版完整性并开展审稿。',approve:'确认初稿，进入审稿',revise:'提交修改意见，重写初稿'},
 review:{question:'这些审稿意见应如何处理？',scope:'逐条决定接受、调整、不采纳或暂缓；检查后统一提交。',next:'提交后，Agent 根据你的逐条裁定准备修订稿。',approve:'提交裁定，修订稿件',revise:'退回当前审稿材料'},
 scientific:{question:'是否确认这版科学内容并允许冻结排版？',scope:'本次确认对应版本的修订稿与核验材料。',next:'确认后冻结本版科学内容，进入排版与交付检查。',approve:'确认科学内容，进入排版',revise:'提交修改意见，修订内容'},
 delivery:{question:'是否确认接收这版交付文件？',scope:'本次审阅 PDF、源包、图表和交付清单。',next:'确认后登记最终交付；投稿与对外发布仍需另行授权。',approve:'确认交付文件',revise:'提交修改意见，更新交付'},
};

/** Question order is bound to the immutable review packet by expected_revision. */
export function authorFeedback(questions:string[],answers:Record<number,string>,comment:string){
 const responses=questions.flatMap((_,index)=>answers[index]?.trim()?[`${index+1}. ${answers[index].trim()}`]:[]);
 return [responses.length?'作者逐项答复：\n'+responses.join('\n'):null,comment.trim()?`${responses.length?'补充意见：\n':''}${comment.trim()}`:null].filter(Boolean).join('\n\n');
}

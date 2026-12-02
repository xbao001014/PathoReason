/** Exact handoff commands only; mentioning a mode in prose is not consent. */
export function innovationEntryIntent(text:string):{mode:'guided'|'autonomous';preferences:string}|null {
 const value=text.trim();
 if(/[？?]$/.test(value))return null;
 const automatic=/^(?:开启|开始)?自主研究(?:[，,:：]\s*([^\n]{1,4000}))?[。！!？?]?$/.exec(value);
 if(automatic)return {mode:'autonomous',preferences:automatic[1]?.trim()||''};
 const guided=/^(?:逐个想法尝试|逐个尝试|一个想法一个想法尝试)(?:[，,:：]\s*([^\n]{1,4000}))?[。！!？?]?$/.exec(value);
 return guided?{mode:'guided',preferences:guided[1]?.trim()||''}:null;
}

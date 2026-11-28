import {formatBeijingTime} from './beijingTime';
import './timeEvidence.css';

export function TimeEvidence({value,label}:{value:string|null|undefined;label:string}){
 const formatted=formatBeijingTime(value);
 return <span className="time-evidence">{formatted?<><span>{label}：</span><time dateTime={value??undefined} title="北京时间（UTC+8）">{formatted}</time><span className="time-evidence-zone">北京时间</span></>:<span>{label}时间未记录</span>}</span>;
}

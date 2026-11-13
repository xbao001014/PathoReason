/** Error bodies from a proxy/runtime may be plain text or HTML. */
export async function apiResponse<T>(response:Response):Promise<T>{
 const text=await response.text();
 let body:unknown;
 try{body=text?JSON.parse(text):null;}catch{
  if(!response.ok)throw new Error(`服务请求失败（HTTP ${response.status}），请稍后重试或核对服务状态。`);
  throw new Error('服务返回了无法解析的响应，请核对服务状态。');
 }
 if(!response.ok){
  const data=body as {detail?:unknown;message?:unknown}|null;
  throw new Error(typeof data?.message==='string'?data.message:typeof data?.detail==='string'?data.detail:`服务请求失败（HTTP ${response.status}）。`);
 }
 return body as T;
}

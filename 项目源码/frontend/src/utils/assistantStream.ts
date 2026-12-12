import type { MaterialUpdate } from './assistantMaterials'
export interface StreamEvent extends MaterialUpdate {type:string;text?:string;message?:string;evidence_ids?:string[];first_text_ms?:number;total_ms?:number}
export async function readEvents(response:Response,onEvent:(event:StreamEvent)=>void){
 if(!response.body)throw new Error('浏览器未提供流式响应，请重试。')
 const reader=response.body.getReader(),decoder=new TextDecoder();let buffer=''
 try{
  while(true){const {value,done}=await reader.read();buffer+=decoder.decode(value,{stream:!done});const lines=buffer.split('\n');buffer=lines.pop()||'';for(const line of lines){if(line.trim())onEvent(JSON.parse(line))}if(done)break}
  if(buffer.trim())onEvent(JSON.parse(buffer))
 }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
export function latencySummary(values:number[]){
 const sorted=values.filter(v=>Number.isFinite(v)&&v>=0).sort((a,b)=>a-b)
 if(!sorted.length)return null
 return {count:sorted.length,p50:sorted[Math.ceil(sorted.length*.5)-1]!,p95:sorted[Math.ceil(sorted.length*.95)-1]!}
}
export function readableAnswer(text:string,evidenceIds:string[]){
 return text.replace(/\[(E[^\]\s]+)\]/g,(_marker,id:string)=>{const i=evidenceIds.indexOf(id);return i<0?'[引用待核查]':`[依据${i+1}]`}).replace(/\[E[^\]]*$/,'')
}

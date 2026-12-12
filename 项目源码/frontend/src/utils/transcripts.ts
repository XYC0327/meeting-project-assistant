export interface TranscriptSegment {id:string;speaker_id:string|null;start_ms:number;end_ms:number;text:string;source_ids?:string[]}
// Keep the original ASR IDs even when several adjacent sentences share one editor.
export function mergeTranscriptTurns(segments:TranscriptSegment[]):TranscriptSegment[]{
 const result:TranscriptSegment[]=[]
 for(const segment of segments){
  const ids=segment.source_ids?.length?[...segment.source_ids]:[segment.id]
  const last=result[result.length-1]
  if(last&&segment.speaker_id!==null&&last.speaker_id===segment.speaker_id){
   last.text+=segment.text;last.end_ms=Math.max(last.end_ms,segment.end_ms);last.source_ids!.push(...ids)
  }else result.push({...segment,source_ids:ids})
 }
 return result
}
export const speakerLabel=(id:string|null,names:Record<string,string>)=>id===null?'发言人待确认':names[id]?.trim()||`发言人${id}`
export const renderTranscript=(segments:TranscriptSegment[],names:Record<string,string>)=>segments.map(s=>`${speakerLabel(s.speaker_id,names)}：${s.text.trim()}`).join('\n')
export const completeTranscript=(segments:TranscriptSegment[],text:string)=>!!segments.length&&segments.map(s=>s.text).join('').replace(/\s/g,'')===text.replace(/\s/g,'')
export const participantNames=(existing:string[],names:Record<string,string>)=>[...new Set([...existing,...Object.values(names)].map(v=>v.trim()).filter(Boolean))]

export type TranscriptPhase='idle'|'speaking'|'recognizing'|'partial'|'final'|'ambient'|'failed'
export interface InputEvent {type:string;id?:string;text?:string;confirmed?:string;stash?:string;message?:string;invalid?:boolean}
/** A late final for an earlier turn must not replace the subtitles of the new turn. */
export class LiveTranscript {
 id:string|null=null
 phase:TranscriptPhase='idle'
 confirmed=''
 tentative=''
 detail=''
 reset(){this.id=null;this.phase='idle';this.confirmed='';this.tentative='';this.detail=''}
 accept(event:InputEvent){
  if(event.type==='speech.started'){
   this.id=event.id||null;this.phase='speaking';this.confirmed='';this.tentative='';this.detail='';return
  }
  if(this.id&&event.id&&event.id!==this.id)return
  if(event.id)this.id=event.id
  if(event.type==='speech.stopped'){
   if(event.invalid){this.phase='ambient';this.detail='这段声音未被作为有效提问，请说一个完整问题。'}
   else if(this.phase!=='final')this.phase='recognizing'
  }
  if(event.type==='user.partial'){
   this.confirmed=event.confirmed??event.text??'';this.tentative=event.stash||'';this.phase='partial';this.detail='浅色文字仍在识别，可能修正。'
  }
  if(event.type==='user.final'){
   this.confirmed=event.text||'';this.tentative='';this.phase=this.confirmed.trim()?'final':'failed';this.detail=this.confirmed.trim()?'本句已识别，正在用于本次对话。':'没有识别到有效文字，请再说一次。'
  }
  if(event.type==='user.failed'){this.phase='failed';this.tentative='';this.detail=event.message||'这句话未能转写，请再说一次。'}
 }
 ambient(event:InputEvent){
  // Ambient events have independent IDs and do not become user questions.
  if(['speaking','recognizing','partial'].includes(this.phase))return
  this.id=null;this.phase='ambient';this.confirmed=event.text||'';this.tentative=event.stash||'';this.detail='检测到声音，但服务未将其作为提问；请说一个完整问题。'
 }
}
export function inputHealth(now:number,started:number,lastPacket:number,lastSound:number,lastServer:number){
 if(now-started<3000)return '麦克风已连接，正在采集音频。'
 if(!lastPacket||now-lastPacket>3000)return '暂未收到麦克风音频，请检查输入设备或恢复浏览器音频。'
 if(!lastServer||now-lastServer>4000)return '本机正在采集，尚未收到后端音频确认，请检查网络。'
 if(!lastSound||now-lastSound>5000)return '音频传输正常，暂未检测到明显声音。请靠近麦克风或检查输入音量。'
 return '本机检测到声音，后端正在接收音频；识别文字将在下方显示。'
}

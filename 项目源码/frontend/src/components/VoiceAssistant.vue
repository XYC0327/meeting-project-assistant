<script setup lang="ts">
import {ref,computed,onMounted,onUnmounted,nextTick,reactive} from 'vue'
import {ElMessageBox} from 'element-plus'
import {get} from '../api/client'
import {readEvents,latencySummary,readableAnswer} from '../utils/assistantStream'
import {voiceControlIntent} from '../utils/voiceControl'
import {VoicePlayer} from '../utils/voiceAudio'
import {LiveTranscript,inputHealth} from '../utils/liveTranscript'
import {mergeMaterials,type MaterialEvidence as Evidence,type MaterialUpdate} from '../utils/assistantMaterials'
import type {Segment} from '../api/types'
import EvidencePanel from './EvidencePanel.vue'
import {userMessage} from '../utils/userMessage'

type MeetingOption={id:string;title:string;meeting_time:string|null;revision:number;stale:boolean}
type Snapshot={token:string;scope:{kind:'meeting'|'project';id:string;title:string;version:number};facts:{kind:string;content:string;edited:boolean|null}[];evidence:Evidence[];sources:{id:string;segments:Segment[]}[];realtime_available:boolean;max_session_seconds:number;meetings:MeetingOption[];overview_too_large?:boolean}
type Message={id:string;role:'user'|'assistant';text:string;complete:boolean;interrupted?:boolean;failed?:boolean;limited?:boolean;evidenceIds:string[]}
type VoiceEvent=MaterialUpdate&{type:string;id?:string;response_id?:string;text?:string;data?:string;ids?:string[];message?:string;cancelled?:boolean;invalid?:boolean;confirmed?:string;stash?:string;frames?:number;final?:boolean;limited?:boolean}
const props=defineProps<{kind:'meeting'|'project';scopeId:string}>(),emit=defineEmits<{close:[]}>()
const snapshot=ref<Snapshot|null>(null),loading=ref(true),error=ref(''),question=ref(''),messages=ref<Message[]>([]),asking=ref(false),voiceState=ref<'off'|'connecting'|'listening'|'thinking'|'speaking'>('off'),notice=ref(''),chat=ref<HTMLElement|null>(null),evidenceOpen=ref(false),chosenEvidence=ref<Evidence|null>(null)
const diagnostics=ref(false)
async function refreshMaterials(){if(messages.value.length){try{await ElMessageBox.confirm('更新资料将清空本次问答记录，是否继续？','更新问答资料',{confirmButtonText:'更新资料',cancelButtonText:'保留当前问答'})}catch{return}}await loadScope()}
const allMeetings='__project__'
const projectMeetings=ref<MeetingOption[]>([]),selectedMeeting=ref(allMeetings),evidenceLoading=ref(false)
let scopeRequest=0
const voiceActive=computed(()=>voiceState.value!=='off'),textLatency=ref<number|null>(null),voiceLatencies=ref<number[]>([]),stats=computed(()=>latencySummary(voiceLatencies.value)),missingReferences=ref(false)
const live=reactive(new LiveTranscript()),micLevel=ref(0),micName=ref(''),serverFrames=ref(0),inputNow=ref(0),inputStarted=ref(0),lastPacket=ref(0),lastSound=ref(0),lastServer=ref(0),deviceWarning=ref('')
const health=computed(()=>inputHealth(inputNow.value,inputStarted.value,lastPacket.value,lastSound.value,lastServer.value))
const waitingForTranscript=computed(()=>voiceActive.value&&voiceState.value!=='connecting'&&live.phase==='idle'&&inputNow.value-inputStarted.value>8000&&lastSound.value>inputNow.value-5000)
const subtitleLabels={idle:'等待你说话',speaking:'听到你说话，正在识别',recognizing:'正在识别刚才的话',partial:'实时转写中',final:'最近一句已识别',ambient:'这段声音未作为提问',failed:'本句识别未完成'}
let inputTimer:ReturnType<typeof setInterval>|undefined
const labels={off:'语音未开启',connecting:'正在准备语音，请稍候',listening:'正在聆听，可以继续说',thinking:'正在理解问题',speaking:'正在回答，可开口打断'}
let abort:AbortController|null=null,socket:WebSocket|null=null,media:MediaStream|null=null,audioContext:AudioContext|null=null,player:VoicePlayer|null=null,capture:AudioWorkletNode|null=null,micSource:MediaStreamAudioSourceNode|null=null,mute:GainNode|null=null,epoch=0,timer:ReturnType<typeof setTimeout>|undefined,readyTimer:ReturnType<typeof setTimeout>|undefined,turnEnded=0
const blocked=new Set<string>(),audioSeen=new Set<string>();let latestEvidence:string[]=[],currentResponse='',voiceSession=0
const voiceMessageId=(id:string)=>`voice-${voiceSession}:${id}`
function scroll(){void nextTick(()=>{if(chat.value)chat.value.scrollTop=chat.value.scrollHeight})}
function message(id:string,role:'user'|'assistant'){
 let m=messages.value.find(m=>m.id===id);if(!m){m={id,role,text:'',complete:false,evidenceIds:role==='assistant'?[...latestEvidence]:[]};messages.value.push(m);m=messages.value[messages.value.length-1]!}return m
}
function markInterrupted(id?:string){const last=id?messages.value.find(m=>m.id===voiceMessageId(id)&&m.role==='assistant'):[...messages.value].reverse().find(m=>m.role==='assistant');if(last&&(!last.complete||player?.playing)){last.interrupted=true;last.complete=false}}
function interrupt(){
 if(currentResponse)blocked.add(currentResponse);markInterrupted(currentResponse||undefined);player?.stop();latestEvidence=[]
 if(socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify({type:'interrupt'}))
 if(voiceActive.value)voiceState.value='listening'
}
function stopText(){abort?.abort();abort=null;if(asking.value)markInterrupted();asking.value=false}
function stopVoice(){
 if(['speaking','recognizing','partial'].includes(live.phase)){live.phase='failed';live.detail='语音已结束，本句尚未识别完成，暂存文字仅供核查。';const m=messages.value.find(m=>m.id===voiceMessageId(live.id||''));if(m){m.failed=true;m.complete=false}}
 if(currentResponse&&(player?.playing||voiceState.value==='thinking'||voiceState.value==='speaking'))markInterrupted(currentResponse)
 epoch++;clearTimeout(timer);clearTimeout(readyTimer);clearInterval(inputTimer);micLevel.value=0;serverFrames.value=0;deviceWarning.value='';const old=socket;socket=null
 if(old){old.onclose=null;old.onmessage=null;if(old.readyState===WebSocket.OPEN)old.send(JSON.stringify({type:'end'}));old.close()}
 capture?.disconnect();capture=null;micSource?.disconnect();micSource=null;mute?.disconnect();mute=null
 media?.getTracks().forEach(t=>t.stop());media=null;player?.stop();player=null
 const oldContext=audioContext;audioContext=null;if(oldContext)void oldContext.close().catch(()=>{})
 voiceState.value='off';blocked.clear();audioSeen.clear();latestEvidence=[];currentResponse='';turnEnded=0
}
function cleanup(){stopText();stopVoice()}
function close(done:()=>void){cleanup();done();emit('close')}
function evidenceLabel(id:string){const e=snapshot.value?.evidence.find(e=>e.id===id);return e?(e.label||(e.source_kind==='meeting_metadata'?'已保存参会名单':'原文片段'))+(props.kind==='project'?' · '+e.meeting_title:''):'依据待核查'}
function acceptMaterials(update:MaterialUpdate){if(snapshot.value)Object.assign(snapshot.value,mergeMaterials(snapshot.value,update))}
async function showEvidence(id:string){
 const saved=snapshot.value,item=saved?.evidence.find(e=>e.id===id),request=scopeRequest
 if(!saved||!item||evidenceLoading.value)return
 evidenceLoading.value=true
 try{
  if(!saved.sources.some(s=>s.id===item.source_id)){
   const result=await get<{evidence:Evidence;sources:Snapshot['sources']}>(`/v1/assistant/evidence?kind=${saved.scope.kind}&scope_id=${encodeURIComponent(saved.scope.id)}&token=${encodeURIComponent(saved.token)}&evidence_id=${encodeURIComponent(id)}`)
   if(request!==scopeRequest)return
   acceptMaterials({evidence:[result.evidence],sources:result.sources})
  }
  chosenEvidence.value=item;evidenceOpen.value=true
 }catch(e){if(request===scopeRequest)error.value=userMessage((e as Error).message)}finally{if(request===scopeRequest)evidenceLoading.value=false}
}
const evidenceSegments=computed(()=>snapshot.value?.sources.find(s=>s.id===chosenEvidence.value?.source_id)?.segments||[])
async function sendQuestion(){
 if(asking.value||!snapshot.value||snapshot.value.overview_too_large||!question.value.trim())return
 if(voiceActive.value){error.value='请先结束语音对话，再使用文字问答，避免两段会话混淆。';return}
 const q=question.value.trim(),id=crypto.randomUUID(),answerId=crypto.randomUUID(),saved=snapshot.value
 const history=messages.value.filter(m=>m.complete&&!m.failed&&!m.interrupted).slice(-6).map(m=>({role:m.role,content:m.text.slice(0,4000)}))
 messages.value.push({id,role:'user',text:q,complete:true,evidenceIds:[]});const reply=message(answerId,'assistant')
 asking.value=true;error.value='';missingReferences.value=false;scroll();const controller=new AbortController();abort=controller
 const deadline=setTimeout(()=>controller.abort(),120000);let completed=false
 try{
  const response=await fetch('/api/v1/assistant/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:saved.scope.kind,scope_id:saved.scope.id,token:saved.token,question:q,history}),signal:controller.signal})
  if(!response.ok){const data=await response.json().catch(()=>null);throw new Error(data?.message||'问答暂时不可用，请稍后重试。')}
  question.value=''
  await readEvents(response,event=>{
   if(event.type==='materials'){acceptMaterials(event);if(event.coverage)notice.value=event.coverage.mode==='overview'?'根据项目概览和当前已确认任务回答。':event.coverage.more_available?'已查阅与问题相关的会议片段和任务记录；可指定会议继续核查。':'已查阅本次范围内保存的会议资料。'}
   if(event.type==='delta'){reply.text+=event.text||'';scroll()}
   if(event.type==='error')throw new Error(event.message||'回答未完成')
   if(event.type==='done'){reply.complete=true;reply.evidenceIds=event.evidence_ids||[];textLatency.value=event.first_text_ms??null;completed=true;missingReferences.value=!reply.evidenceIds.length}
  })
  if(!completed)throw new Error('连接中断，回答尚未完整生成，请重试。')
 }catch(e){
  reply.failed=true;if(controller.signal.aborted){reply.interrupted=true;notice.value='已停止文字回答；部分内容不作为完整回答使用。'}else error.value=userMessage((e as Error).message)
  if(abort===controller&&!question.value)question.value=q
 }finally{clearTimeout(deadline);if(abort===controller){abort=null;asking.value=false}scroll()}
}
async function captureMicrophone(expected:number){
 if(!media||!audioContext||expected!==epoch)return
 await audioContext.audioWorklet.addModule('/pcm-capture.js')
 if(!media||!audioContext||expected!==epoch)return
 capture=new AudioWorkletNode(audioContext,'pcm-capture');micSource=audioContext.createMediaStreamSource(media);mute=audioContext.createGain();mute.gain.value=0
 capture.port.onmessage=event=>{
  if(expected!==epoch||socket?.readyState!==WebSocket.OPEN)return
  if(socket.bufferedAmount>128000){error.value='网络拥堵，语音已结束。请检查网络后重新开始。';stopVoice();return}
  const packet=event.data,bytes=new Uint8Array(packet.pcm??packet);lastPacket.value=performance.now();const rms=Number(packet.rms)||0;micLevel.value=Math.min(1,rms*8);if(rms>.008)lastSound.value=lastPacket.value;socket.send(JSON.stringify({type:'audio',data:btoa(String.fromCharCode(...bytes))}))
 }
 micSource.connect(capture);capture.connect(mute);mute.connect(audioContext.destination)
 inputStarted.value=performance.now();inputNow.value=inputStarted.value;clearInterval(inputTimer);inputTimer=setInterval(()=>{inputNow.value=performance.now();if(audioContext?.state==='suspended')deviceWarning.value='浏览器已暂停音频，请点击恢复收音。'},500);voiceState.value='listening'
}
async function resumeAudio(){try{await audioContext?.resume();deviceWarning.value=''}catch{deviceWarning.value='无法恢复音频，请结束后重新开启语音。'}}
function receive(event:VoiceEvent){
 if(event.type==='materials')acceptMaterials(event)
 if(event.type==='input.received'){serverFrames.value=event.frames||0;lastServer.value=performance.now()}
 if(['speech.started','speech.stopped','user.partial','user.final','user.failed'].includes(event.type))live.accept(event)
 if(event.type==='user.ambient')live.ambient(event)
 if(event.type==='user.failed'){const m=messages.value.find(m=>m.id===voiceMessageId(event.id||''));if(m){m.failed=true;m.complete=false}}
 if(event.type==='ready'){clearTimeout(readyTimer);void captureMicrophone(epoch).catch(()=>{error.value='麦克风音频初始化失败，请检查浏览器设备设置后重试。';stopVoice()})}
 if(event.type==='speech.started'){if(currentResponse)blocked.add(currentResponse);if(player?.playing)markInterrupted(currentResponse||undefined);player?.stop();latestEvidence=[];voiceState.value='listening';missingReferences.value=false}
 if(event.type==='speech.stopped'){if(!event.invalid){turnEnded=performance.now();voiceState.value='thinking'}}
 if(event.type==='user.partial'||event.type==='user.final'){if(event.id){const m=message(voiceMessageId(event.id),'user');m.text=event.text||'';m.complete=event.type==='user.final';scroll()}}
 if((event.type==='user.final'||(event.type==='user.ambient'&&event.final))&&event.text){const intent=voiceControlIntent(event.text);if(intent==='end'){stopVoice();notice.value='语音已结束，麦克风已关闭。';return}if(intent==='interrupt'){interrupt();notice.value='已停止播报，仍可继续提问。';return}}
 if(event.type==='answer.limited'){const m=message(voiceMessageId(event.id||currentResponse),'assistant');if(event.text!==undefined)m.text=event.text;m.limited=true;m.complete=false;player?.stop();if(event.id)blocked.add(event.id);voiceState.value='listening';notice.value=event.message||'已停止过长回答，可追问展开。'}
 if(event.type==='answer.started'){currentResponse=event.id||'';voiceState.value='thinking'}
 if(event.type==='answer.delta'&&event.id&&!blocked.has(event.id)){message(voiceMessageId(event.id),'assistant').text+=event.text||'';scroll()}
 if(event.type==='audio'&&event.response_id&&!blocked.has(event.response_id)&&event.data){
  try{const queued=player?.play(event.data);voiceState.value='speaking';if(!audioSeen.has(event.response_id)&&queued!==undefined){audioSeen.add(event.response_id);if(turnEnded){voiceLatencies.value=[...voiceLatencies.value,Math.round(performance.now()-turnEnded+queued)].slice(-30);turnEnded=0}}}catch(e){error.value=userMessage((e as Error).message);interrupt()}
 }
 if(event.type==='interrupted'){if(event.response_id)blocked.add(event.response_id);markInterrupted(event.response_id||currentResponse||undefined);player?.stop();voiceState.value='listening'}
 if(event.type==='playback.stopped'){player?.stop();voiceState.value='listening';notice.value='已停止播报，仍可继续提问。'}
 if(event.type==='session.ended'){stopVoice();notice.value=event.message||'语音已结束，麦克风已关闭。';return}
 if(event.type==='evidence'){latestEvidence=event.ids||[];const last=messages.value.find(m=>m.id===voiceMessageId(currentResponse)&&!m.complete);if(last)last.evidenceIds=[...latestEvidence]}
 if(event.type==='answer.done'){const m=messages.value.find(m=>m.id===voiceMessageId(event.id||''));if(m){m.complete=!event.cancelled&&!event.limited;m.limited=!!event.limited;m.interrupted=!!event.cancelled&&!event.limited;m.evidenceIds=[...latestEvidence];missingReferences.value=!m.evidenceIds.length}if(event.cancelled&&event.id)blocked.add(event.id);if(!player?.playing)voiceState.value='listening'}
 if(event.type==='notice')notice.value=event.message||''
 if(event.type==='error'){error.value=userMessage(event.message||'语音服务暂不可用')||'实时语音失败';stopVoice()}
}
async function startVoice(){
 if(!snapshot.value||snapshot.value.overview_too_large||voiceActive.value||asking.value)return
 if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode){error.value='当前浏览器不支持实时麦克风，请使用Chrome/Edge的localhost页面；文字问答仍可使用。';return}
 try{await ElMessageBox.confirm('将通过已配置的实时语音服务发送当前保存的会议／项目资料，以及本次麦克风语音，可能产生调用费用。结束对话或关闭面板会关闭麦克风；不会自动保存录音或修改记录。','开启语音对话',{confirmButtonText:'开启麦克风并连接',cancelButtonText:'取消'})}catch{return}
 cleanup();voiceSession++;live.reset();serverFrames.value=0;lastPacket.value=0;lastSound.value=0;lastServer.value=0;deviceWarning.value='';const expected=epoch;voiceState.value='connecting';error.value='';notice.value='';textLatency.value=null
 try{
  audioContext=new AudioContext({sampleRate:16000});await audioContext.resume();player=new VoicePlayer(audioContext,()=>{if(voiceState.value==='speaking')voiceState.value='listening'})
  const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
  if(expected!==epoch){stream.getTracks().forEach(t=>t.stop());return}media=stream;const track=stream.getAudioTracks()[0];micName.value=track?.label||'默认麦克风';if(track){track.onended=()=>{if(expected===epoch){error.value='麦克风已断开，请检查设备后重新开始。';stopVoice()}};track.onmute=()=>{deviceWarning.value='麦克风暂时没有输入，请检查设备静音状态。'};track.onunmute=()=>{deviceWarning.value=''}}
  const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/api/v1/assistant/realtime`);socket=ws
  const saved=snapshot.value
  ws.onopen=()=>ws.send(JSON.stringify({type:'start',kind:saved.scope.kind,scope_id:saved.scope.id,token:saved.token}))
  ws.onmessage=e=>{if(expected!==epoch)return;try{receive(JSON.parse(e.data))}catch{error.value='实时消息格式异常，语音已结束。';stopVoice()}}
  ws.onerror=()=>{if(expected===epoch){error.value='实时语音连接失败，请检查服务与模型配置；可继续文字问答。';stopVoice()}}
  ws.onclose=()=>{if(expected===epoch){notice.value='语音会话已结束，麦克风已关闭。';stopVoice()}}
  readyTimer=setTimeout(()=>{error.value='实时服务未及时就绪，请检查配置和网络后重新开始。';stopVoice()},25000)
  timer=setTimeout(()=>{notice.value='已到会话时长上限，麦克风已关闭。';stopVoice()},snapshot.value.max_session_seconds*1000)
 }catch(e){if(expected!==epoch)return;error.value=(e as Error).name==='NotAllowedError'?'麦克风权限未允许，可在浏览器设置中开启；文字问答仍可使用。':'无法开启麦克风，请检查设备及浏览器设置。';stopVoice()}
}
async function loadScope(){
 const request=++scopeRequest;cleanup();snapshot.value=null;messages.value=[];question.value='';notice.value='';error.value='';evidenceOpen.value=false;chosenEvidence.value=null;evidenceLoading.value=false;missingReferences.value=false;textLatency.value=null;voiceLatencies.value=[];loading.value=true;live.reset()
 const meetingSelected=selectedMeeting.value!==allMeetings,kind=meetingSelected?'meeting':props.kind,id=meetingSelected?selectedMeeting.value:props.scopeId
 try{const result=await get<Snapshot>(`/v1/assistant/context?kind=${kind}&scope_id=${encodeURIComponent(id)}`);if(request!==scopeRequest)return;snapshot.value=result;if(props.kind==='project'&&!meetingSelected)projectMeetings.value=result.meetings}
 catch(e){if(request===scopeRequest)error.value=userMessage((e as Error).message)}finally{if(request===scopeRequest)loading.value=false}
}
onMounted(loadScope)
onUnmounted(()=>{scopeRequest++;cleanup()})
</script>
<template><el-drawer :model-value="true" :title="kind==='project'?'项目助手':'会议助手'" size="min(680px,96vw)" :before-close="close" class="voice-drawer">
<div v-if="kind==='project'&&projectMeetings.length" class="voice-range"><label for="voice-meeting-scope">查询范围</label><el-select id="voice-meeting-scope" v-model="selectedMeeting" :disabled="loading||asking||voiceActive" aria-label="语音助手查询范围" @change="loadScope"><el-option :value="allMeetings" :label="`整个项目（${projectMeetings.length}场会议）`"/><el-option v-for="(m,i) in projectMeetings" :key="m.id" :value="m.id" :label="`第${i+1}场 · ${m.title} · ${m.meeting_time?.replace('T',' ').slice(0,16)||'时间未记录'}`"/></el-select><small>切换范围会清空本次问答；语音对话结束后可切换。</small></div>
<el-skeleton v-if="loading" :rows="5" animated/>
<div v-if="error" class="voice-error" role="alert">{{error}}</div>
<template v-if="snapshot"><div class="voice-scope"><strong>{{snapshot.scope.title}}</strong><p>{{snapshot.scope.kind==='meeting'?'会议':'项目'}} · 基于已保存资料回答</p><small v-if="snapshot.scope.kind==='project'">默认查看项目概览和当前任务，提问时自动查阅相关会议原文与变更记录。</small><small>会议或任务有更新时，可点击“更新资料”。问答不会修改会议和任务。</small><el-button link :disabled="asking||voiceActive||loading" @click="refreshMaterials">更新资料</el-button></div>
<p v-if="snapshot.overview_too_large" class="mic-warning" role="status">当前项目概览和任务较多，请在上方选择具体会议后继续。资料已保留。</p>
<div class="voice-controls"><el-button v-if="!voiceActive" type="primary" :disabled="asking||!snapshot.realtime_available||snapshot.overview_too_large" @click="startVoice">开始语音对话</el-button><el-button v-else type="danger" plain @click="stopVoice">结束语音对话</el-button><el-button :disabled="!voiceActive" @click="interrupt">停止播报</el-button><el-button v-if="asking" @click="stopText">停止文字回答</el-button><span role="status">{{labels[voiceState]}}</span></div>
<p class="voice-hint">默认简短回答；需要细节可说“展开”或“详细说明”。可说“结束对话”关闭麦克风。</p><p v-if="!snapshot.realtime_available" class="voice-hint">语音服务暂不可用，可在下方输入问题。</p><p v-else class="voice-hint">支持连续追问和开口打断。建议使用耳机减少回声；单次最长 {{Math.floor(snapshot.max_session_seconds/60)}} 分钟。</p>
<p v-if="notice" class="voice-hint" role="status">{{notice}}</p>
<section v-if="voiceActive||live.phase!=='idle'" class="live-input" aria-label="实时语音转写"><div v-if="voiceActive" class="mic-status"><div><span>麦克风输入</span><span class="mic-bars" role="meter" aria-label="麦克风输入音量" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="Math.round(micLevel*100)"><i v-for="n in 10" :key="n" :class="{lit:n<=Math.ceil(micLevel*10)}"/></span><small>{{micLevel>.06?'本机检测到声音':'等待声音'}}</small></div><small v-if="diagnostics">{{serverFrames?'后端正在接收音频':'等待后端音频确认'}}</small></div><p v-if="voiceActive" class="voice-hint">{{voiceState==='connecting'?'正在连接，请稍后开口。':health}}</p><p v-if="waitingForTranscript" class="mic-warning">本机检测到声音，但识别服务尚未返回文字。请说完整问题并稍作停顿；仍无结果时检查麦克风设备或重新开启语音。</p><p v-if="deviceWarning" class="mic-warning" role="status">{{deviceWarning}} <el-button link @click="resumeAudio">恢复收音</el-button></p><div class="live-caption" aria-live="polite" aria-atomic="false"><strong>实时转写 · {{subtitleLabels[live.phase]}}</strong><p v-if="live.confirmed||live.tentative"><span>{{live.confirmed}}</span><span class="caption-tentative">{{live.tentative}}</span></p><p v-else class="voice-hint">{{live.phase==='failed'?'未识别出完整句子，请再说一次。':'开口说一个完整问题，例如：“这次会议还有哪些任务没有负责人？”'}}</p><small>{{live.detail||'识别文字会随你说话逐步出现；部分服务结果会在停顿后返回。'}}</small></div><details v-if="voiceActive&&micName" class="mic-device"><summary>当前麦克风</summary><small>{{micName}}</small></details><small class="caption-note">实时字幕用于核对本次提问，不会自动保存为会议原文。</small></section>
<div ref="chat" class="voice-chat" aria-label="问答记录"><p v-if="!messages.length" class="voice-hint">可以问：“这次确定了什么？”“哪些任务还缺负责人？”“这些安排来自哪场会议？”</p><article v-for="m in messages" :key="m.id" class="voice-message" :class="m.role"><strong>{{m.role==='user'?'你':'会议助手'}}</strong><p>{{readableAnswer(m.text,snapshot.evidence.map(e=>e.id))||'正在准备回答…'}}</p><small v-if="m.limited">已停止过长回答，可追问具体部分或要求展开</small><small v-else-if="m.interrupted">已打断，回答可能不完整</small><small v-else-if="m.failed">{{m.role==='user'?'本句语音未完整识别，请重说':'回答未完成，请重试'}}</small><div v-if="m.evidenceIds.length" class="voice-citations"><el-button v-for="id in m.evidenceIds" :key="id" link size="small" @click="showEvidence(id)">查看{{evidenceLabel(id)}}</el-button></div></article></div>
<p v-if="missingReferences" class="voice-hint">最近回答尚未关联原文引用；请结合下方保存资料核查，人工补充内容可能没有原文依据。</p>
<form class="voice-input" @submit.prevent="sendQuestion"><el-input v-model="question" type="textarea" :rows="2" maxlength="2000" :disabled="voiceActive||asking||snapshot.overview_too_large" placeholder="也可以输入问题，连续追问当前会议或项目" aria-label="问答问题"/><el-button native-type="submit" type="primary" :loading="asking" :disabled="voiceActive||asking||!question.trim()||snapshot.overview_too_large">发送问题</el-button></form>
<details class="voice-reference-list"><summary>已载入的资料依据（{{snapshot.evidence.length}}）</summary><p class="voice-hint">提问后会补充相关原文；点击依据可查看对应保存版本。可点击来源对照回答；人工补充内容以确认记录为准。</p><div v-for="e in snapshot.evidence" :key="e.id" class="voice-reference"><strong>{{e.label||'原文片段'}} · {{e.meeting_title}} · 纪要版本 {{e.revision_number}}</strong><p>{{e.quote}}</p><el-button link :disabled="evidenceLoading" @click="showEvidence(e.id)">{{e.source_kind==='meeting_metadata'?'查看名单字段':'定位原文'}}</el-button></div><p v-if="!snapshot.evidence.length" class="voice-hint">尚未载入原文依据，可直接提问查阅；人工新增内容请另行核查。</p></details>
<el-button link size="small" @click="diagnostics=!diagnostics">{{diagnostics?'收起诊断信息':'服务诊断'}}</el-button><details v-if="diagnostics" class="voice-metrics"><summary>本次响应耗时</summary><p>文字模型首字：{{textLatency===null?'尚无样本':`${textLatency} ms（后端观测）`}}</p><p v-if="stats">语音样本 {{stats.count}} 次：P50 {{stats.p50}} ms · P95 {{stats.p95}} ms</p><p v-else>语音尚无有效样本。</p><small>语音从客户端收到断句事件计时，到首段音频安排播放；不包含此前音频上传及云端断句等待，不代表端到端实测延迟。关闭面板后记录清空。</small></details>
</template>
<el-drawer v-model="evidenceOpen" title="问答依据与原文" size="min(620px,94vw)" append-to-body><div v-if="chosenEvidence?.source_kind==='meeting_metadata'" class="saved-roster-evidence"><h3>已保存参会名单</h3><p>{{chosenEvidence.meeting_title}} · 纪要版本 {{chosenEvidence.revision_number}}</p><blockquote>{{chosenEvidence.quote}}</blockquote><p class="voice-hint">来自该版本保存的参会人字段，不是从任务负责人推断，也不保证实际到场人员没有遗漏。</p></div><EvidencePanel v-else-if="chosenEvidence" :segments="evidenceSegments" :refs="[{segment_id:chosenEvidence.segment_id,quote:chosenEvidence.quote}]" :edited="false" :label="`${chosenEvidence.meeting_title} · 纪要版本 ${chosenEvidence.revision_number}`" :can-prev="false" :can-next="false"/></el-drawer>
</el-drawer></template>
<style scoped>
.voice-range{display:grid;gap:8px;margin-bottom:16px}.voice-range label{font-weight:600;color:var(--app-text-strong);font-size:13px}.voice-range small{font-size:12px;color:var(--app-muted);line-height:1.6}.voice-range .el-select{width:100%}.voice-scope small{display:block;margin-top:7px}
.saved-roster-evidence{padding:16px}.saved-roster-evidence blockquote{margin:20px 0;padding:18px;background:var(--app-accent-soft);border-left:3px solid var(--app-muted);border-radius:6px;line-height:1.9}

.live-input{border:1px solid var(--app-border);background:var(--app-surface-soft);border-radius:9px;padding:13px;margin:12px 0}.mic-status{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--app-muted)}.mic-status>div{display:flex;align-items:center;gap:10px}.mic-bars{display:inline-flex;gap:3px;height:16px;align-items:center}.mic-bars i{width:5px;height:13px;border-radius:2px;background:var(--app-accent-soft)}.mic-bars i.lit{background:#438364}.live-caption{background:var(--app-surface);border-radius:7px;padding:12px;margin-top:10px;min-height:82px}.live-caption strong{font-size:12px;color:var(--app-text-strong)}.live-caption p{font-size:15px;line-height:1.85;margin:9px 0;white-space:pre-wrap;overflow-wrap:anywhere}.live-caption small,.caption-note,.mic-device{font-size:12px;color:var(--app-muted);line-height:1.7}.caption-tentative{color:var(--app-muted);border-bottom:1px dashed var(--app-muted)}.mic-warning{font-size:12px;color:#9b6d27}.mic-device{margin:8px 0}.caption-note{display:block;margin-top:8px}.voice-scope{padding:14px;background:var(--app-accent-soft);border:1px solid var(--app-border);border-radius:9px}.voice-scope p{margin:8px 0}.voice-scope small,.voice-hint{color:var(--app-muted);font-size:12px;line-height:1.8}.voice-controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:16px 0}.voice-controls .el-button{margin-left:0}.voice-controls span{font-size:12px;color:var(--app-text-strong)}.voice-error{background:#fff0ed;color:#a43c30;padding:12px;border-radius:8px;margin-bottom:12px}.voice-chat{max-height:45vh;min-height:150px;overflow-y:auto;overscroll-behavior:contain;padding:4px 8px 4px 0}.voice-message{padding:13px;margin:10px 0;border:1px solid var(--app-border);border-radius:9px;background:var(--app-surface)}.voice-message.user{margin-left:40px;background:var(--app-accent-soft)}.voice-message.assistant{margin-right:20px}.voice-message strong{font-size:12px;color:var(--app-accent)}.voice-message p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.85;font-size:14px;margin:7px 0}.voice-message small{color:#9b6b27}.voice-input{display:flex;gap:10px;align-items:flex-end;margin:14px 0}.voice-input>.el-button{flex-shrink:0;min-width:88px}.voice-reference-list,.voice-metrics{border-top:1px solid var(--app-border);padding:14px 0;font-size:13px}.voice-reference{padding:10px 0;border-bottom:1px solid var(--app-border)}.voice-reference p{line-height:1.8;white-space:pre-wrap}.voice-metrics small{color:var(--app-muted);line-height:1.8}.voice-citations{display:flex;flex-wrap:wrap;gap:8px}
</style>

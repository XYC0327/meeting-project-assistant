<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { get, post, put, download } from './api/client'
import type { Meeting, History, Minutes, Item } from './api/types'
import { extractParticipants } from './utils/participants'
import MinutesView from './components/MinutesView.vue'
import EvidencePanel from './components/EvidencePanel.vue'
import VoiceAssistant from './components/VoiceAssistant.vue'
import ProjectAssignment from './components/ProjectAssignment.vue'

const voiceOpen=ref(false),assignmentOpen=ref(false)
const props=defineProps<{projectId?:string;projectTitle?:string}>()
const emit=defineEmits<{'reset-project':[];'continue-project':[string];'project-assigned':[{id:string;title:string;meeting_id:string}]}>()
const candidateDrafts=ref<Record<string,Minutes>>({}),linkPending=ref(false)
const candidateDirty=computed(()=>Object.entries(candidateDrafts.value).some(([id,draft])=>JSON.stringify(draft)!==JSON.stringify(meeting.value?.runs.find(r=>r.id===id)?.result)))
const candidateResult=computed(()=>candidate.value?candidateDrafts.value[candidate.value.id]||candidate.value.result:null)
const history=ref<History[]>([]), meeting=ref<Meeting|null>(null)
const title=ref(''),date=ref(''),participants=ref(''),text=ref(''),result=ref<Minutes|null>(null)
const participantsManual=ref(false),participantsHint=ref('')
const search=ref(''),filterDate=ref(''),page=ref(1),total=ref(0),limit=ref(20000)
const baseline=ref(''),activeEditors=ref(0),error=ref(''),failedOperation=ref('')
type Operation=''|'loading'|'listing'|'saving'|'generating'|'exporting'|'deleting'
const operation=ref<Operation>(''),busy=computed(()=>operation.value!==''),elapsed=ref(0)
const operationLabels={loading:'正在加载会议',listing:'正在加载历史记录',saving:'正在保存修改',generating:'正在整理纪要',exporting:'正在准备导出文件',deleting:'正在移除会议'}
const operationLabel=computed(()=>operation.value?operationLabels[operation.value]:'')
const sourcePanel=ref<HTMLDetailsElement|null>(null)
const mode=ref<'current'|'candidate'>('current'),selectedRunId=ref('')
const candidates=computed(()=>meeting.value?.runs.filter(r=>r.status==='succeeded'&&r.source_id===meeting.value?.source?.id).slice().reverse()||[])
const candidate=computed(()=>candidates.value.find(r=>r.id===selectedRunId.value)||candidates.value[0])
const currentVisible=computed(()=>mode.value==='current'&&!!result.value)
const candidateVisible=computed(()=>mode.value==='candidate'&&!!candidate.value?.result)
const unchecked=computed(()=>{const r=candidateVisible.value?candidateResult.value:result.value;return r?[...r.decisions,...r.open_questions,...r.action_items].filter(i=>!i.reviewed).length:0})
const snapshot=()=>JSON.stringify([title.value,date.value,participants.value,text.value,result.value])
const dirty=computed(()=>snapshot()!==baseline.value||activeEditors.value>0||candidateDirty.value||linkPending.value)
const draftSourceChanged=computed(()=>!!meeting.value?.source&&text.value!==meeting.value.source.text)
const stale=computed(()=>!!meeting.value?.current&&(meeting.value.current.source_id!==meeting.value.source?.id||text.value!==meeting.value.source?.text))
const clone=<T,>(value:T):T=>JSON.parse(JSON.stringify(value))

const evidenceOpen=ref(false),pinEvidence=ref(true),wide=ref(false),evidenceItem=ref<Item|null>(null),evidenceKind=ref<'current'|'candidate'>('current'),evidenceRunId=ref('')
const showPinned=computed(()=>evidenceOpen.value&&pinEvidence.value&&wide.value)
const drawerVisible=computed({get:()=>evidenceOpen.value&&!showPinned.value,set:(value:boolean)=>{evidenceOpen.value=value}})
const evidenceMinutes=computed(()=>evidenceKind.value==='current'?result.value:candidateDrafts.value[evidenceRunId.value]||meeting.value?.runs.find(r=>r.id===evidenceRunId.value)?.result)
const evidenceEntries=computed(()=>evidenceMinutes.value?[...evidenceMinutes.value.decisions,...evidenceMinutes.value.open_questions,...evidenceMinutes.value.action_items]:[])
const evidenceIndex=computed(()=>evidenceEntries.value.findIndex(i=>i.id===evidenceItem.value?.id))
const evidenceSegments=computed(()=>evidenceKind.value==='current'?meeting.value?.current?.segments||[]:meeting.value?.source?.segments||[])
const evidenceLabel=computed(()=>`${evidenceKind.value==='current'?'已保存纪要':'待核对草稿'} · 条目 ${evidenceIndex.value+1}`)
function showEvidence(item:Item,kind:'current'|'candidate') {evidenceItem.value=item;evidenceKind.value=kind;evidenceRunId.value=candidate.value?.id||'';evidenceOpen.value=true}
function nextEvidence(direction:number){const item=evidenceEntries.value[evidenceIndex.value+direction];if(item)evidenceItem.value=item}
function clearEvidence(){evidenceOpen.value=false;evidenceItem.value=null}
function changeMode(value:'current'|'candidate') {if(activeEditors.value){ElMessage.warning('请先完成或取消正在编辑的条目');return}mode.value=value;clearEvidence()}
function chooseCandidate(){clearEvidence()}
function setCandidate(value:Minutes){if(!candidate.value)return;candidateDrafts.value={...candidateDrafts.value,[candidate.value.id]:value};if(evidenceKind.value==='candidate'&&evidenceItem.value){evidenceItem.value=[...value.decisions,...value.open_questions,...value.action_items].find(i=>i.id===evidenceItem.value?.id)||null;if(!evidenceItem.value)clearEvidence()}}
async function resetCandidate(){if(!candidate.value)return;try{await ElMessageBox.confirm('放弃这份草稿的人工修改与核对标记，恢复AI原始草稿？','恢复纪要草稿',{confirmButtonText:'确认恢复',cancelButtonText:'继续核对'})}catch{return}delete candidateDrafts.value[candidate.value.id];clearEvidence()}
function setResult(value:Minutes){result.value=value;if(evidenceKind.value==='current'&&evidenceItem.value){const found=[...value.decisions,...value.open_questions,...value.action_items].find(i=>i.id===evidenceItem.value?.id);if(found)evidenceItem.value=found;else clearEvidence()}}
function load(m:Meeting,preserveEvidence=false){voiceOpen.value=false;candidateDrafts.value={};meeting.value=m;title.value=m.title;date.value=m.meeting_time?.slice(0,16)||'';participants.value=m.participants||'';participantsManual.value=!!m.participants?.trim();participantsHint.value='';text.value=m.source?.text||'';result.value=m.current?clone(m.current.result):null;activeEditors.value=0;selectedRunId.value=candidates.value[0]?.id||'';mode.value=m.current?'current':candidates.value.length?'candidate':'current';baseline.value=snapshot();if(!preserveEvidence)clearEvidence();else if(evidenceItem.value&&result.value){evidenceItem.value=[...result.value.decisions,...result.value.open_questions,...result.value.action_items].find(i=>i.id===evidenceItem.value?.id)||null;if(!evidenceItem.value)clearEvidence()}}
async function task(kind:Exclude<Operation,''>,fn:()=>Promise<void>):Promise<boolean>{if(busy.value)return false;operation.value=kind;error.value='';failedOperation.value='';elapsed.value=0;try{await fn();return true}catch(e){error.value=(e as Error).message;failedOperation.value=kind;if(kind==='generating'){try{await refreshHistory()}catch{}}return false}finally{operation.value=''}}
async function guard(){if(!dirty.value)return true;try{await ElMessageBox.confirm('当前有未保存修改，切换将丢弃这些修改。','未保存修改',{confirmButtonText:'丢弃并切换',cancelButtonText:'继续编辑',type:'warning'});return true}catch{return false}}
async function refreshHistory(){const query=new URLSearchParams({q:search.value,meeting_date:filterDate.value,page:String(page.value),page_size:'8'});const response=await get<{items:History[];total:number}>('/v1/meetings?'+query);history.value=response.items;total.value=response.total}
let searchTimer:ReturnType<typeof setTimeout>
function findHistory(){clearTimeout(searchTimer);searchTimer=setTimeout(()=>{page.value=1;void task('listing',refreshHistory)},300)}
async function changePage(value:number){page.value=value;await task('listing',refreshHistory)}
async function open(id:string){if(busy.value||!await guard())return false;linkPending.value=false;emit('reset-project');return await task('loading',async()=>{const m=await get<Meeting>('/v1/meetings/'+id);load(m);await nextTick();window.scrollTo({top:0})})}
async function create(inProject=false){if(busy.value||!await guard())return false;if(!inProject)emit('reset-project');load({id:'',title:'',meeting_date:null,meeting_time:null,participants:'',updated_at:'',revision:0,source:null,current:null,runs:[]});linkPending.value=inProject;error.value='';window.scrollTo({top:0});return true}
async function back(){if(busy.value||!await guard())return;linkPending.value=false;candidateDrafts.value={};meeting.value=null;result.value=null;title.value='';date.value='';participants.value='';text.value='';activeEditors.value=0;clearEvidence();baseline.value=snapshot();error.value='';window.scrollTo({top:0})}
function identifyParticipants(source:string,force=false){if(!force&&(!meeting.value||meeting.value.id||participantsManual.value))return;const names=extractParticipants(source);participants.value=names.join('、');participantsHint.value=names.length?`已识别 ${names.length} 位（组）参会人，请核对，可直接修改。`:source.trim()?'未找到明确参会名单，可手动填写。':''}
function editParticipants(){participantsManual.value=true;participantsHint.value='已手动修改，粘贴新原文时不会覆盖。'}
async function reidentifyParticipants(){if(participants.value.trim()){try{await ElMessageBox.confirm('将用原文中识别到的名单替换当前参会人，请核对后保存。','重新识别参会人',{confirmButtonText:'重新识别',cancelButtonText:'保留当前名单'})}catch{return}}participantsManual.value=false;identifyParticipants(text.value,true)}
function viewSource(){if(sourcePanel.value){sourcePanel.value.open=true;sourcePanel.value.scrollIntoView({behavior:'smooth',block:'start'})}}
async function linkProject(){if(!props.projectId||!meeting.value?.id)return;const project=await get<{revision:number;meetings:{id:string}[]}>(`/v1/projects/${props.projectId}`);if(!project.meetings.some(m=>m.id===meeting.value!.id))await post(`/v1/projects/${props.projectId}/meetings`,{meeting_id:meeting.value.id,expected_revision:project.revision});linkPending.value=false}
async function persistSource(){
 if(!title.value.trim())throw new Error('请填写会议主题。')
 if(!date.value)throw new Error('请填写会议时间；不会用今天代替未知时间。')
 if(!text.value.trim())throw new Error('请输入会议原文。')
 if(Array.from(text.value.replace(/\r\n?/g,'\n')).length>limit.value)throw new Error('原文超出支持长度，请缩短后重试。')
 if(!meeting.value!.id)meeting.value=await post<Meeting>('/v1/meetings')
 const m=meeting.value!
 if(title.value!==m.title||date.value!==(m.meeting_time?.slice(0,16)||'')||participants.value!==m.participants||text.value!==(m.source?.text||'')){
  meeting.value=await put<Meeting>(`/v1/meetings/${m.id}/source`,{title:title.value,meeting_time:date.value,participants:participants.value,text:text.value,expected_revision:m.revision})
  baseline.value=JSON.stringify([title.value,date.value,participants.value,text.value,meeting.value.current?.result||null])
 }
 await linkProject()
}
function noEditors(){if(!activeEditors.value)return true;ElMessage.warning('请先完成或取消条目编辑，再保存或继续操作');return false}
async function save():Promise<boolean>{if(!meeting.value||!noEditors())return false;if(candidateDirty.value){ElMessage.warning('请先保存纪要草稿，或在待核对草稿中恢复AI原始草稿，再保存当前纪要');return false}if(meeting.value.id&&!dirty.value)return true;return task('saving',async()=>{await persistSource();if(result.value)meeting.value=await put<Meeting>(`/v1/meetings/${meeting.value!.id}/revision`,{expected_revision:meeting.value!.revision,result:result.value});load(meeting.value!,true);await refreshHistory();ElMessage.success('修改与核查标记已保存')})}
async function generate(){if(!noEditors())return;const invalidatesDrafts=candidateDirty.value&&(draftSourceChanged.value||date.value!==(meeting.value?.meeting_time?.slice(0,16)||''));if(result.value||candidateDirty.value){try{await ElMessageBox.confirm(invalidatesDrafts?'原文或会议时间有变化，现有纪要草稿将失效。继续后保存新原文并放弃这些纪要草稿；已保存的人工纪要仍保留。':'重新整理仅生成新的待核对草稿。已保存的人工修订与当前纪要草稿均会保留，可切换结果继续核对。','重新整理会议',{confirmButtonText:'继续整理',cancelButtonText:'取消'})}catch{return}}
 await task('generating',async()=>{await persistSource();if(invalidatesDrafts)candidateDrafts.value={};await refreshHistory();const m=meeting.value!;await post(`/v1/meetings/${m.id}/generate`,{source_id:m.source!.id,expected_revision:m.revision},Number(import.meta.env.VITE_ANALYSIS_TIMEOUT_MS)||120000);meeting.value=await get<Meeting>(`/v1/meetings/${m.id}`);selectedRunId.value=candidates.value[0]?.id||'';mode.value='candidate';clearEvidence();await refreshHistory();await nextTick();document.getElementById('meeting-results')?.scrollIntoView({block:'start'});ElMessage.success('整理完成，请核查后保存纪要')})
}
async function apply(){if(!candidate.value||!noEditors())return;try{await ElMessageBox.confirm('采用后将保存为新版本。将一并保存当前草稿的编辑和核对标记。此前保存版本仍保留；其他草稿及当前会议信息中的未保存修改将丢失。','保存会议纪要',{confirmButtonText:'保存纪要',cancelButtonText:'继续核对'})}catch{return}const id=candidate.value.id;await task('saving',async()=>{const m=meeting.value!;load(await post<Meeting>(`/v1/meetings/${m.id}/apply`,{run_id:id,expected_revision:m.revision,result:candidateResult.value}));await refreshHistory();ElMessage.success('已保存纪要，可继续编辑和核对')})}
async function removeMeeting(){if(!meeting.value?.id)return;try{await ElMessageBox.confirm('删除后将从历史列表移除。'+(dirty.value?'未保存修改也会丢弃。':''),'删除会议',{confirmButtonText:'确认删除',cancelButtonText:'取消',type:'warning'})}catch{return}await task('deleting',async()=>{await post(`/v1/meetings/${meeting.value!.id}/delete`,{expected_revision:meeting.value!.revision});linkPending.value=false;candidateDrafts.value={};meeting.value=null;result.value=null;title.value='';date.value='';participants.value='';text.value='';activeEditors.value=0;clearEvidence();baseline.value=snapshot();page.value=1;await refreshHistory();ElMessage.success('会议已移除')})}
function more(command:string){if(command==='delete')void removeMeeting();else if(command==='generate')void generate();else viewSource()}
const exportDialog=ref(false),exportFormat=ref('docx'),includeRefs=ref(true),includeMissing=ref(false)
async function exportFile(){if(!noEditors())return;if(candidateDirty.value){ElMessage.warning('纪要草稿有未保存修改，请先保存纪要后导出');return}if(dirty.value){try{await ElMessageBox.confirm('导出使用已保存版本。是否先保存当前修改并继续导出？','保存后导出',{confirmButtonText:'保存并导出',cancelButtonText:'取消'})}catch{return}if(!await save())return}
 await task('exporting',async()=>{const m=meeting.value!;if(!m.current)throw new Error('请先保存纪要整理结果。');const query=new URLSearchParams({format:exportFormat.value,include_refs:String(includeRefs.value),include_missing:String(includeMissing.value)});await download(`/v1/meetings/${m.id}/export/${m.current.id}?${query}`,`${title.value.replace(/[<>:"/\\|?*]/g,'_')}-v${m.current.number}.${exportFormat.value}`);exportDialog.value=false;ElMessage.success('已导出保存版本 '+m.current.number)})
}
const sample='主持人：今天确认首版只支持文本输入和 Markdown 导出。\n产品组：安排产品组周五前整理验收清单。\n主持人：还需要补充异常场景测试，负责人待确认，时间未定。\n小林：建议增加语音输入，是否做留待下次讨论。\n研发组：登录页面已经完成。\n主持人：先说周三演示，现改为下周一，大家确认。🙂'
const media=window.matchMedia('(min-width: 1200px)')
function resize(){wide.value=media.matches}
defineExpose({canLeave:()=>!dirty.value&&!busy.value,open,create,endVoice:()=>{voiceOpen.value=false}})
function beforeUnload(e:BeforeUnloadEvent){if(dirty.value){e.preventDefault();e.returnValue=''}}
let timer:ReturnType<typeof setInterval>
onMounted(()=>{resize();media.addEventListener('change',resize);window.addEventListener('beforeunload',beforeUnload);timer=setInterval(()=>{if(operation.value==='generating')elapsed.value++},1000);baseline.value=snapshot();void task('listing',async()=>{limit.value=(await get<{max_source_chars:number}>('/v1/config')).max_source_chars;await refreshHistory()})})
onUnmounted(()=>{clearTimeout(searchTimer);clearInterval(timer);media.removeEventListener('change',resize);window.removeEventListener('beforeunload',beforeUnload)})
</script>

<template>
 <div class="workspace">
  <header class="topbar"><div><strong>会议工作台</strong><small>看清决定，落实行动</small></div><span class="save-state" role="status">{{busy?operationLabel:!meeting?'请选择会议或新建会议':!meeting.id?'新会议尚未保存':dirty?'有未保存修改':'已保存'}}<span v-if="meeting?.current"> · 版本 {{meeting.current.number}}</span></span></header>
  <div class="layout">
   <aside class="history"><el-button type="primary" :disabled="busy" @click="create()">＋ 新建会议</el-button><h3>历史会议 <small>{{total}}</small></h3><el-input v-model="search" placeholder="搜索会议主题" clearable :disabled="busy" @input="findHistory"/><label class="history-filter">会议日期<el-date-picker :model-value="filterDate" @update:model-value="filterDate=$event||''" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" placeholder="选择会议日期" aria-label="筛选会议日期" class="meeting-date-picker" popper-class="meeting-date-popper" :disabled="busy" clearable @change="findHistory"/></label><p v-if="!history.length&&!busy" class="muted">没有匹配的会议，可调整筛选或新建。</p><details class="history-entries" :open="wide"><summary>选择会议（{{total}}）</summary><button v-for="h in history" :key="h.id" class="history-item" :class="{active:h.id===meeting?.id}" :disabled="busy" @click="open(h.id)"><strong>{{h.title}}</strong><small>会议：{{h.meeting_time?.replace('T',' ').slice(0,16)||h.meeting_date||'时间未记录'}}</small><small v-if="h.participants">{{h.participants}}</small><span>{{h.status}}</span></button></details><el-pagination small layout="prev, pager, next" :page-size="8" :total="total" :current-page="page" :disabled="busy" @current-change="changePage"/></aside>
   <main v-if="operation==='loading'" class="loading-meeting" aria-busy="true"><h2>正在加载会议…</h2><p>加载完成后显示该会议原文和已保存纪要。</p><el-skeleton :rows="8" animated/></main>
   <main v-else-if="meeting">
    <div v-if="projectTitle" class="context-bar"><span>项目 <strong>{{projectTitle}}</strong> / 会议纪要</span><el-button :disabled="busy" @click="emit('continue-project',meeting.id)">返回项目 →</el-button></div>
    <div v-if="error" class="error-banner" role="alert"><span>{{error}}</span><el-button v-if="failedOperation==='generating'" size="small" :disabled="busy" @click="generate">重试整理</el-button></div>
    <div v-if="operation==='generating'" class="processing-banner" role="status"><strong>会议已保存，正在整理纪要…</strong><span>已等待 {{elapsed}} 秒。完成后生成待核对草稿，已保存纪要保持不变。</span></div>
    <div class="editor-layout" :class="{'has-results':!!result||!!candidate,'with-evidence':showPinned}">
     <details ref="sourcePanel" id="meeting-source" class="panel source" :open="!result&&!candidate"><summary>会议信息与逐字稿</summary><p v-if="result||candidate"><a href="#meeting-results">返回会议纪要</a></p><div class="section-head"><h2>会议原文</h2><el-button link :disabled="busy" @click="text=sample;title='产品验收讨论会';date='2026-11-20T14:00';participants='主持人、产品组、研发组'">载入脱敏示例</el-button></div>
      <label>会议主题 *<el-input v-model="title" :disabled="busy" maxlength="200" placeholder="例如：产品验收讨论会"/></label><label>会议时间 *<el-date-picker :model-value="date" @update:model-value="date=$event||''" type="datetime" format="YYYY-MM-DD HH:mm" value-format="YYYY-MM-DDTHH:mm" placeholder="选择日期和时间" aria-label="会议时间" class="meeting-date-picker" popper-class="meeting-date-popper" :disabled="busy"/></label><label>参会人（选填）<el-input v-model="participants" :disabled="busy" maxlength="2000" placeholder="粘贴逐字稿后自动识别，也可手动填写" @input="editParticipants"/></label><div class="section-head"><small class="muted">{{participantsHint||'根据明确参会名单和发言标签识别，不据此推断任务负责人。'}}</small><el-button link :disabled="busy||!text.trim()" @click="reidentifyParticipants">从原文重新识别</el-button></div>
      <label>讨论记录<el-input v-model="text" :disabled="busy" @input="identifyParticipants" type="textarea" :rows="18" placeholder="粘贴会议记录。原文没有的信息将标记为未提及或待确认。"/></label><div class="section-head"><small :class="{'error-text':Array.from(text).length>limit}">{{Array.from(text).length}} / {{limit}} 字符</small><el-button type="primary" :disabled="busy" :loading="operation==='generating'" @click="generate">{{operation==='generating'?'正在整理…':result?'重新整理会议':'保存并整理会议'}}</el-button></div><p class="muted hint">将生成可编辑的纪要草稿，原始记录会保留。</p>
     </details>
     <section id="meeting-results" class="panel results">
      <div class="results-toolbar"><div class="title-row"><el-button link :disabled="busy" @click="back">← 返回列表</el-button><span class="meeting-save-status">{{activeEditors?`${activeEditors} 项正在编辑`:dirty?'有未保存修改':meeting.id?'会议已保存':'尚未保存'}}</span></div><div class="section-head"><h2>{{title||'会议纪要'}}</h2><div class="toolbar-actions"><el-button :disabled="busy||dirty||!meeting.current" title="根据已保存的会议纪要回答" @click="voiceOpen=true">问助手</el-button><el-button v-if="candidateVisible" type="primary" :disabled="busy" :loading="operation==='saving'" @click="apply">保存纪要</el-button><el-button v-else type="primary" :disabled="busy||(!dirty&&!!meeting.id)" :loading="operation==='saving'" @click="save">保存修改</el-button><el-button :disabled="busy||!meeting.current||candidateVisible" :title="candidateVisible?'保存纪要后可导出':'导出已保存纪要'" @click="exportDialog=true">导出</el-button><el-dropdown :disabled="busy" trigger="click" @command="more"><el-button :disabled="busy">更多操作</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="source">查看或修改逐字稿</el-dropdown-item><el-dropdown-item command="generate">重新整理会议</el-dropdown-item><el-dropdown-item command="delete" divided :disabled="!meeting.id">删除会议</el-dropdown-item></el-dropdown-menu></template></el-dropdown></div></div>
       <p v-if="dirty||!meeting.current" class="muted">保存纪要后可提问和导出。</p><div v-if="result||candidate" class="review-switch"><div class="view-tabs"><button v-if="result" :class="{active:mode==='current'}" :disabled="busy" @click="changeMode('current')">已保存纪要 · 版本 {{meeting.current?.number}}</button><button v-if="candidate" :class="{active:mode==='candidate'}" :disabled="busy" @click="changeMode('candidate')">待核对草稿 {{candidates.length}}</button></div><el-checkbox v-model="pinEvidence">并排核查原文</el-checkbox></div>
      </div>
      <p class="muted meeting-meta">会议：{{date.replace('T',' ')||meeting.meeting_date||'时间未记录'}} · 参会人：{{participants||'未填写'}}<template v-if="meeting.current"> · 纪要保存于 {{meeting.current.created_at?new Date(meeting.current.created_at).toLocaleString('zh-CN'):'旧记录未记录'}}</template></p>
      <el-alert v-if="draftSourceChanged" title="原文有未保存改动：当前结果和引用仍使用已保存的原文，需重新整理才能生成新结果。" type="warning" :closable="false"/><el-alert v-else-if="stale" title="原文已变化：已保存纪要仍对应旧原文，核查引用会使用它原来的版本。" type="warning" :closable="false"/>
      <div v-if="result||candidate" class="result-overview"><div><strong>{{(candidateVisible?candidateResult:result)?.decisions.length||0}}</strong><span>会议结论</span></div><div><strong>{{(candidateVisible?candidateResult:result)?.open_questions.length||0}}</strong><span>待确认事项</span></div><div><strong>{{(candidateVisible?candidateResult:result)?.action_items.length||0}}</strong><span>会议行动项</span></div><div><strong>{{unchecked}}</strong><span>内容未标记核对</span></div></div><div v-if="currentVisible&&meeting.current&&!stale&&!dirty" class="next-action"><div><strong>下一步：跟进项目任务</strong><p>{{projectTitle?'继续核对这场会议对项目任务的影响。':'识别会议所属项目，支持改选或新建；将行动项归入项目待办核查。'}}</p></div><el-button type="primary" plain @click="assignmentOpen=true">关联项目并查看任务 →</el-button></div><div v-if="candidateVisible" class="candidate-notice"><strong>AI纪要草稿 · 尚未保存</strong><p>可编辑内容并查看原文，核对后保存纪要。保存纪要不会直接更新项目任务。</p><el-button v-if="candidateDrafts[candidate!.id]" link :disabled="busy||activeEditors>0" @click="resetCandidate">恢复AI原始草稿</el-button><label v-if="candidates.length>1">选择结果（最新在前）<el-select v-model="selectedRunId" :disabled="busy||activeEditors>0" @change="chooseCandidate"><el-option v-for="(run,i) in candidates" :key="run.id" :value="run.id" :label="i===0?'最新整理结果':`较早结果 ${candidates.length-i}`"/></el-select></label></div>
      <MinutesView v-if="result" v-show="currentVisible" :key="'current-'+meeting.id+'-'+meeting.current?.id" :model-value="result" :saved="meeting.current?.result" :disabled="busy" prefix="current" :active-id="evidenceKind==='current'?evidenceItem?.id:undefined" @update:model-value="setResult" @evidence="showEvidence($event,'current')" @editing="activeEditors=$event"/>
      <MinutesView v-if="candidateVisible&&candidate&&candidateResult" :key="candidate.id" :model-value="candidateResult" :saved="candidate.result||undefined" review-draft @update:model-value="setCandidate" @editing="activeEditors=$event" :disabled="busy" prefix="candidate" :active-id="evidenceKind==='candidate'?evidenceItem?.id:undefined" @evidence="showEvidence($event,'candidate')"/>
      <el-empty v-if="!result&&!candidate" description="填写会议信息，保存并整理后在这里核查成果"/>
     </section>
     <aside v-if="showPinned&&evidenceItem" class="panel evidence-aside"><div class="section-head"><h2>原文核查</h2><el-button link @click="evidenceOpen=false">收起</el-button></div><EvidencePanel :segments="evidenceSegments" :refs="evidenceItem.source_refs" :edited="evidenceItem.edited" :label="evidenceLabel" :can-prev="evidenceIndex>0" :can-next="evidenceIndex<evidenceEntries.length-1" @previous="nextEvidence(-1)" @next="nextEvidence(1)"/></aside>
    </div>
   </main>
   <div v-else class="welcome"><h1>开始整理会议</h1><p>看清决定、待确认问题和接下来要做的事。</p><el-button type="primary" :disabled="busy" @click="create()">粘贴会议记录</el-button><p class="muted">也可从顶部“录音与校对”上传会议录音。</p><p v-if="error" class="error-text">{{error}}</p><p v-if="busy" role="status">{{operationLabel}}…</p></div>
  </div>
  <ProjectAssignment v-if="assignmentOpen&&meeting?.id" :meeting-id="meeting.id" @close="assignmentOpen=false" @assigned="assignmentOpen=false;emit('project-assigned',$event)"/><VoiceAssistant v-if="voiceOpen&&meeting?.id" kind="meeting" :scope-id="meeting.id" @close="voiceOpen=false"/>
  <el-dialog v-model="exportDialog" title="导出会议纪要" width="min(520px, 95vw)" :close-on-click-modal="!busy"><p>会议：{{title}}<br>导出已保存版本 {{meeting?.current?.number}}{{dirty?'（当前有未保存修改，将先确认保存）':''}}</p><el-radio-group v-model="exportFormat" class="export-formats" :disabled="busy"><el-radio value="docx"><strong>Word</strong><small>阅读、打印和正式归档</small></el-radio><el-radio value="xlsx"><strong>Excel</strong><small>行动项分表，筛选和跟进</small></el-radio><el-radio value="md"><strong>Markdown</strong><small>纯文本、复制和二次编辑</small></el-radio></el-radio-group><p><el-checkbox v-model="includeMissing" :disabled="busy">附加缺失信息汇总</el-checkbox><el-checkbox v-model="includeRefs" :disabled="busy">附加原文引用</el-checkbox></p><p class="muted">导出包含会议摘要、结论、待确认事项及行动项。</p><template #footer><el-button :disabled="busy" @click="exportDialog=false">取消</el-button><el-button type="primary" :disabled="busy" :loading="operation==='exporting'" @click="exportFile">{{dirty?'保存并导出':'导出文件'}}</el-button></template></el-dialog>
  <el-drawer v-model="drawerVisible" title="原文核查" size="min(650px, 95vw)"><p v-if="pinEvidence&&!wide" class="muted">当前窗口较窄，已使用抽屉核查；返回不会丢失编辑。</p><EvidencePanel v-if="evidenceItem" :segments="evidenceSegments" :refs="evidenceItem.source_refs" :edited="evidenceItem.edited" :label="evidenceLabel" :can-prev="evidenceIndex>0" :can-next="evidenceIndex<evidenceEntries.length-1" @previous="nextEvidence(-1)" @next="nextEvidence(1)"/></el-drawer>
 </div>
</template>

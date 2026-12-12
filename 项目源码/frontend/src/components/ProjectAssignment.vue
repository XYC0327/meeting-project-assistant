<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {get,post} from '../api/client'
type Option={id:string;title:string;revision:number;linked:boolean}
type Options={meeting_id:string;title:string;expected_revision:number;projects:Option[]}
type Recommendation=Options&{matches:{project_id:string;reason:string}[];suggested_title:string;explanation:string;recognition:string}
const props=defineProps<{meetingId:string}>()
const emit=defineEmits<{close:[];assigned:[{id:string;title:string;meeting_id:string}]}>()
const selectionTouched=ref(false)
const options=ref<Options|null>(null),recommendation=ref<Recommendation|null>(null),selected=ref(''),title=ref(''),loading=ref(true),recognizing=ref(false),saving=ref(false),error=ref(''),notice=ref('')
async function recognize(){if(!options.value||recognizing.value)return;recognizing.value=true;notice.value='';try{const r=await post<Recommendation>(`/v1/meetings/${props.meetingId}/recommend-project`,{},120000);recommendation.value=r;options.value=r;if(!selectionTouched.value){selected.value=r.matches[0]?.project_id||'new';title.value=r.suggested_title||''}}catch(e){notice.value=(e as Error).message}finally{recognizing.value=false}}
async function load(){loading.value=true;error.value='';try{options.value=await get<Options>(`/v1/meetings/${props.meetingId}/project-options`);const linked=options.value.projects.find(p=>p.linked);selected.value=linked?.id||'new';if(linked)notice.value='已选中当前关联项目，可以改选或新建项目。';else if(options.value.projects.length){loading.value=false;await recognize();}else{title.value=options.value.title;notice.value='还没有项目，请为这项持续推进的工作填写名称。'}}catch(e){error.value=(e as Error).message}finally{loading.value=false}}
async function refreshOptions(){if(saving.value||recognizing.value)return;error.value='';try{options.value=await get<Options>(`/v1/meetings/${props.meetingId}/project-options`);recommendation.value=null;notice.value='项目列表已刷新，请重新核对归属。';if(!options.value.projects.some(p=>p.id===selected.value))selected.value='new'}catch(e){error.value=(e as Error).message}}
async function assign(){if(!options.value||saving.value)return;if(selected.value==='new'&&!title.value.trim()){error.value='请填写新项目名称';return}const existing=options.value.projects.find(p=>p.id===selected.value);if(selected.value!=='new'&&!existing){error.value='请选择项目';return}saving.value=true;error.value='';try{const r=await post<{id:string;title:string;meeting_id:string}>(`/v1/meetings/${props.meetingId}/assign-project`,{expected_revision:options.value.expected_revision,...(existing?{project_id:existing.id,expected_project_revision:existing.revision}:{title:title.value.trim()})});emit('assigned',r)}catch(e){error.value=(e as Error).message}finally{saving.value=false}}
onMounted(load)
</script>
<template><el-dialog :model-value="true" title="确认会议所属项目" width="min(640px,95vw)" :close-on-click-modal="false" :show-close="!saving" :before-close="()=>{if(!saving)emit('close')}">
<el-skeleton v-if="loading" :rows="4" animated/>
<el-alert v-if="error" :title="error" type="error" :closable="false"/>
<template v-if="options&&!loading"><p class="assignment-meeting">会议：<strong>{{options.title}}</strong></p><p class="muted">系统根据会议总结与项目资料推荐归属，由你决定。会议涉及多个主题时，请选择本次要跟进的项目。</p>
<div v-if="recommendation" class="assignment-recommendation"><strong>{{recommendation.matches.length?'推荐归属':'未找到合适的已有项目'}}</strong><p>{{recommendation.explanation}}</p><p v-for="m in recommendation.matches" :key="m.project_id"><b>{{options.projects.find(p=>p.id===m.project_id)?.title}}</b> · {{m.reason}}</p></div>
<p v-if="notice" class="assignment-notice" role="status">{{notice}}</p>
<label>所属项目<el-select v-model="selected" @change="selectionTouched=true" filterable :disabled="saving" aria-label="所属项目" style="width:100%"><el-option v-for="p in options.projects" :key="p.id" :value="p.id" :label="p.title+(p.linked?' · 已关联':'')"/><el-option value="new" label="＋ 新建项目"/></el-select></label>
<label v-if="selected==='new'">新项目名称<el-input v-model="title" @input="selectionTouched=true" maxlength="200" :disabled="saving" placeholder="例如：AI分享会筹备、社团物资借还工具"/></label>
<el-button v-if="options.projects.length" link :loading="recognizing" :disabled="saving" @click="recognize">重新识别项目归属</el-button><el-button link :disabled="saving||recognizing" @click="refreshOptions">刷新项目列表</el-button><p class="muted">确认后关联会议并进入项目。会议行动项先形成待办建议，任务新增和调整经人工核查后生效。</p></template>
<template #footer><el-button :disabled="saving" @click="emit('close')">暂不归类</el-button><el-button v-if="error&&!options" @click="load">重新加载</el-button><el-button type="primary" :loading="saving" :disabled="loading||!options" @click="assign">{{selected==='new'?'创建项目并继续':'确认归属并继续'}} →</el-button></template>
</el-dialog></template>
<style scoped>.assignment-meeting{padding-bottom:12px;border-bottom:1px solid var(--app-border)}.assignment-recommendation{padding:16px;border-radius:9px;background:var(--app-accent-soft);border:1px solid var(--app-border);margin:16px 0;color:var(--app-text-strong)}.assignment-recommendation p,.assignment-notice{font-size:13px;line-height:1.8}.assignment-notice{padding:12px;border-radius:6px;background:#fff6df;color:#80601f}</style>

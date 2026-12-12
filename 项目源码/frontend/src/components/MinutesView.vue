<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { Action, Item, Minutes } from '../api/types'
import { missingStats, needsCompletion, sameContent } from '../utils/minutes'
import MinuteCard from './MinuteCard.vue'
const props=defineProps<{modelValue:Minutes;saved?:Minutes;readOnly?:boolean;reviewDraft?:boolean;disabled?:boolean;prefix:string;activeId?:string}>()
const emit=defineEmits<{'update:modelValue':[Minutes];evidence:[Item];editing:[number]}>()
const groups=[{key:'decisions',label:'会议结论'},{key:'open_questions',label:'待确认事项'},{key:'action_items',label:'行动项'}] as const
const missing=computed(()=>missingStats(props.modelValue)), onlyMissing=ref(false), expanded=ref(false), summaryEditing=ref(false), summaryDraft=ref('')
const editingIds=ref(new Set<string>())
function editing(id:string, active:boolean) {const ids=new Set(editingIds.value);active?ids.add(id):ids.delete(id);editingIds.value=ids;emit('editing',ids.size)}
function update(group:typeof groups[number]['key'], item:Item) {const next=JSON.parse(JSON.stringify(props.modelValue)) as Minutes;const list=next[group] as Item[];list[list.findIndex(i=>i.id===item.id)]=item;emit('update:modelValue',next)}
function review(group:typeof groups[number]['key'],item:Item) {update(group,{...item,reviewed:!item.reviewed,reviewed_at:item.reviewed?null:item.reviewed_at})}
type Group = typeof groups[number]['key']
const root=ref<HTMLElement|null>(null), addOpen=ref(false), addGroup=ref<Group>('decisions')
const newDraft=ref<Action|null>(null), newBaseline=ref('')
async function remove(group:Group,id:string) {
 const item=props.modelValue[group].find(i=>i.id===id)
 try {await ElMessageBox.confirm(`确定移除「${item?.content.slice(0,100)}」吗？移除后需采用或保存才会生效，会议原文会保留。`,'移除此条内容',{confirmButtonText:'确认移除',cancelButtonText:'取消',type:'warning',autofocus:false})} catch{return}
 const next=JSON.parse(JSON.stringify(props.modelValue)) as Minutes
 ;(next[group] as Item[])=(next[group] as Item[]).filter(i=>i.id!==id)
 emit('update:modelValue',next);ElMessage.info('已移除，采用或保存后生效')
}
function add(group:Group) {
 addGroup.value=group
 newDraft.value={id:crypto.randomUUID(),content:'',edited:true,reviewed:false,source_refs:[],owner:{status:'not_mentioned',value:null},deadline:{status:'not_mentioned',value:null}}
 newBaseline.value=JSON.stringify(newDraft.value);addOpen.value=true;editing('new',true)
}
async function closeNew(done?:()=>void) {
 if(JSON.stringify(newDraft.value)!==newBaseline.value){try{await ElMessageBox.confirm('已填写的内容尚未加入纪要，是否放弃？','放弃新增内容',{confirmButtonText:'放弃填写',cancelButtonText:'继续填写',autofocus:false})}catch{return}}
 addOpen.value=false;editing('new',false);done?.()
}
async function commitNew() {
 const draft=newDraft.value
 if(!draft?.content.trim()){ElMessage.warning('请填写内容');return}
 if(addGroup.value==='action_items'&&[draft.owner,draft.deadline].some(f=>f.status==='specified'&&!f.value?.trim())){ElMessage.warning('请填写明确的负责人或截止时间');return}
 const next=JSON.parse(JSON.stringify(props.modelValue)) as Minutes
 const {owner,deadline,...item}=JSON.parse(JSON.stringify(draft)) as Action
 if(addGroup.value==='action_items')next.action_items.push({...item,owner,deadline})
 else next[addGroup.value].push(item)
 onlyMissing.value=false;emit('update:modelValue',next);addOpen.value=false;editing('new',false)
 ElMessage.success('已加入纪要，尚未保存');await locate(draft.id)
}
async function locate(id?:string) {
 if(!id)return
 await nextTick()
 const card=root.value?.querySelector<HTMLElement>(`[data-item-id="${CSS.escape(id)}"]`)
 if(!card)return
 const rect=card.getBoundingClientRect()
 const toolbar=root.value?.closest('.results')?.querySelector('.results-toolbar')?.getBoundingClientRect()
 const top=Math.max(20,(toolbar?.bottom||0)+18)
 if(rect.top<top||rect.bottom>window.innerHeight-24){
  // Instant scroll cancels no queued animations and works while the drawer locks wheel scrolling.
  window.scrollBy({top:rect.top-top-24,behavior:'instant'})
 }
}
watch(()=>props.activeId,id=>void locate(id))
function editSummary(){summaryDraft.value=props.modelValue.summary;summaryEditing.value=true;editing('summary',true)}
function finishSummary(commit:boolean) {if(commit&&summaryDraft.value!==props.modelValue.summary)emit('update:modelValue',{...props.modelValue,summary:summaryDraft.value,summary_edited:true,summary_reviewed:false,summary_reviewed_at:null});summaryEditing.value=false;editing('summary',false)}
function reviewSummary(){emit('update:modelValue',{...props.modelValue,summary_reviewed:!props.modelValue.summary_reviewed,summary_reviewed_at:null})}
function visibleItems(group:typeof groups[number]['key']) {return group==='action_items'&&onlyMissing.value?props.modelValue.action_items.filter(i=>needsCompletion(i)||i.id===props.activeId):props.modelValue[group]}
function jump(group:string){document.getElementById(props.prefix+'-'+group)?.scrollIntoView({behavior:'smooth',block:'start'})}
</script>
<template>
 <div ref="root" class="minutes-view">
  <div v-if="missing.tasks" class="missing-summary" role="status"><div><strong>{{missing.tasks}} 项行动还需补充信息</strong><p>负责人 {{missing.owners}} 项 · 截止时间 {{missing.deadlines}} 项（含“未提及”和“待确认”）</p></div><el-button size="small" :disabled="editingIds.size>0" title="编辑时请先完成或取消，避免筛选隐藏编辑内容" @click="onlyMissing=true;jump('action_items')">查看待补充项</el-button></div>
  <nav class="result-nav" aria-label="纪要分类"><button v-for="group in groups" :key="group.key" @click="jump(group.key)">{{group.label}} <b>{{modelValue[group.key].length}}</b></button></nav>
  <section class="summary-section"><div class="section-head"><h3>会议摘要</h3><div v-if="!readOnly&&!summaryEditing"><el-button link :disabled="disabled" @click="editSummary">编辑摘要</el-button><el-button link :disabled="disabled||(!reviewDraft&&saved?.summary!==modelValue.summary)" :title="reviewDraft?'核查当前内容，采用时一并保存':'内容修改请先保存再核对'" @click="reviewSummary">{{modelValue.summary_reviewed?'撤销核对':'标为已核对'}}</el-button></div></div><div class="provenance"><span>{{modelValue.summary_edited?'人工修改':'AI生成'}}</span><span :class="modelValue.summary_reviewed?'reviewed-tag':'pending-tag'">{{modelValue.summary_reviewed?(modelValue.summary_reviewed_at?'已核对':'已核对 · 待保存'):'未标记核对'}}</span></div>
   <template v-if="summaryEditing"><el-input v-model="summaryDraft" type="textarea" :rows="6" :disabled="disabled"/><div class="card-actions"><span class="muted">完成后请保存修改。</span><el-button :disabled="disabled" @click="finishSummary(false)">取消编辑</el-button><el-button :disabled="disabled" type="primary" @click="finishSummary(true)">完成编辑</el-button></div></template><template v-else><p class="summary-preview">{{expanded?modelValue.summary:modelValue.summary.slice(0,180)}}{{!expanded&&modelValue.summary.length>180?'…':''}}</p><el-button v-if="modelValue.summary.length>180" link @click="expanded=!expanded">{{expanded?'收起摘要':'展开全文'}}</el-button></template>
  </section>
  <section v-for="group in groups" :id="prefix+'-'+group.key" :key="group.key" class="result-group"><div class="section-head"><h3>{{group.label}} <span class="count">{{modelValue[group.key].length}}</span></h3><el-button v-if="!readOnly" link :disabled="disabled" @click="add(group.key)">＋ 添加{{group.label==='行动项'?'任务':'条目'}}</el-button></div>
   <div v-if="group.key==='action_items'&&modelValue.action_items.length" class="task-filter"><el-radio-group v-model="onlyMissing" size="small" :disabled="editingIds.size>0"><el-radio-button :value="false">全部 {{modelValue.action_items.length}}</el-radio-button><el-radio-button :value="true">待补充 {{missing.tasks}}</el-radio-button></el-radio-group></div>
   <p v-if="!modelValue[group.key].length" class="empty">{{group.key==='action_items'?'未发现明确安排的后续工作。':'暂无'+group.label+'。'}}</p><p v-else-if="!visibleItems(group.key).length" class="empty">没有待补充的信息，可切回查看全部任务。</p>
   <MinuteCard v-for="item in visibleItems(group.key)" :key="item.id" :data-item-id="item.id" :item="item" :number="modelValue[group.key].findIndex(i=>i.id===item.id)+1" :action="group.key==='action_items'" :read-only="readOnly" :disabled="disabled" :active="activeId===item.id" :can-review="reviewDraft||sameContent(saved?.[group.key].find(i=>i.id===item.id),item)" @change="update(group.key,$event)" @remove="remove(group.key,item.id)" @review="review(group.key,item)" @evidence="emit('evidence',item)" @editing="editing(item.id,$event)"/>
  </section>
  <el-dialog v-model="addOpen" :title="addGroup==='action_items'?'添加行动项':addGroup==='decisions'?'添加会议结论':'添加待确认事项'" width="min(560px, 95vw)" :before-close="closeNew" :close-on-click-modal="false">
   <template v-if="newDraft"><label>{{addGroup==='action_items'?'任务内容':'条目内容'}} *<el-input v-model="newDraft.content" type="textarea" :rows="4" maxlength="10000" placeholder="填写确认后才会加入纪要"/></label>
   <div v-if="addGroup==='action_items'" class="facts"><label v-for="field in ['owner','deadline'] as const" :key="field">{{field==='owner'?'负责人':'截止时间'}}<el-select v-model="newDraft[field].status" @change="newDraft[field].value=newDraft[field].status==='specified'?'':null"><el-option value="specified" label="明确填写 / 人工补充"/><el-option value="not_mentioned" label="未提及"/><el-option value="to_confirm" label="待确认"/></el-select><el-input v-if="newDraft[field].status==='specified'" v-model="newDraft[field].value" :placeholder="field==='deadline'?'如：下周一下午三点前，或 2026-12-08 15:00':'填写负责人'"/></label></div>
   <p class="muted">人工新增内容需核查，不自动附加原文依据。添加后仍需采用或保存；截止日期在保存时换算，保留填写表达。</p></template>
   <template #footer><el-button @click="closeNew()">取消</el-button><el-button type="primary" @click="commitNew">添加到纪要</el-button></template>
  </el-dialog>
 </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { Item, Action } from '../api/types'
import { factText } from '../utils/minutes'
const props=defineProps<{item:Item;number:number;action?:boolean;readOnly?:boolean;disabled?:boolean;canReview?:boolean;active?:boolean}>()
const emit=defineEmits<{change:[Item];remove:[];evidence:[];editing:[boolean];review:[]}>()
const editing=ref(false), draft=ref<Item | Action | null>(null)
function begin() {draft.value=JSON.parse(JSON.stringify(props.item));editing.value=true;emit('editing',true)}
function cancel() {editing.value=false;draft.value=null;emit('editing',false)}
function done() {
 if(!draft.value?.content.trim()) {ElMessage.warning('请填写条目内容');return}
 if(props.action) {for(const key of ['owner','deadline'] as const) {const f=(draft.value as Action)[key];if(f.status==='specified'&&!f.value?.trim()){ElMessage.warning('明确的负责人和截止时间需要填写内容');return}}}
 const next=JSON.parse(JSON.stringify(draft.value)) as Item
 if(JSON.stringify(next)!==JSON.stringify(props.item)) {if(props.action&&JSON.stringify((next as Action).deadline)!==JSON.stringify((props.item as Action).deadline))(next as Action).deadline_resolution=null;next.edited=true;next.reviewed=false;next.reviewed_at=null;emit('change',next)}
 cancel()
}
</script>
<template>
 <article class="minute-card" :class="{selected:active,editing,missing:action&&((item as Action).owner.status!=='specified'||(item as Action).deadline.status!=='specified')}">
  <template v-if="editing&&draft">
   <label>内容<el-input v-model="draft.content" type="textarea" :rows="3" :disabled="disabled"/></label>
   <div v-if="action" class="facts"><label v-for="field in ['owner','deadline'] as const" :key="field">{{field==='owner'?'负责人':'截止时间'}}<el-select v-model="(draft as Action)[field].status" :disabled="disabled" @change="(draft as Action)[field].value=(draft as Action)[field].status==='specified'?'':null"><el-option value="specified" label="明确内容 / 人工补充"/><el-option value="not_mentioned" label="未提及"/><el-option value="to_confirm" label="待确认"/></el-select><el-input v-if="(draft as Action)[field].status==='specified'" v-model="(draft as Action)[field].value" :disabled="disabled" placeholder="填写内容"/></label></div>
   <div class="card-actions"><span class="muted">完成编辑后，仍需点击顶部“保存纪要”或“保存修改”。</span><el-button link @click="emit('evidence')">查看依据（{{item.source_refs.length}}）</el-button><el-button :disabled="disabled" @click="cancel">取消编辑</el-button><el-button type="primary" :disabled="disabled" @click="done">完成编辑</el-button></div>
  </template>
  <template v-else>
   <div class="card-main"><span class="item-number">{{number}}</span><p class="item-content">{{item.content}}</p><el-button v-if="!readOnly" link :disabled="disabled" @click="begin">编辑</el-button></div>
   <dl v-if="action" class="action-facts"><div><dt>负责人</dt><dd :class="{attention:(item as Action).owner.status!=='specified'}">{{factText((item as Action).owner)}}</dd></div><div><dt>截止时间</dt><dd :class="{attention:(item as Action).deadline.status!=='specified'}">{{(item as Action).deadline_resolution?.value||factText((item as Action).deadline)}}<small v-if="(item as Action).deadline_resolution" class="deadline-note">原始表达：{{(item as Action).deadline_resolution?.original||factText((item as Action).deadline)}}<br>{{(item as Action).deadline_resolution?.note}}<br>换算基准：{{(item as Action).deadline_resolution?.basis?.replace('T',' ')||'未记录'}}</small><small v-else-if="(item as Action).deadline.status==='specified'" class="deadline-note">保留原始表达，保存后更新日期换算。</small></dd></div></dl>
   <div class="card-footer"><div class="provenance"><span :class="item.edited?'manual-tag':'origin-tag'">{{item.edited?(item.source_refs.length?'人工修改 / 补充':'人工新增'):'AI生成'}}</span><span :class="item.reviewed?'reviewed-tag':'pending-tag'">{{item.reviewed?(item.reviewed_at?'已核对':'已核对 · 待保存'):'未标记核对'}}</span><small v-if="item.reviewed_at">{{new Date(item.reviewed_at).toLocaleString('zh-CN')}}</small></div><div class="card-actions"><el-button link @click="emit('evidence')">查看依据（{{item.source_refs.length}}）</el-button><el-button v-if="!readOnly" link :disabled="disabled||!canReview" :title="canReview?'核对标记将在保存后保留':'请先保存内容修改，再标记核对'" @click="emit('review')">{{item.reviewed?'撤销核对':'标为已核对'}}</el-button><el-button v-if="!readOnly" link type="danger" :disabled="disabled" @click="emit('remove')">移除</el-button></div></div>
   <p v-if="item.edited" class="muted provenance-note">人工补充内容以保存时的确认为准，原文仅供对照。</p>
  </template>
 </article>
</template>

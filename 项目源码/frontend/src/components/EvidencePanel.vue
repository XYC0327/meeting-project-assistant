<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { Ref, Segment } from '../api/types'
const props=defineProps<{segments:Segment[];refs:Ref[];edited:boolean;label:string;canPrev:boolean;canNext:boolean}>()
const emit=defineEmits<{previous:[];next:[]}>()
const full=ref(false), host=ref<HTMLElement|null>(null)
const context=computed(()=>props.segments.filter((s,i,all)=>full.value||props.refs.some(r=>r.segment_id===s.segment_id||r.segment_id===all[i-1]?.segment_id||r.segment_id===all[i+1]?.segment_id)))
const cited=(s:Segment)=>props.refs.some(r=>r.segment_id===s.segment_id)
function parts(s:Segment) {
 const quotes=props.refs.filter(r=>r.segment_id===s.segment_id).map(r=>r.quote).sort((a,b)=>b.length-a.length)
 const result:{text:string;highlight:boolean}[]=[];let index=0
 while(index<s.text.length){const q=quotes.find(q=>s.text.startsWith(q,index));const text=q||String.fromCodePoint(s.text.codePointAt(index)!);const highlight=!!q;const last=result[result.length-1];if(last&&last.highlight===highlight)last.text+=text;else result.push({text,highlight});index+=text.length}
 return result
}
watch(()=>[props.refs,props.label],async()=>{await nextTick();host.value?.querySelector('.evidence.cited')?.scrollIntoView({block:'nearest'})},{flush:'post'})
</script>
<template>
 <div ref="host" class="evidence-content"><div class="section-head evidence-controls"><strong>{{label}}</strong><div><el-button size="small" :disabled="!canPrev" @click="emit('previous')">上一条</el-button><el-button size="small" :disabled="!canNext" @click="emit('next')">下一条</el-button></div></div>
  <el-alert :title="edited?'此条经过人工修改，原引用仅供核查，不证明补充内容。':'高亮内容与该版本原文逐字匹配，请核查是否支持结论。'" :type="edited?'warning':'info'" :closable="false"/>
  <p v-if="!refs.length" class="empty">此条没有原文依据，人工新增内容需自行核查。</p><el-button v-else link @click="full=!full">{{full?'只看引用与上下文':'查看该版本全文'}}</el-button>
  <div v-for="segment in context" :key="segment.segment_id" class="evidence" :class="{cited:cited(segment)}"><small>{{cited(segment)?'引用片段':'上下文'}} · 第 {{segments.findIndex(s=>s.segment_id===segment.segment_id)+1}} 段</small><p><template v-for="(part,i) in parts(segment)" :key="i"><mark v-if="part.highlight">{{part.text}}</mark><template v-else>{{part.text}}</template></template></p></div>
  <details v-if="refs.length" class="reference-details"><summary>引用详细信息</summary><p v-for="(r,i) in refs" :key="i">{{r.segment_id}}</p></details>
 </div>
</template>

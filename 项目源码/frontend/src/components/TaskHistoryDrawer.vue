<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, Document } from '@element-plus/icons-vue'
import type { Ref } from '../api/types'
import type { BoardTask } from '../utils/taskBoard'
import { boardTaskNumber, taskHeading } from '../utils/taskBoard'
import { factText } from '../utils/minutes'
import { confirmedReason, taskChangeFields, taskStatusNames } from '../utils/taskHistory'

type Change = { id: string; task_id: string; batch_id: string; before: BoardTask | null; after: BoardTask; refs: Ref[]; reason: string; created_at: string; confirmation_method?: string }
type Meeting = { id: string; title: string; meeting_time: string | null }
const props = defineProps<{ modelValue: boolean; task: BoardTask | null; changes: Change[]; meetings: Meeting[]; batches: { id: string; meeting_id: string }[]; busy: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; evidence: [string, Ref[]] }>()
const history = computed(() => props.changes.filter(change => change.task_id === props.task?.id).slice().sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)))
const confirmation = (method?: string) => method === 'manual' ? '人工确认' : method === 'automatic' ? '自动确认' : '未记录'
const meeting = (id?: string) => props.meetings.find(item => item.id === id)
function meetingLabel(id?: string) {
  const index = props.meetings.findIndex(item => item.id === id)
  const item = meeting(id)
  return item ? `第 ${props.meetings.length - index} 场 · ${item.meeting_time?.slice(0, 10) || '时间未记录'}` : '来源未记录'
}
const sourceMeeting = (change: Change) => props.batches.find(batch => batch.id === change.batch_id)?.meeting_id
function dateTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '时间未记录' : date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}
function changeKind(change: Change) {
  if (!change.before) return { label: '新建任务', tone: 'created' }
  if (change.before.status !== change.after.status && change.after.status === 'completed') return { label: '任务完成', tone: 'completed' }
  if (change.before.status !== change.after.status && change.after.status === 'cancelled') return { label: '任务取消', tone: 'cancelled' }
  return { label: '任务调整', tone: 'updated' }
}
const statusType = (status: string) => status === 'completed' ? 'success' : status === 'in_progress' ? 'primary' : 'info'
</script>

<template>
  <el-drawer :model-value="modelValue" title="任务详情与历史" size="min(720px,100vw)" class="task-history-drawer" append-to-body @update:model-value="emit('update:modelValue', $event)">
    <template v-if="task">
      <section class="task-overview">
        <div class="task-overview-top"><span class="history-task-number">{{ boardTaskNumber(task) }}</span><el-tag :type="statusType(task.status)" effect="light" size="small">{{ taskStatusNames[task.status] || task.status }}</el-tag></div>
        <h2>{{ taskHeading(task.content) }}</h2>
        <details v-if="taskHeading(task.content) !== task.content" class="task-description"><summary>完整任务内容</summary><p>{{ task.content }}</p></details>
        <dl class="task-overview-facts">
          <div><dt>负责人</dt><dd>{{ factText(task.owner) }}</dd></div>
          <div><dt>截止时间</dt><dd>{{ factText(task.deadline) }}</dd></div>
          <div class="fact-meeting"><dt>来源会议</dt><dd>{{ meeting(task.origin_meeting_id)?.title || '来源未记录' }}<small>{{ meetingLabel(task.origin_meeting_id) }}</small></dd></div>
          <div><dt>确认方式</dt><dd><el-tag effect="plain" :type="task.confirmation_method ? 'success' : 'info'" size="small">{{ confirmation(task.confirmation_method) }}</el-tag></dd></div>
        </dl>
        <div class="task-latest"><span class="latest-dot" /><div><span>最近更新</span><strong>{{ meeting(task.latest_meeting_id)?.title || '来源未记录' }}</strong><small>{{ meetingLabel(task.latest_meeting_id) }}</small></div></div>
      </section>
      <section class="task-history-section" aria-label="任务变化记录">
        <div class="history-section-heading"><h3>任务历史 <span>{{ history.length }}</span></h3><small>最近更新在前</small></div>
        <ol v-if="history.length" class="task-history-timeline">
          <li v-for="(change, index) in history" :key="change.id" class="task-history-event" :class="changeKind(change).tone">
            <span class="timeline-dot" aria-hidden="true" />
            <article class="task-change-card">
              <div class="change-card-heading"><div><h4>{{ changeKind(change).label }}</h4><span v-if="index === 0" class="latest-label">最新</span></div><el-tag effect="plain" :type="change.confirmation_method ? 'success' : 'info'" size="small">{{ confirmation(change.confirmation_method) }}</el-tag></div>
              <p class="change-source"><el-icon><Document /></el-icon><span>{{ meeting(sourceMeeting(change))?.title || '来源未记录' }}</span></p>
              <div class="change-meta"><span>{{ meetingLabel(sourceMeeting(change)) }}</span><time :datetime="change.created_at">确认于 {{ dateTime(change.created_at) }}</time></div>
              <div class="task-field-changes" aria-label="本次字段变更">
                <div v-for="field in taskChangeFields(change.before, change.after)" :key="field.key" class="task-field-change"><span class="field-label">{{ field.label }}</span><span class="field-before">{{ field.before }}</span><el-icon class="field-arrow"><ArrowRight /></el-icon><strong class="field-after">{{ field.after }}</strong></div>
                <p v-if="!taskChangeFields(change.before, change.after).length" class="history-no-fields">任务字段未变化，本次补充进展说明。</p>
              </div>
              <blockquote v-if="change.refs[0]" class="history-quote"><span>原文依据</span><p>{{ change.refs[0].quote }}</p></blockquote>
              <details v-if="change.refs.length > 1" class="more-evidence"><summary>其余依据（{{ change.refs.length - 1 }}）</summary><blockquote v-for="(source, quoteIndex) in change.refs.slice(1)" :key="quoteIndex" class="history-quote"><p>{{ source.quote }}</p></blockquote></details>
              <p v-if="change.reason" class="change-reason">{{ confirmedReason(change.reason) }}</p>
              <div class="change-card-footer"><el-button link type="primary" :disabled="busy || !change.refs.length" @click="emit('evidence', change.batch_id, change.refs)">查看此次变化原文 <el-icon><ArrowRight /></el-icon></el-button></div>
            </article>
          </li>
        </ol>
        <div v-else class="history-empty">暂无任务变化记录</div>
      </section>
    </template>
  </el-drawer>
</template>

<style>
.task-history-drawer{background:var(--app-surface-soft);color:var(--app-text-strong)}.task-history-drawer .el-drawer__header{margin:0;padding:20px 26px;border-bottom:1px solid var(--app-border);background:var(--app-surface)}.task-history-drawer .el-drawer__title{font-size:15px;font-weight:600;color:var(--app-muted)}.task-history-drawer .el-drawer__body{padding:0;overflow-x:hidden}.task-overview{padding:24px 28px;background:linear-gradient(135deg,var(--app-surface) 55%,var(--app-surface-soft));border-bottom:1px solid var(--app-border)}.task-overview-top{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}.history-task-number{padding:5px 9px;color:var(--app-accent);background:var(--app-accent-soft);border:1px solid var(--app-accent-border);border-radius:6px;font:600 12px ui-monospace,Consolas,monospace}.task-overview h2{font-size:22px;color:var(--app-text-strong);line-height:1.55;margin:0 0 12px;font-weight:650;overflow-wrap:anywhere}.task-description{font-size:12px;line-height:1.75;margin-bottom:18px}.task-description summary{color:var(--app-muted);cursor:pointer;list-style:revert}.task-description p{margin:10px 0;padding:12px;background:var(--app-surface-soft);border-radius:6px;color:var(--app-muted);white-space:pre-wrap;overflow-wrap:anywhere}.task-overview-facts{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:20px 24px;margin:22px 0}.task-overview-facts>div{min-width:0}.task-overview-facts dt{color:var(--app-muted);font-size:12px;margin-bottom:7px}.task-overview-facts dd{font-size:14px;margin:0;color:var(--app-text-strong);line-height:1.6;overflow-wrap:anywhere}.task-overview-facts small{display:block;margin-top:4px;color:var(--app-muted);font-size:11px}.task-latest{display:flex;align-items:flex-start;gap:10px;border:1px solid var(--app-border);background:var(--app-accent-soft);border-radius:8px;padding:12px 14px}.latest-dot{flex:0 0 6px;height:6px;border-radius:50%;background:#579771;margin-top:7px}.task-latest>div{min-width:0}.task-latest span:not(.latest-dot){font-size:11px;color:var(--app-muted);display:block;margin-bottom:4px}.task-latest strong{font-size:13px;font-weight:500;line-height:1.6;color:var(--app-accent);overflow-wrap:anywhere}.task-latest small{display:block;color:var(--app-muted);font-size:11px;margin-top:3px}.task-history-section{padding:26px 28px 36px}.history-section-heading{display:flex;align-items:center;justify-content:space-between;margin-bottom:22px}.history-section-heading h3{font-size:15px;margin:0;color:var(--app-text-strong)}.history-section-heading h3 span{display:inline-block;min-width:23px;padding:2px 6px;background:var(--app-accent-soft);color:var(--app-muted);border-radius:12px;font-size:11px;margin-left:6px;text-align:center}.history-section-heading>small{font-size:11px;color:var(--app-muted)}.task-history-timeline{list-style:none;margin:0;padding:0 0 0 20px}.task-history-event{position:relative;padding:0 0 22px 0}.task-history-event:before{content:'';position:absolute;left:-17px;top:11px;bottom:-11px;width:1px;background:var(--app-accent-soft)}.task-history-event:last-child:before{bottom:calc(100% - 11px)}.timeline-dot{position:absolute;left:-21px;top:9px;width:9px;height:9px;border:2px solid var(--app-border);border-radius:50%;background:#c49848;box-shadow:0 0 0 2px var(--app-accent-soft)}.task-history-event.completed .timeline-dot{background:#579671;box-shadow:0 0 0 2px #e2ede2}.task-history-event.created .timeline-dot{background:#7496c0;box-shadow:0 0 0 2px #e3eaf1}.task-history-event.cancelled .timeline-dot{background:var(--app-muted)}.task-change-card{padding:18px 20px;border:1px solid var(--app-border);border-radius:11px;background:var(--app-surface);box-shadow:0 3px 12px color-mix(in srgb,var(--app-accent) 6.27%,transparent)}.change-card-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.change-card-heading>div{display:flex;align-items:center;gap:8px}.change-card-heading h4{margin:0;font-size:14px;font-weight:650;color:var(--app-text-strong)}.latest-label{color:var(--app-muted);background:var(--app-accent-soft);font-size:10px;padding:3px 6px;border-radius:4px}.change-source{display:flex;align-items:flex-start;gap:7px;color:var(--app-accent);font-size:12px;line-height:1.6;margin:14px 0 5px}.change-source .el-icon{flex-shrink:0;margin-top:3px}.change-source span{overflow-wrap:anywhere}.change-meta{display:flex;align-items:center;justify-content:space-between;gap:5px 12px;flex-wrap:wrap;color:var(--app-muted);font-size:10px;line-height:1.7;padding-left:19px}.task-field-changes{margin:16px 0;padding-top:12px;border-top:1px solid var(--app-border)}.task-field-change{display:grid;grid-template-columns:58px minmax(0,1fr) 16px minmax(0,1fr);gap:8px;align-items:start;margin:10px 0;font-size:12px;line-height:1.75}.field-label{color:var(--app-muted)}.field-before{color:var(--app-muted);overflow-wrap:anywhere;white-space:pre-wrap}.field-arrow{color:var(--app-border);margin-top:4px}.field-after{font-weight:500;color:var(--app-text-strong);overflow-wrap:anywhere;white-space:pre-wrap}.history-no-fields{font-size:12px;color:var(--app-muted)}.history-quote{margin:14px 0 10px;padding:12px 14px;border:0;border-left:3px solid #d6b76a;background:#fcf9ed;border-radius:0 7px 7px 0;font-size:12px;color:#8b805f;line-height:1.85}.history-quote>span{display:block;font-size:10px;color:#b19c65;margin-bottom:4px}.history-quote p{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.more-evidence{margin:8px 0;font-size:11px;color:var(--app-muted)}.more-evidence summary{cursor:pointer}.change-reason{font-size:11px;color:var(--app-muted);line-height:1.85;margin:12px 0;overflow-wrap:anywhere}.change-card-footer{border-top:1px solid var(--app-border);padding-top:10px;margin-top:14px;display:flex;justify-content:flex-end}.change-card-footer .el-button{font-size:12px;gap:6px}.history-empty{border:1px dashed var(--app-border);border-radius:9px;padding:24px;text-align:center;font-size:13px;color:var(--app-muted)}.task-history-drawer .el-tag{border-radius:4px}
@media(max-width:520px){.task-history-drawer .el-drawer__header{padding:16px 18px}.task-overview{padding:20px}.task-overview h2{font-size:20px}.task-overview-facts{gap:16px;grid-template-columns:1fr 1fr}.task-history-section{padding:22px 18px}.task-change-card{padding:15px 13px}.task-field-change{grid-template-columns:50px minmax(0,1fr) 12px minmax(0,1fr);gap:5px;font-size:11px}.change-meta{padding-left:0}.history-section-heading>small{font-size:10px}}
</style>

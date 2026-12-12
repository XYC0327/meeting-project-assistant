<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Refresh, Search, ArrowRight } from '@element-plus/icons-vue'
import { factText } from '../utils/minutes'
import { boardTaskNumber, taskHeading, taskNeedsInfo, taskIsOverdue, boardFilters, matchesBoardFilter } from '../utils/taskBoard'
import type { BoardTask, BoardFilter } from '../utils/taskBoard'

type Meeting = { id: string; title: string; meeting_time: string | null }
const props = defineProps<{ tasks: BoardTask[]; meetings: Meeting[]; busy: boolean }>()
const emit = defineEmits<{ refresh: []; open: [BoardTask]; review: [] }>()
const search = ref(''), view = ref<BoardFilter>('all'), now = ref(Date.now())
let clock: ReturnType<typeof setInterval> | undefined
onMounted(() => { clock = setInterval(() => { now.value = Date.now() }, 30000) })
onUnmounted(() => clearInterval(clock))
const names: Record<string, string> = { pending: '待开始', in_progress: '进行中', completed: '已完成', cancelled: '已取消' }
const statusTypes: Record<string, 'info' | 'primary' | 'success' | 'warning'> = { pending: 'info', in_progress: 'primary', completed: 'success', cancelled: 'info' }
const metrics = computed(() => boardFilters.map(filter => ({ ...filter, count: props.tasks.filter(t => matchesBoardFilter(t, filter.id, now.value)).length })))
const visibleTasks = computed(() => props.tasks.filter(task => {
  const keyword = search.value.trim().toLowerCase()
  return matchesBoardFilter(task, view.value, now.value) && `${boardTaskNumber(task)} ${task.content} ${factText(task.owner)}`.toLowerCase().includes(keyword)
}).sort((a, b) => (a.number ?? Number.MAX_SAFE_INTEGER) - (b.number ?? Number.MAX_SAFE_INTEGER)))
const hasFilter = computed(() => view.value !== 'all' || !!search.value)
function clearFilters() { view.value = 'all'; search.value = '' }
function meeting(id?: string) { return props.meetings.find(m => m.id === id) }
function meetingDate(id?: string) { return meeting(id)?.meeting_time?.slice(0, 10) || '时间未记录' }
function meetingLabel(id?: string) {
  const index = props.meetings.findIndex(m => m.id === id)
  return index < 0 ? '来源未记录' : `第 ${props.meetings.length - index} 场`
}
function confirmation(method?: string) { return method === 'manual' ? '人工确认' : method === 'automatic' ? '自动确认' : '未记录' }
function confirmedTime(value?: string) {
  if (!value) return ''
  const time = new Date(value)
  return Number.isNaN(time.getTime()) ? '' : time.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}
function deadlineParts(task: BoardTask) {
  const text = factText(task.deadline)
  const match = /^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2})(?::\d{2})?)?$/.exec(text)
  return { date: match?.[1] || text, time: match?.[2] || '' }
}
</script>

<template>
  <section class="panel task-board" aria-label="项目任务看板">
    <div class="board-toolbar">
      <div class="board-heading"><h2>任务看板</h2><p>查看当前任务安排，点击任务可追溯来源与变化。</p></div>
      <div class="board-controls">
        <el-input v-model="search" clearable placeholder="搜索编号 / 任务 / 负责人" aria-label="搜索项目任务" :prefix-icon="Search" />
        <el-select v-model="view" aria-label="筛选任务">
          <el-option v-for="filter in boardFilters" :key="filter.id" :value="filter.id" :label="filter.label" />
        </el-select>
        <el-button :icon="Refresh" :loading="busy" @click="emit('refresh')">刷新</el-button>
      </div>
    </div>
    <div class="board-metrics" aria-label="任务统计">
      <button v-for="metric in metrics" :key="metric.id" type="button" class="metric-card" :class="[metric.tone, { selected: view === metric.id }]" :aria-pressed="view === metric.id" @click="view = metric.id">
        <strong>{{ metric.count }}</strong><span>{{ metric.label }}</span>
      </button>
    </div>
    <p class="metric-note">待补充、已逾期可与任务状态重叠。</p>
    <div v-if="hasFilter" class="board-filter-summary" role="status"><span>找到 <strong>{{ visibleTasks.length }}</strong> 项任务<span v-if="view !== 'all'"> · {{ metrics.find(m => m.id === view)?.label }}</span></span><el-button link @click="clearFilters">清除筛选</el-button></div>
    <el-table :data="visibleTasks" row-key="id" border stripe class="board-table" :empty-text="tasks.length ? '没有匹配任务，请调整或清除筛选。' : '尚未确认项目任务，先到会议中核查更新建议。'">
      <el-table-column label="编号" width="105" fixed><template #default="{ row }"><span class="task-number">{{ boardTaskNumber(row) }}</span></template></el-table-column>
      <el-table-column label="任务" min-width="280"><template #default="{ row }"><button type="button" class="board-task-title" :title="row.content" @click="emit('open', row)">{{ taskHeading(row.content) }}<el-icon class="task-arrow"><ArrowRight /></el-icon></button><span v-if="taskNeedsInfo(row)" class="task-missing">{{ row.owner.status !== 'specified' ? '负责人待补充' : '截止时间待补充' }}</span></template></el-table-column>
      <el-table-column label="负责人" width="115"><template #default="{ row }"><span :class="{ 'muted-fact': row.owner.status !== 'specified' }">{{ factText(row.owner) }}</span></template></el-table-column>
      <el-table-column label="截止时间" width="145"><template #default="{ row }"><span class="deadline-date" :class="{ overdue: taskIsOverdue(row, now), 'muted-fact': row.deadline.status !== 'specified' }">{{ deadlineParts(row).date }}</span><small v-if="deadlineParts(row).time" class="cell-secondary">{{ deadlineParts(row).time }}<span v-if="taskIsOverdue(row, now)"> · 已逾期</span></small></template></el-table-column>
      <el-table-column label="状态" width="110"><template #default="{ row }"><el-tag :type="statusTypes[row.status] || 'info'" effect="light" size="small" class="task-status"><span class="status-dot" />{{ names[row.status] || row.status }}</el-tag></template></el-table-column>
      <el-table-column label="确认方式" width="115"><template #default="{ row }"><el-tag :type="row.confirmation_method ? 'success' : 'info'" effect="plain" size="small">{{ confirmation(row.confirmation_method) }}</el-tag></template></el-table-column>
      <el-table-column label="来源会议" min-width="210"><template #default="{ row }"><span class="cell-meeting" :title="meeting(row.origin_meeting_id)?.title">{{ meeting(row.origin_meeting_id)?.title || '来源未记录' }}</span><small class="cell-secondary">{{ meetingLabel(row.origin_meeting_id) }} · {{ meetingDate(row.origin_meeting_id) }}</small></template></el-table-column>
      <el-table-column label="最近更新" min-width="215"><template #default="{ row }"><span class="cell-meeting" :title="meeting(row.latest_meeting_id)?.title">{{ meeting(row.latest_meeting_id)?.title || '来源未记录' }}</span><small class="cell-secondary">{{ meetingLabel(row.latest_meeting_id) }} · {{ meetingDate(row.latest_meeting_id) }}</small><small v-if="row.confirmed_at" class="cell-secondary">更新于 {{ confirmedTime(row.confirmed_at) }}</small></template></el-table-column>
    </el-table>
    <div class="board-footer"><span>共 {{ tasks.length }} 项任务<span v-if="hasFilter">，当前显示 {{ visibleTasks.length }} 项</span> · 点击任务查看完整内容与变化历史</span><el-button v-if="!tasks.length" type="primary" plain @click="emit('review')">去核查会议更新建议 →</el-button></div>
  </section>
</template>

<style scoped>
.task-board{padding:24px;background:var(--app-surface);--el-table-border-color:#e6e9ed;--el-table-header-bg-color:var(--app-surface);--el-table-row-hover-bg-color:var(--app-surface-soft);--el-table-tr-bg-color:var(--app-surface);--el-table-text-color:var(--app-muted);--el-table-header-text-color:var(--app-muted)}
.board-toolbar{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:20px;flex-wrap:wrap}.board-heading h2{margin:0 0 7px;font-size:20px;color:var(--app-text-strong)}.board-heading p{margin:0;color:var(--app-muted);font-size:13px;line-height:1.6}.board-controls{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.board-controls>.el-input{width:280px}.board-controls>.el-select{width:155px}.board-controls>.el-button{margin-left:0}.board-metrics{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:12px;margin-bottom:20px}.metric-card{padding:16px 18px;border:1px solid var(--app-border);border-radius:10px;background:var(--app-surface);text-align:left;cursor:pointer;transition:border-color .15s,box-shadow .15s,background .15s}.metric-card strong{display:block;font-size:25px;line-height:1.2;font-weight:650;color:var(--app-text-strong);font-variant-numeric:tabular-nums}.metric-card span{display:block;margin-top:7px;font-size:12px;color:var(--app-muted)}.metric-card.pending strong{color:var(--app-muted)}.metric-card.cancelled strong{color:var(--app-muted)}.metric-note{font-size:11px;color:var(--app-muted);margin:-8px 0 17px;line-height:1.6}.metric-card.progress strong{color:#3676bd}.metric-card.complete strong{color:#33815c}.metric-card.missing strong{color:#ba812b}.metric-card.overdue strong{color:#c35848}.metric-card.selected{border-color:var(--app-accent-border);background:var(--app-surface);box-shadow:0 0 0 2px var(--app-accent-soft),0 3px 8px color-mix(in srgb,var(--app-accent) 6.27%,transparent)}.metric-card:hover{border-color:var(--app-border);background:var(--app-surface-soft)}.metric-card:focus-visible,.board-task-title:focus-visible{outline:2px solid var(--app-accent);outline-offset:3px}.board-filter-summary{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:var(--app-muted);margin:-3px 0 12px}.task-number{display:inline-block;background:var(--app-accent-soft);color:var(--app-accent);border:1px solid var(--app-accent-border);border-radius:6px;padding:5px 8px;font:600 12px ui-monospace,Consolas,monospace;white-space:nowrap}.board-task-title{display:flex;align-items:center;gap:8px;border:0;background:none;padding:0;text-align:left;font-size:14px;line-height:1.65;color:var(--app-text-strong);font-weight:600;cursor:pointer;overflow-wrap:anywhere}.board-task-title:hover{color:var(--app-accent)}.task-arrow{flex-shrink:0;font-size:12px;color:var(--app-muted)}.task-missing{display:block;font-size:11px;color:#ae7b2b;margin-top:5px}.muted-fact{color:var(--app-muted)}.deadline-date{font-variant-numeric:tabular-nums;font-size:13px}.deadline-date.overdue{color:#bf5948}.cell-secondary{display:block;margin-top:5px;color:var(--app-muted);font-size:11px;line-height:1.5;font-variant-numeric:tabular-nums}.cell-meeting{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:13px;line-height:1.6}.task-status{font-weight:500}.status-dot{display:inline-block;width:5px;height:5px;border-radius:50%;background:currentColor;margin-right:5px;vertical-align:middle}.board-footer{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:15px;font-size:12px;color:var(--app-muted);line-height:1.6}.board-table{width:100%;border-radius:7px;overflow:hidden}.board-table :deep(th.el-table__cell){font-size:13px;font-weight:600;padding:13px 0}.board-table :deep(td.el-table__cell){padding:16px 0}.board-table :deep(.cell){padding:0 16px}.board-table :deep(.el-table__row--striped td.el-table__cell){background:var(--app-surface)}.board-table :deep(.el-tag){border-radius:4px}.board-table :deep(.el-scrollbar__bar.is-horizontal){height:8px}
@media(max-width:1150px){.board-metrics{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:1050px){.board-toolbar{align-items:flex-start}.board-controls{width:100%}.board-controls>.el-input{flex:1;min-width:200px}.board-metrics{gap:9px}.metric-card{padding:14px}}
@media(max-width:600px){.task-board{padding:16px}.board-controls>.el-input{width:100%;flex-basis:100%}.board-controls>.el-select{flex:1}.board-metrics{grid-template-columns:repeat(3,minmax(0,1fr))}.metric-card{padding:12px}.metric-card strong{font-size:22px}.board-footer{align-items:flex-start;flex-direction:column}.board-table :deep(.cell){padding:0 12px}}
</style>

import type { Fact } from '../api/types'

export type BoardTask = {
  id: string; content: string; owner: Fact; deadline: Fact; status: string;
  number?: number; confirmation_method?: string; confirmed_at?: string;
  origin_meeting_id?: string; latest_meeting_id?: string;
}
export const boardTaskNumber = (task: BoardTask) => task.number ? `T-${String(task.number).padStart(3, '0')}` : task.id.slice(0, 8)
export const isActiveTask = (task: BoardTask) => task.status === 'pending' || task.status === 'in_progress'
export const taskNeedsInfo = (task: BoardTask) => isActiveTask(task) && (task.owner.status !== 'specified' || !task.owner.value?.trim() || task.deadline.status !== 'specified' || !task.deadline.value?.trim())

// Only unambiguous dates qualify for overdue alerts. Date-only deadlines last through that day.
export function deadlineTime(fact: Fact): number | null {
  if (fact.status !== 'specified' || !fact.value) return null
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?$/.exec(fact.value.trim())
  if (!match) return null
  const [, y, m, d, h, min, sec] = match
  const year = Number(y), month = Number(m), day = Number(d)
  const hour = h === undefined ? 23 : Number(h), minute = min === undefined ? 59 : Number(min), second = sec === undefined ? (h === undefined ? 59 : 0) : Number(sec)
  const date = new Date(year, month - 1, day, hour, minute, second, h === undefined ? 999 : 0)
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day || hour > 23 || minute > 59 || second > 59) return null
  return date.getTime()
}
export const taskIsOverdue = (task: BoardTask, now: number) => {
  const deadline = deadlineTime(task.deadline)
  return isActiveTask(task) && deadline !== null && deadline < now
}
export const boardFilters = [
  { id: 'all', label: '全部任务', tone: 'all' },
  { id: 'pending', label: '待开始', tone: 'pending' },
  { id: 'in_progress', label: '进行中', tone: 'progress' },
  { id: 'completed', label: '已完成', tone: 'complete' },
  { id: 'cancelled', label: '已取消', tone: 'cancelled' },
  { id: 'missing', label: '待补充', tone: 'missing' },
  { id: 'overdue', label: '已逾期', tone: 'overdue' },
] as const
export type BoardFilter = typeof boardFilters[number]['id']
export function matchesBoardFilter(task: BoardTask, filter: BoardFilter, now: number): boolean {
  if (filter === 'all') return true
  if (filter === 'missing') return taskNeedsInfo(task)
  if (filter === 'overdue') return taskIsOverdue(task, now)
  return task.status === filter
}
export function taskHeading(content: string): string {
  const clauses = content.trim().split(/[，；。\n]/).filter(Boolean)
  let heading = clauses.shift() || content
  while (heading.length < 6 && clauses.length) heading += `，${clauses.shift()}`
  return heading.length > 48 ? `${heading.slice(0, 48)}…` : heading
}

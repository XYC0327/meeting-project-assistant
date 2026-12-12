import type { BoardTask } from './taskBoard'
const factText = (fact: BoardTask['owner']) => fact.status === 'specified' ? fact.value || '未填写' : fact.status === 'to_confirm' ? '待确认' : '未提及'

export const taskStatusNames: Record<string, string> = { pending: '待开始', in_progress: '进行中', completed: '已完成', cancelled: '已取消' }
export function taskChangeFields(before: BoardTask | null, after: BoardTask) {
  const fields = [
    { key: 'content', label: '任务', before: before?.content ?? '—', after: after.content, changed: !before || before.content !== after.content },
    ...(['owner', 'deadline'] as const).map(key => ({ key, label: key === 'owner' ? '负责人' : '截止时间', before: before ? factText(before[key]) : '—', after: factText(after[key]), changed: !before || before[key].status !== after[key].status || before[key].value !== after[key].value })),
    { key: 'status', label: '状态', before: before ? taskStatusNames[before.status] || before.status : '—', after: taskStatusNames[after.status] || after.status, changed: !before || before.status !== after.status },
  ]
  return fields.filter(field => field.changed)
}

// Present legacy confirmation records without altering the stored audit trail.
export function confirmedReason(reason:string):string {
 return reason.replace(/（经用户确认；调整内容需复核）/g,'（已人工确认。）').replace(/等待人工确认项目归属与任务内容。/g,'已人工确认项目归属与任务内容。')
}

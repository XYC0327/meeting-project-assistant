import type { Action, Fact, Item, Minutes } from '../api/types'
export const factText = (f: Fact) => f.status === 'specified' ? f.value || '未填写' : f.status === 'to_confirm' ? '待确认' : '未提及'
export const needsCompletion = (a: Action) => a.owner.status !== 'specified' || a.deadline.status !== 'specified'
export function missingStats(minutes: Minutes) {
 return {tasks: minutes.action_items.filter(needsCompletion).length, owners: minutes.action_items.filter(a=>a.owner.status!=='specified').length, deadlines:minutes.action_items.filter(a=>a.deadline.status!=='specified').length}
}
export function sameContent(a?: Item, b?: Item) {
 if(!a || !b) return false
 const fields=(item:Item)=>[item.id,item.content,item.source_refs,'owner' in item?(item as Action).owner:null,'deadline' in item?(item as Action).deadline:null]
 return JSON.stringify(fields(a))===JSON.stringify(fields(b))
}

import test from 'node:test'
import assert from 'node:assert/strict'
import { deadlineTime, taskIsOverdue, taskNeedsInfo, boardFilters, matchesBoardFilter } from '../src/utils/taskBoard.ts'
import type { BoardTask } from '../src/utils/taskBoard.ts'

const task: BoardTask = { id:'sample', content:'阶段报告', owner:{status:'specified',value:'许宁'}, deadline:{status:'specified',value:'2026-12-21'}, status:'pending' }
test('a date-only deadline remains valid throughout its last day', () => {
  assert.equal(taskIsOverdue(task, new Date(2026,11,21,23,0).getTime()),false)
  assert.equal(taskIsOverdue(task, new Date(2026,11,22,0,0).getTime()),true)
})
test('completed and cancelled work is excluded from current overdue and missing counts', () => {
  for (const status of ['completed','cancelled']) {
    const closed = {...task,status,owner:{status:'to_confirm' as const,value:null}}
    assert.equal(taskNeedsInfo(closed),false)
    assert.equal(taskIsOverdue(closed,new Date(2027,0,1).getTime()),false)
  }
  assert.equal(taskNeedsInfo({...task,deadline:{status:'not_mentioned',value:null}}),true)
})
test('unknown, relative, and impossible dates never produce a false overdue alert', () => {
  for (const value of ['下周一','12月21日17点前','2026-02-30','2026-12-21 25:00']) assert.equal(deadlineTime({status:'specified',value}),null)
  assert.equal(deadlineTime({status:'to_confirm',value:null}),null)
})
test('status and attention filters select the same tasks for both cards and dropdown', () => {
  const now = new Date(2026,11,22).getTime()
  const tasks: BoardTask[] = [
    {...task,id:'pending'},
    {...task,id:'progress',status:'in_progress'},
    {...task,id:'done',status:'completed'},
    {...task,id:'cancelled',status:'cancelled',deadline:{status:'to_confirm',value:null}},
    {...task,id:'missing',deadline:{status:'not_mentioned',value:null}},
  ]
  const memberships = Object.fromEntries(boardFilters.map(filter => [filter.id,tasks.filter(t=>matchesBoardFilter(t,filter.id,now)).map(t=>t.id)]))
  assert.deepEqual(memberships,{
    all:['pending','progress','done','cancelled','missing'],pending:['pending','missing'],in_progress:['progress'],completed:['done'],cancelled:['cancelled'],missing:['missing'],overdue:['pending','progress'],
  })
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { taskChangeFields } from '../src/utils/taskHistory.ts'
import type { BoardTask } from '../src/utils/taskBoard.ts'

const original: BoardTask = {id:'task',content:'复核试采结果',owner:{status:'to_confirm',value:null},deadline:{status:'not_mentioned',value:null},status:'pending'}
test('filling a missing owner and date retains before/after distinctions',()=>{
  const updated: BoardTask={...original,owner:{status:'specified',value:'许宁'},deadline:{status:'specified',value:'2026-12-16 17:00'},status:'in_progress'}
  assert.deepEqual(taskChangeFields(original,updated).map(f=>[f.label,f.before,f.after]),[
    ['负责人','待确认','许宁'],['截止时间','未提及','2026-12-16 17:00'],['状态','待开始','进行中'],
  ])
  assert.deepEqual(taskChangeFields(updated,{...updated,status:'completed'}).map(f=>f.key),['status'])
})
test('new tasks show all initial values; no-change records do not invent a change',()=>{
  assert.equal(taskChangeFields(null,original).length,4)
  assert.equal(taskChangeFields(original,original).length,0)
  assert.deepEqual(taskChangeFields(original,{...original,deadline:{status:'to_confirm',value:null}}).map(f=>[f.label,f.before,f.after]),[['截止时间','未提及','待确认']])
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { missingStats, needsCompletion, sameContent } from '../src/utils/minutes.ts'
import type { Minutes, Action, Item } from '../src/api/types.ts'
const specified={status:'specified',value:'研发组'} as const
const missing={status:'not_mentioned',value:null} as const
const pending={status:'to_confirm',value:null} as const
const item:Item={id:'a',content:'任务',source_refs:[],edited:false}
const a=(id:string,owner:Action['owner'],deadline:Action['deadline']):Action=>({...item,id,owner,deadline})
test('missing summary counts tasks once and fields independently',()=>{
 const result:Minutes={summary:'',summary_edited:false,decisions:[],open_questions:[],action_items:[a('a',missing,pending),a('b',specified,missing),a('c',specified,specified)]}
 assert.deepEqual(missingStats(result),{tasks:2,owners:1,deadlines:2})
 assert.equal(result.action_items.filter(needsCompletion).length,2)
})
test('review toggles do not change content, field changes do',()=>{
 assert.ok(sameContent(item,{...item,reviewed:true,reviewed_at:'now'}))
 assert.ok(!sameContent(item,{...item,content:'修改'}))
 assert.ok(!sameContent(a('a',missing,pending),a('a',specified,pending)))
 assert.ok(!sameContent(undefined,item))
})

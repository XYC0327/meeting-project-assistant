import test from 'node:test'
import assert from 'node:assert/strict'
import { confirmedReason } from '../src/utils/taskHistory.ts'
import { userMessage } from '../src/utils/userMessage.ts'

test('confirmed history keeps the business reason without a pending-confirmation instruction',()=>{
 const stored='由已保存纪要行动项建立，等待人工确认项目归属与任务内容。（经用户确认；调整内容需复核）'
 const shown=confirmedReason(stored)
 assert.ok(shown.includes('由已保存纪要行动项建立'))
 assert.ok(shown.includes('已人工确认'))
 assert.ok(!shown.includes('等待人工确认')&&!shown.includes('需复核'))
 assert.ok(stored.includes('等待人工确认'))
})
test('configuration and provider errors become actionable user messages',()=>{
 for(const message of ['请配置 backend/.env 的 LLM_API_KEY','鉴权失败，请检查地域与额度']){
  const shown=userMessage(message)
  assert.ok(!/\.env|API_KEY|鉴权|地域|额度/.test(shown))
  assert.ok(shown.includes('维护人员'))
 }
})
test('specific business errors remain useful instead of being replaced by a generic service failure',()=>{
 const message='项目已更新，请刷新后重新确认。'
 assert.equal(userMessage(message),message)
})

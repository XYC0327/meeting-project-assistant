import test from 'node:test'
import assert from 'node:assert/strict'
import {voiceControlIntent} from '../src/utils/voiceControl.ts'

test('natural closing utterances end locally without waiting for server acknowledgement',()=>{
 for(const phrase of ['好的，不要说了，结束吧。','那我们就先这样吧，谢谢。','今天就到这里吧，再见','好，结束聊天吧','停止对话','关闭麦克风','谢谢，再见','拜拜'])assert.equal(voiceControlIntent(phrase),'end',phrase)
})
test('stopping playback keeps conversation open and quoted or negated speech never exits',()=>{
 for(const phrase of ['不要说了','停一下','请停止播报'])assert.equal(voiceControlIntent(phrase),'interrupt',phrase)
 for(const phrase of ['不要结束对话','他说结束吧','“再见”是什么意思','会议结束后谁整理？','任务完成了吗','先这样做再继续讨论','如果我说结束对话会怎样'])assert.equal(voiceControlIntent(phrase),null,phrase)
})

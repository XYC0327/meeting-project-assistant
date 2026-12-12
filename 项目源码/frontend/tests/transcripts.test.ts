import test from 'node:test'
import assert from 'node:assert/strict'
import {renderTranscript,participantNames,completeTranscript,speakerLabel,mergeTranscriptTurns} from '../src/utils/transcripts.ts'
const segments=[{id:'a',speaker_id:'0',start_ms:0,end_ms:100,text:'王悦提到李航🙂。'},{id:'b',speaker_id:null,start_ms:100,end_ms:200,text:'第二段'}]
test('names only replace speaker labels, never names mentioned inside speech',()=>{
 assert.equal(renderTranscript(segments,{'0':'陈晨'}),'陈晨：王悦提到李航🙂。\n发言人待确认：第二段')
 assert.equal(speakerLabel('1',{}),'发言人1')
})
test('roster preserves additions and deduplicates mapped names',()=>assert.deepEqual(participantNames(['手动补充','陈晨'],{'0':'陈晨','1':'赵宁','2':''}),['手动补充','陈晨','赵宁']))
test('incomplete sentence lists never replace the full transcript',()=>{
 assert.equal(completeTranscript(segments,'王悦提到李航🙂。\n第二段'),true)
 assert.equal(completeTranscript(segments,'还有一段王悦提到李航🙂。第二段'),false)
 assert.equal(completeTranscript([],'正文'),false)
})

test('adjacent sentences from one speaker become one editable turn with original IDs and full time range',()=>{
 const raw=[
  {id:'1',speaker_id:'0',start_ms:26000,end_ms:29000,text:'现在有56'},
  {id:'2',speaker_id:'0',start_ms:29000,end_ms:35000,text:'个人正式报名。🙂'},
  {id:'3',speaker_id:'0',start_ms:35000,end_ms:38000,text:'不是之前42个人的意向调查。'},
  {id:'4',speaker_id:'1',start_ms:38000,end_ms:40000,text:'收到。'},
  {id:'5',speaker_id:'0',start_ms:40000,end_ms:41000,text:'下一项。'},
 ]
 const original=JSON.stringify(raw),merged=mergeTranscriptTurns(raw)
 assert.equal(merged.length,3)
 assert.deepEqual(merged[0],{id:'1',speaker_id:'0',start_ms:26000,end_ms:38000,text:'现在有56个人正式报名。🙂不是之前42个人的意向调查。',source_ids:['1','2','3']})
 assert.equal(JSON.stringify(raw),original)
 assert.deepEqual(mergeTranscriptTurns(merged),merged)
})

test('unknown speaker labels do not imply they belong to the same person',()=>{
 assert.equal(mergeTranscriptTurns([{...segments[0]!,speaker_id:null},segments[1]!]).length,2)
})

"""Explicit manual integration probe: synthetic facts only, two provider calls maximum."""
import asyncio,base64,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services import assistant,realtime
from app.core.errors import AppError

SNAPSHOT=dict(scope=dict(kind='meeting',id='synthetic-only',title='合成接口验收',version=1),facts=[dict(kind='action_items',content='整理验收清单',owner=dict(status='specified',value='陈晨'),deadline=dict(status='not_mentioned',value=None),edited=False,evidence_ids=['E123456abcdef'])],evidence=[dict(id='E123456abcdef',meeting_id='synthetic-only',meeting_title='合成接口验收',source_id='synthetic-source',revision_id='synthetic-revision',revision_number=1,segment_id='synthetic:1',quote='安排陈晨整理验收清单，截止时间未提及。')])

class Probe:
    def __init__(self):
        self.queue=asyncio.Queue();self.text='';self.bytes=0;self.interrupted=False;self.cancelled=False;self.sent_interrupt=False;self.ready=False;self.first_audio_ms=None;self.started=time.monotonic();self.error=''
    async def receive_text(self):return json.dumps(await self.queue.get(),ensure_ascii=False)
    async def send_json(self,event):
        kind=event['type']
        if kind=='ready':
            self.ready=True
            await self.queue.put(dict(type='text',text='谁负责整理清单？先说负责人，再详细解释当前记录的证据与信息缺失情况。'))
        if kind=='answer.delta':self.text+=event.get('text','')
        if kind=='audio':
            self.bytes+=len(base64.b64decode(event['data']))
            if self.first_audio_ms is None:self.first_audio_ms=int((time.monotonic()-self.started)*1000)
            if not self.sent_interrupt:
                self.sent_interrupt=True;await self.queue.put(dict(type='interrupt'))
        if kind=='interrupted':self.interrupted=True
        if kind=='answer.done' and event.get('cancelled'):
            self.cancelled=True;await self.queue.put(dict(type='end'))

async def main():
    result=dict(synthetic_data_only=True,text={},realtime={})
    try:
        async def collect():
            answer=''
            async for delta in assistant.answer_stream(SNAPSHOT,'谁负责整理清单？截止时间是什么？',[]):answer+=delta
            return answer
        answer=await asyncio.wait_for(collect(),45)
        ids=assistant.citations(answer,SNAPSHOT)
        result['text']=dict(status='passed' if '陈晨' in answer and ('未提及' in answer or '没有' in answer) and ids else 'needs_review',answer=answer,evidence_ids=ids)
    except Exception as e:result['text']=dict(status='failed',category=type(e).__name__,message=e.message if isinstance(e,AppError) else 'Provider call failed')
    probe=Probe()
    try:
        await asyncio.wait_for(realtime.run(probe,SNAPSHOT),55)
        result['realtime']=dict(status='passed' if probe.ready and probe.bytes>0 and probe.cancelled else 'needs_review',ready=probe.ready,audio_bytes=probe.bytes,answer_text=probe.text,interrupt_sent=probe.interrupted,provider_cancelled=probe.cancelled,connect_to_first_audio_ms=probe.first_audio_ms)
    except Exception as e:result['realtime']=dict(status='failed',category=type(e).__name__,message=e.message if isinstance(e,AppError) else 'Provider connection or protocol failed',ready=probe.ready,audio_bytes=probe.bytes)
    folder=Path(__file__).resolve().parents[2]/'.run';folder.mkdir(exist_ok=True)
    (folder/'voice-real.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:{key:value for key,value in v.items() if key not in ('answer','answer_text')} if isinstance(v,dict) else v for k,v in result.items()},ensure_ascii=True))

if __name__=='__main__':asyncio.run(main())

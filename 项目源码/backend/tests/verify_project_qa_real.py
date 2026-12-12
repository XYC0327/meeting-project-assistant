"""Opt-in read-only QA check of the synthetic SCYM project (3 text calls, 1 voice session)."""
import argparse,asyncio,base64,json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


async def run(out,voice):
    from sqlalchemy import select
    from app.db.session import Session
    from app.models.tracking import Project
    from app.services import assistant,realtime
    from app.services.assistant_retrieval import model_data
    from app.core.config import settings
    with Session() as db:
        p=db.scalar(select(Project).where(Project.title=='SCYM课题',Project.deleted==False))
        if not p:raise SystemExit('Synthetic SCYM project not found; no model request made.')
        s=assistant.context(db,'project',p.id)
    report=dict(synthetic_scyM_only=True,read_only=True,prompt=assistant.PROMPT_VERSION,model=settings.llm_model,
        full_library_chars=len(assistant.pack(model_data(s))),overview_chars=len(assistant.pack(assistant.model_context(s))),
        configured_limit=settings.voice_max_context_chars,text=[],realtime={})
    def write():out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for question in ['项目现在还有哪些任务未完成？请简短说负责人、期限和缺失信息。','基线分析脚本的截止时间从最初到后来怎样调整，现在完成了吗？','数据采集与授权确认最初和后来分别由谁负责，现在完成了吗？']:
        begin=time.monotonic();selected=assistant.prepare_question(s,question);answer='';first=None
        try:
            async for chunk in assistant.answer_stream(selected,question,[]):
                if first is None:first=round((time.monotonic()-begin)*1000)
                answer+=chunk
            ids=assistant.citations(answer,selected)
            row=dict(question=question,answer=answer,evidence_ids=ids,status='received' if answer.strip() and ids else 'needs_review')
        except Exception as exc:row=dict(question=question,status='failed',category=type(exc).__name__)
        row.update(first_text_ms=first,total_ms=round((time.monotonic()-begin)*1000),model_chars=len(assistant.pack(assistant.model_context(selected))),coverage=selected.get('coverage'))
        report['text'].append(row);write();print(row['status'],row['total_ms'],flush=True)
    if voice:
        class Probe:
            def __init__(self):self.queue=asyncio.Queue();self.answers={};self.audio_bytes=0;self.lookups=0;self.ids=[];self.ready=False;self.sent_end=False
            async def receive_text(self):return json.dumps(await self.queue.get(),ensure_ascii=False)
            async def send_json(self,event):
                kind=event['type'];rid=event.get('id','')
                if kind=='ready':
                    self.ready=True
                    await self.queue.put(dict(type='text',text='基线脚本的期限从哪天调整到哪天，目前完成了吗？请先查阅任务历史再简短回答。'))
                if kind=='materials':self.lookups+=1
                if kind=='answer.delta':self.answers[rid]=self.answers.get(rid,'')+event.get('text','')
                if kind=='audio':self.audio_bytes+=len(base64.b64decode(event['data']))
                if kind=='evidence':self.ids=list(dict.fromkeys(self.ids+event.get('ids',[])))
                if kind=='answer.done' and self.answers.get(rid) and not event.get('cancelled') and self.lookups and not self.sent_end:
                    self.sent_end=True;await self.queue.put(dict(type='end'))
        probe=Probe();begin=time.monotonic()
        try:
            await asyncio.wait_for(realtime.run(probe,s),65)
            report['realtime']=dict(status='received' if probe.ready and probe.audio_bytes and probe.lookups else 'needs_review',ready=probe.ready,audio_bytes=probe.audio_bytes,lookup_events=probe.lookups,answers=probe.answers,evidence_ids=probe.ids)
        except Exception as exc:report['realtime']=dict(status='failed',category=type(exc).__name__,ready=probe.ready,audio_bytes=probe.audio_bytes,lookup_events=probe.lookups,answers=probe.answers)
        report['realtime']['total_ms']=round((time.monotonic()-begin)*1000);write();print('realtime',report['realtime']['status'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);parser.add_argument('--voice',action='store_true');args=parser.parse_args()
    if os.getenv('RUN_REAL_LLM')!='1':raise SystemExit('Set RUN_REAL_LLM=1 explicitly.')
    output=Path(args.output).resolve()
    if output.exists():raise SystemExit('Existing evidence retained; use a new path.')
    output.parent.mkdir(parents=True,exist_ok=True)
    asyncio.run(run(output,args.voice))

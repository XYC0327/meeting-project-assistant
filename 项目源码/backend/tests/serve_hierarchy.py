"""Offline browser acceptance: temporary DB and controlled extraction, no external calls."""
import sys,tempfile,copy
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from app import main
from app.api import minutes as api,tracking
from app.db.session import Base,make_engine
from app.db.migrate import migrate
from app.models.meeting import Meeting,AnalysisRun
from app.models.tracking import Project,ProjectMeeting,Task,Batch,Change
from app.services import minutes,asr
from app.schemas.minutes import SourceInput,Minutes,ApplyInput,uid
from app.schemas.tracking import Suggestions
import uvicorn

folder=tempfile.TemporaryDirectory(prefix='hierarchy-ui-')
engine=make_engine('sqlite:///'+str(Path(folder.name)/'test.db'))
main.engine=engine;main.Session=api.Session=sessionmaker(engine,expire_on_commit=False)
Base.metadata.create_all(engine);migrate(engine)
TEXT='主持人：确认本周完成准备。\n陈晨：安排陈晨周五前整理验收清单。\n主持人：还要校对文档，负责人待确认，时间未定。\n赵宁：建议增加语音朗读，留待下次讨论。'

def result(parts):
    def ref(i):return [dict(segment_id=parts[i]['segment_id'],quote=parts[i]['text'])]
    return Minutes.model_validate(dict(summary='确认准备进度，安排验收清单和文档校对，语音朗读留待讨论。',
        decisions=[dict(content='本周完成准备',source_refs=ref(0))],open_questions=[dict(content='是否增加语音朗读',source_refs=ref(3))],
        action_items=[dict(content='整理验收清单',source_refs=ref(1),owner=dict(status='specified',value='陈晨'),deadline=dict(status='specified',value='周五前')),
            dict(content='校对文档',source_refs=ref(2),owner=dict(status='to_confirm',value=None),deadline=dict(status='to_confirm',value=None))]))

async def extract(parts,date):return result(parts)
async def propose(context):
    return Suggestions.model_validate(dict(suggestions=[dict(kind='new',content='整理验收清单',owner=dict(status='specified',value='陈晨'),deadline=dict(status='specified',value='周五前'),reason='会议明确安排',source_refs=[dict(segment_id=context['segments'][1]['segment_id'],quote=context['segments'][1]['text'])])]))
api.client.extract=extract;tracking.llm.propose=propose
asr.validate_config=lambda:(_ for _ in ()).throw(RuntimeError('Offline harness: ASR disabled'))

with api.Session() as db:
    p=Project(title='离线验收 · 活动筹备');db.add(p);db.commit()
    meeting_rows=[]
    for i,title in enumerate(['第一次筹备会','第二次跟进会','待核查会（采用前编辑）']):
        m=Meeting();db.add(m);db.commit()
        minutes.source_save(db,m.id,SourceInput(expected_revision=0,title=title,meeting_time=datetime(2026,12,i+1,14),text=TEXT),20000)
        db.expire_all()
        m=minutes.meeting(db,m.id);parts=minutes.detail(db,m.id)['source']['segments'];raw=result(parts)
        run=AnalysisRun(meeting_id=m.id,source_id=m.source_id,model='offline-fixture',prompt_version='test',status='succeeded',result=raw.model_dump());db.add(run);db.commit()
        if i<2:
            minutes.apply(db,m.id,ApplyInput(run_id=run.id,expected_revision=m.revision))
            db.expire_all()
            db.add(ProjectMeeting(project_id=p.id,meeting_id=m.id));db.commit()
        meeting_rows.append((m,run))
    m1,m2=meeting_rows[0][0],meeting_rows[1][0]
    task=Task(project_id=p.id,content='整理验收清单',owner=dict(status='specified',value='陈晨'),deadline=dict(status='specified',value='周五前'),status='pending');db.add(task);db.commit()
    for m in (m1,m2):
        parts=minutes.detail(db,m.id)['source']['segments'];refs=[dict(segment_id=parts[1]['segment_id'],quote=parts[1]['text'])]
        batch=Batch(project_id=p.id,meeting_id=m.id,revision_id=m.current_id,source_id=m.source_id,base_revision=0,status='applied',suggestions=[]);db.add(batch);db.flush()
        after=tracking.task_dict(task);db.add(Change(project_id=p.id,batch_id=batch.id,task_id=task.id,before=None if m.id==m1.id else copy.deepcopy(after),after=after,refs=refs,reason='离线验收：经人工确认的任务安排'));db.commit()
    # A ready suggestion with missing fields, distinct from saved project tasks.
    b=db.get(Batch,batch.id);b.status='ready';b.suggestions=[dict(id=uid(),kind='new',task_id=None,content='校对文档',owner=dict(status='to_confirm',value=None),deadline=dict(status='not_mentioned',value=None),status='pending',reason='原文明确安排校对，负责人和时间未定',source_refs=[dict(segment_id=parts[2]['segment_id'],quote=parts[2]['text'])],before=None)];db.commit()
if __name__=='__main__':uvicorn.run(main.app,host='127.0.0.1',port=8023)

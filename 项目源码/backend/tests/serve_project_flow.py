"""Isolated UI acceptance server. Synthetic data and fixed model responses only."""
import sys,tempfile
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from app import main
from app.api import minutes as api,tracking
from app.db.session import Base,make_engine
from app.db.migrate import migrate
from app.models.meeting import Meeting,AnalysisRun
from app.models.tracking import Project
from app.schemas.minutes import SourceInput,Minutes,ApplyInput
from app.schemas.tracking import Suggestions,ProjectRecommendation
from app.services import minutes,asr
import uvicorn

folder=tempfile.TemporaryDirectory(prefix='project-flow-')
engine=make_engine('sqlite:///'+str(Path(folder.name)/'test.db'))
main.engine=engine;main.Session=api.Session=sessionmaker(engine,expire_on_commit=False)
Base.metadata.create_all(engine);migrate(engine)

with api.Session() as db:
    p=Project(title='AI分享会筹备');db.add(p);db.add(Project(title='物资借还工具'));db.commit();pid=p.id
    for i,title in enumerate(['第一场筹备会','第二场进度会','独立工具讨论']):
        text='主持人：确认举行分享会。\n安排陈晨周三前整理验收清单。\n安排赵宁周四前准备签到名单。' if i!=1 else '主持人：验收清单改由李航负责，截止改为周五前。\n安排王悦周六前制作介绍图。'
        m=Meeting();db.add(m);db.commit()
        minutes.source_save(db,m.id,SourceInput(expected_revision=0,title=title,meeting_time=datetime(2026,12,i+1,14),text=text),20000)
        db.expire_all();m=minutes.meeting(db,m.id);parts=minutes.detail(db,m.id)['source']['segments']
        actions=[]
        for n,(owner,deadline,content) in enumerate(([('陈晨','周三前','整理验收清单'),('赵宁','周四前','准备签到名单')] if i!=1 else [('李航','周五前','整理验收清单'),('王悦','周六前','制作介绍图')])):
            segment=parts[n+1 if i!=1 else n]
            actions.append(dict(content=content,owner=dict(status='specified',value=owner),deadline=dict(status='specified',value=deadline),source_refs=[dict(segment_id=segment['segment_id'],quote=segment['text'])]))
        result=Minutes.model_validate(dict(summary='会议确认准备安排，明确负责人和截止时间。',decisions=[],open_questions=[],action_items=actions))
        run=AnalysisRun(meeting_id=m.id,source_id=m.source_id,model='offline-ui',prompt_version='fixture',status='succeeded',result=result.model_dump());db.add(run);db.commit()
        minutes.apply(db,m.id,ApplyInput(run_id=run.id,expected_revision=m.revision));db.expire_all()

async def recommend(context):
    if '独立' in context['meeting']['title']:
        return ProjectRecommendation(matches=[],suggested_title='独立工具项目',explanation='这项工作与现有项目不同，请人工新建项目。')
    return ProjectRecommendation(matches=[dict(project_id=pid,reason='会议讨论分享会准备，与该项目目标一致。')],suggested_title='',explanation='根据会议总结和项目资料推荐，请人工确认。')

async def propose(context):
    target=next(t for t in context['tasks'] if t['content']=='整理验收清单')
    def refs(i):return [dict(segment_id=context['segments'][i]['segment_id'],quote=context['segments'][i]['text'])]
    return Suggestions.model_validate(dict(suggestions=[dict(kind='update',task_id=target['id'],content='整理验收清单',owner=dict(status='specified',value='李航'),deadline=dict(status='specified',value='周五前'),status='in_progress',reason='本场明确调整负责人和期限',source_refs=refs(0)),dict(kind='new',content='制作介绍图',owner=dict(status='specified',value='王悦'),deadline=dict(status='specified',value='周六前'),reason='本场新增任务',source_refs=refs(1))]))

tracking.llm.recommend_project=recommend;tracking.llm.propose=propose
asr.validate_config=lambda:(_ for _ in ()).throw(RuntimeError('Offline UI: ASR disabled'))
if __name__=='__main__':uvicorn.run(main.app,host='127.0.0.1',port=8026)

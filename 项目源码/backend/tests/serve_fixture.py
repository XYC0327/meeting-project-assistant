"""Temporary-DB browser harness; real model only with T1_UI_REAL_LLM=1."""
import sys
import os
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from app import main
from app.api import minutes as api
from app.db.session import make_engine
from app.schemas.minutes import Minutes
from app.core.config import settings
import uvicorn

folder=tempfile.TemporaryDirectory(prefix='t1-browser-')
engine=make_engine('sqlite:///'+str(Path(folder.name)/'browser.db'))
main.engine=engine
main.Session=api.Session=sessionmaker(engine,expire_on_commit=False)
async def fixture(segments,date):
    s=segments[0]
    ref=[dict(segment_id=s['segment_id'],quote=s['text'])]
    count=12 if os.getenv('T1_UI_LONG_FIXTURE')=='1' else 1
    return Minutes.model_validate(dict(summary='离线界面测试：确认文本输入，安排验收。',decisions=[dict(content='确认文本输入',source_refs=ref)],open_questions=[],action_items=[dict(content=f'整理验收清单 {i+1}',source_refs=ref,owner=dict(status='not_mentioned',value=None),deadline=dict(status='specified',value='明天下午三点前') if count>1 else dict(status='to_confirm',value=None)) for i in range(count)]))
real_model=os.getenv('T1_UI_REAL_LLM')=='1'
if not real_model:
    api.client.extract=fixture
if __name__=='__main__':
    print('REAL MODEL / TEMPORARY DATABASE' if real_model else 'OFFLINE UI FIXTURE ONLY; no model semantics verified')
    uvicorn.run(main.app,host='127.0.0.1',port=8013)

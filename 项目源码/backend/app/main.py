from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import logging
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import update
from app.db.session import Base, engine, Session
from app.models.meeting import AnalysisRun
from app.api.minutes import router
from app.core.errors import AppError

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    from app.db.migrate import migrate
    migrate(engine)
    with Session() as db:
        db.execute(update(AnalysisRun).where(AnalysisRun.status=='running').values(status='failed',error='服务重启中断了分析，请重试。'))
        from app.models.tracking import Batch, Audio
        db.execute(update(Batch).where(Batch.status=='running').values(status='failed',error='服务重启中断，请重试。'))
        db.execute(update(Audio).where(Audio.state=='running').values(state='failed',error='服务重启中断，请重试。'))
        db.commit()
    for index in AnalysisRun.__table__.indexes:
        index.create(engine, checkfirst=True)
    yield

app=FastAPI(title='会议与项目助手',version='1.0.0',lifespan=lifespan)
app.include_router(router)
from app.api.tracking import router as tracking_router
app.include_router(tracking_router)
from app.api.assistant import router as assistant_router
app.include_router(assistant_router)

@app.middleware('http')
async def trace(request, call_next):
    request.state.trace_id=str(uuid4())
    response=await call_next(request)
    response.headers['X-Trace-Id']=request.state.trace_id
    return response

def failure(request,message,status):
    return JSONResponse(status_code=status,content=dict(code=status,message=message,data=None,trace_id=getattr(request.state,'trace_id',None)))

@app.exception_handler(AppError)
async def business(request,exc):
    return failure(request,exc.message,exc.status)

@app.exception_handler(RequestValidationError)
async def invalid(request,exc):
    return failure(request,'输入字段不符合要求，请检查日期、标题、字段状态及修订号。',422)

@app.exception_handler(SQLAlchemyError)
async def storage(request,exc):
    logging.getLogger('t1').error('storage trace=%s type=%s',request.state.trace_id,type(exc).__name__)
    return failure(request,'数据库保存失败，修改未确认保存，请重试并检查磁盘及数据库权限。',500)

@app.exception_handler(Exception)
async def unexpected(request,exc):
    logging.getLogger('t1').error('unexpected trace=%s type=%s',getattr(request.state,'trace_id',None),type(exc).__name__)
    return failure(request,'服务暂时不可用，请重试并凭追踪编号检查日志。',500)

@app.get('/api/v1/time')
def current_time(request: Request):
    now=datetime.now().astimezone()
    offset=int((now.utcoffset() or timedelta()).total_seconds())
    return dict(code=0,message='ok',data=dict(iso=now.isoformat(timespec='seconds'),date=now.date().isoformat(),time=now.strftime('%H:%M:%S'),timestamp=int(now.timestamp()),timezone=f'{"+" if offset>=0 else "-"}{abs(offset)//3600:02d}:{abs(offset)%3600//60:02d}'),trace_id=request.state.trace_id)

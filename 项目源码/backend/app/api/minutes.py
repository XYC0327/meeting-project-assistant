import logging
import time
from fastapi import APIRouter, Request, Query
from fastapi.responses import Response
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.db.session import Session
from app.models.meeting import Meeting, SourceVersion, AnalysisRun, MinutesRevision
from app.schemas.minutes import SourceInput, GenerateInput, ApplyInput, EditInput, DeleteInput, uid
from app.services import minutes as svc
from app.services.llm import client
from app.services.llm.prompt import VERSION
from app.core.config import settings
from app.core.errors import AppError
from urllib.parse import quote

router = APIRouter(prefix='/api/v1')

def ok(request, data):
    return dict(code=0,message='ok',data=data,trace_id=request.state.trace_id)

@router.get('/config')
def config(request: Request):
    return ok(request, {'max_source_chars':settings.max_source_chars})

@router.post('/meetings')
def create(request: Request):
    with Session() as db:
        m=Meeting()
        db.add(m); db.commit()
        return ok(request, svc.detail(db,m.id))

@router.get('/meetings')
def listing(request: Request, q: str = "", meeting_date: str = "", page: int | None = Query(default=None, ge=1), page_size: int = Query(default=10, ge=1, le=50)):
    with Session() as db:
        query=select(Meeting).where(Meeting.deleted == False)
        if q.strip(): query=query.where(Meeting.title.contains(q.strip(), autoescape=True))
        if meeting_date: query=query.where(Meeting.meeting_date == meeting_date)
        total=db.scalar(select(func.count()).select_from(query.subquery()))
        query=query.order_by(Meeting.updated_at.desc())
        if page is not None: query=query.offset((page-1)*page_size).limit(page_size)
        rows=db.scalars(query).all()
        result=[]
        for m in rows:
            statuses=db.scalars(select(AnalysisRun.status).where(AnalysisRun.meeting_id==m.id)).all()
            status='分析中' if 'running' in statuses else '已保存纪要' if m.current_id else '待核查' if 'succeeded' in statuses else '分析失败' if 'failed' in statuses else '待处理'
            result.append(dict(id=m.id,title=m.title,updated_at=m.updated_at,meeting_date=m.meeting_date,meeting_time=m.meeting_time,participants=m.participants,status=status))
        return ok(request, dict(items=result,total=total,page=page,page_size=page_size) if page is not None else result)

@router.post('/meetings/{mid}/delete')
def remove(mid: str, data: DeleteInput, request: Request):
    with Session() as db:
        svc.meeting(db, mid)
        svc.bump(db, mid, data.expected_revision, deleted=True)
        db.commit()
        return ok(request, None)

@router.get('/meetings/{mid}')
def read(mid: str, request: Request):
    with Session() as db:
        return ok(request, svc.detail(db,mid))

@router.put('/meetings/{mid}/source')
def source(mid: str, data: SourceInput, request: Request):
    with Session() as db:
        svc.source_save(db,mid,data,settings.max_source_chars)
        return ok(request,svc.detail(db,mid))

@router.post('/meetings/{mid}/generate')
async def generate(mid: str, data: GenerateInput, request: Request):
    with Session() as db:
        m=svc.meeting(db,mid)
        if m.revision != data.expected_revision or m.source_id != data.source_id:
            raise AppError('原文或修订已变化，请重新打开会议。',409)
        src=db.get(SourceVersion,data.source_id)
        running=db.scalar(select(AnalysisRun).where(AnalysisRun.meeting_id==mid,AnalysisRun.status=='running'))
        if running:
            raise AppError('该会议正在分析，请稍候。',409)
        rid=uid()
        db.add(AnalysisRun(id=rid,meeting_id=mid,source_id=src.id,model=settings.llm_model,prompt_version=VERSION))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AppError('该会议已开始分析，请稍候。',409)
        parts, date=src.segments,src.meeting_time or m.meeting_time or m.meeting_date
    started=time.monotonic()
    error=None
    try:
        result=await client.extract(parts,date)
        from app.services.deadlines import normalize_deadlines
        normalize_deadlines(result, date)
        result.summary_edited=False
        result.summary_reviewed=False
        result.summary_reviewed_at=None
        for group in ('decisions','open_questions','action_items'):
            for item in getattr(result,group):
                item.id=uid(); item.edited=False; item.reviewed=False; item.reviewed_at=None
        # Model IDs are temporary labels; only program-generated IDs need global uniqueness.
        svc.validate_refs(result,src)
    except AppError as exc:
        error=exc
    except Exception:
        error=AppError('分析未完成，请检查模型服务并重试。',502)
    with Session() as db:
        run=db.get(AnalysisRun,rid)
        run.duration_ms=int((time.monotonic()-started)*1000)
        run.status='failed' if error else 'succeeded'
        run.error=error.message if error else None
        run.result=None if error else result.model_dump()
        db.commit()
        logging.getLogger('t1').info('analysis trace=%s run=%s status=%s elapsed_ms=%s',request.state.trace_id,rid,run.status,run.duration_ms)
    if error:
        raise error
    return ok(request, {'run_id':rid})

@router.post('/meetings/{mid}/apply')
def apply(mid: str,data: ApplyInput,request: Request):
    with Session() as db:
        svc.apply(db,mid,data)
        return ok(request,svc.detail(db,mid))

@router.put('/meetings/{mid}/revision')
def edit(mid: str,data: EditInput,request: Request):
    with Session() as db:
        svc.edit(db,mid,data)
        return ok(request,svc.detail(db,mid))

@router.get('/meetings/{mid}/export/{revision_id}')
def export(mid: str, revision_id: str, format: str = 'md', include_refs: bool = True, include_missing: bool = False):
    from app.services.export import render
    with Session() as db:
        svc.meeting(db,mid)
        rev=db.get(MinutesRevision,revision_id)
        if not rev or rev.meeting_id != mid:
            raise AppError('修订版本不存在。',404)
        content, mime=render(rev,db.get(SourceVersion,rev.source_id),format,include_refs,include_missing)
        filename=quote(''.join(c for c in rev.title if c.isalnum() or c in ' _-')[:80] or '会议纪要')
        return Response(content,media_type=mime,headers={'Content-Disposition':f"attachment; filename=minutes.{format}; filename*=UTF-8''{filename}-r{rev.number}.{format}"})

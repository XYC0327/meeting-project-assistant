from pathlib import Path
from fastapi import APIRouter, Request, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError
from app.services import asr
from app.api import minutes as t1
from app.api.minutes import ok
from app.services import minutes as svc
from app.services import tracking as llm
from app.models.meeting import Meeting, MinutesRevision, SourceVersion, now
from app.models.tracking import Project, ProjectMeeting, Task, Batch, Change, Audio
from app.schemas.minutes import uid, Fact, SourceInput, DeleteInput
from app.schemas.tracking import ProjectInput, Generate, Confirm, AudioConfirm, AudioVersion, LinkMeeting, AssignProject, ActionItemsInput
from app.core.config import settings, BACKEND
from app.core.errors import AppError
from app.services.deadlines import synchronize_deadline_text

router=APIRouter(prefix='/api/v1')
missing={'status':'not_mentioned','value':None}

def task_dict(t, db=None):
    content = t.content
    if db is not None:
        # Older rows may repeat a superseded deadline. Project the latest confirmed value
        # without modifying stored source text or any before/after history.
        for change in db.scalars(select(Change).where(Change.task_id==t.id).order_by(Change.created_at)):
            if change.before:
                content = synchronize_deadline_text(content, change.before.get('deadline'), t.deadline)
    return dict(id=t.id,content=content,owner=t.owner,deadline=t.deadline,status=t.status,updated_at=t.updated_at,number=t.number)

def project(db,pid):
    p=db.get(Project,pid)
    if not p or p.deleted: raise AppError('项目不存在或已删除。',404)
    return p

def detail(db,pid):
    p=project(db,pid)
    links=db.scalars(select(ProjectMeeting).where(ProjectMeeting.project_id==pid)).all()
    batches=db.scalars(select(Batch).where(Batch.project_id==pid).order_by(Batch.created_at.desc())).all()
    meetings=[]
    for mid in dict.fromkeys([link.meeting_id for link in links]+[b.meeting_id for b in batches]):
        m=db.get(Meeting,mid)
        if m and not m.deleted:
            rev=db.get(MinutesRevision,m.current_id) if m.current_id else None
            meetings.append(dict(id=m.id,title=m.title,meeting_time=m.meeting_time,has_minutes=bool(rev),
                minutes_number=rev.number if rev else None,stale=bool(rev and rev.source_id!=m.source_id),
                action_items=rev.result.get('action_items',[]) if rev else [],minutes=rev.result if rev else None,minutes_segments=db.get(SourceVersion,rev.source_id).segments if rev else []))
    meetings.sort(key=lambda m:m['meeting_time'] or '',reverse=True)
    tasks=db.scalars(select(Task).where(Task.project_id==pid).order_by(Task.updated_at.desc())).all()
    changes=db.scalars(select(Change).where(Change.project_id==pid).order_by(Change.created_at.desc())).all()
    source_by_task={}
    for change in reversed(changes):
        batch=db.get(Batch,change.batch_id)
        origin=source_by_task.setdefault(change.task_id,dict(origin_meeting_id=batch.meeting_id,latest_meeting_id=batch.meeting_id))
        origin['latest_meeting_id']=batch.meeting_id
        origin['confirmation_method']=change.confirmation_method
        origin['confirmed_at']=change.created_at
    return dict(id=p.id,title=p.title,revision=p.revision,tasks=[dict(task_dict(t,db),**source_by_task.get(t.id,{})) for t in tasks],meetings=meetings,
        batches=[dict(id=b.id,status=b.status,meeting_id=b.meeting_id,source_id=b.source_id,base_revision=b.base_revision,prompt_version=b.prompt_version,model=b.model,choices=b.choices,suggestions=b.suggestions,error=b.error,created_at=b.created_at) for b in batches],
        changes=[dict(id=c.id,task_id=c.task_id,batch_id=c.batch_id,before=c.before,after=c.after,refs=c.refs,reason=c.reason,created_at=c.created_at,confirmation_method=c.confirmation_method) for c in changes])

@router.get('/projects')
def listing(request:Request):
    with t1.Session() as db:
        items=[]
        for p in db.scalars(select(Project).where(Project.deleted==False).order_by(Project.created_at.desc())).all():
            d=detail(db,p.id)
            items.append(dict(id=p.id,title=p.title,revision=p.revision,meeting_count=len(d['meetings']),task_count=len(d['tasks']),
                completed_count=sum(t['status']=='completed' for t in d['tasks']),
                active_count=sum(t['status'] in ('pending','in_progress') for t in d['tasks']),
                pending_count=sum(len(b['suggestions'])-len(b['choices']) for b in d['batches'] if b['status']=='ready'),meetings=[{k:v for k,v in m.items() if k not in ('minutes','minutes_segments')} for m in d['meetings']]))
        return ok(request,items)

@router.post('/projects')
def create(data:ProjectInput,request:Request):
    if not data.title.strip(): raise AppError('请填写项目名称。',422)
    with t1.Session() as db:
        p=Project(title=data.title.strip());db.add(p);db.commit();return ok(request,detail(db,p.id))

@router.get('/projects/{pid}')
def read(pid:str,request:Request):
    with t1.Session() as db:return ok(request,detail(db,pid))

@router.post('/projects/{pid}/delete')
def delete_project(pid:str,data:DeleteInput,request:Request):
    with t1.Session() as db:
        project(db,pid)
        if db.scalar(select(Batch.id).where(Batch.project_id==pid,Batch.status=='running')):
            raise AppError('项目正在整理更新建议，请完成后再删除。',409)
        changed=db.execute(update(Project).where(Project.id==pid,Project.deleted==False,Project.revision==data.expected_revision).values(deleted=True,revision=data.expected_revision+1))
        if changed.rowcount!=1:raise AppError('项目已更新，请刷新项目列表后再删除。',409)
        db.commit()
        return ok(request,dict(id=pid,revision=data.expected_revision+1))

@router.post('/projects/{pid}/restore')
def restore_project(pid:str,data:DeleteInput,request:Request):
    with t1.Session() as db:
        changed=db.execute(update(Project).where(Project.id==pid,Project.deleted==True,Project.revision==data.expected_revision).values(deleted=False,revision=data.expected_revision+1))
        if changed.rowcount!=1:raise AppError('项目状态已变化，无法重复撤销。',409)
        db.commit()
        return ok(request,detail(db,pid))

@router.post('/projects/{pid}/meetings')
def link_meeting(pid:str,data:LinkMeeting,request:Request):
    with t1.Session() as db:
        p=project(db,pid);svc.meeting(db,data.meeting_id)
        if db.scalar(select(ProjectMeeting).where(ProjectMeeting.project_id==pid,ProjectMeeting.meeting_id==data.meeting_id)):
            return ok(request,detail(db,pid))
        # Linking does not alter tasks, so it must not invalidate already-reviewed task proposals.
        changed=db.execute(update(Project).where(Project.id==pid,Project.deleted==False,Project.revision==data.expected_revision).values(revision=p.revision))
        if changed.rowcount!=1:raise AppError('项目已更新，请重新加载后关联会议。',409)
        db.add(ProjectMeeting(project_id=pid,meeting_id=data.meeting_id));db.commit()
        return ok(request,detail(db,pid))

def assignment_options(db,mid):
    m=svc.meeting(db,mid)
    if not m.current_id:raise AppError('请先核查并保存会议纪要，再识别项目归属。',422)
    rev=db.get(MinutesRevision,m.current_id)
    if rev.source_id!=m.source_id:raise AppError('会议原文已变化，请重新整理并保存纪要。',409)
    linked=set(db.scalars(select(ProjectMeeting.project_id).where(ProjectMeeting.meeting_id==mid)).all())
    projects=db.scalars(select(Project).where(Project.deleted==False).order_by(Project.created_at.desc())).all()
    return m,rev,dict(meeting_id=mid,title=m.title,expected_revision=m.revision,revision_id=rev.id,
        projects=[dict(id=p.id,title=p.title,revision=p.revision,linked=p.id in linked) for p in projects])

@router.get('/meetings/{mid}/project-options')
def project_options(mid:str,request:Request):
    with t1.Session() as db:
        _,_,options=assignment_options(db,mid)
        return ok(request,options)

@router.post('/meetings/{mid}/recommend-project')
async def recommend_project(mid:str,request:Request):
    with t1.Session() as db:
        m,rev,options=assignment_options(db,mid)
        linked=[dict(project_id=p['id'],reason='这场会议已关联此项目，可继续核查项目任务。') for p in options['projects'] if p['linked']]
        if linked:return ok(request,dict(**options,matches=linked,suggested_title='',explanation='已有项目归属，仍可人工选择其他项目。',recognition='linked'))
        if not options['projects']:return ok(request,dict(**options,matches=[],suggested_title=m.title,explanation='还没有项目，请填写工作名称后创建项目。',recognition='manual'))
        context=dict(meeting=dict(title=m.title,minutes=rev.result),projects=[])
        for p in options['projects']:
            d=detail(db,p['id'])
            context['projects'].append(dict(id=p['id'],title=p['title'],meetings=[dict(title=x['title'],summary=(x['minutes'] or {}).get('summary','')) for x in d['meetings']],tasks=[dict(id=t['id'],content=t['content'],status=t['status']) for t in d['tasks']]))
    output=await llm.recommend_project(context)
    ids={p['id'] for p in options['projects']}
    if len({r.project_id for r in output.matches})!=len(output.matches) or any(r.project_id not in ids for r in output.matches):
        raise AppError('模型推荐了无效项目，请人工选择。',502)
    with t1.Session() as db:
        latest,_,_=assignment_options(db,mid)
        if latest.revision!=options['expected_revision']:raise AppError('会议已更新，请重新识别项目。',409)
    return ok(request,dict(**options,**output.model_dump(),recognition='model'))

@router.post('/meetings/{mid}/assign-project')
def assign_project(mid:str,data:AssignProject,request:Request):
    with t1.Session() as db:
        m,rev,_=assignment_options(db,mid)
        locked=db.execute(update(Meeting).where(Meeting.id==mid,Meeting.revision==data.expected_revision,Meeting.deleted==False).values(revision=m.revision))
        if locked.rowcount!=1:raise AppError('会议已更新，请重新加载后确认项目。',409)
        if data.project_id:
            if data.title:raise AppError('请选择已有项目或新建项目，不能同时提交。',422)
            p=project(db,data.project_id)
            if p.revision!=data.expected_project_revision:raise AppError('项目已更新，请刷新后重试。',409)
        else:
            title=(data.title or '').strip()
            if not title:raise AppError('请填写新项目名称。',422)
            p=db.scalar(select(Project).join(ProjectMeeting,ProjectMeeting.project_id==Project.id).where(ProjectMeeting.meeting_id==mid,Project.title==title,Project.deleted==False))
            if not p:p=Project(title=title);db.add(p);db.flush()
        if not db.scalar(select(ProjectMeeting.id).where(ProjectMeeting.project_id==p.id,ProjectMeeting.meeting_id==mid)):
            db.add(ProjectMeeting(project_id=p.id,meeting_id=mid))
        db.commit()
        return ok(request,dict(id=p.id,title=p.title,revision=p.revision,meeting_id=mid))

@router.post('/projects/{pid}/action-items')
def action_items(pid:str,data:ActionItemsInput,request:Request):
    """Prepare a reviewable baseline from saved actions, without another LLM call."""
    with t1.Session() as db:
        p=project(db,pid);m,rev,_=assignment_options(db,data.meeting_id)
        locked=db.execute(update(Project).where(Project.id==pid,Project.revision==data.expected_revision,Project.deleted==False).values(revision=p.revision))
        if locked.rowcount!=1:raise AppError('项目已更新，请刷新后重试。',409)
        if p.revision!=data.expected_revision:raise AppError('项目已更新，请刷新后重试。',409)
        existing=db.scalar(select(Batch).where(Batch.project_id==pid,Batch.revision_id==rev.id))
        if existing and (existing.suggestions or existing.status=='applied'):return ok(request,detail(db,pid))
        if db.scalar(select(Task.id).where(Task.project_id==pid)):
            raise AppError('项目已有历史任务，请使用差异分析识别调整和新增，避免重复建任务。',409)
        if db.scalar(select(Batch.id).where(Batch.project_id==pid,Batch.source_id==rev.source_id,Batch.status=='applied')):
            raise AppError('这份原文已处理，请核查已有记录。',409)
        if existing:
            if existing.status=='running' or existing.base_revision!=p.revision:raise AppError('建议正在处理或已过期，请刷新核查。',409)
            locked=db.execute(update(Batch).where(Batch.id==existing.id,Batch.status.in_(['ready','failed'])).values(status='ready'))
            if locked.rowcount!=1:raise AppError('建议状态已变化，请刷新。',409)
            b=existing
        else:
            b=Batch(project_id=pid,meeting_id=m.id,revision_id=rev.id,source_id=rev.source_id,base_revision=p.revision);db.add(b)
        from app.schemas.minutes import Minutes
        result=Minutes.model_validate(rev.result);src=db.get(SourceVersion,rev.source_id)
        svc.validate_refs(result,src,require=False)
        b.suggestions=[dict(id=uid(),kind='new',task_id=None,content=a.content,owner=a.owner.model_dump(),deadline=a.deadline.model_dump(),status='pending',reason='由已保存纪要行动项建立，等待人工确认项目归属与任务内容。',source_refs=[r.model_dump() for r in a.source_refs],before=None) for a in result.action_items]
        b.status='ready';b.error=None;b.prompt_version='saved-actions-1.0';b.model='saved-minutes'
        try:db.commit()
        except IntegrityError:db.rollback();raise AppError('该会议任务建议已在处理中，请刷新。',409)
        return ok(request,detail(db,pid))

@router.post('/projects/{pid}/suggestions')
async def generate(pid:str,data:Generate,request:Request):
    with t1.Session() as db:
        p=project(db,pid);m=svc.meeting(db,data.meeting_id)
        if p.revision!=data.expected_revision:raise AppError('项目已变化，请重新加载项目。',409)
        if not m.current_id:raise AppError('请先在会议工作台核查并采用保存纪要。',422)
        rev=db.get(MinutesRevision,m.current_id);src=db.get(SourceVersion,rev.source_id)
        if m.source_id!=rev.source_id:raise AppError('会议原文已变化，请重新分析并保存后再同步。',409)
        existing=db.scalar(select(Batch).where(Batch.project_id==pid,Batch.revision_id==rev.id))
        if existing and existing.status!='failed':
            if not data.retry_empty:return ok(request,detail(db,pid))
            if existing.status!='ready' or existing.suggestions:
                raise AppError('只能重新分析尚未确认的空结果；已有建议与已确认记录保留。',409)
            if existing.base_revision!=p.revision:
                raise AppError('项目已更新，请重新核查会议并保存新修订。',409)
            locked=db.execute(update(Batch).where(Batch.id==existing.id,Batch.status=='ready').values(status='running'))
            if locked.rowcount!=1:raise AppError('该会议已在处理中，请刷新项目状态。',409)
        applied=db.scalar(select(Batch).where(Batch.project_id==pid,Batch.source_id==src.id,Batch.status=='applied'))
        if applied:raise AppError('这份原文已同步。修改原文后再生成更新，避免重复添加任务。',409)
        if existing:
            if existing.base_revision!=p.revision:raise AppError('失败建议已过期，请核查会议并保存新修订。',409)
            b=existing;b.status='running';b.error=None
        else:
            b=Batch(project_id=pid,meeting_id=m.id,revision_id=rev.id,source_id=src.id,base_revision=p.revision);db.add(b)
        b.prompt_version=llm.PROMPT_VERSION;b.model=settings.llm_model
        tasks={t.id:task_dict(t,db) for t in db.scalars(select(Task).where(Task.project_id==pid)).all()}
        context=dict(project=p.title,tasks=list(tasks.values()),meeting_time=src.meeting_time,segments=src.segments,minutes=rev.result)
        try: db.commit()
        except IntegrityError:db.rollback();raise AppError('该会议更新正在处理，请重新加载项目。',409)
        bid=b.id;lookup={s['segment_id']:s['text'] for s in src.segments}
    try:
        output=await llm.propose(context)
        proposals=[]
        for item in output.suggestions:
            if any(r.segment_id not in lookup or r.quote not in lookup[r.segment_id] for r in item.source_refs):raise AppError('更新建议的原文依据无法验证，未修改任务。',502)
            if item.task_id and item.task_id not in tasks:raise AppError('模型关联了不存在的任务，未修改任务。',502)
            if item.kind not in ('new','uncertain') and not item.task_id:raise AppError('模型未指定要更新的历史任务，请重试。',502)
            old=tasks.get(item.task_id,{})
            content=item.content or old.get('content')
            if not content or not content.strip():raise AppError('模型未提供任务内容，请重试。',502)
            content=synchronize_deadline_text(content,old.get('deadline'),item.deadline.model_dump() if item.deadline else old.get('deadline'))
            proposals.append(dict(id=uid(),kind=item.kind,task_id=item.task_id,content=content,owner=item.owner.model_dump() if item.owner else old.get('owner',missing),deadline=item.deadline.model_dump() if item.deadline else old.get('deadline',missing),status='completed' if item.kind=='completed' else 'cancelled' if item.kind=='cancelled' else item.status or old.get('status','pending'),reason=item.reason,source_refs=[r.model_dump() for r in item.source_refs],before=old or None))
        with t1.Session() as db:
            b=db.get(Batch,bid);b.status='ready';b.suggestions=proposals;db.commit();return ok(request,detail(db,pid))
    except Exception as e:
        message=e.message if isinstance(e,AppError) else '更新建议生成失败，请稍后重试。'
        with t1.Session() as db:b=db.get(Batch,bid);b.status='failed';b.error=message;db.commit()
        if isinstance(e,AppError):raise
        raise AppError(message,502)

@router.post('/projects/{pid}/batches/{bid}/confirm')
def confirm(pid:str,bid:str,data:Confirm,request:Request):
    with t1.Session() as db:
        p=project(db,pid);b=db.get(Batch,bid)
        if not b or b.project_id!=pid:raise AppError('建议不存在。',404)
        if b.status=='applied':return ok(request,detail(db,pid))
        if b.status!='ready':raise AppError('建议尚未准备完成。',409)
        if b.base_revision!=p.revision or data.expected_revision!=p.revision:raise AppError('项目已更新，旧建议不能覆盖新任务。请重新核查会议并保存新修订后重试。',409)
        m=svc.meeting(db,b.meeting_id)
        if m.current_id!=b.revision_id or m.source_id!=b.source_id:raise AppError('会议已修订，请生成最新建议。',409)
        byid={i['id']:i for i in b.suggestions}
        if len(data.choices)!=len(byid) or {c.suggestion_id for c in data.choices}!=set(byid):raise AppError('请为每条建议选择采用、不采用或稍后处理，不能遗漏或重复。',422)
        resolved={c['suggestion_id']:c for c in (b.choices or [])}
        pending=[]
        for choice in data.choices:
            if choice.defer and choice.accept:raise AppError('稍后处理的建议不能同时采用。',422)
            if choice.suggestion_id in resolved:
                previous=dict(resolved[choice.suggestion_id]);previous.setdefault('defer',False)
                if choice.model_dump()!=previous:raise AppError('已处理的建议不能重复修改，请刷新后继续处理其余建议。',409)
            elif not choice.defer:pending.append(choice)
        if not pending and byid:return ok(request,detail(db,pid))
        changed=db.execute(update(Project).where(Project.id==pid,Project.deleted==False,Project.revision==data.expected_revision).values(revision=p.revision+1))
        if changed.rowcount!=1:raise AppError('项目版本冲突，请重新加载。',409)
        targets={c.task_id for c in db.scalars(select(Change).where(Change.batch_id==bid))}
        for choice in pending:
            if not choice.accept:continue
            original=byid[choice.suggestion_id]
            if not choice.content.strip():raise AppError('任务内容不能为空。',422)
            target=choice.task_id
            if original['kind']=='uncertain' and not target:raise AppError('归属不明的建议需选择历史任务，或暂不采用。',422)
            if original['kind'] in ('update','completed','cancelled') and not target:raise AppError('更新历史任务必须选择对应任务。',422)
            old=db.get(Task,target) if target else None
            if target and (not old or old.project_id!=pid):raise AppError('请选择本项目内的任务。',422)
            if target in targets:raise AppError('同一批次不能同时改写同一任务，请合并建议或暂不采用其中一条。',422)
            if target:targets.add(target)
            before=task_dict(old) if old else None
            if old and synchronize_deadline_text(choice.content,old.deadline,choice.deadline.model_dump())!=choice.content:
                raise AppError('任务描述仍包含旧截止时间，请同步修改描述后再确认；历史任务保持不变。',422)
            task=old or Task(id=uid(),project_id=pid,number=(db.scalar(select(func.max(Task.number)).where(Task.project_id==pid)) or 0)+1)
            task.content=choice.content.strip();task.owner=choice.owner.model_dump();task.deadline=choice.deadline.model_dump();task.status=choice.status;task.updated_at=now()
            db.add(task);db.flush()
            edited=any(choice.model_dump().get(k)!=original.get(k) for k in ('content','owner','deadline','status','task_id'))
            reason=original['reason'].replace('等待人工确认项目归属与任务内容。','已人工确认项目归属与任务内容。')
            db.add(Change(project_id=pid,batch_id=bid,task_id=task.id,before=before,after=task_dict(task),refs=original['source_refs'],reason=reason+('（已人工调整并确认；补充内容由确认者提供。）' if edited else '（已人工确认。）')))
        if not db.scalar(select(ProjectMeeting).where(ProjectMeeting.project_id==pid,ProjectMeeting.meeting_id==m.id)):db.add(ProjectMeeting(project_id=pid,meeting_id=m.id))
        resolved.update({c.suggestion_id:c.model_dump() for c in pending})
        b.status='applied' if len(resolved)==len(byid) else 'ready'
        b.choices=list(resolved.values());b.base_revision=data.expected_revision+1
        db.commit();return ok(request,detail(db,pid))

@router.get('/projects/{pid}/batches/{bid}/evidence')
def evidence(pid:str,bid:str,request:Request):
    with t1.Session() as db:
        project(db,pid);b=db.get(Batch,bid)
        if not b or b.project_id!=pid:raise AppError('来源不存在。',404)
        src=db.get(SourceVersion,b.source_id);m=db.get(Meeting,b.meeting_id)
        return ok(request,dict(title=m.title,segments=src.segments,source_id=src.id))

def audio_dict(a):return dict(id=a.id,meeting_id=a.meeting_id,filename=a.filename,state=a.state,original=a.original,corrected=a.corrected,error=a.error,version=a.version,source_id=a.source_id,segments=a.segments or [],corrected_segments=a.corrected_segments or [],speaker_names=a.speaker_names or {},participants=a.participants or [],parent_id=a.parent_id)

@router.get('/audio')
def audio_list(request:Request):
    with t1.Session() as db:return ok(request,[audio_dict(a) for a in db.scalars(select(Audio).where(Audio.deleted==False)).all()])

@router.post('/audio/{aid}/delete')
def delete_audio(aid:str,data:AudioVersion,request:Request):
    with t1.Session() as db:
        a=db.get(Audio,aid)
        if not a or a.deleted:raise AppError('录音记录不存在或已删除。',404)
        if a.state=='running':raise AppError('录音正在转写，请完成后再删除。',409)
        changed=db.execute(update(Audio).where(Audio.id==aid,Audio.deleted==False,Audio.state!='running',Audio.version==data.expected_version).values(deleted=True,version=data.expected_version+1))
        if changed.rowcount!=1:raise AppError('录音记录已更新，请重新加载后再删除。',409)
        db.commit()
        return ok(request,dict(id=aid,version=data.expected_version+1))

@router.post('/audio/{aid}/restore')
def restore_audio(aid:str,data:AudioVersion,request:Request):
    with t1.Session() as db:
        changed=db.execute(update(Audio).where(Audio.id==aid,Audio.deleted==True,Audio.version==data.expected_version).values(deleted=False,version=data.expected_version+1))
        if changed.rowcount!=1:raise AppError('录音状态已变化，无法重复撤销。',409)
        db.commit()
        return ok(request,audio_dict(db.get(Audio,aid)))

@router.post('/audio')
async def upload(request:Request,file:UploadFile=File(...)):
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in ('.mp3','.wav','.m4a','.ogg','.webm'):raise AppError('请选择 MP3、WAV、M4A、OGG 或 WebM 音频。',422)
    if asr.protocol()=='qwen' and suffix not in ('.mp3','.wav'):raise AppError('当前转写服务支持 MP3、WAV，请转换格式后上传。',422)
    body=await file.read(20*1024*1024+1)
    if not body or len(body)>20*1024*1024:raise AppError('音频须非空且不超过20MB；未截断文件。',422)
    aid=uid();folder=BACKEND/'storage/audio';folder.mkdir(parents=True,exist_ok=True);path=folder/(aid+suffix);path.write_bytes(body)
    try:
        with t1.Session() as db:
            m=Meeting(title=Path(file.filename).stem[:200]);db.add(m);db.flush();a=Audio(id=aid,meeting_id=m.id,filename=Path(file.filename).name,path=str(path),base_meeting_revision=0);db.add(a);db.commit();return ok(request,audio_dict(a))
    except Exception:path.unlink(missing_ok=True);raise

@router.get('/audio/{aid}/file')
def audio_file(aid:str):
    with t1.Session() as db:
        a=db.get(Audio,aid)
        if not a or a.deleted or not Path(a.path).is_file():raise AppError('原录音不存在或已删除。',404)
        return FileResponse(a.path,media_type={'.mp3':'audio/mpeg','.wav':'audio/wav','.m4a':'audio/mp4','.ogg':'audio/ogg','.webm':'audio/webm'}.get(Path(a.path).suffix,'application/octet-stream'))

@router.post('/audio/{aid}/transcribe')
async def transcribe(aid:str,request:Request):
    with t1.Session() as db:
        a=db.get(Audio,aid)
        if not a or a.deleted:raise AppError('录音不存在或已删除。',404)
        asr.validate_config()
        if a.state not in ('uploaded','failed'):raise AppError('已转写或已确认的文字不被重新转写覆盖。',409)
        locked=db.execute(update(Audio).where(Audio.id==aid,Audio.deleted==False,Audio.state.in_(['uploaded','failed'])).values(state='running',error=None))
        if locked.rowcount!=1:raise AppError('正在转写，请稍候。',409)
        path=a.path;db.commit()
    try:
        result=await asr.transcribe_file(path,structured=True)
        text=result['text']
        if not text:raise AppError('未识别出有效文字，请对照录音后重试。',502)
        if len(text)>settings.max_source_chars:raise AppError('转写文字超出支持长度，未自动截断；请使用更短录音。',422)
        with t1.Session() as db:a=db.get(Audio,aid);a.original=text;a.segments=result['segments'];a.state='transcribed';db.commit();return ok(request,audio_dict(a))
    except Exception as e:
        message=e.message if isinstance(e,AppError) else '转写服务调用失败，请检查地址、模型、密钥、格式或额度；录音已保留。'
        with t1.Session() as db:a=db.get(Audio,aid);a.state='failed';a.error=message;db.commit()
        raise AppError(message,e.status if isinstance(e,AppError) else 502)

@router.post('/audio/{aid}/confirm')
def audio_confirm(aid:str,data:AudioConfirm,request:Request):
    with t1.Session() as db:
        a=db.get(Audio,aid)
        if not a or a.deleted:raise AppError('录音不存在或已删除。',404)
        m=svc.meeting(db,a.meeting_id)
        if a.base_meeting_revision is not None and m.revision!=a.base_meeting_revision:raise AppError('会议已修订，旧转写候选不能覆盖新内容，请重新创建候选。',409)
        from app.services.transcripts import confirm_transcript
        text,segments,names,participants=confirm_transcript(a,data)
        changed=db.execute(update(Audio).where(Audio.id==aid,Audio.deleted==False,Audio.version==data.expected_version,Audio.state!='running',Audio.state!='confirmed').values(version=data.expected_version+1))
        if changed.rowcount!=1:raise AppError('录音状态已变化，请重新加载。',409)
        if a.version!=data.expected_version+1 or a.state=='running':raise AppError('录音状态已变化，请重新加载。',409)
        if a.state=='confirmed':raise AppError('已确认文字保留在会议原文中，后续请在会议工作台新建原文修订。',409)
        if not data.text.strip():raise AppError('请先填写并校对文字。',422)
        m=svc.meeting(db,a.meeting_id)
        # One transaction binds the confirmed transcript and immutable source version.
        checked=SourceInput(title=data.title,meeting_time=data.meeting_time,text=text,participants='、'.join(participants),expected_revision=data.expected_revision)
        svc.source_save(db,m.id,checked,settings.max_source_chars,commit=False)
        a=db.get(Audio,aid);a.corrected=text;a.corrected_segments=segments;a.speaker_names=names;a.participants=participants;a.state='confirmed';a.source_id=db.get(Meeting,m.id).source_id;db.commit()
        return ok(request,audio_dict(a))

@router.post('/audio/{aid}/candidate')
def audio_candidate(aid:str,request:Request):
    with t1.Session() as db:
        parent=db.get(Audio,aid)
        if not parent or parent.deleted:raise AppError('原录音不存在或已删除。',404)
        if parent.state=='running':raise AppError('原录音正在处理，请稍候。',409)
        m=svc.meeting(db,parent.meeting_id)
        pending=db.scalar(select(Audio).where(Audio.parent_id==aid,Audio.deleted==False,Audio.state!='confirmed',Audio.base_meeting_revision==m.revision))
        if pending:return ok(request,audio_dict(pending))
        locked=db.execute(update(Audio).where(Audio.id==aid,Audio.deleted==False,Audio.state!='running',Audio.version==parent.version).values(version=parent.version))
        if locked.rowcount!=1:raise AppError('录音状态已变化，请重新加载。',409)
        a=Audio(meeting_id=m.id,filename=parent.filename,path=parent.path,parent_id=aid,base_meeting_revision=m.revision)
        if parent.segments and ''.join(''.join(s['text'] for s in parent.segments).split())==''.join(parent.original.split()):
            import copy
            a.original=parent.original;a.segments=copy.deepcopy(parent.segments);a.corrected=parent.corrected;a.corrected_segments=copy.deepcopy(parent.corrected_segments or []);a.speaker_names=copy.deepcopy(parent.speaker_names or {});a.participants=list(parent.participants or []);a.state='transcribed'
        db.add(a);db.commit();return ok(request,audio_dict(a))

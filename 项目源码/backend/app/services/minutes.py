import hashlib
import re
from sqlalchemy import select, update
from app.core.errors import AppError
from app.models.meeting import Meeting, SourceVersion, AnalysisRun, MinutesRevision, now
from app.schemas.minutes import Minutes, uid


def segments(text, source_id):
    return [{'segment_id': f'{source_id}:{i+1}', 'text': line} for i, line in enumerate(text.split('\n')) if line.strip()]


def validate_refs(result, source, require=True):
    lookup = {s['segment_id']: s['text'] for s in source.segments}
    ids = set()
    for group in ('decisions', 'open_questions', 'action_items'):
        for item in getattr(result, group):
            if item.id in ids:
                raise AppError('条目 ID 重复。', 422)
            ids.add(item.id)
            if require and not item.source_refs:
                raise AppError('模型条目缺少原文依据，请重新分析。', 502)
            for ref in item.source_refs:
                if ref.segment_id not in lookup or ref.quote not in lookup[ref.segment_id]:
                    raise AppError('原文依据无法逐字验证，请重新分析或检查引用。', 502)
    if require:
        for item in result.decisions:
            quoted = '\n'.join(ref.quote for ref in item.source_refs)
            unresolved = re.search(r'(?:尚未|还未|没有|未|不)(?:作出|做出)?(?:决定|确定|决策|批准)', quoted)
            negative_claim = re.search(r'(?:决定|确定|确认|明确)(?:不|取消|否决|禁止)', item.content)
            explicit_negative = re.search(r'(?<!未)(?<!有)(?<!不)(?:决定|确定|确认|明确)(?:不|取消|否决|禁止)|(?:明确否决|不予批准)', quoted)
            if unresolved and negative_claim and not explicit_negative:
                raise AppError('模型将尚未决定的事项写成明确否决，请核查原文后重新分析；原文已保留。', 502)


def meeting(db, mid):
    m = db.get(Meeting, mid)
    if not m or m.deleted:
        raise AppError('会议不存在。', 404)
    return m


def bump(db, mid, expected, **values):
    changed = db.execute(update(Meeting).where(Meeting.id == mid, Meeting.revision == expected, Meeting.deleted == False).values(
        revision=expected+1, updated_at=now(), **values))
    if changed.rowcount != 1:
        db.rollback()
        raise AppError('会议已更新，请重新打开后再操作。当前输入未清空。', 409)


def source_save(db, mid, data, limit, commit=True):
    m = meeting(db, mid)
    text = data.text.replace('\r\n', '\n').replace('\r', '\n')
    if not text.strip():
        raise AppError('请输入会议原文。', 422)
    if len(text) > limit:
        raise AppError(f'原文超过 {limit} 字符，请缩短后重试；未截断原文。', 422)
    if not data.title.strip():
        raise AppError('请填写会议主题。', 422)
    if not data.meeting_time and not data.meeting_date:
        raise AppError('请填写会议时间。', 422)
    stamp = data.meeting_time.isoformat() if data.meeting_time else None
    day = data.meeting_time.date().isoformat() if data.meeting_time else data.meeting_date.isoformat()
    digest = hashlib.sha256((text + '\0' + str(stamp or day)).encode()).hexdigest()
    old = db.get(SourceVersion, m.source_id) if m.source_id else None
    if old and old.hash == digest:
        sid = old.id
    else:
        sid = uid()
        db.add(SourceVersion(id=sid, meeting_id=mid, text=text, hash=digest, segments=segments(text, sid), meeting_time=stamp or day))
    bump(db, mid, data.expected_revision, title=data.title.strip(), meeting_date=day, meeting_time=stamp, participants=data.participants.strip(), source_id=sid)
    if commit: db.commit()


def detail(db, mid):
    m = meeting(db, mid)
    src = db.get(SourceVersion, m.source_id) if m.source_id else None
    rev = db.get(MinutesRevision, m.current_id) if m.current_id else None
    evidence = db.get(SourceVersion, rev.source_id) if rev else None
    runs = db.scalars(select(AnalysisRun).where(AnalysisRun.meeting_id == mid)).all()
    return dict(id=m.id, title=m.title, meeting_date=m.meeting_date, meeting_time=m.meeting_time, participants=m.participants, updated_at=m.updated_at, revision=m.revision,
                source={'id':src.id,'text':src.text,'segments':src.segments} if src else None,
                current={'id':rev.id,'number':rev.number,'source_id':rev.source_id,'result':rev.result,
                         'segments':evidence.segments,'created_at':rev.created_at} if rev else None,
                runs=[dict(id=r.id, source_id=r.source_id,status=r.status,result=r.result,error=r.error) for r in runs])


def apply(db, mid, data):
    m = meeting(db, mid)
    run = db.get(AnalysisRun, data.run_id)
    if not run or run.meeting_id != mid or run.status != 'succeeded':
        raise AppError('候选结果不存在或尚未成功。', 422)
    if run.source_id != m.source_id:
        raise AppError('候选结果对应旧原文，请分析当前版本。', 409)
    from app.services.deadlines import normalize_deadlines
    original = Minutes.model_validate(run.result)
    result = data.result.model_copy(deep=True) if data.result is not None else original.model_copy(deep=True)
    src = db.get(SourceVersion, run.source_id)
    validate_refs(result, src, require=False)
    result.summary_edited = result.summary != original.summary
    result.summary_reviewed_at = now() if result.summary_reviewed else None
    excluded = {'edited', 'reviewed', 'reviewed_at', 'deadline_resolution'}
    for group in ('decisions', 'open_questions', 'action_items'):
        prior = {item.id:item for item in getattr(original, group)}
        for item in getattr(result, group):
            previous = prior.get(item.id)
            item.edited = previous is None or item.model_dump(exclude=excluded) != previous.model_dump(exclude=excluded)
            # The client resets review on each edit. Review here records a later explicit human check.
            item.reviewed_at = now() if item.reviewed else None
    normalize_deadlines(result, src.meeting_time or m.meeting_time or m.meeting_date, original)
    save_revision(db, m, data.expected_revision, run.source_id, run.id, result.model_dump())


def save_revision(db, m, expected, source_id, run_id, result):
    rid = uid()
    db.add(MinutesRevision(id=rid, meeting_id=m.id, source_id=source_id, run_id=run_id, number=expected+1,
                          result=result, title=m.title, meeting_date=m.meeting_date, meeting_time=m.meeting_time, participants=m.participants))
    bump(db, m.id, expected, current_id=rid)
    db.commit()


def edit(db, mid, data):
    m = meeting(db, mid)
    old = db.get(MinutesRevision, m.current_id) if m.current_id else None
    if not old:
        raise AppError('请先应用候选结果。', 422)
    result = data.result
    validate_refs(result, db.get(SourceVersion, old.source_id), require=False)
    summary_changed = result.summary != old.result['summary']
    result.summary_edited = old.result.get('summary_edited', False) or summary_changed
    result.summary_reviewed = result.summary_reviewed and not summary_changed
    result.summary_reviewed_at = (old.result.get('summary_reviewed_at') or now()) if result.summary_reviewed else None
    from app.services.deadlines import normalize_deadlines
    bound_source = db.get(SourceVersion, old.source_id)
    first = db.scalar(select(MinutesRevision).where(MinutesRevision.source_id == old.source_id).order_by(MinutesRevision.number))
    normalize_deadlines(result, bound_source.meeting_time or first.meeting_time or first.meeting_date, Minutes.model_validate(old.result))
    excluded = {'edited', 'reviewed', 'reviewed_at', 'deadline_resolution'}
    for group in ('decisions', 'open_questions', 'action_items'):
        prior = {item['id']: item for item in old.result[group]}
        for item in getattr(result, group):
            previous = prior.get(item.id)
            changed = previous is None or item.model_dump(exclude=excluded) != {k:v for k,v in previous.items() if k not in excluded}
            item.edited = changed or bool(previous and previous.get('edited'))
            # Reviewing is a human action on saved content, never a model assertion.
            item.reviewed = item.reviewed and not changed
            item.reviewed_at = (previous.get('reviewed_at') or now()) if item.reviewed else None
    save_revision(db, m, data.expected_revision, old.source_id, old.run_id, result.model_dump())


def export_markdown(rev, source):
    from app.services.export import render
    return render(rev, source, 'md')[0].decode('utf-8')

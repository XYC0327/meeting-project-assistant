from sqlalchemy import String, Text, Integer, JSON, Boolean, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.session import Base
from app.schemas.minutes import uid
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat()

class Meeting(Base):
    __tablename__ = 't1_meetings'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    title: Mapped[str] = mapped_column(String, default='未命名会议')
    meeting_date: Mapped[str | None] = mapped_column(String, nullable=True)
    meeting_time: Mapped[str | None] = mapped_column(String, nullable=True)
    participants: Mapped[str] = mapped_column(Text, default='')
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String, default=now)
    updated_at: Mapped[str] = mapped_column(String, default=now)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    source_id: Mapped[str | None] = mapped_column(String, nullable=True)
    current_id: Mapped[str | None] = mapped_column(String, nullable=True)

class SourceVersion(Base):
    __tablename__ = 't1_sources'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey('t1_meetings.id'))
    text: Mapped[str] = mapped_column(Text)
    hash: Mapped[str] = mapped_column(String)
    segments: Mapped[list] = mapped_column(JSON)
    meeting_time: Mapped[str | None] = mapped_column(String, nullable=True)

class AnalysisRun(Base):
    __tablename__ = 't1_runs'
    __table_args__ = (Index('t1_one_running_per_meeting', 'meeting_id', unique=True, sqlite_where=text("status = 'running'")),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey('t1_meetings.id'))
    source_id: Mapped[str] = mapped_column(ForeignKey('t1_sources.id'))
    status: Mapped[str] = mapped_column(String, default='running')
    model: Mapped[str] = mapped_column(String)
    prompt_version: Mapped[str] = mapped_column(String)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

class MinutesRevision(Base):
    __tablename__ = 't1_revisions'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    meeting_id: Mapped[str] = mapped_column(ForeignKey('t1_meetings.id'))
    source_id: Mapped[str] = mapped_column(ForeignKey('t1_sources.id'))
    run_id: Mapped[str] = mapped_column(ForeignKey('t1_runs.id'))
    number: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict] = mapped_column(JSON)
    title: Mapped[str] = mapped_column(String)
    meeting_date: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[str | None] = mapped_column(String, nullable=True, default=now)
    meeting_time: Mapped[str | None] = mapped_column(String, nullable=True)
    participants: Mapped[str] = mapped_column(Text, default='')

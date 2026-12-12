from sqlalchemy import String, Text, Integer, JSON, ForeignKey, UniqueConstraint, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.db.session import Base
from app.models.meeting import now
from app.schemas.minutes import uid

class Project(Base):
    __tablename__='t2_projects'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    title: Mapped[str]=mapped_column(String)
    revision: Mapped[int]=mapped_column(Integer,default=0)
    deleted: Mapped[bool]=mapped_column(Boolean,default=False)
    created_at: Mapped[str]=mapped_column(String,default=now)

class ProjectMeeting(Base):
    __tablename__='t2_project_meetings'
    __table_args__=(UniqueConstraint('project_id','meeting_id'),)
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    project_id: Mapped[str]=mapped_column(ForeignKey('t2_projects.id'))
    meeting_id: Mapped[str]=mapped_column(ForeignKey('t1_meetings.id'))

class Task(Base):
    __tablename__='t2_tasks'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    project_id: Mapped[str]=mapped_column(ForeignKey('t2_projects.id'))
    number: Mapped[int|None]=mapped_column(Integer,nullable=True)
    content: Mapped[str]=mapped_column(Text)
    owner: Mapped[dict]=mapped_column(JSON)
    deadline: Mapped[dict]=mapped_column(JSON)
    status: Mapped[str]=mapped_column(String,default='pending')
    updated_at: Mapped[str]=mapped_column(String,default=now)

class Batch(Base):
    __tablename__='t2_batches'
    __table_args__=(UniqueConstraint('project_id','revision_id'),)
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    project_id: Mapped[str]=mapped_column(ForeignKey('t2_projects.id'))
    meeting_id: Mapped[str]=mapped_column(ForeignKey('t1_meetings.id'))
    revision_id: Mapped[str]=mapped_column(ForeignKey('t1_revisions.id'))
    source_id: Mapped[str]=mapped_column(ForeignKey('t1_sources.id'))
    base_revision: Mapped[int]=mapped_column(Integer)
    prompt_version: Mapped[str]=mapped_column(String,default='legacy-unknown')
    model: Mapped[str]=mapped_column(String,default='legacy-unknown')
    status: Mapped[str]=mapped_column(String,default='running')
    suggestions: Mapped[list]=mapped_column(JSON,default=list)
    choices: Mapped[list]=mapped_column(JSON,default=list)
    error: Mapped[str|None]=mapped_column(Text,nullable=True)
    created_at: Mapped[str]=mapped_column(String,default=now)

class Change(Base):
    __tablename__='t2_changes'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    project_id: Mapped[str]=mapped_column(ForeignKey('t2_projects.id'))
    batch_id: Mapped[str]=mapped_column(ForeignKey('t2_batches.id'))
    task_id: Mapped[str]=mapped_column(ForeignKey('t2_tasks.id'))
    before: Mapped[dict|None]=mapped_column(JSON,nullable=True)
    after: Mapped[dict]=mapped_column(JSON)
    refs: Mapped[list]=mapped_column(JSON)
    reason: Mapped[str]=mapped_column(Text)
    confirmation_method: Mapped[str]=mapped_column(String,default='manual')
    created_at: Mapped[str]=mapped_column(String,default=now)

class Audio(Base):
    __tablename__='t2_audio'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    meeting_id: Mapped[str]=mapped_column(ForeignKey('t1_meetings.id'))
    filename: Mapped[str]=mapped_column(String)
    path: Mapped[str]=mapped_column(String)
    state: Mapped[str]=mapped_column(String,default='uploaded')
    original: Mapped[str]=mapped_column(Text,default='')
    corrected: Mapped[str]=mapped_column(Text,default='')
    error: Mapped[str|None]=mapped_column(Text,nullable=True)
    version: Mapped[int]=mapped_column(Integer,default=0)
    deleted: Mapped[bool]=mapped_column(Boolean,default=False)
    source_id: Mapped[str|None]=mapped_column(String,nullable=True)
    segments: Mapped[list]=mapped_column(JSON,default=list)
    corrected_segments: Mapped[list]=mapped_column(JSON,default=list)
    speaker_names: Mapped[dict]=mapped_column(JSON,default=dict)
    participants: Mapped[list]=mapped_column(JSON,default=list)
    parent_id: Mapped[str|None]=mapped_column(String,nullable=True)
    base_meeting_revision: Mapped[int|None]=mapped_column(Integer,nullable=True)

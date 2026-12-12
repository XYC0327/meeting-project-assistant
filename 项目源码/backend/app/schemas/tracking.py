from typing import Literal
from datetime import datetime
from pydantic import Field
from app.schemas.minutes import Strict, Fact, SourceRef

class ProjectInput(Strict):
    title: str=Field(min_length=1,max_length=200)

class Generate(Strict):
    retry_empty: bool = False
    meeting_id: str
    expected_revision: int

class LinkMeeting(Strict):
    meeting_id: str
    expected_revision: int

class ProjectMatch(Strict):
    project_id: str
    reason: str = Field(min_length=1,max_length=2000)

class ProjectRecommendation(Strict):
    matches: list[ProjectMatch] = Field(max_length=5)
    suggested_title: str = Field(max_length=200)
    explanation: str = Field(min_length=1,max_length=2000)

class AssignProject(Strict):
    expected_revision: int
    project_id: str | None = None
    expected_project_revision: int | None = None
    title: str | None = Field(default=None,max_length=200)

class ActionItemsInput(Strict):
    meeting_id: str
    expected_revision: int

class Proposal(Strict):
    kind: Literal['new','update','completed','cancelled','uncertain']
    task_id: str|None=None
    content: str=Field(min_length=1,max_length=10000)
    owner: Fact|None=None
    deadline: Fact|None=None
    status: Literal['pending','in_progress','completed','cancelled']|None=None
    reason: str=Field(min_length=1,max_length=4000)
    source_refs: list[SourceRef]=Field(min_length=1)

class Suggestions(Strict):
    suggestions: list[Proposal]=Field(max_length=100)

class Choice(Strict):
    suggestion_id: str
    accept: bool
    defer: bool = False
    task_id: str|None=None
    content: str=Field(min_length=1,max_length=10000)
    owner: Fact
    deadline: Fact
    status: Literal['pending','in_progress','completed','cancelled']

class Confirm(Strict):
    expected_revision: int
    choices: list[Choice]

class AudioConfirm(Strict):
    expected_version: int
    expected_revision: int
    title: str=Field(min_length=1,max_length=200)
    meeting_time: datetime
    text: str=Field(min_length=1)
    speaker_names: dict[str,str]=Field(default_factory=dict)
    participants: list[str]=Field(default_factory=list,max_length=100)
    segments: list['TranscriptEdit']=Field(default_factory=list,max_length=3000)

class AudioVersion(Strict):
    expected_version: int=Field(ge=0)

class TranscriptEdit(Strict):
    id: str
    source_ids: list[str]=Field(default_factory=list,max_length=3000)
    speaker_id: str|None
    text: str=Field(min_length=1,max_length=10000)

AudioConfirm.model_rebuild()

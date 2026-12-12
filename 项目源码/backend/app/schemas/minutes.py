from datetime import date, datetime
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, model_validator

def uid():
    return str(uuid4())

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class SourceRef(Strict):
    segment_id: str
    quote: str = Field(min_length=1)

class Fact(Strict):
    status: Literal['specified', 'not_mentioned', 'to_confirm']
    value: str | None

    @model_validator(mode='after')
    def consistent(self):
        if self.status == 'specified' and (not self.value or not self.value.strip()):
            raise ValueError('specified 必须有内容')
        if self.status != 'specified' and self.value is not None:
            raise ValueError('缺失或待确认时 value 必须为 null')
        return self

class Item(Strict):
    id: str = Field(default_factory=uid)
    content: str = Field(min_length=1, max_length=10000)
    source_refs: list[SourceRef]
    edited: bool = False
    reviewed: bool = False
    reviewed_at: str | None = None

class DeadlineResolution(Strict):
    original: str
    basis: str | None
    value: str | None
    precision: Literal['date', 'minute'] | None
    note: str

class Action(Item):
    owner: Fact
    deadline: Fact
    deadline_resolution: DeadlineResolution | None = None

class Minutes(Strict):
    summary: str = Field(max_length=20000)
    summary_edited: bool = False
    summary_reviewed: bool = False
    summary_reviewed_at: str | None = None
    decisions: list[Item]
    open_questions: list[Item]
    action_items: list[Action]

class SourceInput(Strict):
    expected_revision: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    meeting_date: date | None = None
    meeting_time: datetime | None = None
    participants: str = Field(default="", max_length=2000)
    text: str

class GenerateInput(Strict):
    source_id: str
    expected_revision: int

class ApplyInput(Strict):
    run_id: str
    expected_revision: int
    result: Minutes | None = None

class EditInput(Strict):
    expected_revision: int
    result: Minutes

class DeleteInput(Strict):
    expected_revision: int

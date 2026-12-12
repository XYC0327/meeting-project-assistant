from typing import Literal
from pydantic import Field
from app.schemas.minutes import Strict

class HistoryMessage(Strict):
    role: Literal['user','assistant']
    content: str=Field(min_length=1,max_length=4000)

class Question(Strict):
    kind: Literal['meeting','project']
    scope_id: str=Field(min_length=1,max_length=100)
    token: str=Field(min_length=1,max_length=100)
    question: str=Field(min_length=1,max_length=2000)
    history: list[HistoryMessage]=Field(default_factory=list,max_length=8)

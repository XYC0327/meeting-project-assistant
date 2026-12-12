import json
from types import SimpleNamespace
import pytest
from openai import APITimeoutError, AuthenticationError, RateLimitError, APIConnectionError
import httpx
from app.services.llm import client
from app.schemas.minutes import Minutes
from app.core.errors import AppError

@pytest.mark.parametrize('kind,status',[('timeout',504),('auth',502),('rate',429),('network',502),('empty',502),('json',502),('valid',200)])
def test_sdk_adapter(monkeypatch,kind,status):
    monkeypatch.setattr(client.settings,'llm_api_key','test-only')
    monkeypatch.setattr(client.settings,'llm_model','test-only')
    monkeypatch.setattr(client.settings,'llm_base_url','https://example.invalid/v1')
    request=httpx.Request('POST','https://example.invalid')
    async def create(**kwargs):
        assert 'response_format' not in kwargs
        assert kwargs['messages'][0]['role']=='system'
        if kind=='timeout':raise APITimeoutError(request=request)
        if kind=='network':raise APIConnectionError(request=request)
        if kind in ('auth','rate'):
            response=httpx.Response(401 if kind=='auth' else 429,request=request)
            raise (AuthenticationError if kind=='auth' else RateLimitError)('test',response=response,body=None)
        content='' if kind=='empty' else 'bad' if kind=='json' else json.dumps(dict(summary='无待办',decisions=[],open_questions=[],action_items=[]))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
    class Fake:
        def __init__(self,**kwargs):self.chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
    monkeypatch.setattr(client,'AsyncOpenAI',Fake)
    import asyncio
    if status==200:assert isinstance(asyncio.run(client.extract([],None)),Minutes)
    else:
        with pytest.raises(AppError) as e:asyncio.run(client.extract([],None))
        assert e.value.status==status

def test_missing_config(monkeypatch):
    monkeypatch.setattr(client.settings,'llm_api_key','')
    import asyncio
    with pytest.raises(AppError,match='backend/.env'):asyncio.run(client.extract([],None))

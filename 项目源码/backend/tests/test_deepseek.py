import asyncio
import json
from types import SimpleNamespace
import pytest
from app.services.llm import client
from app.core.errors import AppError

@pytest.mark.parametrize('url,model,official',[
    ('https://api.deepseek.com','deepseek-flash',True),
    ('https://api.deepseek.com/v1','deepseek-v4-pro',True),
    ('https://api.deepseek.com.attacker.invalid','deepseek-flash',False),
    ('https://example.invalid/v1','deepseek-flash',False),
])
def test_deepseek_parameters(url,model,official):
    options=client.provider_options(url,model)
    if official:
        assert options['response_format']=={'type':'json_object'}
        assert options['max_tokens']==8192
        assert options['extra_body']=={'thinking':{'type':'disabled'}}
    else:assert options=={}

@pytest.mark.parametrize('finish_reason',['stop','length','content_filter','insufficient_system_resource','aborted'])
def test_deepseek_extract(monkeypatch,finish_reason):
    monkeypatch.setattr(client.settings,'llm_api_key','test-only')
    monkeypatch.setattr(client.settings,'llm_model','deepseek-flash')
    monkeypatch.setattr(client.settings,'llm_base_url','https://api.deepseek.com')
    async def create(**kwargs):
        assert kwargs['response_format']=={'type':'json_object'}
        assert kwargs['extra_body']['thinking']['type']=='disabled'
        data=json.loads(kwargs['messages'][-1]['content'])
        assert data['data']['segments'][0]['text']=='安排研发组周五前完成测试。'
        content=json.dumps(dict(summary='安排测试',decisions=[],open_questions=[],action_items=[]))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content),finish_reason=finish_reason)])
    class Fake:
        def __init__(self,**kwargs):
            assert kwargs['base_url']=='https://api.deepseek.com'
            assert kwargs['max_retries']==0
            self.chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
    monkeypatch.setattr(client,'AsyncOpenAI',Fake)
    call=lambda: asyncio.run(client.extract([dict(segment_id='s:1',text='安排研发组周五前完成测试。')],None))
    if finish_reason=='stop':assert call().summary=='安排测试'
    else:
        with pytest.raises(AppError):call()

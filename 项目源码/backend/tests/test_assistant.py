import asyncio
import base64
import copy
import json
import pytest
from fastapi import WebSocketDisconnect
from test_t1 import client,applied
from test_tracking import seeded
from app.api import minutes as api
from app.core.errors import AppError
from app.core.config import settings
from app.services import assistant,realtime


def snapshot(c,m,kind='meeting'):
    response=c.get('/api/v1/assistant/context',params=dict(kind=kind,scope_id=m['id']))
    assert response.status_code==200,response.text
    return response.json()['data']


def test_context_uses_saved_revision_and_exact_immutable_sources(client,monkeypatch):
    base,m=applied(client,monkeypatch);s=snapshot(client,m)
    assert s['token']==snapshot(client,m)['token'] and s['scope']['id']==m['id']
    assert {f['kind'] for f in s['facts']}=={'meeting_metadata','summary','decisions','open_questions','action_items'}
    source=s['sources'][0]
    for ref in s['evidence']:
        assert ref['revision_id']==m['current']['id']
        assert ref['quote'] in next(p['text'] for p in source['segments'] if p['segment_id']==ref['segment_id'])
    new=client.put(base+'/source',json=dict(expected_revision=m['revision'],title=m['title'],meeting_time=m['meeting_time'],text='后来保存的新原文，不属于旧纪要')).json()['data']
    newer=snapshot(client,new)
    assert newer['token']!=s['token'] and all(f['stale'] for f in newer['facts'])
    assert newer['evidence']==s['evidence']
    assert client.post('/api/v1/assistant/ask',json=dict(kind='meeting',scope_id=m['id'],token=s['token'],question='负责人是谁')).status_code==409


def test_project_snapshot_contains_current_tasks_and_meeting_facts_without_keys(client,monkeypatch):
    p=seeded(client,monkeypatch);monkeypatch.setattr(settings,'voice_realtime_api_key','secret-must-stay-server')
    s=snapshot(client,p,'project')
    tasks=[f for f in s['facts'] if f['kind']=='project_task']
    assert tasks[0]['id']==p['tasks'][0]['id'] and tasks[0]['owner']==p['tasks'][0]['owner']
    assert tasks[0]['edited'] is False
    assert tasks[0]['evidence_ids'] and 'secret-must-stay-server' not in json.dumps(s)
    assert 'sources' not in assistant.model_context(s)


def test_stream_answer_validates_citations_and_does_not_write_meeting(client,monkeypatch):
    base,m=applied(client,monkeypatch);s=snapshot(client,m);eid=s['evidence'][0]['id']
    async def fake(scope,question,history):
        assert scope['token']==s['token'] and question=='本次决定了什么？' and history==[]
        yield '确认文本上线。🙂';yield '['+eid+']'
    monkeypatch.setattr(assistant,'answer_stream',fake)
    r=client.post('/api/v1/assistant/ask',json=dict(kind='meeting',scope_id=m['id'],token=s['token'],question='本次决定了什么？'))
    events=[json.loads(line) for line in r.text.splitlines()]
    assert events[0]['type']=='meta' and events[-1]['type']=='done' and events[-1]['evidence_ids']==[eid]
    assert '🙂' in r.text and client.get(base).json()['data']==m


@pytest.mark.parametrize('mode',['invalid_ref','empty','timeout'])
def test_stream_errors_are_not_successful_answers(client,monkeypatch,mode):
    _,m=applied(client,monkeypatch);s=snapshot(client,m)
    async def fake(*_):
        if mode=='timeout':raise AppError('问答超时',504)
        if mode=='invalid_ref':yield '编造引用[Einvalid]'
        if mode=='empty':yield ''
    monkeypatch.setattr(assistant,'answer_stream',fake)
    r=client.post('/api/v1/assistant/ask',json=dict(kind='meeting',scope_id=m['id'],token=s['token'],question='有什么任务？'))
    events=[json.loads(line) for line in r.text.splitlines()]
    assert events[-1]['type']=='error' and not any(e['type']=='done' for e in events)


def test_context_missing_unsaved_deleted_and_size_boundaries(client,monkeypatch):
    assert client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id='missing')).status_code==404
    m=client.post('/api/v1/meetings').json()['data']
    assert client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id=m['id'])).status_code==422
    base,m=applied(client,monkeypatch)
    monkeypatch.setattr(settings,'voice_max_context_chars',10)
    assert client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id=m['id'])).status_code==422
    client.post(base+'/delete',json=dict(expected_revision=m['revision']))
    assert client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id=m['id'])).status_code==404


def test_realtime_config_does_not_send_asr_key_to_another_host(monkeypatch):
    monkeypatch.setattr(settings,'asr_base_url','https://dashscope.aliyuncs.com/api/v1')
    monkeypatch.setattr(settings,'asr_api_key','original-private-key')
    monkeypatch.setattr(settings,'voice_realtime_url','')
    monkeypatch.setattr(settings,'voice_realtime_api_key','')
    url,key=realtime.provider_config();assert url.startswith('wss://dashscope.aliyuncs.com/api-ws/v1/realtime?') and key=='original-private-key'
    monkeypatch.setattr(settings,'voice_realtime_url','wss://another.example/realtime')
    with pytest.raises(AppError):realtime.provider_config()
    monkeypatch.setattr(settings,'voice_realtime_api_key','separate-provider-key')
    assert realtime.provider_config()[1]=='separate-provider-key'
    monkeypatch.setattr(settings,'voice_realtime_url','http://another.example/realtime')
    with pytest.raises(AppError):realtime.provider_config()


class Client:
    def __init__(self):self.events=[]
    async def send_json(self,event):self.events.append(event)
class Remote:
    def __init__(self):self.events=[]
    async def send(self,event):self.events.append(json.loads(event))


def test_repeated_interrupt_and_already_stopped_provider_event_keep_session_usable():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{});r.ready=True
        await r.from_remote(dict(type='response.created',response={'id':'first'}))
        await r.interrupt();await r.interrupt()
        assert sum(e['type']=='response.cancel' for e in remote.events)==1
        await r.from_remote(dict(type='error',error=dict(type='invalid_request_error',code='invalid_value',param='response.cancel',message='There is no active response to cancel.')))
        assert c.events[-1]['type']=='notice'
        await r.from_remote(dict(type='response.done',response={'id':'first','status':'cancelled'}))
        await r.from_remote(dict(type='response.created',response={'id':'second'}))
        await r.from_remote(dict(type='response.audio.delta',response_id='second',delta='next-audio'))
        assert c.events[-1]['data']=='next-audio'
    asyncio.run(check())


def test_busy_response_is_a_notice_but_invalid_session_parameters_are_fatal():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{});r.ready=True
        await r.from_remote(dict(type='error',error=dict(type='invalid_request_error',code='invalid_value',param='response.create',message='Cannot create response while another response is in progress.')))
        assert c.events[-1]['type']=='notice'
        with pytest.raises(AppError) as exc:
            await r.from_remote(dict(type='error',error=dict(type='invalid_request_error',code='invalid_value',param='session.voice',message='Invalid voice.')))
        assert 'session.voice' in exc.value.message
    asyncio.run(check())


def test_provider_error_diagnostics_never_echo_free_text_or_secrets(caplog):
    async def check():
        r=realtime.Relay(Client(),Remote(),{})
        secret='sk-private-diagnostic-fixture'
        with pytest.raises(AppError) as exc:
            await r.from_remote(dict(type='error',event_id='event_safe',error=dict(type='server_error',code='insufficient_quota',param='response.create',message='private meeting content '+secret)))
        assert '额度' in exc.value.message and 'insufficient_quota' in exc.value.message
        assert secret not in exc.value.message and 'private meeting content' not in exc.value.message
    asyncio.run(check())
    assert 'sk-private-diagnostic-fixture' not in caplog.text and 'private meeting content' not in caplog.text


def test_interrupt_discards_late_audio_and_text_but_allows_next_turn():
    async def check():
        client,remote=Client(),Remote();r=realtime.Relay(client,remote,{});r.ready=True
        await r.from_remote(dict(type='response.created',response=dict(id='old')))
        await r.from_remote(dict(type='response.audio.delta',response_id='old',delta='first'))
        await r.from_client(dict(type='interrupt'))
        count=len(client.events)
        await r.from_remote(dict(type='response.audio.delta',response_id='old',delta='must-discard'))
        await r.from_remote(dict(type='response.audio_transcript.delta',response_id='old',delta='must-discard'))
        assert len(client.events)==count and remote.events[-1]['type']=='response.cancel'
        await r.from_remote(dict(type='response.done',response=dict(id='old',status='cancelled')))
        await r.from_remote(dict(type='response.created',response=dict(id='new')))
        await r.from_remote(dict(type='response.audio.delta',response_id='new',delta='next'))
        assert client.events[-1]['data']=='next'
        await r.from_remote(dict(type='input_audio_buffer.speech_started',item_id='u2'))
        count=len(client.events)
        await r.from_remote(dict(type='response.audio.delta',response_id='new',delta='discard-after-speech'))
        assert len(client.events)==count
    asyncio.run(check())


def test_realtime_evidence_tool_is_read_only_and_waits_for_response_done():
    async def check():
        client,remote=Client(),Remote();r=realtime.Relay(client,remote,dict(evidence=[dict(id='Eknown',quote='确认内容')]))
        await r.from_remote(dict(type='response.created',response=dict(id='r1')))
        await r.from_remote(dict(type='response.function_call_arguments.done',response_id='r1',call_id='c1',name='cite_evidence',arguments='{"ids":["Eknown"]}'))
        assert not remote.events and client.events[-1]['ids']==['Eknown']
        await r.from_remote(dict(type='response.done',response=dict(id='r1',status='completed')))
        assert remote.events[-1]['type']=='response.create'
        assert json.loads(remote.events[-2]['item']['output'])['evidence'][0]['quote']=='确认内容'
        await r.from_remote(dict(type='response.created',response=dict(id='r2')))
        await r.from_remote(dict(type='response.function_call_arguments.done',response_id='r2',call_id='c2',name='delete_meeting',arguments='{}'))
        await r.from_remote(dict(type='response.done',response=dict(id='r2',status='completed')))
        assert 'error' in json.loads(remote.events[-2]['item']['output'])
        assert [tool['function']['name'] for tool in realtime.session_event()['session']['tools']]==['cite_evidence','lookup_saved_material']
    asyncio.run(check())


def test_native_inline_citations_are_validated_and_failed_response_is_not_done():
    async def check():
        client,remote=Client(),Remote();r=realtime.Relay(client,remote,dict(evidence=[dict(id='Eknown')]))
        await r.from_remote(dict(type='response.created',response=dict(id='r1')))
        await r.from_remote(dict(type='response.audio_transcript.delta',response_id='r1',delta='确认[Eknown]'))
        await r.from_remote(dict(type='response.done',response=dict(id='r1',status='completed')))
        assert client.events[-2]==dict(type='evidence',ids=['Eknown'])
        await r.from_remote(dict(type='response.created',response=dict(id='r2')))
        await r.from_remote(dict(type='response.audio_transcript.delta',response_id='r2',delta='错误[Eunknown]'))
        await r.from_remote(dict(type='response.done',response=dict(id='r2',status='completed')))
        assert client.events[-2]['type']=='notice'
        with pytest.raises(AppError):await r.from_remote(dict(type='response.done',response=dict(id='r3',status='failed')))
    asyncio.run(check())


def test_audio_frames_acknowledge_reception_and_subtitles_separate_stash_final_failure():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{});r.ready=True
        await r.from_client(dict(type='audio',data=base64.b64encode(b'\0\0'*1600).decode()))
        assert c.events[-1]==dict(type='input.received',frames=1,bytes=3200)
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.delta',item_id='u',text='请问',stash='谁负'))
        assert c.events[-1]==dict(type='user.partial',id='u',text='请问谁负',confirmed='请问',stash='谁负')
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.delta',item_id='u',text='谁负责',stash='清单'))
        assert c.events[-1]['confirmed']=='请问谁负责' and c.events[-1]['stash']=='清单'
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.completed',item_id='u',transcript='请问谁负责整理清单？🙂'))
        assert c.events[-1]['text']=='请问谁负责整理清单？🙂' and 'u' not in r.partial
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.failed',item_id='bad'))
        assert c.events[-1]['type']=='user.failed'
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.completed',item_id='empty',transcript=''))
        assert c.events[-1]['type']=='user.failed'
        await r.from_remote(dict(type='conversation.item.ambient_audio_transcription.completed',item_id='ambient',transcript='嗯'))
        assert c.events[-1]==dict(type='user.ambient',id='ambient',text='嗯',stash='',final=True)
    asyncio.run(check())


@pytest.mark.parametrize('event',[dict(type='audio',data='not-base64'),dict(type='audio',data=base64.b64encode(b'x').decode()),dict(type='session.update'),dict(type='text',text=' ')])
def test_realtime_rejects_invalid_frames_and_client_reconfiguration(event):
    async def check():
        r=realtime.Relay(Client(),Remote(),{});r.ready=True
        with pytest.raises(AppError):await r.from_client(event)
        assert r.remote.events==[]
    asyncio.run(check())


def test_websocket_scope_token_origin_and_clean_disconnect(client,monkeypatch):
    _,m=applied(client,monkeypatch);s=snapshot(client,m);closed=[]
    async def fake(ws,snapshot):
        try:
            await ws.send_json(dict(type='ready'))
            assert await ws.receive_json()==dict(type='end')
        finally:closed.append(True)
    monkeypatch.setattr(realtime,'run',fake)
    with client.websocket_connect('/api/v1/assistant/realtime') as ws:
        ws.send_json(dict(type='start',kind='meeting',scope_id=m['id'],token=s['token']))
        assert ws.receive_json()['type']=='scope' and ws.receive_json()['type']=='ready'
        ws.send_json(dict(type='end'))
    assert closed
    with client.websocket_connect('/api/v1/assistant/realtime') as ws:
        ws.send_json(dict(type='start',kind='meeting',scope_id=m['id'],token='old-token'))
        assert ws.receive_json()['type']=='error'
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/api/v1/assistant/realtime',headers={'origin':'https://unrelated.example'}):pass

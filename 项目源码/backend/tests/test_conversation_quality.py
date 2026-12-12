import asyncio
import pytest
from test_t1 import client,applied
from test_assistant import Client,Remote
from app.api import minutes as api
from app.services import assistant,realtime
from app.services.conversation import control_intent


def roster(client,monkeypatch):
    base,m=applied(client,monkeypatch)
    with api.Session() as db:
        from app.models.meeting import MinutesRevision,SourceVersion
        r=db.get(MinutesRevision,m['current']['id']);r.participants='陈晨、赵宁、王悦、李航'
        s=db.get(SourceVersion,r.source_id)
        s.text+='\n陈晨：我主持会议，没有分配给我的待办。'
        s.segments=[*s.segments,dict(segment_id=s.id+':host',text='陈晨：我主持会议，没有分配给我的待办。')]
        db.commit()
    return base,m,client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id=m['id'])).json()['data']


def test_complete_saved_roster_and_uncited_host_are_available_to_both_models(client,monkeypatch):
    _,_,s=roster(client,monkeypatch)
    data=assistant.model_context(s);m=next(f for f in data['facts'] if f['kind']=='meeting_metadata')
    assert m['participants']==['陈晨','赵宁','王悦','李航'] and m['recorded_count']==4
    assert '陈晨' in m['speaker_labels']
    assert any('我主持会议' in e['quote'] for e in data['evidence'])
    assert all(e['source_kind']=='meeting_metadata' for e in s['evidence'] if e['id'] in m['evidence_ids'])
    text,ids=assistant.attendance_reply(s,'可以可以，呃，有几个人参加了会议？')
    assert '4 人' in text and '陈晨' in text and '至少' not in text
    assert ids==m['evidence_ids']


def test_roster_correction_ignores_wrong_previous_answer_and_supports_its_own_evidence(client,monkeypatch):
    _,_,s=roster(client,monkeypatch)
    history=[dict(role='user',content='有几个人参加会议？'),dict(role='assistant',content='资料只有王悦、李航和赵宁三人，没有陈晨。')]
    answer,ids=assistant.attendance_reply(s,'有一个陈晨是吧？你怎么没说啊？',history)
    assert '更正' in answer and '陈晨' in answer and '4 人' in answer
    answer,ids=assistant.attendance_reply(s,'你的回答依据是什么？',history)
    assert '不是任务负责人' in answer
    assert all(next(e for e in s['evidence'] if e['id']==i)['source_kind']=='meeting_metadata' for i in ids)
    async def collect():
        return ''.join([part async for part in assistant.answer_stream(s,'有几个人参加会议？',history)])
    assert '4 人' in asyncio.run(collect())
    assert assistant.attendance_reply(s,'刘明也参加了是吧？') is None


def test_missing_roster_and_multi_meeting_scope_do_not_invent_a_total(client,monkeypatch):
    _,m=applied(client,monkeypatch)
    s=client.get('/api/v1/assistant/context',params=dict(kind='meeting',scope_id=m['id'])).json()['data']
    answer,_=assistant.attendance_reply(s,'这场会议有几个人参加？')
    assert '未保存参会名单' in answer and '不足以确定参会人数' in answer
    s['facts'].append(dict(kind='meeting_metadata',participants=['另一个人'],recorded_count=1))
    answer,ids=assistant.attendance_reply(s,'这场会议有几个人参加？')
    assert '指明' in answer and not ids


@pytest.mark.parametrize('text',['好的，不要说了，结束吧。','结束本次语音对话','关闭麦克风','不聊了','请结束对话'])
def test_explicit_exit_commands(text):assert control_intent(text)=='end'

@pytest.mark.parametrize('text',['不要说了','停一下','停止播报','请暂停播报'])
def test_stop_playback_is_distinct_from_ending(text):assert control_intent(text)=='interrupt'

@pytest.mark.parametrize('text',['不要结束对话','“结束吧”是什么意思？','他说结束吧','会议结束后谁整理材料？','任务结束了吗？','如果我说结束对话，会怎样？'])
def test_quoted_negated_and_discussed_exit_is_not_executed(text):assert control_intent(text) is None


def test_final_exit_stops_remote_output_but_partial_and_quoted_text_do_not():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{});r.ready=True
        await r.from_remote(dict(type='response.created',response=dict(id='old')))
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.delta',item_id='u',text='结束',stash=''))
        assert not r.ending
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.completed',item_id='u',transcript='好的，不要说了，结束吧。'))
        assert r.ending and c.events[-1]['type']=='session.ended'
        count=len(c.events)
        await r.from_remote(dict(type='response.audio.delta',response_id='old',delta='must-not-play'))
        assert len(c.events)==count
    asyncio.run(check())


def test_stop_playback_suppresses_farewell_but_next_speech_can_answer():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{});r.ready=True
        await r.from_remote(dict(type='conversation.item.input_audio_transcription.completed',item_id='u',transcript='停止播报'))
        assert not r.ending and any(e['type']=='playback.stopped' for e in c.events)
        await r.from_remote(dict(type='response.created',response=dict(id='farewell')))
        await r.from_remote(dict(type='response.audio.delta',response_id='farewell',delta='unwanted'))
        assert not any(e['type']=='audio' for e in c.events)
        await r.from_remote(dict(type='response.done',response=dict(id='farewell',status='cancelled')))
        await r.from_remote(dict(type='input_audio_buffer.speech_started',item_id='next'))
        await r.from_remote(dict(type='response.created',response=dict(id='answer')))
        await r.from_remote(dict(type='response.audio.delta',response_id='answer',delta='next-answer'))
        assert c.events[-1]['data']=='next-answer'
    asyncio.run(check())


def test_readonly_lookup_rechecks_saved_names_and_complete_transcript(client,monkeypatch):
    _,_,s=roster(client,monkeypatch)
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,s)
        await r.from_remote(dict(type='response.created',response=dict(id='r')))
        await r.from_remote(dict(type='response.function_call_arguments.done',response_id='r',call_id='lookup',name='lookup_saved_material',arguments='{"question":"有一个陈晨是吧，你怎么没说？"}'))
        assert not remote.events
        await r.from_remote(dict(type='response.done',response=dict(id='r',status='completed')))
        import json
        result=json.loads(remote.events[-2]['item']['output'])
        assert '陈晨' in result['verified_roster_answer'] and '4 人' in result['verified_roster_answer']
        assert all(e['source_kind']=='meeting_metadata' for e in result['evidence'])
        full=assistant.lookup_material(s,'请核查主持人的原话')
        assert any('我主持会议' in e['quote'] for e in full['evidence'])
    asyncio.run(check())


@pytest.mark.parametrize('text',['那我们就先这样吧，谢谢。','今天就到这里吧，再见','好，结束聊天吧','停止对话','谢谢，再见','拜拜'])
def test_natural_closing_variants(text):assert control_intent(text)=='end'


def test_final_ambient_exit_is_handled_but_partial_ambient_is_not():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{})
        await r.from_remote(dict(type='conversation.item.ambient_audio_transcription.delta',item_id='exit',text='那我们就先这样吧',stash=''))
        assert not r.ending
        await r.from_remote(dict(type='conversation.item.ambient_audio_transcription.completed',item_id='exit',transcript='那我们就先这样吧，谢谢。'))
        assert r.ending and c.events[-1]['type']=='session.ended'
    asyncio.run(check())


def test_end_notification_does_not_wait_for_remote_cancellation():
    class SlowRemote(Remote):
        async def send(self,event):
            await asyncio.sleep(.2)
    async def check():
        c=Client();r=realtime.Relay(c,SlowRemote(),{});r.active=True;r.current='r'
        task=asyncio.create_task(r.control('结束吧'))
        await asyncio.sleep(.01)
        assert c.events[-1]['type']=='session.ended' and not task.done()
        await task
    asyncio.run(check())


def test_citation_after_answer_does_not_trigger_a_second_inference():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,dict(evidence=[dict(id='Eknown')]))
        await r.from_remote(dict(type='response.created',response=dict(id='r')))
        await r.from_remote(dict(type='response.audio_transcript.delta',response_id='r',delta='会议确认周五演示。'))
        await r.from_remote(dict(type='response.function_call_arguments.done',response_id='r',call_id='cite',name='cite_evidence',arguments='{"ids":["Eknown"]}'))
        await r.from_remote(dict(type='response.done',response=dict(id='r',status='completed')))
        assert remote.events[-1]['type']=='conversation.item.create'
        assert not any(e['type']=='response.create' for e in remote.events)
    asyncio.run(check())


def test_length_and_audio_limits_stop_overlong_answer_and_allow_explicit_detail():
    async def check():
        c,remote=Client(),Remote();r=realtime.Relay(c,remote,{})
        await r.from_remote(dict(type='response.created',response=dict(id='r')))
        await r.from_remote(dict(type='response.audio_transcript.delta',response_id='r',delta='内容。'*100))
        assert c.events[-1]['type']=='answer.limited' and len(c.events[-1]['text'])<=111
        count=len(c.events);await r.from_remote(dict(type='response.audio.delta',response_id='r',delta='late'))
        assert len(c.events)==count
        r.set_answer_budget('请详细展开说明');assert r.answer_limit==450
        await r.from_remote(dict(type='response.created',response=dict(id='audio')))
        r.response_audio['audio']=r.audio_limit
        await r.from_remote(dict(type='response.audio.delta',response_id='audio',delta='AAAA'))
        assert c.events[-1]['type']=='answer.limited'
    asyncio.run(check())


def test_realtime_initial_context_omits_uncited_paragraphs_but_lookup_can_retrieve_them(client,monkeypatch):
    _,_,s=roster(client,monkeypatch)
    initial=assistant.realtime_context(s)
    assert next(f for f in initial['facts'] if f['kind']=='meeting_metadata')['recorded_count']==4
    assert not any('我主持会议' in e['quote'] for e in initial['evidence'])
    assert not any(f['kind']=='decisions' for f in initial['facts'])
    assert any(f['kind']=='decisions' for f in assistant.lookup_material(s,'请查会议详细决定')['facts'])
    assert any('我主持会议' in e['quote'] for e in assistant.lookup_material(s,'请查主持人的原话')['evidence'])

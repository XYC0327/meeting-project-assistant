import asyncio
import copy
import json
import pytest
from test_t1 import client
from test_assistant import Client,Remote
from app.api import minutes as api
from app.models.tracking import Project,ProjectMeeting,Task,Batch,Change
from app.schemas.minutes import Minutes
from app.services import assistant,realtime
from app.services.assistant_retrieval import model_data,retrieve,resolve_meetings


def library(c,monkeypatch):
    noise='后勤说明：茶歇在休息区，停车使用东门，请妥善保管物品。'*430
    rows=[('采集启动会','林舟、周悦','林舟：安排林舟12月7日提交字段字典。','确认开始采集，林舟提交字典。'),
          ('分工调整会','许宁、周悦','周悦：字段字典改由许宁负责，延期到12月9日，原因是授权材料尚未齐全。','字典转交许宁并延期。'),
          ('验证复核会','许宁','许宁：确认字段字典已完成。林舟12月14日交付基线脚本。','字典完成，脚本继续准备。')]
    meetings=[]
    for i,(title,names,line,summary) in enumerate(rows,1):
        m=c.post('/api/v1/meetings').json()['data'];url='/api/v1/meetings/'+m['id']
        text=line+'\n'+noise
        if i==2:text+='\n附录说明：南桥校验码使用蓝色标签核对，仍需双人复验。'
        m=c.put(url+'/source',json=dict(expected_revision=0,title=title,meeting_time=f'2026-12-0{i}T10:00:00',participants=names,text=text)).json()['data']
        async def fake(*args):return Minutes(summary=summary,decisions=[],open_questions=[],action_items=[])
        monkeypatch.setattr(api.client,'extract',fake)
        rid=c.post(url+'/generate',json=dict(source_id=m['source']['id'],expected_revision=m['revision'])).json()['data']['run_id']
        m=c.post(url+'/apply',json=dict(run_id=rid,expected_revision=m['revision'])).json()['data'];meetings.append(m)
    p=c.post('/api/v1/projects',json={'title':'SCYM检索测试'}).json()['data']
    def state(owner,date,status='pending'):
        return dict(content='提交字段字典',owner=dict(status='specified',value=owner),deadline=dict(status='specified',value=date),status=status)
    states=[state('林舟','2026-12-07'),state('许宁','2026-12-09'),state('许宁','2026-12-09','completed')]
    with api.Session() as db:
        db.get(Project,p['id']).revision=3
        task=Task(id='dictionary',project_id=p['id'],number=1,**states[-1]);db.add(task);db.flush()
        for i,m in enumerate(meetings):
            db.add(ProjectMeeting(project_id=p['id'],meeting_id=m['id']))
            b=Batch(project_id=p['id'],meeting_id=m['id'],revision_id=m['current']['id'],source_id=m['source']['id'],base_revision=i,status='applied');db.add(b);db.flush()
            db.add(Change(project_id=p['id'],batch_id=b.id,task_id=task.id,before=states[i-1] if i else None,after=states[i],refs=[dict(segment_id=m['source']['segments'][0]['segment_id'],quote=rows[i][2])],reason='已确认变更',created_at=f'2026-12-0{i+1}T11:00:00+00:00'))
        db.commit()
        s=assistant.context(db,'project',p['id'])
    return p,meetings,s


def test_project_opens_over_full_text_limit_with_compact_overview(client,monkeypatch):
    p,meetings,s=library(client,monkeypatch)
    assert len(assistant.pack(model_data(s)))>40000
    r=client.get('/api/v1/assistant/context',params=dict(kind='project',scope_id=p['id']))
    assert r.status_code==200
    public=r.json()['data']
    assert public['sources']==[] and len(public['meetings'])==3
    assert 'task_history' not in public
    assert len(assistant.pack(assistant.model_context(s)))<40000
    assert {f['kind'] for f in public['facts']}=={'meeting_metadata','summary','project_task'}
    assert not any('停车' in e['quote'] for e in public['evidence'])
    assert all(e['label']=='原文第 2 段（节选）' for e in s['evidence'] if '停车' in e['quote'])


def test_history_retrieval_covers_initial_transfer_and_latest_completion(client,monkeypatch):
    _,meetings,s=library(client,monkeypatch)
    result=assistant.prepare_question(s,'字段字典从最初到现在，负责人、截止时间有哪些变化？')
    changes=[f for f in result['facts'] if f['kind']=='task_change']
    assert len(changes)==3
    assert changes[0]['after']['owner']['value']=='林舟'
    assert changes[1]['before']['deadline']['value']=='2026-12-07'
    assert changes[1]['after']['deadline']['value']=='2026-12-09'
    assert changes[-1]['after']['status']=='completed'
    assert next(f for f in result['facts'] if f['kind']=='project_task')['status']=='completed'
    assert {f['meeting_id'] for f in changes}=={m['id'] for m in meetings}
    assert len(assistant.pack(assistant.model_context(result)))<=40000
    assert not any('停车' in e['quote'] for e in result['evidence'])
    current=assistant.prepare_question(s,'项目现在还有哪些任务未完成？')
    assert current['coverage']['mode']=='overview' and current['coverage']['returned_changes']==0
    numbered=assistant.prepare_question(s,'T-001的负责人有哪些历史变化？')
    assert len([f for f in numbered['facts'] if f['kind']=='task_change'])==3


def test_followup_retrieves_reason_and_uncited_original(client,monkeypatch):
    _,meetings,s=library(client,monkeypatch)
    result=assistant.prepare_question(s,'那为什么延期？',[dict(role='user',content='字段字典最初由谁负责？')])
    assert any('授权材料尚未齐全' in e['quote'] for e in result['evidence'])
    original=assistant.prepare_question(s,'请查南桥校验码的原文要求')
    assert any('蓝色标签' in e['quote'] for e in original['evidence'])
    assert any(e['meeting_id']==meetings[1]['id'] and '双人复验' in e['quote'] for e in original['evidence'])
    assert all(e['quote'] in next(seg['text'] for m in meetings if m['id']==e['meeting_id'] for seg in m['source']['segments'] if seg['segment_id']==e['segment_id']) for e in original['evidence'] if e['source_kind']=='transcript')


def test_meeting_number_date_and_pronoun_select_saved_roster(client,monkeypatch):
    _,meetings,s=library(client,monkeypatch)
    assert resolve_meetings(s,'第2场会议')=={meetings[1]['id']}
    assert resolve_meetings(s,'12月2日会议')=={meetings[1]['id']}
    reply=assistant.attendance_reply(s,'第1场会议有几个人参会？')
    assert '林舟' in reply[0] and '2 人' in reply[0] and '许宁' not in reply[0]
    follow=assistant.attendance_reply(s,'那场会议谁参加？',[dict(role='user',content='第2场会议讲了什么？')])
    assert follow and '许宁' in follow[0]


def test_limited_retrieval_reports_incomplete_coverage_instead_of_truncating_quotes(client,monkeypatch):
    _,_,s=library(client,monkeypatch)
    initial=len(assistant.pack(assistant.model_context(s)))
    limit=initial+1600
    result=retrieve(s,'字段字典负责人和期限的全部历史',limit=limit)
    assert len(assistant.pack(assistant.model_context(result)))<=limit
    assert result['coverage']['more_available'] and not result['coverage']['complete_source']
    assert result['coverage']['returned_changes']<result['coverage']['matching_changes']
    unknown=retrieve(s,'量子纠缠预算是否批准？')
    assert not any(f['kind']=='task_change' for f in unknown['facts'])
    assert not unknown['coverage']['complete_source']


def test_evidence_lazy_load_is_scope_and_version_checked(client,monkeypatch):
    p,meetings,s=library(client,monkeypatch);e=s['evidence'][0]
    q=dict(kind='project',scope_id=p['id'],token=s['token'],evidence_id=e['id'])
    r=client.get('/api/v1/assistant/evidence',params=q);assert r.status_code==200
    assert r.json()['data']['sources'][0]['id']==e['source_id']
    assert client.get('/api/v1/assistant/evidence',params=dict(q,evidence_id='Eoutside')).status_code==404
    m=meetings[-1]
    client.put('/api/v1/meetings/'+m['id']+'/source',json=dict(expected_revision=m['revision'],title=m['title'],meeting_time=m['meeting_time'],text='后来修改的原文'))
    assert client.get('/api/v1/assistant/evidence',params=q).status_code==409
    assert client.post('/api/v1/assistant/ask',json=dict(kind='project',scope_id=p['id'],token=s['token'],question='字典完成了吗')).status_code==409


def test_stream_delivers_retrieved_references_before_answer_without_writes(client,monkeypatch):
    p,_,s=library(client,monkeypatch)
    before=client.get('/api/v1/projects/'+p['id']).json()['data']
    async def fake(selected,question,history):
        assert len([f for f in selected['facts'] if f['kind']=='task_change'])==3
        eid=next(e['id'] for e in selected['evidence'] if '授权材料' in e['quote'])
        yield '因授权材料尚未齐全，字段字典延期。['+eid+']'
    monkeypatch.setattr(assistant,'answer_stream',fake)
    r=client.post('/api/v1/assistant/ask',json=dict(kind='project',scope_id=p['id'],token=s['token'],question='字段字典为什么延期，有哪些历史变化？'))
    events=[json.loads(line) for line in r.text.splitlines()]
    assert events[1]['type']=='materials' and events[1]['evidence'] and events[1]['sources']==[]
    assert events[-1]['type']=='done' and events[-1]['evidence_ids']
    assert client.get('/api/v1/projects/'+p['id']).json()['data']==before


def test_realtime_tool_returns_bounded_originals_and_updates_browser_references(client,monkeypatch):
    _,_,s=library(client,monkeypatch)
    async def check():
        c,remote=Client(),Remote();relay=realtime.Relay(c,remote,s)
        await relay.from_remote(dict(type='session.updated'))
        initial=json.loads(remote.events[-1]['item']['content'][0]['text'])['saved_data']
        assert not any('停车' in e['quote'] for e in initial['evidence'])
        relay.remember_question('字段字典为什么延期？')
        await relay.from_remote(dict(type='response.created',response=dict(id='lookup')))
        await relay.from_remote(dict(type='response.audio_transcript.delta',response_id='lookup',delta='我查一下原来的安排。'))
        await relay.from_remote(dict(type='response.function_call_arguments.done',response_id='lookup',call_id='find',name='lookup_saved_material',arguments=json.dumps(dict(question='字段字典为什么延期，有哪些负责人和截止时间变化？'))))
        materials=next(e for e in c.events if e['type']=='materials')
        assert materials['sources']==[] and materials['coverage']['returned_changes']==3
        await relay.from_remote(dict(type='response.done',response=dict(id='lookup',status='completed')))
        output=json.loads(remote.events[-2]['item']['output'])
        assert len(assistant.pack(output))<40000 and 'sources' not in output
        assert any('授权材料' in e['quote'] for e in output['evidence'])
    asyncio.run(check())

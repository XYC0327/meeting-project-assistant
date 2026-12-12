import copy
import pytest
from test_t1 import client, applied
from app.api import tracking as api
from app.schemas.tracking import Suggestions

def project(c):return c.post('/api/v1/projects',json={'title':'持续项目'}).json()['data']
def propose(c,monkeypatch,p,m,kind='new',bad=None):
    async def fake(context):
        ref=context['segments'][0]
        tasks=context['tasks']
        item=dict(kind=kind,content='整理验收材料',reason='会议明确安排',source_refs=[dict(segment_id=ref['segment_id'],quote=ref['text'])])
        if kind!='new':item['task_id']=tasks[0]['id']
        if kind=='new':item.update(owner={'status':'not_mentioned','value':None},deadline={'status':'to_confirm','value':None})
        if bad=='quote':item['source_refs'][0]['quote']='不存在的引用'
        if bad=='task':item['task_id']='not-this-project'
        return Suggestions.model_validate({'suggestions':[item]})
    monkeypatch.setattr(api.llm,'propose',fake)
    return c.post(f'/api/v1/projects/{p["id"]}/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision']))
def choices(b,accept=True):
    return [dict(suggestion_id=s['id'],accept=accept,task_id=s['task_id'],content=s['content'],owner=s['owner'],deadline=s['deadline'],status=s['status']) for s in b['suggestions']]
def confirm(c,p,accept=True):
    b=p['batches'][0]
    return c.post(f'/api/v1/projects/{p["id"]}/batches/{b["id"]}/confirm',json=dict(expected_revision=p['revision'],choices=choices(b,accept)))
def seeded(c,monkeypatch):
    _,m=applied(c,monkeypatch);p=project(c)
    p=propose(c,monkeypatch,p,m).json()['data']
    return confirm(c,p).json()['data']


def test_deadline_change_is_previewed_before_confirmation_and_stale_text_rejected(client,monkeypatch):
    p=seeded(client,monkeypatch);tid=p['tasks'][0]['id']
    from app.models.tracking import Task
    old={'status':'specified','value':'12月10日17点前'}
    new={'status':'specified','value':'12月14日17点前'}
    with api.t1.Session() as db:
        task=db.get(Task,tid);task.content='基线脚本，12月10日17点前提交';task.deadline=old;db.commit()
    _,m=applied(client,monkeypatch)
    async def fake(context):
        return Suggestions.model_validate({'suggestions':[dict(kind='update',task_id=tid,
            content='基线脚本，12月10日17点前提交',deadline=new,reason='延期',
            source_refs=[dict(segment_id=context['segments'][0]['segment_id'],quote=context['segments'][0]['text'])])]})
    monkeypatch.setattr(api.llm,'propose',fake)
    ready=client.post(f'/api/v1/projects/{p["id"]}/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'])).json()['data']
    assert '12月14日17点前' in ready['batches'][0]['suggestions'][0]['content']
    assert ready['tasks'][0]['deadline']==old
    bad=choices(ready['batches'][0]);bad[0]['content']='基线脚本，12月10日17点前提交'
    r=client.post(f'/api/v1/projects/{p["id"]}/batches/{ready["batches"][0]["id"]}/confirm',json=dict(expected_revision=p['revision'],choices=bad))
    assert r.status_code==422
    assert client.get('/api/v1/projects/'+p['id']).json()['data']==ready
    saved=confirm(client,ready).json()['data']
    assert saved['tasks'][0]['deadline']==new and '12月14日17点前' in saved['tasks'][0]['content']
    assert saved['changes'][0]['before']['deadline']==old


def test_legacy_current_projection_and_assistant_do_not_rewrite_history(client,monkeypatch):
    p=seeded(client,monkeypatch);tid=p['tasks'][0]['id']
    from app.models.tracking import Task,Change
    from sqlalchemy import select
    old={'status':'specified','value':'12月10日17点前'}
    new={'status':'specified','value':'12月14日17点前'}
    with api.t1.Session() as db:
        task=db.get(Task,tid);task.content='基线脚本，12月10日17点前提交';task.deadline=new
        change=db.scalar(select(Change).where(Change.task_id==tid))
        change.before=dict(content=task.content,deadline=old)
        stored=copy.deepcopy(change.after);db.commit()
    fresh=client.get('/api/v1/projects/'+p['id']).json()['data']
    assert '12月14日17点前' in fresh['tasks'][0]['content']
    context=client.get('/api/v1/assistant/context',params=dict(kind='project',scope_id=p['id'])).json()['data']
    assert '12月14日17点前' in next(f for f in context['facts'] if f['kind']=='project_task')['content']
    with api.t1.Session() as db:
        assert db.get(Task,tid).content=='基线脚本，12月10日17点前提交'
        assert db.scalar(select(Change).where(Change.task_id==tid)).after==stored

def test_new_preview_confirm_reload(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    p=propose(client,monkeypatch,p,m).json()['data'];assert not p['tasks']
    saved=confirm(client,p).json()['data'];assert len(saved['tasks'])==1 and len(saved['changes'])==1
    assert saved['tasks'][0]['owner']['status']=='not_mentioned'
    assert client.get('/api/v1/projects/'+p['id']).json()['data']==saved
    assert client.get(f'/api/v1/projects/{p["id"]}/batches/{p["batches"][0]["id"]}/evidence').json()['data']['segments']

def test_empty_result_requires_explicit_retry_and_never_changes_tasks(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client);calls=[]
    async def empty(context):
        calls.append(context)
        return Suggestions(suggestions=[])
    monkeypatch.setattr(api.llm,'propose',empty)
    url=f'/api/v1/projects/{p["id"]}/suggestions'
    body=dict(meeting_id=m['id'],expected_revision=p['revision'])
    first=client.post(url,json=body).json()['data']
    again=client.post(url,json=body).json()['data']
    assert len(calls)==1 and first==again
    retry=client.post(url,json=dict(body,retry_empty=True))
    assert retry.status_code==200 and len(calls)==2
    assert not retry.json()['data']['tasks'] and not retry.json()['data']['changes']
    saved=confirm(client,retry.json()['data']).json()['data']
    response=client.post(url,json=dict(body,expected_revision=saved['revision'],retry_empty=True))
    assert response.status_code==409 and len(calls)==2

def test_retry_cannot_overwrite_nonempty_proposals(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    ready=propose(client,monkeypatch,p,m).json()['data']
    response=client.post(f'/api/v1/projects/{p["id"]}/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'],retry_empty=True))
    assert response.status_code==409
    assert client.get('/api/v1/projects/'+p['id']).json()['data']==ready

@pytest.mark.parametrize('kind,status',[('update','pending'),('completed','completed'),('cancelled','cancelled')])
def test_task_updates_keep_identity_and_history(client,monkeypatch,kind,status):
    p=seeded(client,monkeypatch);tid=p['tasks'][0]['id'];_,m=applied(client,monkeypatch)
    p=propose(client,monkeypatch,p,m,kind).json()['data'];assert p['tasks'][0]['status']=='pending'
    p=confirm(client,p).json()['data'];assert len(p['tasks'])==1 and p['tasks'][0]['id']==tid and p['tasks'][0]['status']==status
    assert len(p['changes'])==2 and p['changes'][0]['before']['id']==tid

def test_reject_and_repeated_processing(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    p=propose(client,monkeypatch,p,m).json()['data'];again=propose(client,monkeypatch,p,m).json()['data'];assert len(again['batches'])==1
    saved=confirm(client,p,False).json()['data'];assert not saved['tasks'] and not saved['changes']
    assert confirm(client,p).json()['data']==saved

@pytest.mark.parametrize('bad',['quote','task'])
def test_bad_model_does_not_touch_tasks(client,monkeypatch,bad):
    _,m=applied(client,monkeypatch);p=project(client)
    assert propose(client,monkeypatch,p,m,bad=bad).status_code==502
    current=client.get('/api/v1/projects/'+p['id']).json()['data'];assert not current['tasks'] and current['batches'][0]['status']=='failed'

def test_source_changes_reject_old_suggestions(client,monkeypatch):
    b,m=applied(client,monkeypatch);p=project(client);p=propose(client,monkeypatch,p,m).json()['data']
    client.put(b+'/source',json=dict(title=m['title'],text='新原文',meeting_time='2026-12-01T14:00',expected_revision=m['revision']))
    assert confirm(client,p).status_code==409

def test_old_batch_conflict(client,monkeypatch):
    _,m1=applied(client,monkeypatch);_,m2=applied(client,monkeypatch);p=project(client)
    first=propose(client,monkeypatch,p,m1).json()['data'];second=propose(client,monkeypatch,p,m2).json()['data']
    assert confirm(client,second).status_code==200
    assert confirm(client,first).status_code==409

def test_audio_placeholder_confirm_and_reload(client,monkeypatch,tmp_path):
    monkeypatch.setattr(api,'BACKEND',tmp_path)
    monkeypatch.setattr(api.settings,'asr_api_key','')
    assert client.post('/api/v1/audio',files={'file':('bad.exe',b'abc')}).status_code==422
    a=client.post('/api/v1/audio',files={'file':('meeting.wav',b'RIFF-test')}).json()['data']
    assert client.get('/api/v1/audio/'+a['id']+'/file').content==b'RIFF-test'
    assert client.post('/api/v1/audio/'+a['id']+'/transcribe').status_code==503
    body=dict(expected_version=0,expected_revision=0,title='录音校对',meeting_time='2026-12-01T14:00',text='人工校对文字')
    r=client.post('/api/v1/audio/'+a['id']+'/confirm',json=body);assert r.status_code==200,r.text
    saved=r.json()['data'];assert saved['corrected']=='人工校对文字' and saved['original']==''
    m=client.get('/api/v1/meetings/'+a['meeting_id']).json()['data'];assert m['source']['text']=='人工校对文字'
    assert client.post('/api/v1/audio/'+a['id']+'/confirm',json=body).status_code==409

def test_empty_title_and_missing_minutes(client):
    assert client.post('/api/v1/projects',json={'title':'  '}).status_code==422
    p=project(client);m=client.post('/api/v1/meetings').json()['data']
    assert client.post(f'/api/v1/projects/{p["id"]}/suggestions',json=dict(meeting_id=m['id'],expected_revision=0)).status_code==422

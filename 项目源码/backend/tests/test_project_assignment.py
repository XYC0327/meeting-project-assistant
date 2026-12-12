import pytest
from test_t1 import client, applied
from test_tracking import project, propose, confirm
from app.api import tracking as api
from app.schemas.tracking import ProjectRecommendation


def test_recommendation_uses_saved_minutes_and_does_not_link_or_create_tasks(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    async def recommend(context):
        assert context['meeting']['minutes']['action_items']
        assert context['projects'][0]['id']==p['id']
        return ProjectRecommendation(matches=[{'project_id':p['id'],'reason':'同一项目目标'}],suggested_title='',explanation='主题相关')
    monkeypatch.setattr(api.llm,'recommend_project',recommend)
    r=client.post(f'/api/v1/meetings/{m["id"]}/recommend-project')
    assert r.status_code==200,r.text
    assert r.json()['data']['matches'][0]['project_id']==p['id']
    d=client.get('/api/v1/projects/'+p['id']).json()['data']
    assert not d['meetings'] and not d['tasks']


@pytest.mark.parametrize('matches',[[{'project_id':'missing','reason':'wrong'}],[{'project_id':'same','reason':'a'},{'project_id':'same','reason':'b'}]])
def test_invalid_project_recommendations_are_rejected(client,monkeypatch,matches):
    _,m=applied(client,monkeypatch);p=project(client)
    for match in matches:
        if match['project_id']=='same':match['project_id']=p['id']
    async def recommend(_):return ProjectRecommendation(matches=matches,suggested_title='',explanation='测试')
    monkeypatch.setattr(api.llm,'recommend_project',recommend)
    assert client.post(f'/api/v1/meetings/{m["id"]}/recommend-project').status_code==502


def test_assignment_supports_new_project_and_is_idempotent_without_task_writes(client,monkeypatch):
    _,m=applied(client,monkeypatch);url=f'/api/v1/meetings/{m["id"]}/assign-project'
    assert client.post(url,json={'expected_revision':99,'title':'不应创建'}).status_code==409
    assert not client.get('/api/v1/projects').json()['data']
    r=client.post(url,json={'expected_revision':m['revision'],'title':'新工作'})
    assert r.status_code==200,r.text
    p=r.json()['data'];assert client.post(url,json={'expected_revision':m['revision'],'title':'新工作'}).json()['data']['id']==p['id']
    assert len(client.get('/api/v1/projects').json()['data'])==1
    body=dict(expected_revision=m['revision'],project_id=p['id'],expected_project_revision=p['revision'])
    assert client.post(url,json=body).status_code==200
    d=client.get('/api/v1/projects/'+p['id']).json()['data']
    assert len(d['meetings'])==1 and not d['tasks']
    assert d['meetings'][0]['minutes']==m['current']['result']
    assert d['meetings'][0]['minutes_segments']==m['current']['segments']
    async def forbidden(_):raise AssertionError('Already linked project must not call a model')
    monkeypatch.setattr(api.llm,'recommend_project',forbidden)
    assert client.post(f'/api/v1/meetings/{m["id"]}/recommend-project').json()['data']['recognition']=='linked'


def test_saved_actions_prepare_all_pending_items_and_confirmation_tracks_latest_meeting(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    async def forbidden(_):raise AssertionError('Baseline must not call a model')
    monkeypatch.setattr(api.llm,'propose',forbidden)
    url=f'/api/v1/projects/{p["id"]}/action-items';body=dict(meeting_id=m['id'],expected_revision=0)
    r=client.post(url,json=body);assert r.status_code==200,r.text
    ready=r.json()['data'];assert not ready['tasks'] and not ready['changes']
    assert len(ready['batches'][0]['suggestions'])==len(m['current']['result']['action_items'])==2
    assert all(s['status']=='pending' for s in ready['batches'][0]['suggestions'])
    assert client.post(url,json=body).json()['data']==ready
    saved=confirm(client,ready).json()['data'];numbers={t['id']:t['number'] for t in saved['tasks']}
    assert sorted(numbers.values())==[1,2]
    assert all(t['confirmation_method']=='manual' and t['origin_meeting_id']==m['id'] for t in saved['tasks'])
    assert confirm(client,ready).json()['data']==saved
    _,second=applied(client,monkeypatch)
    assert client.post(url,json=dict(meeting_id=second['id'],expected_revision=saved['revision'])).status_code==409
    update=propose(client,monkeypatch,saved,second,kind='completed').json()['data']
    changed=confirm(client,update).json()['data']
    latest=next(t for t in changed['tasks'] if t['latest_meeting_id']==second['id'])
    assert latest['number']==numbers[latest['id']] and latest['origin_meeting_id']==m['id']
    assert latest['status']=='completed' and latest['confirmation_method']=='manual'
    assert all(c['confirmation_method']=='manual' for c in changed['changes'])
    assert len([c for c in changed['changes'] if c['task_id']==latest['id']])==2


def test_source_revision_and_project_version_protect_assignment_and_baseline(client,monkeypatch):
    base,m=applied(client,monkeypatch);p=project(client)
    assert client.post(f'/api/v1/meetings/{m["id"]}/assign-project',json=dict(expected_revision=m['revision'],project_id=p['id'],expected_project_revision=99)).status_code==409
    client.put(base+'/source',json=dict(title=m['title'],meeting_time='2026-12-01T14:00:00',text='新会议原文',expected_revision=m['revision']))
    assert client.post(f'/api/v1/projects/{p["id"]}/action-items',json=dict(meeting_id=m['id'],expected_revision=0)).status_code==409
    assert client.get(base+'/project-options').status_code==409
    assert not client.get('/api/v1/projects/'+p['id']).json()['data']['tasks']


def test_project_match_can_be_empty_without_guessing(client,monkeypatch):
    _,m=applied(client,monkeypatch);project(client)
    async def recommend(_):return ProjectRecommendation(matches=[],suggested_title='独立的新工作',explanation='与现有项目不相关')
    monkeypatch.setattr(api.llm,'recommend_project',recommend)
    r=client.post(f'/api/v1/meetings/{m["id"]}/recommend-project').json()['data']
    assert not r['matches'] and r['suggested_title']=='独立的新工作'


def test_task_number_backfill_is_repeatable(client,monkeypatch):
    from sqlalchemy import update
    from app.models.tracking import Task
    from app.db.migrate import migrate
    from app import main
    _,m=applied(client,monkeypatch);p=project(client)
    ready=client.post(f'/api/v1/projects/{p["id"]}/action-items',json=dict(meeting_id=m['id'],expected_revision=0)).json()['data']
    saved=confirm(client,ready).json()['data']
    with api.t1.Session() as db:db.execute(update(Task).values(number=None));db.commit()
    migrate(main.engine);a=client.get('/api/v1/projects/'+p['id']).json()['data']
    migrate(main.engine);b=client.get('/api/v1/projects/'+p['id']).json()['data']
    assert a==b and sorted(t['number'] for t in a['tasks'])==[1,2]
    assert [(t['id'],t['content']) for t in a['tasks']]==[(t['id'],t['content']) for t in saved['tasks']]

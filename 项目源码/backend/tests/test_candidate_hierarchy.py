import copy
import pytest
from test_t1 import client, setup, model, generate, applied
from test_tracking import project, propose, confirm


def candidate(c, monkeypatch):
    base, meeting=setup(c);model(monkeypatch)
    rid=generate(c,base,meeting).json()['data']['run_id']
    raw=c.get(base).json()['data']['runs'][0]['result']
    return base,meeting,rid,raw


def test_review_edit_add_remove_before_first_apply(client,monkeypatch):
    base,m,rid,raw=candidate(client,monkeypatch)
    result=copy.deepcopy(raw)
    result['summary']='人工校正摘要';result['summary_reviewed']=True;result['summary_reviewed_at']='fake'
    result['decisions'][0]['reviewed']=True
    result['open_questions']=[]
    result['action_items'][1]['owner']={'status':'specified','value':'人工确认的同事'}
    result['action_items'][1]['reviewed']=True
    result['action_items'].append(dict(id='manual-task',content='人工补充安排',source_refs=[],edited=False,reviewed=True,reviewed_at='fake',owner={'status':'not_mentioned','value':None},deadline={'status':'to_confirm','value':None}))
    saved=client.post(base+'/apply',json=dict(run_id=rid,expected_revision=m['revision'],result=result))
    assert saved.status_code==200,saved.text
    data=saved.json()['data'];current=data['current']['result']
    assert current['summary_edited'] and current['summary_reviewed'] and current['summary_reviewed_at']!='fake'
    assert not current['open_questions']
    assert current['decisions'][0]['reviewed'] and not current['decisions'][0]['edited']
    assert current['action_items'][1]['edited'] and current['action_items'][1]['reviewed']
    assert current['action_items'][-1]['edited'] and current['action_items'][-1]['reviewed_at']!='fake'
    assert data['runs'][0]['result']==raw
    assert client.get(base).json()['data']['current']==data['current']
    export=client.get(base+'/export/'+data['current']['id']).text
    assert '人工补充安排' in export and '人工编辑' in export and '已核对' in export
    assert client.post(base+'/apply',json=dict(run_id=rid,expected_revision=m['revision'],result=result)).status_code==409


@pytest.mark.parametrize('kind',['quote','duplicate'])
def test_candidate_corrections_validate_evidence_and_ids(client,monkeypatch,kind):
    base,m,rid,raw=candidate(client,monkeypatch);edited=copy.deepcopy(raw)
    if kind=='quote':edited['decisions'][0]['source_refs'][0]['quote']='编造引用'
    else:edited['action_items'][0]['id']=edited['decisions'][0]['id']
    assert client.post(base+'/apply',json=dict(run_id=rid,expected_revision=m['revision'],result=edited)).status_code in (422,502)
    data=client.get(base).json()['data'];assert data['current'] is None and data['runs'][0]['result']==raw


def test_project_meeting_link_without_analysis_is_idempotent_and_versioned(client):
    p=project(client);m=client.post('/api/v1/meetings').json()['data'];url=f'/api/v1/projects/{p["id"]}/meetings'
    body=dict(meeting_id=m['id'],expected_revision=p['revision'])
    linked=client.post(url,json=body).json()['data']
    assert linked['revision']==0 and linked['meetings'][0]['id']==m['id'] and not linked['tasks']
    assert linked['meetings'][0]['action_items']==[] and not linked['meetings'][0]['has_minutes']
    assert client.post(url,json=body).json()['data']==linked
    other=client.post('/api/v1/meetings').json()['data']
    assert client.post(url,json=dict(meeting_id=other['id'],expected_revision=99)).status_code==409
    assert client.post(url,json=dict(meeting_id='missing',expected_revision=0)).status_code==404


def test_hierarchy_retains_each_meeting_tasks_and_task_origin_latest(client,monkeypatch):
    _,m1=applied(client,monkeypatch);p=project(client)
    p=propose(client,monkeypatch,p,m1).json()['data']
    assert p['meetings'][0]['id']==m1['id'] and not p['tasks']
    assert len(p['meetings'][0]['action_items'])==2
    overview=client.get('/api/v1/projects').json()['data'][0]
    assert overview['meeting_count']==1 and overview['pending_count']==1 and overview['task_count']==0
    p=confirm(client,p).json()['data'];tid=p['tasks'][0]['id']
    _,m2=applied(client,monkeypatch)
    p=propose(client,monkeypatch,p,m2,kind='completed').json()['data'];p=confirm(client,p).json()['data']
    t=p['tasks'][0]
    assert t['id']==tid and t['origin_meeting_id']==m1['id'] and t['latest_meeting_id']==m2['id']
    assert {m['id'] for m in p['meetings']}=={m1['id'],m2['id']}
    assert all(len(m['action_items'])==2 for m in p['meetings'])
    overview=client.get('/api/v1/projects').json()['data'][0]
    assert overview['meeting_count']==2 and overview['completed_count']==1 and overview['active_count']==0 and overview['pending_count']==0
    assert len([c for c in p['changes'] if c['task_id']==tid])==2


def test_linking_another_meeting_does_not_invalidate_reviewed_proposals(client,monkeypatch):
    _,m=applied(client,monkeypatch);p=project(client)
    ready=propose(client,monkeypatch,p,m).json()['data']
    other=client.post('/api/v1/meetings').json()['data']
    linked=client.post(f'/api/v1/projects/{p["id"]}/meetings',json=dict(meeting_id=other['id'],expected_revision=p['revision']))
    assert linked.status_code==200 and linked.json()['data']['revision']==p['revision']
    assert confirm(client,ready).status_code==200

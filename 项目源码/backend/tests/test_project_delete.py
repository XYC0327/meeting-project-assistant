import sqlite3
from sqlalchemy import select
from fastapi.testclient import TestClient
from test_t1 import client
from test_tracking import seeded
from app import main
from app.api import tracking as api
from app.models.tracking import Project,Task,Batch,Change,ProjectMeeting
from app.db.session import make_engine
from app.db.migrate import migrate


def test_delete_hides_project_preserves_meeting_tasks_history_and_restores(client,monkeypatch):
    p=seeded(client,monkeypatch);url='/api/v1/projects/'+p['id'];mid=p['meetings'][0]['id']
    response=client.post(url+'/delete',json={'expected_revision':p['revision']})
    assert response.status_code==200
    deleted=response.json()['data']
    assert client.get('/api/v1/projects').json()['data']==[]
    assert client.get(url).status_code==404
    assert client.get('/api/v1/meetings/'+mid).status_code==200
    assert client.post(url+'/meetings',json=dict(meeting_id=mid,expected_revision=deleted['revision'])).status_code==404
    with api.t1.Session() as db:
        assert db.get(Project,p['id']).deleted
        for cls in (Task,Batch,Change,ProjectMeeting):
            assert db.scalar(select(cls).where(cls.project_id==p['id'])) is not None
    with TestClient(main.app) as restarted:
        assert restarted.get('/api/v1/projects').json()['data']==[]
    restored=client.post(url+'/restore',json={'expected_revision':deleted['revision']})
    assert restored.status_code==200
    r=restored.json()['data']
    assert r['tasks']==p['tasks'] and r['meetings']==p['meetings'] and r['changes']==p['changes']
    assert client.get('/api/v1/projects').json()['data'][0]['id']==p['id']
    assert client.post(url+'/restore',json={'expected_revision':deleted['revision']}).status_code==409


def test_delete_checks_revision_and_running_analysis(client,monkeypatch):
    p=seeded(client,monkeypatch);url='/api/v1/projects/'+p['id']
    assert client.post(url+'/delete',json={'expected_revision':p['revision']-1}).status_code==409
    with api.t1.Session() as db:
        b=db.get(Batch,p['batches'][0]['id']);b.status='running';db.commit()
    assert client.post(url+'/delete',json={'expected_revision':p['revision']}).status_code==409
    assert client.get(url).status_code==200
    assert client.post('/api/v1/projects/missing/delete',json={'expected_revision':0}).status_code==404


def test_project_soft_delete_migration_is_additive_repeatable(tmp_path):
    path=tmp_path/'legacy.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE t2_projects (id TEXT PRIMARY KEY, title TEXT, revision INTEGER, created_at TEXT)')
        db.execute("INSERT INTO t2_projects VALUES ('existing','已有项目',4,'2026-12-01')")
    engine=make_engine('sqlite:///'+str(path));migrate(engine);migrate(engine);engine.dispose()
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT id,title,revision,created_at,deleted FROM t2_projects').fetchone()==('existing','已有项目',4,'2026-12-01',0)

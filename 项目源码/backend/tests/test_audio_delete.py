from pathlib import Path
import sqlite3
import pytest
from fastapi.testclient import TestClient
from test_t1 import client
from test_speakers import seed,body
from test_tracking import seeded
from app import main
from app.api import tracking as api
from app.models.tracking import Audio
from app.db.session import make_engine
from app.db.migrate import migrate


def test_delete_confirmed_audio_preserves_meeting_project_and_shared_file(client,monkeypatch,tmp_path):
    p=seeded(client,monkeypatch)
    a=seed(client,monkeypatch,tmp_path);base='/api/v1/audio/'+a['id']
    saved=client.post(base+'/confirm',json=body(a)).json()['data']
    meeting=client.get('/api/v1/meetings/'+a['meeting_id']).json()['data']
    child=client.post(base+'/candidate').json()['data']
    with api.t1.Session() as db:path=Path(db.get(Audio,a['id']).path)
    deleted=client.post(base+'/delete',json={'expected_version':saved['version']})
    assert deleted.status_code==200
    assert a['id'] not in [item['id'] for item in client.get('/api/v1/audio').json()['data']]
    assert client.get('/api/v1/meetings/'+a['meeting_id']).json()['data']==meeting
    assert client.get('/api/v1/projects/'+p['id']).json()['data']==p
    assert path.is_file() and client.get('/api/v1/audio/'+child['id']+'/file').content==path.read_bytes()
    assert client.get(base+'/file').status_code==404
    with TestClient(main.app) as restarted:
        assert a['id'] not in [item['id'] for item in restarted.get('/api/v1/audio').json()['data']]
    restored=client.post(base+'/restore',json={'expected_version':deleted.json()['data']['version']})
    assert restored.status_code==200
    data=restored.json()['data']
    for key in ('original','corrected','source_id','segments','corrected_segments','speaker_names','participants','state'):
        assert data[key]==saved[key]
    assert client.get(base+'/file').status_code==200
    assert client.post(base+'/restore',json={'expected_version':deleted.json()['data']['version']}).status_code==409


def test_delete_stale_version_and_running_transcription_rejected(client,monkeypatch,tmp_path):
    a=seed(client,monkeypatch,tmp_path);base='/api/v1/audio/'+a['id']
    assert client.post(base+'/delete',json={'expected_version':99}).status_code==409
    with api.t1.Session() as db:
        row=db.get(Audio,a['id']);row.state='running';db.commit()
    assert client.post(base+'/delete',json={'expected_version':a['version']}).status_code==409
    assert client.get(base+'/file').status_code==200
    assert client.post('/api/v1/audio/missing/delete',json={'expected_version':0}).status_code==404


@pytest.mark.parametrize('operation',['file','transcribe','confirm','candidate'])
def test_deleted_record_rejects_old_page_actions_without_calling_asr(client,monkeypatch,tmp_path,operation):
    a=seed(client,monkeypatch,tmp_path);base='/api/v1/audio/'+a['id']
    assert client.post(base+'/delete',json={'expected_version':a['version']}).status_code==200
    monkeypatch.setattr(api.asr,'validate_config',lambda:pytest.fail('Deleted audio must not reach ASR'))
    response=client.get(base+'/file') if operation=='file' else client.post(base+'/'+operation,json=body(a) if operation=='confirm' else {})
    assert response.status_code==404


def test_deleting_candidate_does_not_delete_parent_or_reuse_hidden_candidate(client,monkeypatch,tmp_path):
    a=seed(client,monkeypatch,tmp_path);base='/api/v1/audio/'+a['id']
    child=client.post(base+'/candidate').json()['data']
    assert client.post('/api/v1/audio/'+child['id']+'/delete',json={'expected_version':child['version']}).status_code==200
    replacement=client.post(base+'/candidate').json()['data']
    assert replacement['id']!=child['id'] and replacement['parent_id']==a['id']
    assert client.get(base+'/file').status_code==200
    listed=client.get('/api/v1/audio').json()['data']
    assert {a['id'],replacement['id']}=={r['id'] for r in listed}


def test_audio_soft_delete_migration_preserves_existing_row(tmp_path):
    path=tmp_path/'legacy.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE t2_audio (id TEXT PRIMARY KEY,original TEXT,corrected TEXT,version INTEGER)')
        db.execute("INSERT INTO t2_audio VALUES ('existing','初始文字🙂','已校对文字',3)")
    engine=make_engine('sqlite:///'+str(path));migrate(engine);migrate(engine);engine.dispose()
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT id,original,corrected,version,deleted FROM t2_audio').fetchone()==('existing','初始文字🙂','已校对文字',3,0)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from app.db.session import Base, make_engine
from app.api import minutes as api
from app import main
from app.schemas.minutes import Minutes
from app.core.errors import AppError

TEXT='确认本版文本上线。🙂\n安排研发组周五前补测试。\n整理文档，负责人待确认。\n建议语音输入，下次再定。'

def payload():
    def ref(i,q): return [{'segment_id': f'{SID}:{i}', 'quote': q}]
    return dict(summary='确认文本上线，安排测试与文档，语音待定。',decisions=[dict(content='本版文本上线',source_refs=ref(1,'确认本版文本上线。'))],open_questions=[dict(content='语音输入下次决定',source_refs=ref(4,'建议语音输入，下次再定。'))],action_items=[dict(content='补测试',source_refs=ref(2,'安排研发组周五前补测试。'),owner=dict(status='specified',value='研发组'),deadline=dict(status='specified',value='周五前')),dict(content='整理文档',source_refs=ref(3,'整理文档，负责人待确认。'),owner=dict(status='to_confirm',value=None),deadline=dict(status='not_mentioned',value=None))])

@pytest.fixture
def client(tmp_path,monkeypatch):
    engine=make_engine(f'sqlite:///{tmp_path / "test.db"}')
    factory=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr(api,'Session',factory);monkeypatch.setattr(main,'Session',factory);monkeypatch.setattr(main,'engine',engine)
    with TestClient(main.app) as c: yield c
    engine.dispose()

def setup(c):
    global SID
    m=c.post('/api/v1/meetings').json()['data']
    base='/api/v1/meetings/'+m['id']
    m=c.put(base+'/source',json=dict(expected_revision=0,title='验收会议',meeting_time='2026-11-20T14:00:00',text=TEXT)).json()['data']
    SID=m['source']['id']
    return base,m

def model(monkeypatch, data=None):
    async def fake(*_): return Minutes.model_validate(data or payload())
    monkeypatch.setattr(api.client,'extract',fake)

def generate(c,b,m):
    return c.post(b+'/generate',json=dict(source_id=m['source']['id'],expected_revision=m['revision']))

def applied(c,monkeypatch):
    b,m=setup(c);model(monkeypatch)
    run=generate(c,b,m).json()['data']['run_id']
    m=c.post(b+'/apply',json=dict(run_id=run,expected_revision=m['revision'])).json()['data']
    return b,m

def test_full_save_reload_export_and_candidate(client,monkeypatch):
    b,m=applied(client,monkeypatch)
    r=m['current']['result']; assert len(r['action_items'])==2
    assert r['action_items'][0]['owner']['value']=='研发组'
    assert r['action_items'][1]['owner']['status']=='to_confirm'
    assert r['action_items'][1]['deadline']['value'] is None
    assert len(r['decisions'])==1
    r['action_items'][1]['owner']={'status':'specified','value':'人工补充'}
    saved=client.put(b+'/revision',json=dict(expected_revision=m['revision'],result=r)).json()['data']
    assert saved['current']['result']['action_items'][1]['edited']
    assert client.get(b).json()['data']['current']==saved['current']
    export=client.get(b+'/export/'+saved['current']['id']); assert '人工补充' in export.text and '人工编辑' in export.text and 'UTF-8' in export.headers['content-disposition']
    assert generate(client,b,saved).status_code==200
    assert client.get(b).json()['data']['current']==saved['current']
    assert client.put(b+'/revision',json=dict(expected_revision=m['revision'],result=r)).status_code==409
    assert client.get(b+'/export/'+m['current']['id']).text.find('人工补充')==-1

def test_source_isolation(client,monkeypatch):
    b,m=applied(client,monkeypatch)
    old=m['current']
    m=client.put(b+'/source',json=dict(expected_revision=m['revision'],title='验收会议',meeting_time='2026-11-20T14:00:00',text='新原文')).json()['data']
    assert m['current']==old and m['source']['id']!=old['source_id']
    run=m['runs'][0]
    assert client.post(b+'/apply',json=dict(run_id=run['id'],expected_revision=m['revision'])).status_code==409
    r=old['result']; r['decisions'][0]['source_refs'][0]['segment_id']=m['source']['id']+':1'
    assert client.put(b+'/revision',json=dict(expected_revision=m['revision'],result=r)).status_code==502

@pytest.mark.parametrize('text',['','  ','x'*20001])
def test_input_boundaries(client,text):
    m=client.post('/api/v1/meetings').json()['data']
    assert client.put('/api/v1/meetings/'+m['id']+'/source',json=dict(expected_revision=0,title='测试',meeting_time='2026-11-20T14:00:00',text=text)).status_code==422

@pytest.mark.parametrize('failure',['quote','empty_refs','timeout','illegal'])
def test_invalid_model(client,monkeypatch,failure):
    b,m=setup(client)
    p=payload()
    if failure=='quote': p['decisions'][0]['source_refs'][0]['quote']='不存在'
    if failure=='empty_refs': p['decisions'][0]['source_refs']=[]
    async def fake(*_):
        if failure=='timeout': raise AppError('模型请求超时',504)
        if failure=='illegal': raise ValueError('invalid')
        return Minutes.model_validate(p)
    monkeypatch.setattr(api.client,'extract',fake)
    response=generate(client,b,m)
    assert response.status_code in (502,504)
    current=client.get(b).json()['data'];assert current['current'] is None and current['runs'][0]['status']=='failed'

def test_no_actions_unicode_missing_owner(client,monkeypatch):
    b,m=setup(client);p=payload();p['action_items']=[];model(monkeypatch,p)
    assert generate(client,b,m).status_code==200
    assert client.get(b).json()['data']['source']['segments'][0]['text']=='确认本版文本上线。🙂'
    p=payload();p['action_items'][0]['owner']={'status':'not_mentioned','value':None};model(monkeypatch,p)
    assert generate(client,b,m).status_code==200

def test_restart_restores(client,monkeypatch):
    b,m=applied(client,monkeypatch)
    with TestClient(main.app) as other:
        assert other.get(b).json()['data']['current']==m['current']

def test_time_and_null_error(client):
    assert client.get('/api/v1/time').json()['data']['iso']
    assert client.get('/api/v1/meetings/missing').json()['data'] is None

def test_late_generation_preserves_new_edit(client,monkeypatch):
    from app.services import minutes as svc
    from app.schemas.minutes import EditInput
    b,m=applied(client,monkeypatch)
    async def delayed(*_):
        with api.Session() as db:
            r=m['current']['result'];r['summary']='模型请求期间保存的新编辑'
            svc.edit(db,m['id'],EditInput(expected_revision=m['revision'],result=r))
        return Minutes.model_validate(payload())
    monkeypatch.setattr(api.client,'extract',delayed)
    assert generate(client,b,m).status_code==200
    current=client.get(b).json()['data']
    assert current['current']['result']['summary']=='模型请求期间保存的新编辑'
    latest=current['runs'][-1]
    assert client.post(b+'/apply',json=dict(run_id=latest['id'],expected_revision=m['revision'])).status_code==409


def test_multiple_exact_refs_and_emoji(client,monkeypatch):
    b,m=setup(client);p=payload()
    p['decisions'][0]['source_refs']=[dict(segment_id=f'{SID}:1',quote='🙂'),dict(segment_id=f'{SID}:2',quote='研发组')]
    model(monkeypatch,p)
    assert generate(client,b,m).status_code==200
    assert len(client.get(b).json()['data']['runs'][0]['result']['decisions'][0]['source_refs'])==2


def test_model_temporary_ids_are_replaced_before_validation(client,monkeypatch):
    b,m=setup(client);p=payload()
    for group in ('decisions','open_questions','action_items'):
        for item in p[group]: item['id']='1'
    model(monkeypatch,p)
    assert generate(client,b,m).status_code==200
    r=client.get(b).json()['data']['runs'][0]['result']
    ids=[i['id'] for g in ('decisions','open_questions','action_items') for i in r[g]]
    assert len(set(ids))==len(ids) and '1' not in ids

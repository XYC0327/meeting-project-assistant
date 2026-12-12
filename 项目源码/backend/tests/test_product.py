from io import BytesIO
from docx import Document
from openpyxl import load_workbook
from sqlalchemy import text, inspect
from app.db.session import make_engine
from app.db.migrate import migrate
from test_t1 import client, applied, setup


def test_export_formats_options_saved_version(client,monkeypatch,tmp_path):
    b,m=applied(client,monkeypatch)
    r=m['current']['result'];r['action_items'][0]['content']='=HYPERLINK("x") 人工任务'
    saved=client.put(b+'/revision',json=dict(expected_revision=m['revision'],result=r)).json()['data']
    assert saved['current']['created_at']
    url=b+'/export/'+saved['current']['id']
    for format in ('md','docx','xlsx'):
        response=client.get(url,params=dict(format=format,include_refs=False,include_missing=True))
        assert response.status_code==200
        if format=='md':
            assert '缺失信息汇总' in response.text and '依据：' not in response.text
            assert '负责人：研发组' in response.text and '人工编辑' in response.text
        elif format=='docx':
            assert response.content.startswith(b'PK')
            doc=Document(BytesIO(response.content))
            assert any('缺失信息汇总' in p.text for p in doc.paragraphs)
            assert doc.tables[0].cell(1,1).text=='研发组'
            assert doc.tables[0].cell(2,2).text=='未提及'
        else:
            book=load_workbook(BytesIO(response.content))
            assert set(book.sheetnames)=={'会议摘要','已确定结论','待确认议题','行动项','缺失信息汇总'}
            assert book['行动项']['B2'].data_type=='s'
            assert book['行动项']['C2'].value=='研发组'
            assert book['行动项'].auto_filter.ref and book['行动项'].freeze_panes=='A2'
        (tmp_path/('minutes.'+format)).write_bytes(response.content)
    response=client.get(url,params=dict(format='xlsx',include_refs=True))
    assert '原文依据' in load_workbook(BytesIO(response.content)).sheetnames
    assert client.get(b+'/export/'+m['current']['id']).text.find('人工任务')==-1


def test_search_pagination_delete_conflict(client,monkeypatch):
    b,m=applied(client,monkeypatch)
    b2,m2=setup(client)
    response=client.get('/api/v1/meetings',params=dict(q='验收',meeting_date='2026-11-20',page=1,page_size=1)).json()['data']
    assert response['total']==2 and len(response['items'])==1
    assert response['items'][0]['meeting_time']=='2026-11-20T14:00:00'
    assert client.post(b+'/delete',json=dict(expected_revision=m['revision']-1)).status_code==409
    assert client.post(b+'/delete',json=dict(expected_revision=m['revision'])).json()['data'] is None
    assert client.get(b).status_code==404
    assert client.get('/api/v1/meetings',params=dict(page=1)).json()['data']['total']==1


def test_required_metadata(client):
    m=client.post('/api/v1/meetings').json()['data'];b='/api/v1/meetings/'+m['id']
    assert client.put(b+'/source',json=dict(expected_revision=0,title='主题',text='安排测试')).status_code==422
    assert client.put(b+'/source',json=dict(expected_revision=0,title='  ',text='安排测试',meeting_time='2026-11-20T14:00:00')).status_code==422
    saved=client.put(b+'/source',json=dict(expected_revision=0,title='主题',text='安排测试',meeting_time='2026-11-20T14:00:00',participants='研发组')).json()['data']
    assert saved['participants']=='研发组'


def test_additive_migration_preserves_old_data(tmp_path):
    engine=make_engine('sqlite:///'+str(tmp_path/'legacy.db'))
    with engine.begin() as db:
        db.execute(text('CREATE TABLE t1_meetings (id TEXT PRIMARY KEY, title TEXT)'))
        db.execute(text("INSERT INTO t1_meetings VALUES ('old','旧会议')"))
        db.execute(text('CREATE TABLE t1_revisions (id TEXT PRIMARY KEY)'))
    migrate(engine);migrate(engine)
    with engine.connect() as db:
        assert db.execute(text('SELECT title, meeting_time, deleted FROM t1_meetings')).first()==('旧会议',None,0)
        assert 'created_at' in {c['name'] for c in inspect(db).get_columns('t1_revisions')}
    engine.dispose()

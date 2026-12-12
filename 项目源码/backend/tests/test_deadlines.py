import pytest
from app.schemas.minutes import Fact
from app.services.deadlines import resolve_deadline

@pytest.mark.parametrize('expression,expected', [
    ('明天下午三点前', '2026-12-02 15:00'),
    ('明天下午三点半前', '2026-12-02 15:30'),
    ('明天15:45前', '2026-12-02 15:45'),
    ('下周一', '2026-12-07'),
    ('下下周一上午十点前', '2026-12-14 10:00'),
    ('周五前', '2026-12-04'),
    ('两天后', '2026-12-03'),
    ('2026-12-08 15:00', '2026-12-08 15:00'),
    ('12月8日', '2026-12-08'),
    ('周一', None), ('今天上午十点前', None),
    ('明天三点前', None), ('两天内', None), ('尽快', None),
    ('本周五下午', None), ('2026-02-30', None),
])
def test_calendar_rules(expression, expected):
    result = resolve_deadline(Fact(status='specified', value=expression), '2026-12-01T14:00:00')
    assert result.value == expected
    assert result.original == expression and result.basis == '2026-12-01T14:00:00'
    if expected and len(expected) == 10:
        assert result.precision == 'date' and '具体时间未提及' in result.note

def test_year_boundary_and_no_system_clock():
    assert resolve_deadline(Fact(status='specified',value='明天'), '2026-12-31').value == '2027-01-01'
    assert resolve_deadline(Fact(status='specified',value='下周一'), None).value is None
    for status in ('not_mentioned','to_confirm'):
        assert resolve_deadline(Fact(status=status,value=None), '2026-12-01') is None

@pytest.mark.parametrize('legacy', [False, True])
def test_saved_basis_and_exports(client, monkeypatch, legacy):
    from test_t1 import applied
    from io import BytesIO
    from docx import Document
    from openpyxl import load_workbook
    b,m=applied(client,monkeypatch)
    original=m['current']['result']['action_items'][0]['deadline_resolution']
    assert original['value']=='2026-11-20'  # This source meeting is a Friday.
    if legacy:
        from app.api import minutes as api
        from app.models.meeting import SourceVersion
        with api.Session() as db:
            db.get(SourceVersion,m['source']['id']).meeting_time=None
            db.commit()
    # Change meeting time/source, then revise old minutes twice; old basis stays bound.
    updated=client.put(b+'/source',json=dict(expected_revision=m['revision'],title='新时间',meeting_time='2027-02-01T14:00:00',text='新的原文')).json()['data']
    for _ in range(2):
        result=updated['current']['result']
        result['action_items'][0]['deadline_resolution']['value']='2099-01-01'
        updated=client.put(b+'/revision',json=dict(expected_revision=updated['revision'],result=result)).json()['data']
        assert updated['current']['result']['action_items'][0]['deadline_resolution']==original
    for fmt in ('md','docx','xlsx'):
        r=client.get(b+'/export/'+updated['current']['id'],params={'format':fmt})
        assert r.status_code==200
        if fmt=='md': text=r.content.decode('utf-8')
        elif fmt=='docx':
            doc=Document(BytesIO(r.content));text='\n'.join(c.text for t in doc.tables for row in t.rows for c in row.cells)
        else:
            book=load_workbook(BytesIO(r.content));text='\n'.join(str(c.value) for sheet in book for row in sheet for c in row)
        assert '2026-11-20' in text and '原始表达：周五前' in text and '具体时间未提及' in text

from test_t1 import client

@pytest.mark.parametrize('text,basis,expected',[
    ('下周一中午12点前，也就是12月7日中午12点','2026-12-03T10:00:00','2026-12-07 12:00'),
    ('本周三17点前，也就是12月16日17点','2026-12-14T10:00:00','2026-12-16 17:00'),
    ('下周一17点前（12月21日17点）','2026-12-17T16:00:00','2026-12-21 17:00'),
    ('明天中午12点前，即12月15日中午12点','2026-12-14T10:00:00','2026-12-15 12:00'),
    ('下周一（12月21日）','2026-12-17T16:00:00','2026-12-21'),
    ('下周一17点前，也就是12月22日17点','2026-12-17T16:00:00',None),
    ('下周一17点前（12月21日18点）','2026-12-17T16:00:00',None),
])
def test_equivalent_or_conflicting_date_expressions(text,basis,expected):
    result=resolve_deadline(Fact(status='specified',value=text),basis)
    assert result.value==expected and result.original==text

def test_human_date_edit_preserves_model_expression_and_old_revision(client,monkeypatch):
    from test_t1 import applied
    import copy
    b,m=applied(client,monkeypatch)
    original=copy.deepcopy(m['current']['result'])
    edit=copy.deepcopy(original)
    edit['action_items'][0]['deadline']={'status':'specified','value':'2026-11-23 17:00'}
    edit['action_items'][0]['deadline_resolution']['original']='伪造的浏览器原始表达'
    saved=client.put(b+'/revision',json={'expected_revision':m['revision'],'result':edit}).json()['data']
    action=saved['current']['result']['action_items'][0]
    assert action['deadline_resolution']['original']=='周五前'
    assert action['deadline_resolution']['value']=='2026-11-23 17:00'
    assert saved['runs'][0]['result']==m['runs'][0]['result']
    text=client.get(b+'/export/'+saved['current']['id']).content.decode('utf-8')
    assert '原始表达：周五前' in text and '2026-11-23 17:00' in text

def test_synchronize_only_exact_deadline_clauses():
    from app.services.deadlines import synchronize_deadline_text
    old={'status':'specified','value':'12月10日17点前'}
    new={'status':'specified','value':'2026-12-14 17:00'}
    assert synchronize_deadline_text('编写脚本，12月10日17点前提交。',old,new)=='编写脚本，2026-12-14 17:00前提交。'
    assert synchronize_deadline_text('整理12月10日的数据',{'status':'specified','value':'12月10日'},new)=='整理12月10日的数据'

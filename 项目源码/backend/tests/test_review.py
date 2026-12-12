from test_t1 import client, applied


def test_review_does_not_claim_manual_content_and_persists(client,monkeypatch):
    b,m=applied(client,monkeypatch)
    result=m['current']['result']
    result['decisions'][0]['reviewed']=True
    result['decisions'][0]['reviewed_at']='forged-client-time'
    result['summary_reviewed']=True
    response=client.put(b+'/revision',json=dict(expected_revision=m['revision'],result=result))
    assert response.status_code==200
    saved=response.json()['data'];item=saved['current']['result']['decisions'][0]
    assert item['reviewed'] and item['reviewed_at']!='forged-client-time'
    assert not item['edited']
    assert saved['current']['result']['summary_reviewed_at']
    assert client.get(b).json()['data']['current']==saved['current']
    export=client.get(b+'/export/'+saved['current']['id']).text
    assert '已核对' in export and '模型提取' in export
    # Merely changing content must invalidate an old review flag.
    result=saved['current']['result'];result['decisions'][0]['content']='人工修正后的结论';result['summary']='人工摘要'
    updated=client.put(b+'/revision',json=dict(expected_revision=saved['revision'],result=result)).json()['data']
    changed=updated['current']['result']['decisions'][0]
    assert changed['edited'] and not changed['reviewed'] and changed['reviewed_at'] is None
    assert not updated['current']['result']['summary_reviewed']
    # A subsequent explicit human review retains the manual provenance.
    result=updated['current']['result'];result['decisions'][0]['reviewed']=True
    checked=client.put(b+'/revision',json=dict(expected_revision=updated['revision'],result=result)).json()['data']
    assert checked['current']['result']['decisions'][0]['edited']
    assert checked['current']['result']['decisions'][0]['reviewed']
    export=client.get(b+'/export/'+checked['current']['id']).text
    assert '人工编辑' in export and '不证明补充内容' in export and '已核对' in export
    from io import BytesIO
    from docx import Document
    from openpyxl import load_workbook
    for format in ('docx','xlsx'):
        response=client.get(b+'/export/'+checked['current']['id'],params={'format':format})
        assert response.status_code==200
        if format=='docx':
            doc=Document(BytesIO(response.content))
            content='\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join(c.text for table in doc.tables for row in table.rows for c in row.cells)
        else:
            book=load_workbook(BytesIO(response.content))
            content='\n'.join(str(c.value) for sheet in book for row in sheet for c in row if c.value is not None)
        assert '已核对' in content and '人工编辑' in content and '不证明补充内容' in content



def test_model_cannot_set_human_review_flags(client,monkeypatch):
    from test_t1 import setup, payload, generate
    from app.api import minutes as api
    from app.schemas.minutes import Minutes
    b,m=setup(client)
    async def fake(*_):
        data=payload();data['decisions'][0].update(reviewed=True,reviewed_at='fake',edited=True)
        data.update(summary_reviewed=True,summary_reviewed_at='fake',summary_edited=True)
        return Minutes.model_validate(data)
    monkeypatch.setattr(api.client,'extract',fake)
    assert generate(client,b,m).status_code==200
    raw=client.get(b).json()['data']['runs'][0]['result']
    assert not raw['decisions'][0]['reviewed'] and raw['decisions'][0]['reviewed_at'] is None
    assert not raw['decisions'][0]['edited']
    assert not raw['summary_reviewed'] and raw['summary_reviewed_at'] is None

import json,sys
from pathlib import Path
from io import BytesIO
import httpx
from docx import Document
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.schemas.minutes import Minutes
from app.services.minutes import validate_refs
from types import SimpleNamespace

import argparse
parser=argparse.ArgumentParser(description='Validate exports of a saved live meeting without model calls')
parser.add_argument('meeting_id')
args=parser.parse_args()
base='http://127.0.0.1:5175/api/v1'
with httpx.Client(timeout=15,trust_env=False) as c:
    mid=args.meeting_id
    response=c.get(base+'/meetings/'+mid);response.raise_for_status();meeting=response.json()['data']
    current=meeting['current'];result=Minutes.model_validate(current['result'])
    validate_refs(result,SimpleNamespace(segments=current['segments']))
    assert len(result.decisions)==1 and len(result.action_items)==3
    pending=[a for a in result.action_items if a.owner.status=='to_confirm']
    assert len(pending)==1 and pending[0].deadline.status=='to_confirm'
    ops=[a for a in result.action_items if a.owner.value=='运营组']
    assert len(ops)==1 and ops[0].deadline.status=='not_mentioned' and ops[0].edited
    assert '按主题分类' in ops[0].content
    out=Path(__file__).resolve().parents[2]/'.run/deepseek-live-20261130';out.mkdir(parents=True,exist_ok=True)
    evidence={'meeting_id':mid,'saved_revision_id':current['id'],'saved_version':current['number'],'source_id':current['source_id'],'semantic_checks':'passed after prompt correction','exports':{}}
    for format in ('md','docx','xlsx'):
        r=c.get(base+f'/meetings/{mid}/export/{current["id"]}',params={'format':format,'include_refs':'true','include_missing':'true'});r.raise_for_status()
        (out/('minutes.'+format)).write_bytes(r.content)
        if format=='docx':
            d=Document(BytesIO(r.content));text='\n'.join(p.text for p in d.paragraphs)+'\n'+'\n'.join(cell.text for table in d.tables for row in table.rows for cell in row.cells)
        elif format=='xlsx':
            b=load_workbook(BytesIO(r.content));text='\n'.join(str(cell.value) for sheet in b for row in sheet for cell in row if cell.value is not None)
            assert len(b['行动项']['B'])==4
        else:text=r.content.decode('utf-8')
        assert '按主题分类' in text and '待确认' in text and '未提及' in text and '人工编辑' in text
        evidence['exports'][format]={'http_status':r.status_code,'bytes':len(r.content),'parsed_content_checks':'passed'}
    (out/'evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(evidence,ensure_ascii=True))

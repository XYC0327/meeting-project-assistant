"""Explicit six-call real model acceptance; uses a temporary DB, no user meetings."""
import json,os,sys,tempfile,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from app import main
from app.api import minutes as api
from app.db.session import make_engine

def run():
    if os.getenv('RUN_REAL_LLM')!='1':raise SystemExit('Set RUN_REAL_LLM=1 for six paid calls.')
    out=Path(__file__).resolve().parents[2]/'.run/t2-real.json'
    if out.exists():raise SystemExit('Existing evidence retained; choose a new output path before rerunning.')
    out.parent.mkdir(parents=True,exist_ok=True);records=[]
    texts=['确认举办资料交流会。安排王悦周五前完成海报。','王悦的海报已经完成。安排赵宁下周一前确认嘉宾。','确认嘉宾的安排改为研发组负责，截止时间改为下周三。安排李航下周二前准备离线演示材料。']
    with tempfile.TemporaryDirectory() as folder:
        engine=make_engine('sqlite:///'+str(Path(folder)/'real.db'));main.engine=engine;main.Session=api.Session=sessionmaker(engine,expire_on_commit=False)
        try:
            with TestClient(main.app) as c:
                def data(r):
                    assert r.status_code==200,r.text
                    return r.json()['data']
                p=data(c.post('/api/v1/projects',json={'title':'资料交流会'}))
                for i,text in enumerate(texts):
                    m=data(c.post('/api/v1/meetings'));b='/api/v1/meetings/'+m['id']
                    m=data(c.put(b+'/source',json=dict(title=f'第{i+1}场会议',meeting_time=f'2026-12-0{i+1}T14:00',text=text,expected_revision=0)))
                    run=data(c.post(b+'/generate',json=dict(source_id=m['source']['id'],expected_revision=m['revision'])))
                    m=data(c.post(b+'/apply',json=dict(run_id=run['run_id'],expected_revision=m['revision'])))
                    p=data(c.post('/api/v1/projects/'+p['id']+'/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'])))
                    batch=next(b for b in p['batches'] if b['meeting_id']==m['id']);records.append(dict(round=i+1,source=text,suggestions=copy.deepcopy(batch['suggestions'])))
                    assert all(s['kind']!='uncertain' for s in batch['suggestions']), 'Needs manual task association'
                    choices=[dict(suggestion_id=s['id'],accept=True,task_id=s['task_id'],content=s['content'],owner=s['owner'],deadline=s['deadline'],status=s['status']) for s in batch['suggestions']]
                    route=f'/api/v1/projects/{p["id"]}/batches/{batch["id"]}/confirm'
                    body=dict(expected_revision=p['revision'],choices=choices)
                    p=data(c.post(route,json=body));assert data(c.post(route,json=body))==p
                    assert len(data(c.post('/api/v1/projects/'+p['id']+'/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'])))['tasks'])==len(p['tasks'])
                    records[-1]['after']=copy.deepcopy(p);out.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8');print('round',i+1,'tasks',len(p['tasks']),'changes',len(p['changes']),flush=True)
                assert len(p['tasks'])==3 and len(p['meetings'])==3
                assert any('海报' in t['content'] and t['status']=='completed' for t in p['tasks'])
                assert any('嘉宾' in t['content'] and t['owner']['value']=='研发组' and t['deadline']['value']=='下周三' for t in p['tasks'])
                assert any('离线' in t['content'] and t['owner']['value']=='李航' for t in p['tasks'])
            with TestClient(main.app) as c:assert c.get('/api/v1/projects/'+p['id']).json()['data']['tasks']==p['tasks']
            print('Three meetings: real extraction, update, completion, owner/deadline change, new task, idempotence and reload passed.',flush=True)
        finally:engine.dispose()
if __name__=='__main__':run()

"""Opt-in synthetic speech + real ASR + four-meeting acceptance in an isolated DB.

Uses one synthetic speech request, one ASR request, eight text requests maximum.
Confirmation is a scripted API choice, not evidence of a human clicking the UI.
"""
import argparse,asyncio,copy,json,os,sys,tempfile,time,wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

TEXTS=[
    'SCYM课题会议。确认本轮开展数据采集与验证。安排林舟12月7日中午12点前提交字段字典。安排周悦12月8日17点前准备外部演示。今天没有决定采购设备，采购下次再确认。',
    'SCYM课题第二次会议。字段字典改由许宁负责，截止改为12月9日17点前。明确取消外部演示任务，不再准备演示。新增安排周悦提交验证方案，截止时间待定。',
    'SCYM课题第三次会议。确认字段字典已完成。验证方案改由许宁负责，截止改为12月14日17点前。新增安排林舟12月16日17点前提交研究报告。',
    'SCYM课题第四次会议。确认验证方案已完成。林舟负责的研究报告已开始撰写，处于进行中，负责人和截止时间不变。本场不新增任务。',
]

def run():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);args=parser.parse_args()
    if os.getenv('RUN_REAL_LLM')!='1':raise SystemExit('Set RUN_REAL_LLM=1 explicitly.')
    out=Path(args.output).resolve()
    if out.exists():raise SystemExit('Existing evidence retained.')
    out.parent.mkdir(parents=True,exist_ok=True)
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from app import main
    from app.api import minutes as api,tracking
    from app.core.config import settings
    from app.db.session import make_engine
    from verify_voice_input_real import synthesize
    audit=dict(synthetic_only=True,confirmation='scripted API review choices; not a human recording',rounds=[],checks={},audio={},model=settings.llm_model)
    def write():out.write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    def data(r):
        assert r.status_code==200,(r.status_code,r.json().get('message'))
        return r.json()['data']
    started=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='t2-delivery-') as folder:
        folder=Path(folder);engine=make_engine('sqlite:///'+str(folder/'audit.db'))
        main.engine=engine;main.Session=api.Session=sessionmaker(engine,expire_on_commit=False);tracking.BACKEND=folder
        try:
            with TestClient(main.app) as c:
                p=data(c.post('/api/v1/projects',json={'title':'SCYM隔离交付验证'}))
                # Real speech service produces synthetic audio, never a user's recording.
                try:
                    pcm,spoken=asyncio.run(asyncio.wait_for(synthesize(TEXTS[0]),55))
                    wav=folder/'synthetic.wav'
                    with wave.open(str(wav),'wb') as stream:
                        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(16000);stream.writeframes(pcm)
                    a=data(c.post('/api/v1/audio',files={'file':('synthetic.wav',wav.read_bytes(),'audio/wav')}))
                    a=data(c.post('/api/v1/audio/'+a['id']+'/transcribe'))
                    assert a['original'].strip() and ('字典' in a['original'] or '字段' in a['original'])
                    original=a['original'];mid=a['meeting_id'];m=data(c.get('/api/v1/meetings/'+mid))
                    a=data(c.post('/api/v1/audio/'+a['id']+'/confirm',json=dict(expected_version=a['version'],expected_revision=m['revision'],title='SCYM第1场',meeting_time='2026-12-01T10:00:00',text=TEXTS[0],participants=['林舟','周悦','许宁'])))
                    assert a['original']==original and a['corrected']==TEXTS[0]
                    m=data(c.get('/api/v1/meetings/'+mid));assert m['source']['text']==TEXTS[0]
                    audit['audio']=dict(status='passed',synthetic_spoken=spoken,original=original,corrected=a['corrected'],state=a['state'],seconds=len(pcm)/32000,source_linked=a['source_id']==m['source']['id'])
                except Exception as exc:
                    audit['audio']=dict(status='failed',category=type(exc).__name__)
                    m=None
                write()
                for i,text in enumerate(TEXTS):
                    if i or m is None:
                        m=data(c.post('/api/v1/meetings'));base='/api/v1/meetings/'+m['id']
                        m=data(c.put(base+'/source',json=dict(title=f'SCYM第{i+1}场',meeting_time=f'2026-12-0{i+1}T10:00:00',text=text,expected_revision=m['revision'])))
                    base='/api/v1/meetings/'+m['id']
                    r=data(c.post(base+'/generate',json=dict(source_id=m['source']['id'],expected_revision=m['revision'])))
                    m=data(c.post(base+'/apply',json=dict(run_id=r['run_id'],expected_revision=m['revision'])))
                    before=copy.deepcopy(p['tasks'])
                    ready=data(c.post('/api/v1/projects/'+p['id']+'/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'])))
                    assert ready['tasks']==before,'unconfirmed suggestions changed tasks'
                    b=next(b for b in ready['batches'] if b['meeting_id']==m['id'])
                    assert all(s['kind']!='uncertain' for s in b['suggestions']),'Manual association needed; inspect evidence'
                    body=dict(expected_revision=ready['revision'],choices=[{k:s[k] for k in ('task_id','content','owner','deadline','status')}|dict(suggestion_id=s['id'],accept=True) for s in b['suggestions']])
                    route=f'/api/v1/projects/{p["id"]}/batches/{b["id"]}/confirm'
                    p=data(c.post(route,json=body));assert data(c.post(route,json=body))==p
                    assert data(c.post('/api/v1/projects/'+p['id']+'/suggestions',json=dict(meeting_id=m['id'],expected_revision=p['revision'])))['tasks']==p['tasks']
                    assert data(c.get('/api/v1/projects/'+p['id']))==p
                    audit['rounds'].append(dict(round=i+1,source=text,minutes=m['current']['result'],suggestions=b['suggestions'],after=p));write()
                    print('round',i+1,'tasks',len(p['tasks']),'changes',len(p['changes']),flush=True)
                def task(word):return next(t for t in p['tasks'] if word in t['content'])
                assert len(p['tasks'])==4 and len(p['meetings'])==4
                assert task('字典')['status']=='completed' and task('字典')['owner']['value']=='许宁'
                from app.services.deadlines import resolve_deadline
                from app.schemas.minutes import Fact
                assert resolve_deadline(Fact(**task('字典')['deadline']),'2026-12-02T10:00:00').value=='2026-12-09 17:00'
                assert task('演示')['status']=='cancelled'
                assert task('验证')['status']=='completed' and task('验证')['owner']['value']=='许宁'
                assert task('报告')['status']=='in_progress' and task('报告')['owner']['value']=='林舟'
                ids=[{t['id'] for t in r['after']['tasks'] if '字典' in t['content']} for r in audit['rounds']]
                assert all(v==ids[0] for v in ids)
                bad=c.post('/api/v1/audio',files={'file':('bad.exe',b'not-audio')});assert bad.status_code==422
                audit['checks']=dict(new=True,update_owner_deadline=True,completed=True,cancelled=True,in_progress=True,stable_id=True,preview_no_write=True,duplicate_generate_confirm=True,reload=True,invalid_audio_422=True)
            with TestClient(main.app) as restarted:
                assert data(restarted.get('/api/v1/projects/'+p['id']))==p
                audit['checks']['lifespan_restart']=True
            audit['status']='passed' if audit['audio']['status']=='passed' else 'text_passed_audio_failed'
        except Exception as exc:
            import traceback
            audit.update(status='failed',error_type=type(exc).__name__,error=str(exc)[:400],error_line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
        finally:
            engine.dispose();audit['duration_seconds']=round(time.monotonic()-started,2);write()
    print(audit['status'],flush=True)
    if audit['status']!='passed':raise SystemExit(1)

if __name__=='__main__':run()

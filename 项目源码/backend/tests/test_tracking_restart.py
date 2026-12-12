"""A real subprocess restart must retain project tasks and audio confirmation records."""
import os,subprocess,sys,socket,time
from pathlib import Path
import httpx
from sqlalchemy.orm import sessionmaker
from app.db.session import make_engine
from app.models.tracking import Task

def test_project_task_survives_process_restart(tmp_path):
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    backend=Path(__file__).resolve().parents[1];url=f'http://127.0.0.1:{port}/api/v1'
    dburl='sqlite:///'+str(tmp_path/'restart.db');env=dict(os.environ,DATABASE_URL=dburl)
    def start():
        proc=subprocess.Popen([sys.executable,str(backend/'run.py'),'--port',str(port)],cwd=tmp_path,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                if httpx.get(url+'/time',trust_env=False,timeout=.5).status_code==200:return proc
            except httpx.HTTPError:pass
            if proc.poll() is not None:raise AssertionError('test server exited')
            time.sleep(.1)
        proc.terminate();proc.wait(timeout=10);raise AssertionError('test server not ready')
    proc=start()
    try:
        p=httpx.post(url+'/projects',json={'title':'重启验收'},trust_env=False).json()['data']
        engine=make_engine(dburl)
        with sessionmaker(engine)() as db:
            db.add(Task(id='stable-task',number=1,project_id=p['id'],content='验收任务',owner={'status':'not_mentioned','value':None},deadline={'status':'to_confirm','value':None},status='in_progress'));db.commit()
        engine.dispose()
        before=httpx.get(url+'/projects/'+p['id'],trust_env=False).json()['data']
    finally:proc.terminate();proc.wait(timeout=10)
    proc=start()
    try:
        after=httpx.get(url+'/projects/'+p['id'],trust_env=False).json()['data']
        assert after==before and after['tasks'][0]['id']=='stable-task' and after['tasks'][0]['number']==1
    finally:proc.terminate();proc.wait(timeout=10)

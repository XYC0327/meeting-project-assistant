import subprocess,sys,os,time,socket
from pathlib import Path
import httpx

def test_process_restart(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    env=dict(os.environ,DATABASE_URL='sqlite:///'+str(tmp_path/'restart.db'))
    backend=Path(__file__).resolve().parents[1]
    def start():
        p=subprocess.Popen([sys.executable,str(backend/'run.py'),'--host','127.0.0.1','--port',str(port)],cwd=tmp_path,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                if httpx.get(f'http://127.0.0.1:{port}/api/v1/time',trust_env=False,timeout=.5).status_code==200:return p
            except httpx.HTTPError:pass
            if p.poll() is not None:raise AssertionError('server exited')
            time.sleep(.1)
        p.terminate();p.wait();raise AssertionError('server not ready')
    url=f'http://127.0.0.1:{port}/api/v1/meetings'
    p=start()
    try:
        with httpx.Client(trust_env=False) as c:
            m=c.post(url).json()['data']
            saved=c.put(url+'/'+m['id']+'/source',json=dict(title='重启验收',meeting_time='2026-11-20T14:00:00',expected_revision=0,text='中文原文🙂\n安排研发组测试。')).json()['data']
    finally:p.terminate();p.wait(timeout=10)
    p=start()
    try:
        restored=httpx.get(url+'/'+m['id'],trust_env=False).json()['data']
        assert restored['source']==saved['source'] and restored['revision']==saved['revision']
    finally:p.terminate();p.wait(timeout=10)

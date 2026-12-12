"""Isolated UI fixture: synthetic browser audio, controlled subtitle events, no cloud calls."""
import json
from serve_assistant import main
from app.services import realtime
import uvicorn

phase='partial'
@main.app.post('/api/test/subtitles/{value}')
def stage(value:str):
    global phase
    if value not in ('partial','final','ambient','failed'):return {'ok':False}
    phase=value;return {'ok':True}

async def voice(ws,snapshot):
    await ws.send_json(dict(type='ready',sample_rate=24000))
    frames=0;previous=None
    while True:
        event=json.loads(await ws.receive_text())
        if event['type']=='end':return
        if event['type']!='audio':continue
        frames+=1
        if frames==1 or frames%10==0:await ws.send_json(dict(type='input.received',frames=frames,bytes=frames*3200))
        if frames<3 or previous==phase:continue
        previous=phase
        if phase=='partial':
            await ws.send_json(dict(type='speech.started',id='q1'))
            await ws.send_json(dict(type='user.partial',id='q1',text='请问谁负责整理清单',confirmed='请问',stash='谁负责整理清单'))
        if phase=='final':
            await ws.send_json(dict(type='speech.stopped',id='q1',invalid=False))
            await ws.send_json(dict(type='user.final',id='q1',text='请问谁负责整理验收清单？'))
            await ws.send_json(dict(type='answer.done',id='fixture',cancelled=False))
        if phase=='ambient':await ws.send_json(dict(type='user.ambient',id='ambient',text='嗯',stash=''))
        if phase=='failed':await ws.send_json(dict(type='user.failed',id='q1',message='模拟识别失败，请重新提问。'))

realtime.run=voice
if __name__=='__main__':uvicorn.run(main.app,host='127.0.0.1',port=8025)

"""Manual integration: generate a synthetic Chinese question, then stream its PCM to ASR.
Two realtime connections maximum. No user recordings, microphone, or saved meetings.
"""
import asyncio,base64,json,sys,time
from array import array
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from websockets.asyncio.client import connect
from app.services import realtime
from app.core.config import settings
from verify_voice_real import SNAPSHOT

async def synthesize(text='请问，谁负责整理验收清单？'):
    url,key=realtime.provider_config();chunks=[];transcript=''
    async with connect(url,additional_headers={'Authorization':'Bearer '+key},proxy=None,open_timeout=15,close_timeout=3) as ws:
        await ws.send(json.dumps(dict(type='session.update',session=dict(modalities=['audio','text'],voice=settings.voice_realtime_voice,instructions='你是朗读器。只逐字朗读用户提供的句子，不回答问题，不添加解释。',turn_detection=None,input_audio_format='pcm',output_audio_format='pcm'))))
        async for raw in ws:
            e=json.loads(raw)
            if e['type']=='session.updated':
                await ws.send(json.dumps(dict(type='conversation.item.create',item=dict(type='message',role='user',content=[dict(type='input_text',text=text)]))))
                await ws.send(json.dumps(dict(type='response.create')))
            if e['type']=='response.audio.delta':chunks.append(base64.b64decode(e['delta']))
            if e['type']=='response.audio_transcript.delta':transcript+=e['delta']
            if e['type']=='error':raise RuntimeError('Synthetic speech service rejected request')
            if e['type']=='response.done':
                if e['response']['status']!='completed':raise RuntimeError('Synthetic speech incomplete')
                break
    if not chunks:raise RuntimeError('No synthetic PCM')
    raw=array('h');raw.frombytes(b''.join(chunks))
    if sys.byteorder!='little':raw.byteswap()
    converted=array('h')
    for i in range(int(len(raw)*2/3)):
        x=i*1.5;left=int(x);right=min(left+1,len(raw)-1);converted.append(round(raw[left]*(1-(x-left))+raw[right]*(x-left)))
    if sys.byteorder!='little':converted.byteswap()
    return converted.tobytes(),transcript

class Probe:
    def __init__(self,pcm):self.pcm=pcm;self.queue=asyncio.Queue();self.jobs=[];self.partial=[];self.final='';self.ambient='';self.received=0;self.speech=False;self.failed=False
    async def receive_text(self):return json.dumps(await self.queue.get())
    async def feed(self):
        data=b'\0\0'*4800+self.pcm+b'\0\0'*24000
        for i in range(0,len(data),3200):
            await self.queue.put(dict(type='audio',data=base64.b64encode(data[i:i+3200]).decode()))
            await asyncio.sleep(.1)
    async def send_json(self,event):
        kind=event['type']
        if kind=='ready':self.jobs.append(asyncio.create_task(self.feed()))
        if kind=='input.received':self.received=event['frames']
        if kind=='speech.started':self.speech=True
        if kind=='user.partial':self.partial.append(dict(confirmed=event.get('confirmed'),stash=event.get('stash'),text=event.get('text')))
        if kind=='user.final':self.final=event['text'];await self.queue.put(dict(type='end'))
        if kind=='user.ambient':self.ambient=event.get('text','')
        if kind=='user.failed':self.failed=True;await self.queue.put(dict(type='end'))

async def main():
    result=dict(synthetic_audio_only=True);probe=None
    try:
        pcm,spoken=await asyncio.wait_for(synthesize(),25)
        probe=Probe(pcm)
        await asyncio.wait_for(realtime.run(probe,SNAPSHOT),35)
        result.update(status='passed' if '清单' in probe.final and probe.received and probe.speech else 'needs_review',synthetic_spoken=spoken,input_pcm_bytes=len(pcm),backend_received_frames=probe.received,speech_detected=probe.speech,partial_events=probe.partial,final_transcript=probe.final,ambient=probe.ambient,failed=probe.failed)
    except Exception as e:
        result.update(status='failed',category=type(e).__name__)
        if probe:result.update(received=probe.received,speech_detected=probe.speech,partial_events=probe.partial,final_transcript=probe.final,ambient=probe.ambient)
    finally:
        if probe:
            for job in probe.jobs:job.cancel()
            await asyncio.gather(*probe.jobs,return_exceptions=True)
    folder=Path(__file__).resolve().parents[2]/'.run';folder.mkdir(exist_ok=True)
    (folder/'voice-input-real.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:len(v) if k=='partial_events' else v for k,v in result.items() if k not in ('synthetic_spoken','final_transcript','ambient')},ensure_ascii=True))
if __name__=='__main__':asyncio.run(main())

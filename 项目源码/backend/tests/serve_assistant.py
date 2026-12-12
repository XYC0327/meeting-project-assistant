"""Offline UI acceptance only: inherits temporary hierarchy fixture, no external calls."""
import asyncio
import json
from serve_hierarchy import main
from app.services import assistant,realtime
import uvicorn

async def answer(snapshot,question,history):
    if '慢速' in question:
        for _ in range(30):
            yield '正在逐步核查。';await asyncio.sleep(.2)
        return
    fact=next(f for f in snapshot['facts'] if f['kind']=='action_items')
    text='当前保存纪要安排陈晨整理验收清单['+fact['evidence_ids'][0]+']。校对文档的负责人待确认。🙂'
    for part in (text[:14],text[14:28],text[28:]):yield part;await asyncio.sleep(.12)

async def voice(ws,snapshot):
    await ws.send_json(dict(type='ready',sample_rate=24000))
    while True:
        event=json.loads(await ws.receive_text())
        if event['type']=='end':return
        if event['type']=='interrupt':await ws.send_json(dict(type='interrupted',response_id='fixture'))

assistant.answer_stream=answer;realtime.run=voice
if __name__=='__main__':uvicorn.run(main.app,host='127.0.0.1',port=8024)

import asyncio
import json
import logging
import time
from urllib.parse import urlsplit
from fastapi import APIRouter,Request,WebSocket,WebSocketDisconnect
from fastapi.responses import StreamingResponse
from app.api import minutes as api
from app.api.minutes import ok
from app.core.errors import AppError
from app.core.config import settings
from app.schemas.assistant import Question
from app.services import assistant,realtime

router=APIRouter(prefix='/api/v1/assistant')

@router.get('/context')
def context(kind:str,scope_id:str,request:Request):
    with api.Session() as db:snapshot=assistant.context(db,kind,scope_id)
    try:realtime.provider_config();enabled=True
    except AppError:enabled=False
    return ok(request,dict(**assistant.public_context(snapshot),realtime_available=enabled,max_session_seconds=settings.voice_max_session_seconds))

@router.get('/evidence')
def evidence(kind:str,scope_id:str,token:str,evidence_id:str,request:Request):
    with api.Session() as db:snapshot=assistant.context(db,kind,scope_id)
    if snapshot['token']!=token:raise AppError('保存内容已更新，请重新开启问答后查看依据。',409)
    item=next((e for e in snapshot['evidence'] if e['id']==evidence_id),None)
    if not item:raise AppError('该依据不属于本次保存的会议或项目范围。',404)
    return ok(request,dict(evidence=item,sources=[s for s in snapshot['sources'] if s['id']==item['source_id']]))

@router.post('/ask')
async def ask(data:Question,request:Request):
    if not data.question.strip():raise AppError('请输入问题。',422)
    with api.Session() as db:snapshot=assistant.context(db,data.kind,data.scope_id)
    if snapshot['token']!=data.token:raise AppError('保存内容已更新，请重新开启问答，使用最新版本。',409)
    history=[h.model_dump() for h in data.history]
    selected=assistant.prepare_question(snapshot,data.question,history)
    async def events():
        def line(event):return json.dumps(event,ensure_ascii=False)+'\n'
        answer='';started=time.monotonic();first=None
        try:
            yield line(dict(type='meta',scope=snapshot['scope'],token=snapshot['token']))
            yield line(assistant.material_event(selected))
            async for delta in assistant.answer_stream(selected,data.question,history):
                if await request.is_disconnected():return
                if first is None:first=int((time.monotonic()-started)*1000)
                answer+=delta
                if len(answer)>12000:raise AppError('回答过长，已停止，请缩小问题范围。',502)
                yield line(dict(type='delta',text=delta))
            if not answer.strip():raise AppError('模型没有返回有效回答，请重试。',502)
            ids=assistant.citations(answer,selected)
            yield line(dict(type='done',evidence_ids=ids,first_text_ms=first,total_ms=int((time.monotonic()-started)*1000)))
        except AppError as exc:yield line(dict(type='error',message=exc.message))
        except Exception:
            logging.getLogger('t1').warning('assistant stream failed trace=%s',request.state.trace_id)
            yield line(dict(type='error',message='问答未完成，请检查网络及模型配置后重试。'))
    return StreamingResponse(events(),media_type='application/x-ndjson',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})

@router.websocket('/realtime')
async def voice(ws:WebSocket):
    origin=urlsplit(ws.headers.get('origin',''))
    if origin.hostname and origin.hostname not in ('127.0.0.1','localhost','::1') and origin.netloc!=ws.headers.get('host'):
        await ws.close(code=1008);return
    await ws.accept()
    try:
        first=await asyncio.wait_for(ws.receive_json(),timeout=15)
        if not isinstance(first,dict) or first.get('type')!='start':raise AppError('请选择范围后重新开始语音对话。',422)
        with api.Session() as db:snapshot=assistant.context(db,first.get('kind'),first.get('scope_id'))
        if first.get('token')!=snapshot['token']:raise AppError('保存内容已更新，请重新开启问答。',409)
        if len(assistant.pack(assistant.model_context(snapshot)))>settings.voice_max_context_chars:
            raise AppError('当前项目概览和任务较多，请在查询范围中选择具体会议后继续。资料已保留。',422)
        await ws.send_json(dict(type='scope',scope=snapshot['scope'],token=snapshot['token']))
        await asyncio.wait_for(realtime.run(ws,snapshot),timeout=settings.voice_max_session_seconds)
    except WebSocketDisconnect:pass
    except asyncio.TimeoutError:
        try:await ws.send_json(dict(type='error',message='实时会话已到时，请重新开始；会议和任务未改变。'))
        except Exception:pass
    except Exception as exc:
        message=exc.message if isinstance(exc,AppError) else '实时语音连接失败，请检查 backend/.env 的 VOICE_REALTIME 配置、模型权限、额度及网络。可继续使用文字问答。'
        try:await ws.send_json(dict(type='error',message=message))
        except Exception:pass
        logging.getLogger('t1').warning('realtime session ended category=%s',type(exc).__name__)
    finally:
        try:await ws.close()
        except Exception:pass

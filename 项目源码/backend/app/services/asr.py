"""File ASR adapters. No automatic retries, raw audio or credentials in logs."""
import base64
import json
from pathlib import Path
import httpx
from openai import AsyncOpenAI, APIError, APITimeoutError, AuthenticationError, RateLimitError
from app.core.config import settings
from app.core.errors import AppError

SUFFIX='/services/aigc/multimodal-generation/generation'

def protocol():
    return ('qwen' if settings.asr_model.startswith('qwen-audio-') else 'openai') if settings.asr_protocol=='auto' else settings.asr_protocol

def validate_config():
    if not settings.asr_api_key:
        raise AppError('尚未配置转写服务。请在本工程 backend/.env 填写 ASR_API_KEY、ASR_BASE_URL、ASR_MODEL；原录音已保留。',503)
    if not settings.asr_model:
        raise AppError('请填写 backend/.env 的 ASR_MODEL。',503)
    if protocol()=='qwen' and not settings.asr_base_url:
        raise AppError('千问ASR还缺少所属平台和地域的 ASR_BASE_URL，请按控制台配置后重启。',503)

def qwen_text(body):
    if not isinstance(body,dict):raise AppError('转写服务响应格式无效，原录音已保留。',502)
    if body.get('code') and str(body['code']) not in ('200','0'):
        raise AppError('千问ASR拒绝请求，请检查模型权限、地域、额度及录音格式。',502)
    output=body.get('output') or {}
    text=output.get('text')
    if not isinstance(text,str):raise AppError('千问ASR未返回完整转写文字，请重试；未将片段当作完整结果保存。',502)
    return text

def response_text(response):
    if 'text/event-stream' not in response.headers.get('content-type',''):
        return qwen_text(response.json())
    # output.text is cumulative. Keep its latest value; do not concatenate partials.
    data=[];latest=None
    for line in [*response.text.splitlines(),'']:
        if line.startswith('data:'):data.append(line[5:].lstrip())
        elif not line and data:
            event='\n'.join(data);data=[]
            if event=='[DONE]':continue
            latest=qwen_text(json.loads(event))
    if latest is None:raise AppError('千问ASR返回空流，原录音已保留。',502)
    return latest

def response_segments(response):
    """Keep cumulative sentence records; IDs are local to this recording, never real names."""
    bodies=[]
    if 'text/event-stream' not in response.headers.get('content-type',''):
        bodies=[response.json()]
    else:
        data=[]
        for line in [*response.text.splitlines(),'']:
            if line.startswith('data:'):data.append(line[5:].lstrip())
            elif not line and data:
                event='\n'.join(data);data=[]
                if event!='[DONE]':bodies.append(json.loads(event))
    rows={}
    for body in bodies:
        for sentence in (body.get('output') or {}).get('sentences',[]):
            if not isinstance(sentence,dict) or not isinstance(sentence.get('text'),str):continue
            start,end=sentence.get('begin_time'),sentence.get('end_time')
            if not isinstance(start,(int,float)) or not isinstance(end,(int,float)) or start<0 or end<start:continue
            speaker=sentence.get('speaker_id')
            if not isinstance(speaker,(int,str)) or isinstance(speaker,bool):speaker=None
            key=(sentence.get('channel_id',0),sentence.get('sentence_id',start))
            rows[key]=dict(id=f'{key[0]}:{key[1]}',speaker_id=str(speaker) if speaker is not None else None,start_ms=int(start),end_ms=int(end),text=sentence['text'])
    return sorted(rows.values(),key=lambda s:s['start_ms'])

async def transcribe_file(path,structured=False):
    validate_config()
    try:
        if protocol()=='qwen':
            file=Path(path);mime={'.mp3':'audio/mpeg','.wav':'audio/wav'}
            if file.suffix.lower() not in mime:
                raise AppError('当前千问适配已支持MP3/WAV，请转换格式后上传；原文件已保留。',422)
            url=settings.asr_base_url.rstrip('/')
            if not url.endswith(SUFFIX):url+=SUFFIX
            payload={'model':settings.asr_model,'input':{'messages':[{'role':'user','content':[{'type':'input_audio','input_audio':{'data':'data:'+mime[file.suffix.lower()]+';base64,'+base64.b64encode(file.read_bytes()).decode('ascii')}}]}]},'parameters':{'format':file.suffix[1:].lower()}}
            if settings.asr_model=='qwen-audio-3.1-asr-flash':payload['parameters']['speaker_diarization_enabled']=True
            async with httpx.AsyncClient(timeout=settings.asr_timeout_seconds,follow_redirects=False) as client:
                r=await client.post(url,headers={'Authorization':'Bearer '+settings.asr_api_key,'X-DashScope-SSE':'disable'},json=payload)
            if r.status_code in (401,403):raise AppError('ASR鉴权或访问权限失败，请检查北京地域的密钥、模型开通和服务地址。',502)
            if r.status_code==429:raise AppError('ASR限流或额度不足，请稍后重试并检查账户。',429)
            if r.status_code!=200:raise AppError(f'ASR服务返回HTTP {r.status_code}，请检查地址、模型和音频规格；原录音已保留。',502)
            text=response_text(r).strip()
            segments=response_segments(r)
        else:
            async with AsyncOpenAI(api_key=settings.asr_api_key,base_url=settings.asr_base_url or 'https://api.openai.com/v1',timeout=settings.asr_timeout_seconds,max_retries=0) as client:
                with open(path,'rb') as f:r=await client.audio.transcriptions.create(file=f,model=settings.asr_model)
            text=r.text.strip()
            segments=[]
        if not text:raise AppError('未识别出有效文字，请对照原录音后重试。',502)
        return dict(text=text,segments=segments) if structured else text
    except (httpx.TimeoutException,APITimeoutError):raise AppError('ASR转写超时，原录音已保留，可重试。',504)
    except AuthenticationError:raise AppError('ASR鉴权失败，请检查密钥与地域。',502)
    except RateLimitError:raise AppError('ASR限流或额度不足，请稍后重试。',429)
    except (httpx.RequestError,APIError):raise AppError('无法连接ASR服务，请检查网络、地址与服务能力。',502)
    except (ValueError,TypeError,AttributeError):raise AppError('ASR返回格式异常，未保存不完整结果。',502)

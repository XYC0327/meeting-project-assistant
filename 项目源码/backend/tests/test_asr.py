import asyncio,base64,json
import httpx,pytest
from app.services import asr
from app.core.errors import AppError

@pytest.fixture
def configured(monkeypatch,tmp_path):
    for k,v in dict(asr_api_key='unit-test-key',asr_protocol='qwen',asr_base_url='https://asr.example/api/v1',asr_model='qwen-audio-3.1-asr-flash').items():monkeypatch.setattr(asr.settings,k,v)
    f=tmp_path/'meeting.mp3';f.write_bytes(b'test-audio');return f

def test_native_request_and_full_transcript(configured,monkeypatch):
    async def post(self,url,**kwargs):
        assert url=='https://asr.example/api/v1'+asr.SUFFIX
        payload=kwargs['json'];assert payload['parameters']=={'format':'mp3','speaker_diarization_enabled':True}
        assert payload['input']['messages'][0]['content'][0]['input_audio']['data']=='data:audio/mpeg;base64,'+base64.b64encode(b'test-audio').decode()
        assert kwargs['headers']['X-DashScope-SSE']=='disable'
        return httpx.Response(200,json={'output':{'text':'完整会议文字'}})
    monkeypatch.setattr(httpx.AsyncClient,'post',post)
    assert asyncio.run(asr.transcribe_file(configured))=='完整会议文字'

@pytest.mark.parametrize('status,expected',[(401,502),(403,502),(429,429),(400,502)])
def test_http_error_mapping(configured,monkeypatch,status,expected):
    async def post(*a,**kw):return httpx.Response(status,json={'message':'unit-test-key'})
    monkeypatch.setattr(httpx.AsyncClient,'post',post)
    with pytest.raises(AppError) as e:asyncio.run(asr.transcribe_file(configured))
    assert e.value.status==expected and 'unit-test-key' not in e.value.message

def test_timeout(configured,monkeypatch):
    async def post(*a,**kw):raise httpx.ReadTimeout('unit-test-key')
    monkeypatch.setattr(httpx.AsyncClient,'post',post)
    with pytest.raises(AppError) as e:asyncio.run(asr.transcribe_file(configured))
    assert e.value.status==504 and 'unit-test-key' not in e.value.message

def test_sse_uses_cumulative_text_not_duplicate():
    r=httpx.Response(200,headers={'content-type':'text/event-stream'},text='data: '+json.dumps({'output':{'text':'第一句'}})+'\n\ndata: '+json.dumps({'output':{'text':'第一句第二句'}})+'\n\n')
    assert asr.response_text(r)=='第一句第二句'

@pytest.mark.parametrize('body',[{'output':{'sentence':{'text':'仅有片段'}}},{'output':{}},{'code':'BadRequest'},[]])
def test_partial_or_invalid_response_rejected(body):
    with pytest.raises(AppError):asr.qwen_text(body)

def test_qwen_missing_endpoint_never_calls_openai(configured,monkeypatch):
    monkeypatch.setattr(asr.settings,'asr_base_url','')
    with pytest.raises(AppError) as e:asyncio.run(asr.transcribe_file(configured))
    assert e.value.status==503

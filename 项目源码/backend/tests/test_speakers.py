import copy,json
import httpx,pytest
from test_t1 import client
from app.api import tracking as api
from app.models.tracking import Audio
from app.services import asr

SEGMENTS=[dict(id='0:1',speaker_id='0',start_ms=100,end_ms=1200,text='确认测试。🙂'),dict(id='0:2',speaker_id='1',start_ms=1300,end_ms=3000,text='我补充一个建议。')]

def seed(c,monkeypatch,tmp_path):
    monkeypatch.setattr(api,'BACKEND',tmp_path)
    a=c.post('/api/v1/audio',files={'file':('sample.wav',b'RIFF-test')}).json()['data']
    with api.t1.Session() as db:
        row=db.get(Audio,a['id']);row.original=''.join(s['text'] for s in SEGMENTS);row.segments=copy.deepcopy(SEGMENTS);row.state='transcribed';db.commit()
    return next(x for x in c.get('/api/v1/audio').json()['data'] if x['id']==a['id'])

def body(a):
    return dict(expected_version=a['version'],expected_revision=0,title='测试会议',meeting_time='2026-12-01T14:00',text='陈晨：确认测试。🙂\n发言人1：我补充一个建议。',speaker_names={'0':'陈晨'},participants=['陈晨','手动补充'],segments=[{k:s[k] for k in ('id','speaker_id','text')} for s in SEGMENTS])

def test_mapping_and_transcript_persist(client,monkeypatch,tmp_path):
    a=seed(client,monkeypatch,tmp_path);r=client.post('/api/v1/audio/'+a['id']+'/confirm',json=body(a));assert r.status_code==200,r.text
    saved=r.json()['data'];assert saved['speaker_names']=={'0':'陈晨'} and saved['original']==a['original'] and saved['segments']==SEGMENTS
    assert saved['corrected_segments'][0]['start_ms']==100
    m=client.get('/api/v1/meetings/'+a['meeting_id']).json()['data'];assert m['participants']=='陈晨、手动补充' and m['source']['text']==body(a)['text']
    assert client.get('/api/v1/audio').json()['data'][0]['corrected']==body(a)['text']

@pytest.mark.parametrize('kind',['unknown','missing','order','preview','name'])
def test_invalid_correction_no_partial_commit(client,monkeypatch,tmp_path,kind):
    a=seed(client,monkeypatch,tmp_path);b=body(a)
    if kind=='unknown':b['segments'][0]['speaker_id']='unknown'
    if kind=='missing':b['segments'].pop()
    if kind=='order':b['segments'].reverse()
    if kind=='preview':b['text']='未同步的全文'
    if kind=='name':b['speaker_names']['2']='不存在的发言人'
    assert client.post('/api/v1/audio/'+a['id']+'/confirm',json=b).status_code in (409,422)
    assert client.get('/api/v1/meetings/'+a['meeting_id']).json()['data']['source'] is None
    assert client.get('/api/v1/audio').json()['data'][0]['version']==0

def test_candidate_keeps_confirmed_parent_and_old_source(client,monkeypatch,tmp_path):
    a=seed(client,monkeypatch,tmp_path);saved=client.post('/api/v1/audio/'+a['id']+'/confirm',json=body(a)).json()['data']
    url='/api/v1/audio/'+a['id']+'/candidate';candidate=client.post(url).json()['data']
    assert client.post(url).json()['data']['id']==candidate['id']
    assert candidate['meeting_id']==a['meeting_id'] and candidate['parent_id']==a['id']
    assert candidate['state']=='transcribed' and candidate['segments']==saved['segments']
    assert candidate['speaker_names']==saved['speaker_names'] and candidate['corrected']==saved['corrected']
    parent=next(x for x in client.get('/api/v1/audio').json()['data'] if x['id']==a['id']);assert parent==saved
    # A later meeting change makes this candidate stale even after refreshing the page.
    m=client.get('/api/v1/meetings/'+a['meeting_id']).json()['data']
    client.put('/api/v1/meetings/'+m['id']+'/source',json=dict(expected_revision=m['revision'],title=m['title'],meeting_time=m['meeting_time'],text='后来保存的新文字'))
    b=body(candidate);b['expected_revision']=2;b['segments']=[];b['speaker_names']={}
    assert client.post('/api/v1/audio/'+candidate['id']+'/confirm',json=b).status_code==409
    assert client.get('/api/v1/meetings/'+m['id']).json()['data']['source']['text']=='后来保存的新文字'

def test_cumulative_sentence_update_and_unknown_speaker():
    first={'output':{'text':'中文🙂','sentences':[dict(sentence_id=1,channel_id=0,speaker_id=0,begin_time=0,end_time=100,text='中')]}}
    final={'output':{'text':'中文🙂','sentences':[dict(sentence_id=1,channel_id=0,speaker_id=0,begin_time=0,end_time=200,text='中文🙂'),dict(sentence_id=2,begin_time=200,end_time=300,text='待确认')]}}
    response=httpx.Response(200,headers={'content-type':'text/event-stream'},text='data:'+json.dumps(first)+'\n\ndata:'+json.dumps(final)+'\n\n')
    segments=asr.response_segments(response)
    assert len(segments)==2 and segments[0]['text']=='中文🙂' and segments[0]['speaker_id']=='0' and segments[1]['speaker_id'] is None

def test_merged_turn_edit_persists_with_original_timestamps_and_raw_ids(client,monkeypatch,tmp_path):
    a=seed(client,monkeypatch,tmp_path)
    raw=[dict(id='s1',speaker_id='0',start_ms=26000,end_ms=29000,text='现在有56'),dict(id='s2',speaker_id='0',start_ms=29000,end_ms=35000,text='个人正式报名。🙂'),dict(id='s3',speaker_id='0',start_ms=35000,end_ms=38000,text='不是之前42个人的意向调查。')]
    with api.t1.Session() as db:
        row=db.get(Audio,a['id']);row.segments=copy.deepcopy(raw);row.original=''.join(s['text'] for s in raw);db.commit()
    b=body(a);b['text']='陈晨：现在有56个人正式报名。🙂已去除重复提交。';b['segments']=[dict(id='s1',source_ids=['s1','s2','s3'],speaker_id='0',text='现在有56个人正式报名。🙂已去除重复提交。')]
    response=client.post('/api/v1/audio/'+a['id']+'/confirm',json=b)
    assert response.status_code==200,response.text
    saved=response.json()['data'];assert saved['segments']==raw
    assert saved['corrected_segments']==[dict(id='s1',source_ids=['s1','s2','s3'],speaker_id='0',start_ms=26000,end_ms=38000,text=b['segments'][0]['text'])]
    reloaded=next(x for x in client.get('/api/v1/audio').json()['data'] if x['id']==a['id'])
    assert reloaded['corrected_segments']==saved['corrected_segments'] and reloaded['corrected']==b['text']
    candidate=client.post('/api/v1/audio/'+a['id']+'/candidate').json()['data']
    b['expected_version']=candidate['version'];b['expected_revision']=1
    assert client.post('/api/v1/audio/'+candidate['id']+'/confirm',json=b).status_code==200

@pytest.mark.parametrize('ids',[['0:1','0:1'],['0:2','0:1'],['0:1'],['0:1','invented']])
def test_merged_turn_cannot_omit_duplicate_reorder_or_invent_raw_ids(client,monkeypatch,tmp_path,ids):
    a=seed(client,monkeypatch,tmp_path);b=body(a)
    b['segments']=[dict(id=ids[0],source_ids=ids,speaker_id='0',text='合并文字')];b['text']='陈晨：合并文字'
    assert client.post('/api/v1/audio/'+a['id']+'/confirm',json=b).status_code==409
    assert client.get('/api/v1/meetings/'+a['meeting_id']).json()['data']['source'] is None

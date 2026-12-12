"""Offline UI harness only. Temporary DB and synthetic audio; never imports live ASR."""
import sys,tempfile,wave,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy.orm import sessionmaker
from app import main
from app.api import minutes as api
from app.db.session import Base,make_engine
from app.models.tracking import Audio
from app.models.meeting import Meeting
from app.services import asr,minutes
from app.schemas.minutes import SourceInput
from app.db.migrate import migrate
from test_speakers import SEGMENTS
import uvicorn

folder=tempfile.TemporaryDirectory(prefix='speakers-ui-')
engine=make_engine('sqlite:///'+str(Path(folder.name)/'test.db'))
main.engine=engine;main.Session=api.Session=sessionmaker(engine,expire_on_commit=False)
Base.metadata.create_all(engine);migrate(engine)
audio_path=Path(folder.name)/'synthetic.wav'
with wave.open(str(audio_path),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*16000*4)
with api.Session() as db:
    m=Meeting();db.add(m);db.commit()
    minutes.source_save(db,m.id,SourceInput(expected_revision=0,title='隔离校对测试',meeting_time='2026-12-01T14:00',text='已确认旧文字'),20000)
    db.add(Audio(meeting_id=m.id,filename='离线模拟录音.wav',path=str(audio_path),state='confirmed',original='已确认旧文字',corrected='已确认旧文字',source_id=db.get(Meeting,m.id).source_id))
    db.commit()
async def fixture(path,structured=False):
    # Several ASR sentences from one continuous turn should share one editor.
    segments=[dict(id='0:1',speaker_id='0',start_ms=100,end_ms=500,text='现在有56'),dict(id='0:2',speaker_id='0',start_ms=500,end_ms=900,text='个人正式报名。'),dict(id='0:3',speaker_id='0',start_ms=900,end_ms=1200,text='不是意向调查。🙂'),dict(SEGMENTS[1],id='0:4')]
    r=dict(text=''.join(s['text'] for s in segments),segments=segments)
    return r if structured else r['text']
asr.validate_config=lambda:None
asr.transcribe_file=fixture
if __name__=='__main__':uvicorn.run(main.app,host='127.0.0.1',port=8022)

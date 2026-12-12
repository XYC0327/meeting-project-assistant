from pathlib import Path
from typing import Literal
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND / '.env'), extra='ignore')
    llm_api_key: str = Field(default='', validation_alias=AliasChoices('LLM_API_KEY', 'OPENAI_API_KEY'))
    llm_base_url: str = Field(default='https://api.openai.com/v1', validation_alias=AliasChoices('LLM_BASE_URL', 'OPENAI_BASE_URL'))
    llm_model: str = Field(default='', validation_alias=AliasChoices('LLM_MODEL', 'OPENAI_MODEL'))
    llm_timeout_seconds: float = 90
    max_source_chars: int = Field(default=20000, ge=1, le=100000)
    asr_api_key: str = ''
    asr_base_url: str = ''
    asr_protocol: Literal['auto','qwen','openai'] = 'auto'
    asr_model: str = 'whisper-1'
    asr_timeout_seconds: float = 180
    voice_realtime_api_key: str = ''
    voice_realtime_url: str = ''
    voice_realtime_model: str = 'qwen-audio-3.1-realtime-flash'
    voice_realtime_voice: str = 'longanqian_v3.1'
    voice_max_session_seconds: int = Field(default=300, ge=30, le=1800)
    voice_max_context_chars: int = Field(default=40000, ge=1000, le=100000)
    database_url: str = f'sqlite:///{BACKEND / "t2.db"}'

settings = Settings()

import logging
from logging.handlers import RotatingFileHandler
from app.core.config import ROOT

LOG_FILE = ROOT / 'logs' / 'backend.log'

def setup_logging(console=False):
    LOG_FILE.parent.mkdir(exist_ok=True)
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding='utf-8')]
    if console:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True,
                        format='%(asctime)s %(levelname)s %(name)s %(message)s')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('openai').setLevel(logging.WARNING)

def uvicorn_log_config():
    return None

"""Explicit paid pre-delivery audit. Temporary DB; semantic results require human review."""
import argparse
import copy
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--case', help='Run just one case when confirming a correction')
    args = parser.parse_args()
    if os.getenv('RUN_REAL_LLM') != '1':
        raise SystemExit('Set RUN_REAL_LLM=1 explicitly; one paid model call per nonempty case.')
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from app import main as app_main
    from app.api import minutes as api
    from app.db.session import make_engine
    from app.core.config import settings
    from app.services.llm.prompt import VERSION
    from docx import Document
    from openpyxl import load_workbook
    if not settings.llm_api_key or not settings.llm_model:
        raise SystemExit('Missing local model configuration; no calls made.')
    output = Path(args.output).resolve()
    if output.exists():
        raise SystemExit('Refusing to overwrite an existing audit file.')
    output.parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[2]
    cases = json.loads((root/'docs/acceptance-cases.json').read_text(encoding='utf-8'))
    if args.case:
        cases = [c for c in cases if c['id'] == args.case]
        if not cases: raise SystemExit('Unknown case')
    audit = dict(started_at=datetime.now(timezone.utc).isoformat(), prompt=VERSION,
                 model=settings.llm_model, database='temporary', actual_model_calls=0,
                 cases=[], loop_checks={})
    def write():
        output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    def data(response):
        response.raise_for_status()
        body = response.json()
        assert body['code'] == 0
        return body['data']
    with tempfile.TemporaryDirectory(prefix='t1-delivery-') as folder:
        engine = make_engine('sqlite:///'+str(Path(folder)/'audit.db'))
        app_main.engine = engine
        app_main.Session = api.Session = sessionmaker(engine, expire_on_commit=False)
        try:
            saved_first = None
            with TestClient(app_main.app) as client:
                for case in cases:
                    record = dict(case, status='pending_semantic_review')
                    audit['cases'].append(record)
                    started = time.monotonic()
                    try:
                        m = data(client.post('/api/v1/meetings'))
                        base = '/api/v1/meetings/'+m['id']
                        source = client.put(base+'/source', json=dict(title='脱敏交付验收 '+case['id'],
                            meeting_time='2026-12-01T14:00:00', expected_revision=0, text=case['input']))
                        if not case['input'].strip():
                            assert source.status_code == 422
                            assert data(client.get(base))['runs'] == []
                            record['status'] = 'passed_empty_rejected_without_model'
                            continue
                        m = data(source)
                        audit['actual_model_calls'] += 1
                        generated = client.post(base+'/generate', json=dict(source_id=m['source']['id'], expected_revision=m['revision']))
                        record['http_status'] = generated.status_code
                        record['trace_id'] = generated.headers.get('x-trace-id')
                        if generated.status_code != 200:
                            record.update(status='failed', error=generated.json().get('message'))
                            continue
                        rid = data(generated)['run_id']
                        after = data(client.get(base))
                        assert after['current'] is None
                        run = next(r for r in after['runs'] if r['id'] == rid)
                        record['result'] = copy.deepcopy(run['result'])
                        record['source_segments'] = m['source']['segments']
                        record['structural_and_exact_refs'] = 'passed'
                        if case['id'] == 'T1-01':
                            original = copy.deepcopy(run['result'])
                            applied = data(client.post(base+'/apply', json=dict(run_id=rid, expected_revision=m['revision'])))
                            edited = copy.deepcopy(applied['current']['result'])
                            marker = '（交付验收人工修正）'
                            edited['action_items'][0]['content'] += marker
                            saved = data(client.put(base+'/revision', json=dict(expected_revision=applied['revision'], result=edited)))
                            reopened = data(client.get(base))
                            assert reopened['current'] == saved['current']
                            assert reopened['current']['result']['action_items'][0]['edited']
                            assert next(r for r in reopened['runs'] if r['id'] == rid)['result'] == original
                            assert client.put(base+'/revision', json=dict(expected_revision=applied['revision'], result=edited)).status_code == 409
                            exports = {}
                            for fmt in ('md', 'docx', 'xlsx'):
                                r = client.get(base+'/export/'+saved['current']['id'], params=dict(format=fmt, include_refs=True))
                                r.raise_for_status()
                                if fmt == 'md': text = r.content.decode('utf-8')
                                elif fmt == 'docx':
                                    doc = Document(BytesIO(r.content))
                                    text = '\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join(c.text for t in doc.tables for row in t.rows for c in row.cells)
                                else:
                                    book = load_workbook(BytesIO(r.content))
                                    text = '\n'.join(book.sheetnames)+'\n'+'\n'.join(str(c.value) for sheet in book for row in sheet for c in row)
                                assert marker in text and '人工编辑' in text
                                assert all(k in text for k in ('会议摘要','已确定结论','待确认议题','行动项'))
                                exports[fmt] = dict(http=200, parsed=True, bytes=len(r.content), saved_revision=saved['current']['number'])
                            old = client.get(base+'/export/'+applied['current']['id']).text
                            assert marker not in old
                            audit['loop_checks'] = dict(real_generated_then_applied=True, edit_save_reload=True,
                                original_model_result_preserved=True, stale_revision_rejected=True,
                                old_export_unchanged=True, exports=exports)
                            saved_first = (base, saved['current'])
                    except Exception as exc:
                        import traceback
                        record.update(status='failed', error_type=type(exc).__name__,
                                      error_line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
                    finally:
                        record['duration_seconds'] = round(time.monotonic()-started, 2)
                        write()
                        print(case['id'], record['status'], record['duration_seconds'], flush=True)
            with TestClient(app_main.app) as restarted:
                if saved_first:
                    assert data(restarted.get(saved_first[0]))['current'] == saved_first[1]
                    audit['loop_checks']['app_lifespan_restart_restores_revision'] = True
        finally:
            engine.dispose()
    audit['finished_at'] = datetime.now(timezone.utc).isoformat()
    write()
    print('Audit saved; manually review semantics:', output, flush=True)

if __name__ == '__main__':
    main()

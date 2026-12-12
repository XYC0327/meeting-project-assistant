"""Explicit real-model evaluation; 11 paid calls maximum. No database writes."""
import asyncio,json,sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.llm.client import extract
from app.services.minutes import segments,validate_refs
from app.core.config import settings

async def main():
    if not settings.llm_api_key or not settings.llm_model:
        raise SystemExit('Missing backend/.env model configuration. No calls made.')
    cases=json.loads((Path(__file__).resolve().parents[2]/'docs/acceptance-cases.json').read_text(encoding='utf-8'))
    records=[]
    for case in cases:
        record={**case,'status':'pending_manual_semantic_review'}
        if not case['input'].strip():
            record['status']='empty_input_program_test_only'
        else:
            try:
                source=SimpleNamespace(segments=segments(case['input'],case['id']))
                result=await extract(source.segments,None)
                validate_refs(result,source)
                record['result']=result.model_dump()
            except Exception as e:
                record['status']='failed';record['error_type']=type(e).__name__
        records.append(record)
    out=Path(__file__).resolve().parents[1]/'storage/real-evaluation.json'
    out.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Results saved; manually compare each check before assigning pass/fail:',out)
if __name__=='__main__':asyncio.run(main())

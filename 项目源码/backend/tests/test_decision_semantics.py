import pytest
from types import SimpleNamespace
from app.schemas.minutes import Minutes
from app.services.minutes import validate_refs
from app.core.errors import AppError

@pytest.mark.parametrize('quote,decision,rejected',[
    ('今天没有决定采购采集设备，也没有安排任何人去买。','今天决定不采购采集设备。',True),
    ('尚未批准采购，等待补充方案。','明确取消采购。',True),
    ('之前没有决定采购，今天明确决定不采购。','决定不采购。',False),
    ('今天决定不采购采集设备。','决定不采购。',False),
])
def test_undecided_is_not_rejection(quote,decision,rejected):
    result=Minutes(summary='',decisions=[{'content':decision,'source_refs':[{'segment_id':'s1','quote':quote}]}],open_questions=[],action_items=[])
    src=SimpleNamespace(segments=[{'segment_id':'s1','text':quote}])
    if rejected:
        with pytest.raises(AppError,match='尚未决定'):validate_refs(result,src)
    else:validate_refs(result,src)

def test_human_revision_is_not_silently_reclassified():
    quote='今天没有决定采购。'
    result=Minutes(summary='',decisions=[{'content':'人工核查结论','source_refs':[{'segment_id':'s1','quote':quote}]}],open_questions=[],action_items=[])
    validate_refs(result,SimpleNamespace(segments=[{'segment_id':'s1','text':quote}]),require=False)

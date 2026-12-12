import asyncio
import os
import pytest
from app.services.llm.client import extract
from app.services.minutes import segments, validate_refs
from types import SimpleNamespace

@pytest.mark.skipif(os.getenv('RUN_REAL_LLM')!='1',reason='需要有效模型配置，并显式 RUN_REAL_LLM=1 才产生真实调用')
def test_real_model():
    text='安排研发组周五前补测试。\n建议语音输入，下次再定。\n测试报告已经完成。'
    source=SimpleNamespace(segments=segments(text,'integration'))
    result=asyncio.run(extract(source.segments,None))
    validate_refs(result,source)
    assert len(result.action_items)==1
    assert result.action_items[0].owner.value=='研发组'
    assert result.action_items[0].deadline.value=='周五前'
    assert not result.decisions
    assert result.open_questions


@pytest.mark.skipif(os.getenv('RUN_REAL_LLM')!='1',reason='真实调用需显式启用')
def test_real_missing_vs_pending():
    text='安排校对资料，由谁来做另议，交付日期也另议。\n安排运营组核对名单。'
    source=SimpleNamespace(segments=segments(text,'pending-integration'))
    result=asyncio.run(extract(source.segments,None))
    validate_refs(result,source)
    assert len(result.action_items)==2
    pending=[a for a in result.action_items if a.owner.status=='to_confirm']
    assert len(pending)==1 and pending[0].deadline.status=='to_confirm'
    specified=[a for a in result.action_items if a.owner.value=='运营组']
    assert len(specified)==1 and specified[0].deadline.status=='not_mentioned'

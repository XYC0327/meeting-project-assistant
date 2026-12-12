"""Deterministic, read-only retrieval over a version-bound in-memory library.

No embedding service or extra model call. Search spans all linked meetings;
returned excerpts retain their immutable source/revision and character offsets.
"""
import json
import math
import re
from collections import Counter


def pack(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def source_chunks(text,size=900,overlap=100):
    start=0
    while start<len(text):
        end=min(start+size,len(text))
        yield start,end,text[start:end]
        if end==len(text):break
        start=end-overlap


def meeting_index(snapshot):
    if 'meetings' in snapshot:return snapshot['meetings']
    rows={}
    for f in snapshot.get('facts',[]):
        if f.get('kind')=='meeting_metadata':
            rows[f['meeting_id']]=dict(id=f['meeting_id'],title=f['meeting_title'],meeting_time=f.get('meeting_time'),revision=f.get('revision'),stale=f.get('stale',False))
    return sorted(rows.values(),key=lambda r:(r.get('meeting_time') or '',r['id']))


def resolve_meetings(snapshot,question,history=()):
    rows=meeting_index(snapshot)
    titles=[r['id'] for r in rows if r['title'] and r['title'] in question]
    if titles:return set(titles)
    numbers=re.findall(r'第\s*([一二三四五六七八九十\d]+)\s*(?:场|次)',question)
    ids=set()
    for number in numbers:
        n=int(number) if number.isdigit() else '一二三四五六七八九十'.find(number)+1
        if 1<=n<=len(rows):ids.add(rows[n-1]['id'])
    if ids:return ids
    if re.search(r'最早(?:一场|的)?会议|首次会议|最初那场',question):
        return {rows[0]['id']} if rows else set()
    if '最近一次会议' in question or '最新一场' in question or '最后一场' in question:
        return {rows[-1]['id']} if rows else set()
    for row in rows:
        stamp=(row.get('meeting_time') or '')[:10]
        if stamp and (stamp in question or re.sub(r'^\d{4}-0?(\d+)-0?(\d+)$',r'\1月\2日',stamp) in question):ids.add(row['id'])
    # Resolve a follow-up's meeting only when the user actually uses a reference.
    if not ids and re.search(r'那场|这场|该场|它|那次|这次',question):
        for h in reversed(history):
            if h.get('role')=='user':
                ids=resolve_meetings(snapshot,h.get('content',''))
                if ids:break
    return ids


STOP=('这次','这场','那场','项目','会议','任务','请问','请查','查阅','核查','一下','什么','哪些','哪个','多少','为什么','为何','怎么','怎样','如何','是否','有没有','有无','是谁','谁来','负责','负责人','截止','时间','目前','现在','当前','之前','之后','最初','后来','最后','最终','情况','内容','相关','原文','依据','告诉','详细','说明','展开','记录','安排','这个','那个','这项','那项','一下','全部','所有','各场','每场','完整')
def terms(text):
    text=text.lower()
    for word in STOP:text=text.replace(word,' ')
    result=set(re.findall(r'[a-z][a-z0-9_-]*|\d{4}-\d{2}-\d{2}',text))
    for part in re.findall(r'[\u4e00-\u9fff]+',text):
        if len(part)<2:continue
        for n in (2,3):
            result.update(part[i:i+n] for i in range(len(part)-n+1))
    return sorted(result)[:150]


def search_query(question,history):
    if re.search(r'它|这项|那项|这个任务|那个任务|那为什么|为什么会这样|那后来',question):
        prior=next((h.get('content','') for h in reversed(history) if h.get('role')=='user'),'')
        return question+' '+prior
    return question


def overview(snapshot):
    kinds={'meeting_metadata','summary','project_task'}
    facts=[f for f in snapshot['facts'] if f['kind'] in kinds] if snapshot['scope']['kind']=='project' else snapshot['facts']
    used={eid for f in facts for eid in f.get('evidence_ids',[])}
    evidence=[e for e in snapshot['evidence'] if e['id'] in used]
    return dict(scope=snapshot['scope'],facts=facts,evidence=evidence)


def model_data(snapshot):
    common=('meeting_title','meeting_time','revision','stale')
    meetings={}
    for f in snapshot['facts']:
        if f.get('meeting_id'):meetings[f['meeting_id']]={k:f.get(k) for k in common}
    result=dict(scope=snapshot['scope'],meetings=meetings,
        facts=[{k:v for k,v in f.items() if k not in common} for f in snapshot['facts']],
        evidence=[{k:v for k,v in e.items() if k in ('id','meeting_id','source_id','revision_number','source_kind','quote','label')} for e in snapshot['evidence']])
    if snapshot.get('coverage'):result['coverage']=snapshot['coverage']
    return result


def retrieve(snapshot,question,history=(),limit=40000):
    base=overview(snapshot)
    selected=resolve_meetings(snapshot,question,history)
    query=search_query(question,history);tokens=terms(query)
    detail_requested=bool(re.search(r'原文|原话|依据|为什么|为何|原因|具体|要求|讨论|说了|讲了|决定|结论|提到|提及|调整|变化|更改|改为|改由|延期|取消|最初|最早|历史|之前|后来|曾经|对比|第\s*[一二三四五六七八九十\d]+\s*[场次]|哪场',query))
    current_question=not detail_requested and bool(re.search(r'项目.*(?:进展|概况|情况|状态|总结)|(?:现在|目前|当前|还有|哪些).*(?:任务|待办|未完成|负责人|截止|完成)|(?:任务|待办).*(?:未完成|待完成|已完成|负责人|截止|状态)|谁负责|还缺|缺少',query))
    all_evidence=snapshot['evidence'];byid={e['id']:e for e in all_evidence}
    documents=[e for e in all_evidence if e.get('source_kind')=='transcript' and (not selected or e['meeting_id'] in selected)]
    frequency=Counter(t for t in tokens for e in documents if t in e['quote'].lower())
    def score(text):
        text=text.lower()
        return sum((1+math.log(1+len(documents)/(1+frequency[t])))*(1.5 if len(t)>2 else 1) for t in tokens if t in text)
    tasks=[f for f in snapshot['facts'] if f['kind']=='project_task']
    task_scores={t['id']:2*score(re.split(r'[，；。\n]',t['content'])[0])+.3*score(t['content']) for t in tasks}
    best=max(task_scores.values(),default=0)
    task_ids={i for i,s in task_scores.items() if best>0 and s>=max(2,best*.6)}
    numbers={int(n) for n in re.findall(r'(?<![A-Za-z0-9])T[-－]?0*(\d+)(?!\d)',query,re.I)}
    if numbers:task_ids={t['id'] for t in tasks if t.get('number') in numbers}
    if current_question:task_ids=set()
    changes=[f for f in snapshot.get('task_history',[]) if f['task_id'] in task_ids and (not selected or f['meeting_id'] in selected)]
    # Keep all changes for the matched task ahead of lexical excerpts, including
    # early ownership and later corrections that use different wording.
    changes.sort(key=lambda f:(f.get('meeting_time') or '',f.get('confirmed_at') or '',f['id']))
    detail=[f for f in snapshot['facts'] if f['kind'] not in ('meeting_metadata','summary','project_task') and (not selected or f.get('meeting_id') in selected)] if snapshot['scope']['kind']=='project' else []
    detail=[f for f in detail if (score(f['content'])>0 or selected) and not current_question]
    detail.sort(key=lambda f:(-score(f['content']),f.get('meeting_time') or '',f.get('content','')))
    required={e for f in changes+detail for e in f.get('evidence_ids',[])}
    # Query-specific originals across the entire project, not just the last meeting.
    ranked=sorted(documents,key=lambda e:(-(score(e['quote'])+(4 if e['id'] in required else 0)),e.get('meeting_time') or '',e['id']))
    ranked=[e for e in ranked if (score(e['quote'])>0 or selected or e['id'] in required) and not current_question]
    result=dict(**base,token=snapshot.get('token'),sources=snapshot.get('sources',[]))
    result['facts']=list(base['facts']);result['evidence']=list(base['evidence'])
    known={e['id'] for e in result['evidence']};added=[];omitted=False
    # Reserve room for honest coverage metadata; never silently cut quoted text.
    budget=max(0,limit-1400)
    def include(fact=None,evidence=None):
        nonlocal omitted
        refs=[byid[i] for i in fact.get('evidence_ids',[]) if i in byid] if fact else [evidence]
        extra=[e for e in refs if e['id'] not in known]
        proposal=dict(result,facts=result['facts']+([fact] if fact else []),evidence=result['evidence']+extra)
        if len(pack(model_data(proposal)))>budget:
            omitted=True;return False
        if fact:result['facts'].append(fact)
        result['evidence'].extend(extra);known.update(e['id'] for e in extra);added.extend(e['id'] for e in extra)
        return True
    for fact in changes:include(fact=fact)
    for fact in detail:include(fact=fact)
    for e in ranked:
        if e['id'] not in known:include(evidence=e)
    searched=[r for r in meeting_index(snapshot) if not selected or r['id'] in selected]
    returned=[e for e in result['evidence'] if e.get('source_kind')=='transcript' and (not selected or e['meeting_id'] in selected)]
    complete=all(e['id'] in known for e in documents)
    result['coverage']=dict(mode='overview' if current_question else 'on_demand',searched_meetings=[] if current_question else [dict(id=r['id'],title=r['title'],meeting_time=r.get('meeting_time')) for r in searched],
        returned_source_chunks=len(returned),total_source_chunks=len(documents),complete_source=complete,more_available=omitted or not complete,
        returned_changes=sum(f['kind']=='task_change' for f in result['facts']),matching_changes=len(changes),
        note='项目当前任务为最新确认状态；task_change及原文为历史。查阅的是相关片段，未返回部分不能视为不存在；需要时限定会议或具体事项继续查阅。')
    if len(pack(model_data(result)))>limit:
        from app.core.errors import AppError
        raise AppError('当前项目概览和任务较多，请在查询范围中选择具体会议后继续。资料已保留。',422)
    return result

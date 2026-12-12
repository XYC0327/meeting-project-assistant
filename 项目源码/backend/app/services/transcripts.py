from app.core.errors import AppError

def label(speaker,names):
    return names.get(speaker) or ('发言人'+speaker if speaker is not None else '发言人待确认')

def confirm_transcript(audio,data):
    original=audio.segments or []
    known={s['speaker_id'] for s in original if s['speaker_id'] is not None}
    names={k:v.strip() for k,v in data.speaker_names.items() if v.strip()}
    if any(k not in known or len(v)>80 or '\n' in v or '\r' in v for k,v in names.items()):
        raise AppError('发言人映射不属于本次录音，或姓名格式不正确。',422)
    participants=list(dict.fromkeys(v.strip() for v in data.participants if v.strip()))
    if any(len(v)>80 or '\n' in v or '\r' in v for v in participants):raise AppError('参会人姓名格式不正确。',422)
    corrected=[]
    if data.segments:
        groups=[s.source_ids or [s.id] for s in data.segments]
        if [sid for group in groups for sid in group]!=[s['id'] for s in original]:raise AppError('分段版本或顺序已变化，请重新加载。',409)
        raw_by_id={s['id']:s for s in original}
        for edited,ids in zip(data.segments,groups):
            if edited.id!=ids[0]:raise AppError('合并片段标识不一致，请重新加载。',422)
            if edited.speaker_id is not None and edited.speaker_id not in known:raise AppError('请选择本次录音的发言人编号。',422)
            if not edited.text.strip():raise AppError('分段文字不能为空，请保留未听清标记。',422)
            raw=raw_by_id[ids[0]]
            corrected.append(dict(raw,source_ids=ids,speaker_id=edited.speaker_id,text=edited.text.strip(),end_ms=max(raw_by_id[sid]['end_ms'] for sid in ids)))
        text='\n'.join(label(s['speaker_id'],names)+'：'+s['text'] for s in corrected)
        if data.text.replace('\r\n','\n').strip()!=text:raise AppError('全文预览与分段校对不一致，请重新核对。',422)
    else:
        text=data.text
    return text,corrected,names,participants

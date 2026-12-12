"""Conservative calendar normalization. Never infer a clock time or use today's date."""
import re
from datetime import date, datetime, timedelta
from app.schemas.minutes import DeadlineResolution, Fact

DIGITS = dict(zip('零一二三四五六七八九', range(10))) | {'两': 2}

def number(value):
    if value.isdigit():
        return int(value)
    if value in DIGITS:
        return DIGITS[value]
    if '十' in value:
        left, right = value.split('十')
        return (DIGITS.get(left, 1) * 10) + DIGITS.get(right, 0)
    raise ValueError('unsupported number')

def _resolve_single(fact, basis):
    if fact.status != 'specified':
        return None
    original = fact.value.strip()
    outcome = dict(original=original, basis=basis, value=None, precision=None,
                   note='表达存在歧义或暂不支持自动换算，请人工确认。')
    try:
        anchor = datetime.fromisoformat(basis) if basis else None
        raw = re.sub(r'(?<=\d)\s+(?=\d{1,2}[:：])', 'T', original)
        raw = re.sub(r'\s+', '', raw)
        raw = re.sub(r'(之前|以前|前|完成|截止)$', '', raw)
        # Split only explicit clock expressions. Periods without a clock remain unresolved.
        clock = None
        m = re.search(r'(凌晨|早上|上午|中午|下午|晚上)?(\d+|[零一二三四五六七八九十两]+)(?:[:：]([0-5]\d)|点(?:(半)|([\d零一二三四五六七八九十两]+)分?)?|时)(?:前)?$', raw)
        if m:
            period, hours, colon_minutes, half, minutes = m.groups()
            hour = number(hours)
            minute = int(colon_minutes) if colon_minutes else 30 if half else number(minutes) if minutes else 0
            if period in ('下午', '晚上') and 1 <= hour < 12: hour += 12
            elif period == '中午' and hour == 1: hour = 13
            elif period == '凌晨' and hour == 12: hour = 0
            elif period is None and hour < 12 and ':' not in m.group() and '：' not in m.group():
                raise ValueError('ambiguous am/pm')
            if not 0 <= hour <= 23 or not 0 <= minute <= 59: raise ValueError('invalid clock')
            clock = (hour, minute)
            raw = raw[:m.start()].rstrip('T')
        target = None
        full = re.fullmatch(r'(\d{4})[-年/](\d{1,2})[-月/](\d{1,2})日?', raw)
        partial = re.fullmatch(r'(\d{1,2})月(\d{1,2})日?', raw)
        if full:
            target = date(*map(int, full.groups()))
        elif not anchor:
            outcome['note'] = '未记录对应版本的会议时间，不能换算相对日期。'
        elif partial:
            target = date(anchor.year, *map(int, partial.groups()))
        elif raw in ('今天', '当天', '明天', '次日', '后天', '大后天'):
            target = anchor.date() + timedelta(days={'今天':0,'当天':0,'明天':1,'次日':1,'后天':2,'大后天':3}[raw])
        elif (week := re.fullmatch(r'(本|这|下|下下)?(?:周|星期)([一二三四五六日天])', raw)):
            offset = {'本':0,'这':0,None:0,'下':7,'下下':14}[week[1]]
            weekday = '一二三四五六日'.index(week[2].replace('天','日'))
            target = anchor.date() + timedelta(days=-anchor.weekday()+offset+weekday)
        elif (days := re.fullmatch(r'([\d一二三四五六七八九十两]+)天后', raw)):
            target = anchor.date() + timedelta(days=number(days[1]))
        if target:
            # Past expressions are ambiguous; do not silently move to another week/year.
            if anchor and target < anchor.date():
                outcome['note'] = '该日期早于会议日期，请确认；未自动顺延。'
            elif anchor and target == anchor.date() and clock and len(basis) > 10 and clock < (anchor.hour, anchor.minute):
                outcome['note'] = '该时刻早于会议时间，请确认；未自动顺延。'
            else:
                outcome.update(value=target.isoformat() + (f' {clock[0]:02}:{clock[1]:02}' if clock else ''),
                               precision='minute' if clock else 'date',
                               note=('依据会议时间换算；周一为每周起点，天后按自然日。' if anchor else '原文明示完整日期。') + ('' if clock else '具体时间未提及。'))
    except (ValueError, OverflowError):
        pass
    return DeadlineResolution(**outcome)

def resolve_deadline(fact, basis):
    if fact.status != 'specified':
        return None
    raw = fact.value.strip()
    parts = re.split(r'[，,]?\s*(?:也就是|也即为|也即|即为|即)\s*', raw, maxsplit=1)
    if len(parts) == 1:
        bracket = re.fullmatch(r'(.+?)[（(]([^（）()]+)[）)]', raw)
        if bracket:
            parts = list(bracket.groups())
    if len(parts) != 2:
        return _resolve_single(fact, basis)
    resolved = [_resolve_single(Fact(status='specified', value=p.strip()), basis) for p in parts]
    outcome = dict(original=raw, basis=basis, value=None, precision=None, note='补充日期表达暂不支持换算，请人工确认。')
    if all(r.value for r in resolved):
        left, right = resolved
        if left.value[:10] != right.value[:10] or (left.precision == right.precision == 'minute' and left.value != right.value):
            outcome['note'] = '两种日期表达不一致，未自动选择，请人工确认。'
        else:
            chosen = left if left.precision == 'minute' else right
            outcome.update(value=chosen.value, precision=chosen.precision, note='两种日期表达一致；保留完整原始表达。' + ('' if chosen.precision == 'minute' else '具体时间未提及。'))
    return DeadlineResolution(**outcome)


def normalize_deadlines(result, basis, previous=None):
    prior = {item.id:item for item in previous.action_items} if previous else {}
    for item in result.action_items:
        item.deadline_resolution = resolve_deadline(item.deadline, basis)
        old = prior.get(item.id)
        if item.deadline_resolution and old and old.deadline.status == 'specified':
            # Trust the stored model/revision, never the resolution supplied by the browser.
            item.deadline_resolution.original = old.deadline_resolution.original if old.deadline_resolution else old.deadline.value
            if item.deadline != old.deadline:
                item.deadline_resolution.note = '按人工修订值换算；原始表达保留。' + item.deadline_resolution.note


def synchronize_deadline_text(content, before, after):
    """Update only an exact legacy deadline phrase, using the confirmed structured date."""
    if not before or not after or before.get('status') != 'specified' or after.get('status') != 'specified':
        return content
    old, new = before.get('value'), after.get('value')
    if not old or not new or old == new:
        return content
    pattern = re.escape(old)
    if not old.endswith(('前', '之前', '以前')):
        pattern += r'(?=(?:前|之前|以前)?(?:提交|交付|完成|交|提供|截止))'
    replacement = new + ('前' if old.endswith('前') and not new.endswith('前') else '')
    return re.sub(pattern, lambda _:replacement, content)

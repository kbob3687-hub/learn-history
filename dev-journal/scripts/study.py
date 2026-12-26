"""The skill curates concepts. This module only checks evidence and schedules practice."""
import json
import re
from datetime import date, timedelta

from evidence import SECRET


TOPICS = '04-学习与复习/主题.json'
REVIEWS = '04-学习与复习/复习记录.jsonl'
INTERVIEW = '02-项目档案/项目面试.md'
LEVELS = ('接触过', '能理解', '能复述', '能应用', '能讨论取舍')
INTERVALS = (1, 3, 7, 14, 30)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key.strip() != key or not key or key in result:
            raise ValueError('主题或字段重复、为空或两端有空格。')
        result[key] = value
    return result


def valid_text(value):
    return (isinstance(value, str) and bool(value.strip()) and not re.search(r'[\r\n]|<[^>]+>|\]\(', value)
            and not SECRET.search(value))


def validate_result(day, name, level, note, topics):
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError('复习日期应为 YYYY-MM-DD。')
    if not isinstance(name, str) or name not in topics:
        raise ValueError('复习记录找不到对应主题，请保留已复习的主题名。')
    if type(level) is not int or not 0 <= level < len(LEVELS) or not valid_text(note):
        raise ValueError('请给出 0–4 级和一句脱敏的实际答题依据。')


def load(root, cards):
    sources = {f'{c.day}#{c.key}': c for c in cards}
    interview = root / INTERVIEW
    if interview.exists():
        text = interview.read_text(encoding='utf-8-sig')
        if SECRET.search(text):
            raise ValueError(f'{INTERVIEW} 疑似含凭据。')
        links = set(re.findall(r'\]\(\.\./(01-每日日志/[^)]+)\)', text))
        if links - {c.path for c in cards} - {f'{c.path}#{c.key}' for c in cards}:
            raise ValueError(f'{INTERVIEW} 有失效的日报链接。')

    path = root / TOPICS
    topics = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique) if path.exists() else {}
    if not isinstance(topics, dict):
        raise ValueError(f'{TOPICS} 应为以主题名作键的对象。')
    for name, item in topics.items():
        if not valid_text(name) or not isinstance(item, dict):
            raise ValueError(f'{TOPICS} 需要有效的主题名和内容。')
        refs = item.get('来源')
        if (not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r in sources for r in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError(f'{name} 的来源为空、重复或找不到对应的日报锚点。')
        item.setdefault('分钟', 5)
        item.setdefault('分组', '实践')
        if type(item['分钟']) is not int or item['分钟'] <= 0:
            raise ValueError(f'{name} 的分钟数应为正整数。')
        if (item.keys() - {'来源', '分钟', '分组', '问题', '要点', '欠账'}
                or not all(valid_text(item.get(k, '')) for k in ('问题', '要点', '分组'))
                or ('欠账' in item and not valid_text(item['欠账']))):
            raise ValueError(f'{name} 的字段不完整或需脱敏，请检查问题、要点和可选字段。')
        item['cards'] = [sources[r] for r in refs]

    history = root / REVIEWS
    if history.exists():
        for line in history.read_text(encoding='utf-8-sig').splitlines():
            event = json.loads(line)
            if not isinstance(event, list) or len(event) != 4:
                raise ValueError(f'{REVIEWS} 格式不正确。')
            day, name, level, note = event
            validate_result(day, name, level, note, topics)
            item = topics[name]
            if day >= item.get('last', ''):
                item.update(last=day, level=level, note=note,
                            due=date.fromisoformat(day) + timedelta(days=INTERVALS[level]))
    return topics


def select(topics, today, minutes, group):
    """Prefer overdue reviews, then untested gaps. Preserve the curator's order on ties."""
    eligible = (t for t in topics.values() if t['分组'] == group
                and t['分钟'] <= minutes and t.get('due', today) <= today)
    return min(eligible, default=None, key=lambda t: (t.get('due', date.max), not pending(t)))


def record(root, topics, today, name, level, note):
    event = [today.isoformat(), name, level, note]
    validate_result(*event, topics)
    item = topics[name]
    if item.get('last', '') > event[0]:
        raise ValueError('不能用较早的复习覆盖新进度。')
    if (item.get('last'), item.get('level'), item.get('note')) != (event[0], level, note):
        with (root / REVIEWS).open('a+b') as stream:
            separator = b''
            if stream.tell():
                stream.seek(-1, 2)
                if stream.read(1) != b'\n':
                    separator = b'\n'
            stream.write(separator + json.dumps(event, ensure_ascii=False).encode() + b'\n')
    print(f'{name} · L{level} {LEVELS[level]} · 下次 {today + timedelta(days=INTERVALS[level])}')


def pending(item):
    return '欠账' in item and item.get('level', 0) < 3


def outline(topics):
    lines = ['每个主题只练一道题。想试试时说「拿我的项目考我，先别给答案」。']
    for group in dict.fromkeys(t['分组'] for t in topics.values()):
        lines.append(f'## {group}')
        for name, t in topics.items():
            if t['分组'] != group:
                continue
            state = '未检验'
            if 'level' in t:
                state = f'L{t["level"]} {LEVELS[t["level"]]} · 下次 {t["due"]}'
            entry = [f'### {name} · {t["分钟"]} 分钟 · {state}', t['问题']]
            if pending(t):
                entry.append('**待验证**　' + t['欠账'])
            links = '\n'.join('- ' + c.link() for c in t['cards'])
            feedback = f'上次练习（{t["last"]}）　{t["note"]}\n\n' if 'note' in t else ''
            count = len({c.project for c in t['cards']})
            entry.append(f'<details><summary>答完再看 · 要点与 {count} 个项目的原卡</summary>\n\n'
                         f'{feedback}{t["要点"]}\n\n{links}\n\n</details>')
            lines.append('\n\n'.join(entry))
    return lines

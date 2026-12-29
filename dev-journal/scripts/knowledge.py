"""Versioned local learning material. Only authors and post-answer graders attach the key."""

import hashlib
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

from study import unique, valid_text

DB = Path('04-学习与复习/独立验证.sqlite3')
KEY = DB.with_name('评分库.sqlite3')
MAP = '04-学习与复习/知识地图.md'
AUDIT = '03-简历素材/面试审计.md'
LEVEL = ('已接触，待独立验证', '辅助后理解', '独立复述', '业务推理', '分析边界与替代方案', '独立迁移设计')
FIELDS = 'name field background principle flow why alternative limit evidence me ai pitch gap'.split()
META = 'id refs project status role resume attribution value minutes group requires frequent legacy'.split()
SCHEMA = (
    'CREATE TABLE IF NOT EXISTS knowledge(kid TEXT, rev INTEGER, day TEXT, saved TEXT, body TEXT, seal TEXT, PRIMARY KEY(kid,rev))',
    'CREATE TABLE IF NOT EXISTS questions(kid TEXT, rev INTEGER, depth INTEGER, cue TEXT, forms TEXT, PRIMARY KEY(kid,rev,depth))',
    'CREATE TABLE IF NOT EXISTS grading.keys(kid TEXT, rev INTEGER, depth INTEGER, points TEXT, hint TEXT, PRIMARY KEY(kid,rev,depth))',
    'CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, kid TEXT, rev INTEGER, mode TEXT, depth INTEGER, parent INTEGER, '
    'series INTEGER, shown TEXT, prompt TEXT, minutes INTEGER, aid TEXT, response TEXT, closed TEXT, result TEXT)',
    'CREATE UNIQUE INDEX IF NOT EXISTS single_open ON turns((1)) WHERE closed IS NULL',
    'CREATE INDEX IF NOT EXISTS by_topic ON turns(kid,id)',
)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)


def decode(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, TypeError) as exc:
        raise ValueError('需要合法、不含重复键的 JSON。') from exc


def safe(value):
    """Reject high-risk input rather than silently changing what the learner said."""
    if isinstance(value, (dict, list)):
        for v in value.values() if isinstance(value, dict) else value:
            safe(v)
    elif isinstance(value, str):
        require(
            valid_text(value)
            and not re.search(
                r'(?i)https?://|[A-Z]:[\\/]|/(?:Users|home)/|[\w.+-]+@[\w.-]+\.\w+|(?<!\d)1[3-9]\d{9}(?!\d)'
                r'|```|(?:密码|口令|密钥|secret|password|token)[\s*`"：:＝=为是]+[^\s，。]{4,}',
                value,
            ),
            '文本为空、多行或疑含敏感数据，请脱敏后重试。',
        )


def enabled(root):
    if not (root / DB).is_file():
        return False
    db = connect(root)
    try:
        return db.execute('SELECT 1 FROM knowledge LIMIT 1').fetchone() is not None
    finally:
        db.close()


def connect(root, *, create=False, keys=False):
    path = root / DB
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    require(create or path.is_file(), '还没有独立验证题，先提炼日报。')
    if keys:
        require(
            (root / KEY).is_file() or (create and not path.exists()),
            '缺少原评分库，请恢复配套备份，不自动重建。',
        )
    con = sqlite3.connect(path, timeout=8)
    con.row_factory = sqlite3.Row
    if keys:
        con.execute('ATTACH DATABASE ? AS grading', (str(root / KEY),))
    if create:
        with con:
            con.execute('BEGIN IMMEDIATE')
            for sql in SCHEMA:
                con.execute(sql)
    return con


def catalog(db, day):
    rows = db.execute('SELECT * FROM knowledge WHERE day<=? ORDER BY kid,rev', (str(day),))
    return {r['kid']: dict(decode(r['body']), rev=r['rev'], day=r['day']) for r in rows}


def material(db, kid, rev, *, with_keys=False):
    r = db.execute('SELECT * FROM knowledge WHERE kid=? AND rev=?', (kid, rev)).fetchone()
    require(r, '缺少试题对应的知识版本。')
    data = decode(r['body'])
    questions = []
    for q in db.execute('SELECT * FROM questions WHERE kid=? AND rev=? ORDER BY depth', (kid, rev)):
        item = dict(cue=q['cue'], variants=decode(q['forms']))
        if with_keys:
            k = db.execute(
                'SELECT * FROM grading.keys WHERE kid=? AND rev=? AND depth=?', (kid, rev, q['depth'])
            ).fetchone()
            require(k, '缺失对应的评分标准。')
            item.update(points=decode(k['points']), hint=k['hint'])
        questions.append(item)
    require(len(questions) == 3, '每个知识版本必须包含三个层次的问题。')
    if with_keys:
        require(signature(data, questions) == r['seal'], '冻结的题面、知识或评分标准已变化，停止批改。')
    return data, questions


def signature(body, items):
    return hashlib.sha256(encode([body, items]).encode()).hexdigest()


def validate(body, items, sources):
    require(
        set(body) == set(FIELDS + META) | ({'immediate'} if 'immediate' in body else set()),
        '知识字段不完整或不在模板中。',
    )
    safe([body, items])
    require(
        all(isinstance(body[k], str) for k in FIELDS + ['id', 'project', 'group', 'legacy'])
        and re.fullmatch('[a-z][a-z0-9-]{1,63}', body['id']),
        '需要稳定 ID 和非空文本。',
    )
    for key, choices in [
        ('status', ('仅讨论', '未来计划', '已实现', '已验证')),
        ('role', ('自主完成', '人机协作', 'AI主导', '参与度未知')),
        ('resume', ('普通', '候选', '已写入')),
        ('attribution', ('明确', '待核', '有风险')),
    ]:
        require(body[key] in choices, f'{key} 不符合约定。')
    for key, low, high in [('value', 1, 3), ('minutes', 1, 30), ('immediate', 0, 100)]:
        v = body.get(key, low)
        require(type(v) is int and low <= v <= high, f'{key} 超出范围。')
    for key in ('refs', 'requires'):
        vs = body[key]
        require(
            isinstance(vs, list) and all(isinstance(v, str) for v in vs) and len(set(vs)) == len(vs),
            f'{key} 必须是去重的文本列表。',
        )
    require(body['refs'] and all(ref in sources for ref in body['refs']), '缺少有效日报来源。')
    require(any(sources[ref].project == body['project'] for ref in body['refs']), '项目和来源不符。')
    require(isinstance(body['frequent'], str), '高频面试日期格式不正确。')
    if body['frequent'] != '-':
        date.fromisoformat(body['frequent'])
    require(isinstance(items, list) and len(items) == 3, '需要原理、推理、迁移三组题。')
    used = set()
    for item in items:
        require(
            isinstance(item, dict)
            and set(item) == {'cue', 'variants', 'points', 'hint'}
            and isinstance(item['variants'], list)
            and len(item['variants']) >= 2
            and isinstance(item['points'], list)
            and len(item['points']) == 4
            and all(isinstance(p, str) for p in item['points'])
            and len(set(item['points'])) == 4
            and isinstance(item['hint'], str),
            '每层需要提示、自评题、至少两个变式和四条独立评分点。',
        )
        for q in [item['cue'], *item['variants']]:
            require(
                isinstance(q, str)
                and len(q) >= 12
                and q not in used
                and body['name'] not in q
                and not re.search(
                    r'参考答案|评分[要点标准]|解题提示|关键词[：:]|`|[\\/]\w+\.\w+|[.](?:py|js|ts|java)\b', q
                )
                and all(s not in q for s in [*item['points'], item['hint'], body['principle'], body['flow']]),
                '题干重复、过短或含显式答案、题名、代码线索。',
            )
            used.add(q)


def dependencies(items):
    done = set()
    while len(done) < len(items):
        ready = {k for k in items if set(items[k]['requires']) <= done} - done
        require(ready, '前置知识缺失或存在循环。')
        done |= ready


def candidates(cards, day, known):
    """Editorial shortlist only. Reading an existing draft must never change progress."""
    matches = {ref: k for k, a in known.items() for ref in a['refs']}
    ranked = []
    for c in cards:
        if c.day != str(day) or c.state in ('已掌握', '无需复习'):
            continue
        ref = f'{c.day}#{c.key}'
        weight = (
            3 * (c.value != '普通记录')
            + 2 * ('Bug修复' in c.tags)
            + 2 * bool(c.fields.get('用户追问'))
            + (c.state == '待消化')
            + {'P0': 3, 'P1': 1, 'P2': 0}.get(c.priority, 0)
        )
        if weight:
            ranked.append((weight, dict(ref=ref, project=c.project, case=c.title, existing=matches.get(ref))))
    return [row for _, row in sorted(ranked, key=lambda x: -x[0])[:5]]


def learn(db, data, cards, day, now):
    """One transaction across notes, cues and rubrics. An exact replay adds no revisions."""
    require(day <= now.date(), '不能预填未来学习。')
    entries = data if isinstance(data, list) else [data]
    require(0 < len(entries) <= 5, '一次提炼 1–5 个重点即可。')
    sources = {f'{c.day}#{c.key}': c for c in cards if c.day <= day.isoformat()}
    old = catalog(db, date.max)
    batch = set()
    changed = 0
    for entry in entries:
        require(isinstance(entry, dict) and isinstance(entry.get('id'), str), '请提供知识 ID。')
        kid = entry['id']
        require(kid not in batch, '同批重复 ID。')
        batch.add(kid)
        previous = old.get(kid)
        rev = previous['rev'] if previous else 0
        if previous and previous['day'] > str(day):
            # A replay must be compared against that day's snapshot, never today's union of sources.
            stored = db.execute(
                'SELECT rev FROM knowledge WHERE kid=? AND day=? ORDER BY rev DESC', (kid, str(day))
            ).fetchall()
            for row in stored:
                prior, prior_tests = material(db, kid, row['rev'], with_keys=True)
                incoming = entry.get('refs', [])
                if (
                    isinstance(incoming, list)
                    and all(ref in prior['refs'] for ref in incoming)
                    and entry.get('tests', prior_tests) == prior_tests
                    and all(
                        k in prior and prior[k] == v for k, v in entry.items() if k not in ('refs', 'tests')
                    )
                ):
                    break
            else:
                raise ValueError(f'{kid} 与历史版本冲突，拒绝倒序覆盖。请按当前日期追加更正。')
            continue
        base, qs = material(db, kid, rev, with_keys=True) if previous else ({}, [])
        body = dict(
            group='实践',
            value=2,
            minutes=5,
            requires=[],
            frequent='-',
            legacy='-',
            resume='普通',
            attribution='待核',
        )
        body.update(base)
        body.update(entry)
        items = body.pop('tests', qs)
        if previous and 'refs' in entry:
            require(
                isinstance(entry['refs'], list) and all(isinstance(s, str) for s in entry['refs']),
                '来源格式错误。',
            )
            body['refs'] = list(dict.fromkeys(base['refs'] + entry['refs']))
        refs = body.get('refs')
        if isinstance(refs, list) and refs and isinstance(refs[0], str) and refs[0] in sources:
            original = sources[refs[0]]
            body.setdefault('project', original.project)
            body.setdefault('background', re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', original.fields['背景']))
            body.setdefault(
                'role', next(t for t in original.tags if t in ('自主完成', '人机协作', 'AI主导', '参与度未知'))
            )
            if not previous and 'resume' not in entry and original.value != '普通记录':
                body['resume'] = '候选'
        validate(body, items, sources)
        require(body['frequent'] == '-' or body['frequent'] <= str(now.date()), '面试依据不能来自未来。')
        for key, other in old.items():
            if key != kid:
                require(
                    ''.join(other['name'].split()).casefold() != ''.join(body['name'].split()).casefold()
                    and (body['legacy'] == '-' or other['legacy'] != body['legacy']),
                    '同名知识或旧主题已有稳定 ID。',
                )
        if body == base and items == qs:
            continue
        require(any(r.startswith(str(day) + '#') for r in body['refs']) or previous, '新知识需有当日任务锚点。')
        db.execute(
            'INSERT INTO knowledge VALUES(?,?,?,?,?,?)',
            (kid, rev + 1, str(day), now.isoformat(), encode(body), signature(body, items)),
        )
        for depth, q in enumerate(items, 1):
            db.execute(
                'INSERT INTO questions VALUES(?,?,?,?,?)',
                (kid, rev + 1, depth, q['cue'], encode(q['variants'])),
            )
            db.execute(
                'INSERT INTO grading.keys VALUES(?,?,?,?,?)',
                (kid, rev + 1, depth, encode(q['points']), q['hint']),
            )
        changed += 1
        old[kid] = body
    count = db.execute('SELECT COUNT(DISTINCT kid) FROM knowledge WHERE day=?', (str(day),)).fetchone()[0]
    require(count <= 5, '当日已有五个重点，合并重复主题或仅留原卡。')
    dependencies(old)
    return changed

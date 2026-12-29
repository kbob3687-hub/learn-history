"""Small state machine shared by both clients. No answer key on the question path."""

import re
from collections import Counter
from datetime import datetime, timedelta

from knowledge import catalog, decode, encode, material, require, safe

LIMIT = 5
BUDGET = 25
HIGH = 70
AIDS = ('独立', '提示', '看答案')
ERRORS = ('概念混淆', '步骤遗漏', '与代码不符', '只记结论', '边界遗漏', '迁移失败', '无法回忆', '归因错误')


def shift(day, days):
    return (day + timedelta(days=days)).isoformat()


def turns(db, day):
    history = []
    for row in db.execute('SELECT * FROM turns WHERE substr(shown,1,10)<=? ORDER BY id', (str(day),)):
        t = dict(row)
        if t['closed'] and t['closed'][:10] > str(day):
            t['closed'] = t['result'] = None
        for field in ('response', 'result'):
            if t[field]:
                t[field] = decode(t[field])
        history.append(t)
    return history


def state(item, history, day):
    """Derive current level only from grades. A prediction never changes it."""
    attempts = [t for t in history if t['result']]
    rated = [t for t in attempts if t['result']['independent']]
    grade = attempts[-1]['result'] if attempts else {}
    last = rated[-1] if rated else None
    failed = 0
    for t in reversed(rated):
        if t['result']['pass']:
            break
        failed += 1
    prediction = next(
        (
            t
            for t in reversed(history)
            if t['mode'] == 'T1' and t['response'] and 'p' in t['response'] and t['closed']
        ),
        None,
    )
    if prediction and any(t['parent'] == prediction['id'] for t in history):
        prediction = None
    level = grade.get('level', 0)
    due = grade.get('due', shift(datetime.fromisoformat(item['day']).date(), 1))
    depth = 1 if level < 2 else 2 if level < 4 else 3
    if prediction:
        due = shift(datetime.fromisoformat(prediction['closed']).date(), 1)
        depth = prediction['depth']
    elif not attempts or attempts[-1]['rev'] != item['rev']:
        due = max(due, shift(datetime.fromisoformat(item['day']).date(), 1))
    return dict(
        level=level,
        due=due,
        depth=depth,
        failed=failed,
        prediction=prediction,
        last=last,
        blind=bool(failed and last['result']['band'] == '高估'),
        history=history,
        item=item,
    )


def book(db, day):
    items = catalog(db, day)
    records = turns(db, day)
    grouped = {k: [] for k in items}
    for row in records:
        grouped[row['kid']].append(row)
    return {k: state(item, grouped[k], day) for k, item in items.items()}, records


def rank(states, day):
    incoming = Counter(parent for s in states.values() for parent in s['item']['requires'])

    def score(k):
        s = states[k]
        a = s['item']
        stale = max(0, (day - datetime.fromisoformat(s['due']).date()).days)
        recent = shift(day, -28) <= a['frequent'] <= str(day)
        weak = s['level'] < 4
        return (
            100 * s['blind']
            + 45 * (a['resume'] == '已写入' and weak)
            + 25 * recent
            + 10 * min(s['failed'], 3)
            + min(24, 8 * incoming[k])
            + 5 * a['value']
            + 6 * (a['resume'] == '候选' and weak)
            + min(40, stale)
            + 18 * bool(s['prediction'])
            + 8 * (not weak and stale >= 7)
        )

    return sorted(states, key=lambda k: (-score(k), states[k]['due'], k))


def plan(states, records, day, group='实践', budget=BUDGET, project='', kid=''):
    require(type(budget) is int and budget > 0, '可用时间必须是正整数。')
    used = [r for r in records if r['shown'][:10] == str(day) and r['mode'] != '辅导']
    spent = sum(t['minutes'] for t in used)
    left = min(budget, BUDGET - spent)
    taken = {r['kid'] for r in used}
    result = []
    for k in rank(states, day):
        s = states[k]
        item = s['item']
        if k in taken or (kid and kid != k) or item['group'] != group or project not in item['project']:
            continue
        minutes = item['minutes']
        if s['due'] <= str(day) and minutes <= left and len(result) + len(used) < LIMIT:
            result.append(k)
            left -= minutes
    return result


def current(db):
    return db.execute('SELECT * FROM turns WHERE closed IS NULL').fetchone()


def display(t):
    if t['mode'] == 'T1' and t['response']:
        return '已经收下你的回想。下一次不查资料，独立答对同类题有几成把握？可报 0–100%，也可以跳过。'
    if t['response']:
        return '已交卷，等待按原标准评阅。'
    if t['mode'] == 'T1':
        return (
            t['prompt']
            + '\n先在心里想，不用发解法。明天换一道类似的题，不查资料你有几成把握答对？只报 0–100% 就行，也可以说「换个说法」或「跳过」。'
        )
    return t['prompt']


def insert(db, now, kid, rev, mode, depth, prompt, minutes, parent=None, series=None, aid='独立'):
    db.execute(
        'INSERT INTO turns(kid,rev,mode,depth,parent,series,shown,prompt,minutes,aid) '
        'VALUES(?,?,?,?,?,?,?,?,?,?)',
        (kid, rev, mode, depth, parent, series, now.isoformat(), prompt, minutes, aid),
    )
    return current(db)


def form(db, records, kid, rev, depth):
    row = db.execute(
        'SELECT forms FROM questions WHERE kid=? AND rev=? AND depth=?', (kid, rev, depth)
    ).fetchone()
    require(row, '缺少对应题面。')
    choices = decode(row['forms'])
    seen = Counter(t['prompt'] for t in records if t['kid'] == kid)
    return min(choices, key=lambda q: seen[q])


def ask(db, now, *, interview=False, group='实践', minutes=BUDGET, project='', kid=''):
    active = current(db)
    if active:
        return display(active)
    day = now.date()
    states, records = book(db, day)
    if interview:
        # Keep a three-turn drill contiguous. A skip aborts the chain.
        last = records[-1] if records else None
        series = None
        depth = 1
        if (
            last
            and last['mode'] == '面试'
            and last['result']
            and last['depth'] < 3
            and last['closed'][:10] == str(day)
        ):
            series = last['series'] or last['id']
            depth = last['depth'] + 1
            k, rev = last['kid'], last['rev']
        else:
            options = [
                i
                for i in rank(states, day)
                if (not kid or i == kid)
                and project in states[i]['item']['project']
                and states[i]['item']['group'] == group
                and not states[i]['prediction']
                and states[i]['item']['day'] < str(day)
                and not any(t['shown'][:10] == str(day) for t in states[i]['history'])
            ]
            if not options:
                return '目前没有可独立面试的题。'
            k = options[0]
            rev = states[k]['item']['rev']
        q = form(db, records, k, rev, depth)
        return display(insert(db, now, k, rev, '面试', depth, q, 5, series=series))
    queue = plan(states, records, day, group, minutes, project, kid)
    if not queue:
        return '今天在此范围和时长内没有待练题。'
    k = queue[0]
    s = states[k]
    prediction, depth = s['prediction'], s['depth']
    rev = prediction['rev'] if prediction else s['item']['rev']
    if prediction:
        q = form(db, records, k, rev, depth)
    else:
        q = db.execute(
            'SELECT cue FROM questions WHERE kid=? AND rev=? AND depth=?', (k, rev, depth)
        ).fetchone()[0]
    return display(
        insert(
            db,
            now,
            k,
            rev,
            'T2' if prediction else 'T1',
            depth,
            q,
            s['item']['minutes'],
            parent=prediction['id'] if prediction else None,
        )
    )


def pending(db, now):
    t = current(db)
    require(t and datetime.fromisoformat(t['shown']) <= now, '没有可处理的当前题。')
    return t


def predict(db, now, probability, hinted=False):
    t = pending(db, now)
    require(t['mode'] == 'T1', '仅在延迟自评阶段记录预测。')
    require(type(probability) is int and 0 <= probability <= 100, '请输入 0 到 100 的整数百分比。')
    recall = decode(t['response']) if t['response'] else {}
    if recall:
        hinted = hinted or t['aid'] != '独立'
    db.execute(
        'UPDATE turns SET response=?,closed=?,aid=? WHERE id=?',
        (encode(dict(recall, p=probability)), now.isoformat(), '提示' if hinted else '独立', t['id']),
    )
    return f'已记录预测。最早 {shift(now.date(), 1)} 独立作答。'


def answer(db, now, text, source, *, aid='独立', seconds=None):
    t = pending(db, now)
    require(not t['response'], '本题已经收到回答。')
    require(isinstance(text, str) and isinstance(source, str), '需要作答及来源。')
    text = ' '.join(text.split())
    safe([text, source])
    clarification = re.fullmatch(
        r'(?:[。？！?!，,\s]|跳过|下一题|查看答案|给提示|未作答|看不懂|没看懂|'
        r'啥意思|什么意思|我会了|已掌握|我懂了|换个说法|看懂了)+',
        text,
    )
    require(
        text != t['prompt']
        and len(text) <= 3000
        and len(source.strip()) >= 3
        and not text.startswith(('〔', '<send_user_message_question_reply>'))
        and not clarification,
        '请仅记录用户实际作答，跳过请用 skip。',
    )
    require(aid in AIDS, '无效的辅助方式。')
    aid = max((aid, t['aid']), key=AIDS.index)
    elapsed = int((now - datetime.fromisoformat(t['shown'])).total_seconds())
    require(seconds is None or type(seconds) is int and seconds >= 0, '耗时须为非负秒数。')
    response = dict(
        text=text,
        source=source,
        at=now.isoformat(),
        elapsed=elapsed,
        seconds=seconds if seconds is not None else elapsed,
        timer='本人计时' if seconds is not None else '出题至提交，含停顿',
    )
    if t['mode'] == 'T1':
        db.execute('UPDATE turns SET aid=?,response=? WHERE id=?', (aid, encode({'recall': response}), t['id']))
        return '已保存回想，不评分。请先预测，或跳过。得到过提示或反馈请标记 --hinted。'
    db.execute('UPDATE turns SET aid=?,response=? WHERE id=?', (aid, encode(response), t['id']))
    return '作答已锁定，可按冻结标准评阅。'


def rubric(db, now):
    t = pending(db, now)
    require(t['mode'] != 'T1' and t['response'], '尚无真实作答，不能读取评分标准。')
    body, items = material(db, t['kid'], t['rev'], with_keys=True)
    q = items[t['depth'] - 1]
    return dict(
        turn=t['id'],
        depth=t['depth'],
        question=t['prompt'],
        answer=decode(t['response'])['text'],
        points=q['points'],
        evidence=body['evidence'],
        refs=body['refs'],
        limit=body['limit'],
    )


def assessment(data, key):
    require(
        isinstance(data, dict)
        and set(data) == {'turn', 'marks', 'reasons', 'quote', 'evidence', 'errors', 'analysis'},
        '评分字段与模板不符。',
    )
    safe(data)
    require(type(data['turn']) is int and data['turn'] == key['turn'], '本次评分不属于当前作答。')
    require(
        isinstance(data['quote'], str) and data['quote'] in key['answer'] and data['evidence'] in key['refs'],
        '请引用真实作答片段和本题已有证据。',
    )
    marks, errors = data['marks'], data['errors']
    require(
        isinstance(marks, list) and len(marks) == 4 and all(type(x) is int and x in (0, 10, 25) for x in marks),
        '四个分项分别取 0、10、25。',
    )
    for k, n in [('reasons', 4), ('analysis', 6)]:
        require(
            isinstance(data[k], list) and len(data[k]) == n and all(isinstance(s, str) for s in data[k]),
            '需逐项给出理由及六项反馈。',
        )
    require(
        isinstance(errors, list) and all(s in ERRORS for s in errors) and len(errors) == len(set(errors)),
        '错误类型不符合模板。',
    )
    passed = sum(marks) >= 75 and marks[:2] == [25, 25]
    require(passed or errors, '未通过需要记录错误类型。')
    return sum(marks), passed


def grade(db, now, data):
    key = rubric(db, now)
    score, passed = assessment(data, key)
    t = current(db)
    require(now >= datetime.fromisoformat(decode(t['response'])['at']), '评分时间早于提交。')
    state_map, _ = book(db, now.date())
    s = state_map[t['kid']]
    before, d, independent = s['level'], t['depth'], t['aid'] == '独立'
    fresh = not any(r['id'] < t['id'] and r['prompt'] == t['prompt'] for r in s['history'])
    pred = None
    # The live T2 already consumes T1 in state(). Use the exact linked turn, never a later estimate.
    if t['mode'] == 'T2':
        pred = next(r for r in s['history'] if r['id'] == t['parent'])
    valid = (
        independent
        and pred
        and pred['aid'] == '独立'
        and pred['closed'][:10] < t['shown'][:10]
        and pred['depth'] == d
        and pred['rev'] == t['rev']
    )
    prob = pred['response']['p'] if valid else None
    band = (
        '未配对'
        if prob is None
        else (('高信通过' if passed else '高估') if prob >= HIGH else ('可能低估' if passed else '基础待补'))
    )
    if not independent:
        level = max(before, int(passed)) if t['mode'] == '辅导' else int(passed)
    elif not passed:
        level = min(before, (1, 2, 3)[d - 1])
    else:
        target = (
            2,
            4 if data['marks'][2:] == [25, 25] else 3,
            5 if fresh and before >= 4 and data['marks'][3] == 25 else before,
        )[d - 1]
        # A correct answer at a higher depth cannot erase a missing prerequisite in an interview.
        if t['mode'] == '面试' and d > 1 and before < (2 if d == 2 else 4):
            target = before
        level = max(before, target)
    interval = (1, 1, 3, 7, 14, 30)[level]
    if not independent or not passed:
        interval = 1
    elif band == '可能低估' or s['failed'] >= 2:
        interval = max(1, interval // 2)
    elif band == '高信通过':
        interval = min(30, interval + max(1, interval // 3))
    result = dict(
        data,
        score=score,
        independent=independent,
        fresh=fresh,
        probability=prob,
        independentSeconds=decode(t['response'])['seconds'] if independent else None,
        band=band,
        before=before,
        level=level,
        due=shift(now.date(), interval),
    )
    result['pass'] = passed
    db.execute('UPDATE turns SET result=?,closed=? WHERE id=?', (encode(result), now.isoformat(), t['id']))
    if t['mode'] == '面试' and d < 3:
        return '已收下本轮回答。继续面试，三轮后统一反馈。'
    return (
        f'本题 {score}/100 · {t["aid"]}{"通过" if passed else "未通过"} · L{level} · 下次自评 {result["due"]}'
    )


def support(db, now, explain=False):
    require(not current(db), '先完成当前作答。')
    last = db.execute('SELECT * FROM turns ORDER BY id DESC LIMIT 1').fetchone()
    require(
        last
        and last['result']
        and last['closed'][:10] == str(now.date())
        and (last['mode'] != '面试' or last['depth'] == 3),
        '先独立尝试并完成评阅。',
    )
    require(not decode(last['result'])['pass'], '本题已经通过，可在复盘中查看反馈。')
    _, qs = material(db, last['kid'], last['rev'], with_keys=True)
    q = qs[last['depth'] - 1]
    parent = last['parent'] if last['mode'] == '辅导' else last['id']
    if last['aid'] == '看答案':
        explain = True
    insert(
        db,
        now,
        last['kid'],
        last['rev'],
        '辅导',
        last['depth'],
        last['prompt'],
        0,
        parent=parent,
        aid='看答案' if explain else '提示',
    )
    return ' '.join(q['points']) if explain else q['hint']


def skip(db, now):
    t = pending(db, now)
    require(t['mode'] == 'T1' or not t['response'], '已提交回答，不能当作跳过。')
    db.execute('UPDATE turns SET closed=? WHERE id=?', (now.isoformat(), t['id']))
    return '已跳过，未记分。'

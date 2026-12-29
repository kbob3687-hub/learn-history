"""Evidence-based reports. Never use the legacy grades as independent performance."""

from collections import Counter
from datetime import timedelta
from statistics import mean

from knowledge import LEVEL
from practice import HIGH, book, rank, shift

MIN_PAIRS = 20
MIN_GROUP = 5
VERDICTS = (
    '可写简历，能够独立讲解',
    '可写简历，但需要补充复习',
    '有技术价值，缺少实际验证',
    'AI 参与程度较高，暂不建议作为核心亮点',
    '普通业务实现，无需重点沉淀',
)


def measures(records):
    trials = [r for r in records if r['result'] and r['result']['independent']]
    transfer = [r for r in trials if r['depth'] == 3 and r['result']['fresh']]
    paired = [
        (r['result']['probability'], int(r['result']['pass']))
        for r in trials
        if r['result']['probability'] is not None and r['mode'] == 'T2'
    ]
    out = {'预测配对数': len(paired)}
    for name, rows in [('独立', trials), ('陌生迁移', transfer)]:
        successes = sum(r['result']['pass'] for r in rows)
        out[name + '通过数/尝试数'] = f'{successes}/{len(rows)}'
        if len(rows) >= MIN_PAIRS:
            out[name + '通过率'] = round(successes / len(rows), 3)
    if len(paired) < MIN_PAIRS:
        out['说明'] = '样本不足。满 20 组无提示预测与独立验证配对后再看校准和区分能力。'
        return out
    bins = {}
    error = 0
    for lo, hi in ((0, 40), (40, HIGH), (HIGH, 101)):
        rows = [(p / 100, y) for p, y in paired if lo <= p < hi]
        label = f'{lo}–{hi - 1}%'
        group = bins[label] = {'样本': len(rows)}
        if rows:
            confidence, rate = map(mean, zip(*rows))
            error += len(rows) * abs(confidence - rate)
            if len(rows) >= MIN_GROUP:
                group.update(平均预测=round(confidence, 3), 通过率=round(rate, 3))
            else:
                group['说明'] = '样本不足'
    out.update(
        预测分组=bins,
        平均偏差=round(mean(p / 100 - y for p, y in paired), 4),
        分箱绝对校准误差=round(error / len(paired), 4),
        Brier=round(mean((p / 100 - y) ** 2 for p, y in paired), 4),
    )
    low = [y for p, y in paired if p < HIGH]
    high = [y for p, y in paired if p >= HIGH]
    out['区分能力_高减低通过率'] = (
        round(mean(high) - mean(low), 4) if min(len(low), len(high)) >= MIN_GROUP else '分组样本不足'
    )
    return out


def audit(s):
    a = s['item']
    relevant = [t for t in s['history'] if t['rev'] == a['rev'] and t['mode'] == '面试']
    chain = relevant[-3:]
    complete = [t['depth'] for t in chain] == [1, 2, 3] and all(
        (t['series'] or t['id']) == chain[0]['id']
        and t['result']
        and t['result']['independent']
        and t['result']['pass']
        for t in chain
    )
    evidence = a['status'] == '已验证' and a['evidence'] not in ('待核', '无', '待确认', '未知')
    role = (
        a['role'] in ('自主完成', '人机协作')
        and a['attribution'] == '明确'
        and a['me'] not in ('无', '未知', '待核', '待确认')
    )
    level = s['level']
    checks = [
        ('验证证据', evidence),
        ('本人贡献及归因', role),
        ('原理', level >= 2),
        ('设计理由与链路', level >= 3),
        ('局限与替代', level >= 4),
        ('同版连续三轮', complete),
    ]
    if a['resume'] == '普通':
        index = 4
    elif a['role'] == 'AI主导' or a['attribution'] == '有风险':
        index = 3
    elif not evidence or not role:
        index = 2
    elif all(ok for _, ok in checks):
        index = 0
    else:
        index = 1
    return VERDICTS[index], [k for k, ok in checks if not ok]


def candidate_audit(cards, states, project=''):
    """Do not transfer credit for an answer to another project or supporting accomplishment."""
    lines = []
    for card in cards:
        if card.value == '普通记录' or project not in card.project:
            continue
        ref = f'{card.day}#{card.key}'
        matched = [
            s
            for s in states.values()
            if s['item']['project'] == card.project
            and s['item']['refs'][0] == ref
            and s['item']['resume'] != '普通'
        ]
        if matched:
            verdict, gaps = audit(matched[0])
            why = '、'.join(gaps) or '仅限已核对的表述与范围'
        elif 'AI主导' in card.tags:
            verdict, why = VERDICTS[3], '本人贡献及独立讲解待补'
        else:
            verdict, why = VERDICTS[2], '尚无该项单独验证，不能借用相邻主题的成绩'
        lines.append(f'- {card.link()}　{verdict} · {why}')
    return lines


def markdown(states, cards=()):
    details, checks = [], []
    for k, s in states.items():
        a, last = s['item'], s['last']
        current = f'L{s["level"]} {LEVEL[s["level"]]}'
        verified = last['closed'][:10] if last else '暂无'
        refs = []
        for r in a['refs']:
            day, anchor = r.split('#')
            refs.append(f'[{day} · {anchor}](../01-每日日志/{day[:4]}/{day[5:7]}/{day}.md#{anchor})')
        details.append(
            f'<a id="{k}"></a>\n## {a["name"]}\n\n'
            f'{k} · v{a["rev"]} · {a["project"]} · {a["field"]} · {a["status"]}\n\n'
            f'**{current}**　最近独立验证 {verified}　下次 {s["due"]} {"验证" if s["prediction"] else "自评"}\n\n'
            f'**业务问题**　{a["background"]}\n\n**原理**　{a["principle"]}\n\n'
            f'**执行链路**　{a["flow"]}\n\n**选择理由**　{a["why"]}\n\n'
            f'**替代方案**　{a["alternative"]}\n\n**边界**　{a["limit"]}\n\n'
            f'**本人 · {a["role"]}**　{a["me"]}\n\n**AI**　{a["ai"]}\n\n'
            f'**面试草稿**　{a["pitch"]}\n\n**待验证**　{a["gap"]}\n\n'
            f'**依据**　{a["evidence"]}\n\n' + ' · '.join(refs)
        )
        verdict, missing = audit(s)
        if a['resume'] != '普通':
            checks.append(
                f'### [{a["name"]}](../04-学习与复习/知识地图.md#{k}) · {current}\n\n'
                f'**{verdict}**　{a["resume"]} · {a["role"]} · 归因{a["attribution"]}\n\n'
                f'本人负责　{a["me"]}　AI 负责　{a["ai"]}\n\n'
                f'验证范围　{a["evidence"]}　{a["limit"]}\n\n'
                f'待补　{"、".join(missing) or "无"}'
            )
    candidates = candidate_audit(cards, states)
    if candidates:
        checks += [f'## 按原始候选逐条核对 · {len(candidates)} 条', '\n'.join(candidates)]
    return details, checks


def review_report(states, day, mode, project=''):
    lines = []
    for k in rank(states, day):
        s = states[k]
        a = s['item']
        if project not in a['project']:
            continue
        status, gaps = audit(s)
        if mode == 'blind' and not s['failed']:
            continue
        note = f' · {s["last"]["result"]["band"]} · 连续未过 {s["failed"]}' if s['failed'] else ''
        if mode == 'audit':
            note = f' · {status} · 待补 {"、".join(gaps) or "无"}'
        lines.append(f'- {a["project"]} / {a["name"]} · L{s["level"]} · {LEVEL[s["level"]]}{note} · {a["gap"]}')
    return '\n'.join(lines) or (
        '没有独立失败记录，不能据此断言没有盲区。' if mode == 'blind' else '暂无相关记录。'
    )


def week(db, day):
    start = str(day - timedelta(days=day.weekday()))
    states, rows = book(db, day)
    previous, _ = book(db, day - timedelta(days=day.weekday() + 1))
    scored = [t for t in rows if t['result'] and t['result']['independent'] and t['closed'][:10] >= start]
    errors = Counter(e for r in scored for e in r['result']['errors'])
    ready = [k for k, s in states.items() if audit(s)[0] == VERDICTS[0]]
    gained = [k for k, s in states.items() if s['level'] >= 3 and previous.get(k, {}).get('level', 0) < 3]
    unseen = [k for k, s in states.items() if k not in previous and s['level'] < 2]
    over = [r['kid'] for r in scored if r['result']['band'] == '高估']
    next_week = [k for k in rank(states, day) if states[k]['level'] < 4 or states[k]['due'] <= shift(day, 7)][
        :3
    ]

    def names(keys):
        return '、'.join(states[k]['item']['name'] for k in dict.fromkeys(keys)) or '暂无记录'

    return '\n\n'.join(
        [
            f'# 学习周报 · {start} 至 {day}',
            f'本周独立验证 {len(scored)} 次。新增达到业务推理及以上　{names(gained)}',
            f'本周新增、尚不能确认独立复述　{names(unseen)}',
            f'高估过的知识　{names(over)}',
            '反复错误　' + ('、'.join(f'{k} {n} 次' for k, n in errors.most_common() if n > 1) or '暂未观察到'),
            f'可独立讲解的简历亮点　{names(ready)}',
            '下周优先补齐\n'
            + (
                '\n'.join(f'- {states[k]["item"]["name"]}　{states[k]["item"]["gap"]}' for k in next_week)
                or '暂无'
            ),
        ]
    )

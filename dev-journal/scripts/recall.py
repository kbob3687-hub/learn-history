"""Command boundary for interactive reviews. Mutations use the local clock, never a CLI override."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta

import evidence
import insights
import journal
import knowledge as kb
import practice as p


def user_message(sid, shown, now):
    """Copy only a single, visible, post-question user turn. Never auto-select among several."""
    start = datetime.fromisoformat(shown)
    stats = Counter()
    hits = [
        (kind, key, path)
        for kind, key, path in evidence.sources(start.timestamp(), stats)
        if key.startswith(sid)
    ]
    kb.require(len(sid) >= 8 and len(hits) == 1, '请指定唯一会话前缀。')
    kind, key, path = hits[0]
    found = []
    day = start.date()
    while day <= now.date():
        messages, _ = evidence.read_day(path, kind == 'Codex', day, stats)
        for ts, role, text in messages:
            stamp = datetime.fromisoformat(f'{day}T{ts}').replace(tzinfo=now.tzinfo)
            if role == 'user' and not text.startswith('<') and start < stamp <= now:
                found.append((text, f'{kind} {key[:13]} {day} {ts}'))
        day += timedelta(days=1)
    kb.require(len(found) == 1 and '〔' not in found[0][0], '没有唯一可用的用户回答，请对照用户原话脱敏录入。')
    return found[0]


def check(db, cards):
    sources = {f'{c.day}#{c.key}': c for c in cards}
    for kid, rev in db.execute('SELECT kid, rev FROM knowledge'):
        a, qs = kb.material(db, kid, rev, with_keys=True)
        kb.validate(a, qs, sources)
    kb.dependencies(kb.catalog(db, date.max))
    turns = {r['id']: r for r in p.turns(db, date.max)}
    for t in turns.values():
        body, qs = kb.material(db, t['kid'], t['rev'], with_keys=True)
        kb.require(t['depth'] in (1, 2, 3) and t['aid'] in p.AIDS, '题型或提示类型错误。')
        q = qs[t['depth'] - 1]
        allowed = [q['cue']] if t['mode'] == 'T1' else q['variants']
        kb.require(t['prompt'] in allowed, '历史题面与冻结版本不符。')
        pred = None
        if t['mode'] == 'T2':
            pred = turns.get(t['parent'])
            kb.require(
                pred
                and pred['mode'] == 'T1'
                and pred['response']
                and 'p' in pred['response']
                and pred['closed'][:10] < t['shown'][:10]
                and all(pred[k] == t[k] for k in ['kid', 'rev', 'depth']),
                '预测与实测不匹配。',
            )
        if t['mode'] == 'T1' and t['response'] and 'p' in t['response']:
            prob = t['response']['p']
            kb.require(type(prob) is int and 0 <= prob <= 100 and t['closed'], '无效的历史预测。')
        if t['result']:
            kb.require(
                t['response']
                and t['response'].get('source')
                and t['response'].get('text')
                and t['closed']
                and t['shown'] <= t['response']['at'] <= t['closed'],
                '缺少回答证据或答题时间异常。',
            )
            result = t['result']
            expected = pred['response']['p'] if pred and pred['aid'] == t['aid'] == '独立' else None
            kb.require(
                result['probability'] == expected and result['independent'] == (t['aid'] == '独立'),
                '预测或提示归因错误。',
            )
            score, passed = p.assessment(
                {k: result[k] for k in ('turn', 'marks', 'reasons', 'quote', 'evidence', 'errors', 'analysis')},
                dict(turn=t['id'], answer=t['response']['text'], refs=body['refs']),
            )
            kb.require(score == result['score'] and passed == result['pass'], '评分结果不一致。')


def execute(db, args, now, payload=None):
    cmd, day = args.command, now.date()
    if cmd == 'learn':
        n = kb.learn(db, payload, journal.load_cards(), args.date or day, now)
        return f'新增或修订 {n} 项。'
    if cmd in ('next', 'interview'):
        return p.ask(
            db,
            now,
            interview=cmd == 'interview',
            group=args.group,
            kid=args.id,
            project=args.project,
            minutes=args.minutes,
        )
    if cmd == 'predict':
        return p.predict(db, now, args.probability, args.hinted)
    if cmd == 'answer':
        if args.session:
            text, source = user_message(args.session, p.pending(db, now)['shown'], now)
        else:
            text, source = payload, args.source
        return p.answer(db, now, text, source, aid=args.aid, seconds=args.seconds)
    if cmd == 'rubric':
        return p.rubric(db, now)
    if cmd == 'grade':
        return p.grade(db, now, payload)
    if cmd == 'skip':
        return p.skip(db, now)
    if cmd in ('hint', 'explain'):
        return p.support(db, now, explain=cmd == 'explain')
    if cmd == 'check':
        check(db, journal.load_cards())
        return '知识版本、题面、评分标准与作答关联校验通过。'
    if cmd == 'week':
        return insights.week(db, args.date or day)
    if cmd == 'stats':
        return insights.measures(p.turns(db, day))
    if cmd == 'history':
        return {
            '版本': [
                dict(r, body=kb.decode(r['body']))
                for r in db.execute(
                    'SELECT rev,day,saved,body FROM knowledge WHERE kid=? ORDER BY rev', (args.id,)
                )
            ],
            '验证': [t for t in p.turns(db, day) if t['kid'] == args.id],
        }
    states, rows = p.book(db, day)
    if cmd == 'plan':
        queue = p.plan(states, rows, day, args.group, args.minutes, args.project, args.id)
        return {'待练': len(queue), '分钟': sum(states[k]['item']['minutes'] for k in queue)}
    report = insights.review_report(states, day, cmd, args.project)
    if cmd == 'audit':
        candidates = insights.candidate_audit(journal.load_cards(), states, args.project)
        if candidates:
            report += '\n\n原始候选\n' + '\n'.join(candidates)
    return report


def parser():
    main = argparse.ArgumentParser(description='独立验证、学习周报和简历审计。')
    sub = main.add_subparsers(dest='command', required=True)
    for name in ('next', 'plan', 'interview', 'blind', 'audit', 'project'):
        s = sub.add_parser(name)
        s.add_argument('--project', default='')
        if name in ('next', 'plan', 'interview'):
            s.add_argument('--id', default='')
            s.add_argument('--minutes', type=int, default=p.BUDGET)
            s.add_argument('--group', default='实践')
            s.add_argument('--preview', action='store_true', help='只看当前题，不记出题进度')
    for name in ('stats', 'check', 'skip', 'rubric', 'grade', 'hint', 'explain'):
        sub.add_parser(name)
    for name in ('learn', 'week', 'candidates'):
        sub.add_parser(name).add_argument('--date', type=date.fromisoformat)
    sub.add_parser('history').add_argument('id')
    pred = sub.add_parser('predict')
    pred.add_argument('probability', type=int)
    pred.add_argument('--hinted', action='store_true')
    ans = sub.add_parser('answer')
    src = ans.add_mutually_exclusive_group(required=True)
    src.add_argument('--session', help='从本次会话定位唯一的真实回答')
    src.add_argument('--source', help='从标准输入读取脱敏后的回答，给出消息定位或本人手动输入标记')
    ans.add_argument('--seconds', type=int)
    ans.add_argument('--aid', choices=p.AIDS, default='独立')
    return main


def main(argv=None):
    args = parser().parse_args(argv)
    cmd = args.command
    try:
        payload = None
        if cmd == 'candidates':
            known = {}
            if kb.enabled(journal.ROOT):
                with closing(kb.connect(journal.ROOT)) as db:
                    known = kb.catalog(db, date.max)
            shortlist = kb.candidates(
                journal.load_cards(), args.date or datetime.now(evidence.ZONE).date(), known
            )
            print(json.dumps(shortlist, ensure_ascii=False))
            return
        if cmd in ('learn', 'grade'):
            payload = kb.decode(sys.stdin.read().lstrip('\ufeff'))
        if cmd == 'answer' and args.source:
            payload = sys.stdin.read().strip()
        if cmd != 'learn' and not (journal.ROOT / kb.DB).exists():
            raise ValueError('还没有独立验证题，先提炼日报。')
        with closing(
            kb.connect(
                journal.ROOT,
                create=cmd == 'learn',
                keys=cmd in ('learn', 'check', 'rubric', 'grade', 'hint', 'explain'),
            )
        ) as db:
            with db:
                if cmd in (
                    'learn',
                    'next',
                    'interview',
                    'answer',
                    'grade',
                    'predict',
                    'skip',
                    'hint',
                    'explain',
                ):
                    db.execute('BEGIN IMMEDIATE')
                else:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                result = execute(db, args, datetime.now(evidence.ZONE), payload)
                if getattr(args, 'preview', False):
                    db.rollback()
        print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))
        if cmd in ('learn', 'grade', 'predict', 'skip'):
            try:
                journal.build(False)
            except (ValueError, OSError, sqlite3.Error):
                raise ValueError('记录已保存，索引未同步，请检查并重建。') from None
    except (KeyError, IndexError, TypeError):
        raise SystemExit('记录结构不完整，请检查数据版本与配套备份。') from None
    except (ValueError, OSError, sqlite3.Error, OverflowError) as exc:
        if cmd in ('next', 'plan', 'interview'):
            raise SystemExit('出题失败，请单独运行 check 检查本地档案。') from None
        raise SystemExit(str(exc)) from None


if __name__ == '__main__':
    main()

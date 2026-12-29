"""Controlled, synthetic inputs only. No client transcripts or user files are needed."""

# ruff: noqa: E402
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / 'dev-journal/scripts'
sys.path.insert(0, str(HERE))
import journal
import knowledge as kb
import practice as p
import insights
import recall
import evidence

START = datetime(2025, 12, 31, 10, tzinfo=timezone(timedelta(hours=8)))
REF = '2025-12-31#sample'
A = 'FIXTURE: first criterion; second; third; fourth'
Q = '一个离线客户端第二次提交时显示了两行，如何解释和检验？'
BASE = dict(
    id='demo',
    name='私有题名',
    refs=[REF],
    field='缓存',
    status='已验证',
    role='人机协作',
    resume='候选',
    attribution='明确',
    project='示例工程',
    background='列表更新',
    principle='保密原理',
    flow='读取、检查、写入',
    why='避免覆盖',
    alternative='长锁会阻塞',
    limit='仅本机用例',
    evidence='internal.py 内部测试',
    me='组织测试',
    ai='实现',
    pitch='复现重复写入',
    gap='隐藏考点',
    tests=[
        dict(
            cue=f'{i} {Q}',
            variants=[f'{i} 场景甲 {Q}', f'{i} 场景乙 {Q}'],
            points=['KEY_HIDDEN', '准则二', '准则三', '准则四'],
            hint='HINT_HIDDEN',
        )
        for i in range(1, 4)
    ],
)


def judge(key, success=True):
    return dict(
        turn=key['turn'],
        quote='FIXTURE',
        evidence=REF,
        errors=[] if success else ['步骤遗漏'],
        marks=[25] * 4 if success else [25, 10, 0, 10],
        reasons=['fixture evidence'] * 4,
        analysis=['fixture feedback'] * 6,
    )


class PracticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        original = journal.ROOT
        self.addCleanup(setattr, journal, 'ROOT', original)
        journal.ROOT = self.root
        card = self.root / journal.DAILY / '2025/12/2025-12-31.md'
        card.parent.mkdir(parents=True)
        card.write_text(
            """<a id="sample"></a>
## 隐藏标题
- 项目：示例工程
- 标签：#普通记录 #人机协作 #未确认 #P1
- 背景：示例
- 处理：修改
- 验证：本地
- 证据：internal.py
- 复习：历史题面
- 参考答案：LEGACY_SECRET
""",
            encoding='utf8',
        )
        self.cards = journal.load_cards()
        self.db = kb.connect(self.root, create=True, keys=True)
        self.addCleanup(self.db.close)
        self.today = START
        self.learn(BASE)

    def learn(self, data):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return kb.learn(self.db, data, self.cards, self.today.date(), self.today)

    def advance(self, days=1):
        self.today += timedelta(days=days)

    def state(self):
        return p.book(self.db, self.today.date())[0]['demo']

    def pair(self, prob=90, hinted=False):
        self.advance()
        self.assertIn('把握', p.ask(self.db, self.today))
        p.predict(self.db, self.today, prob, hinted)
        self.assertNotIn(Q, p.ask(self.db, self.today))
        self.advance()
        return p.ask(self.db, self.today)

    def submit(self, ok=True, aid='独立'):
        self.today += timedelta(seconds=51)
        p.answer(self.db, self.today, A, 'fixture #1', aid=aid)
        p.grade(self.db, self.today, judge(p.rubric(self.db, self.today), ok))
        return self.state()

    def test_no_answer_no_grade_no_leak(self):
        self.assertNotIn(Q, p.ask(self.db, START))
        first = self.pair(99)
        self.assertIn('场景甲', first)
        for i in range(3):
            self.assertEqual(p.ask(self.db, self.today), first)
            for f in (p.rubric, p.support):
                with self.assertRaises(ValueError):
                    f(self.db, self.today)
            with self.assertRaises(ValueError):
                p.grade(self.db, self.today, {})
        for secret in [
            '隐藏标题',
            '私有题名',
            'KEY_HIDDEN',
            'HINT_HIDDEN',
            'internal.py',
            '保密原理',
            '示例工程',
            REF,
        ]:
            self.assertNotIn(secret, first)
        self.assertEqual(self.state()['level'], 0)
        self.assertIsNone(self.state()['last'])
        p.skip(self.db, self.today)
        self.assertEqual(self.state()['level'], 0)
        self.assertEqual(insights.measures(p.turns(self.db, self.today.date()))['预测配对数'], 0)

    def test_two_databases_and_cli_no_preload(self):
        self.db.commit()
        with redirect_stdout(io.StringIO()):
            journal.build(False)
            journal.build(True)
        # Make the grading key unavailable and the historic journal unreadable.
        # Retrieval still works and the key command must not create a blank file.
        self.db.close()
        (self.root / kb.KEY).rename(self.root / 'offline')
        (self.root / journal.DAILY).rename(self.root / 'offline-logs')
        for args in [('recall.py', 'next'), ('journal.py', 'review')]:
            r = self.command(*args)
            self.assertIn(Q, r)
            self.assertNotIn('私有题名', r)
        self.command('recall.py', 'rubric', ok=False)
        self.command('journal.py', 'record', '私有题名', '4', '自评', ok=False)
        self.assertFalse((self.root / kb.KEY).exists())

    def command(self, *args, ok=True, stdin=''):
        out = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', HERE / args[0], *args[1:]],
            env=dict(os.environ, DEV_JOURNAL_HOME=str(self.root)),
            capture_output=True,
            input=stdin,
            encoding='utf8',
        )
        self.assertEqual(out.returncode == 0, ok, out.stderr)
        self.assertNotIn('Traceback', out.stderr)
        return out.stdout

    def test_immutable_revision_and_source(self):
        self.assertEqual(self.learn(BASE), 0)
        self.advance()
        p.ask(self.db, self.today)
        p.predict(self.db, self.today, 80)
        self.db.commit()
        self.advance()
        other = json.loads(json.dumps(BASE))
        other['tests'][0]['points'][0] = 'UPDATED'
        self.assertEqual(self.learn(dict(other, refs=[REF])), 1)
        self.assertIn('场景甲', p.ask(self.db, self.today))
        p.answer(self.db, self.today, A, 'fixture #2')
        key = p.rubric(self.db, self.today)
        self.assertEqual(key['points'][0], 'KEY_HIDDEN')
        for bad in (
            dict(quote='made up'),
            dict(turn=88),
            dict(evidence='missing'),
            dict(marks=[True] * 4),
            dict(analysis=[]),
            dict(marks=[25] * 5),
        ):
            with self.assertRaises(ValueError):
                p.grade(self.db, self.today, dict(judge(key), **bad))
        p.grade(self.db, self.today, judge(key))
        with self.assertRaises(ValueError):
            p.grade(self.db, self.today, judge(key))
        self.assertEqual(self.state()['level'], 2)
        recall.check(self.db, self.cards)
        self.db.execute("UPDATE grading.keys SET hint='改动' WHERE rev=1")
        with self.assertRaises(ValueError):
            recall.check(self.db, self.cards)

    def test_assisted_attempt_does_not_erase_first_failure(self):
        self.pair(97)
        state = self.submit(False)
        self.assertTrue(state['blind'])
        self.assertEqual(state['last']['response']['seconds'], 51)
        self.assertEqual(state['level'], 0)
        self.assertEqual(p.support(self.db, self.today), 'HINT_HIDDEN')
        self.assertEqual(self.submit()['level'], 1)
        self.assertTrue(self.state()['blind'])
        stats = insights.measures(self.state()['history'])
        self.assertEqual(stats['独立通过数/尝试数'], '0/1')
        self.assertNotIn('Brier', stats)

    def test_guidance_and_declines(self):
        self.pair(80, True)
        state = self.submit(False)
        self.assertFalse(state['blind'])
        self.assertIn('KEY_HIDDEN', p.support(self.db, self.today, True))
        self.assertEqual(self.submit()['level'], 1)
        self.assertEqual(self.state()['history'][-1]['aid'], '看答案')
        self.pair(20)
        low = self.submit()
        self.assertEqual(low['last']['result']['band'], '可能低估')
        self.assertEqual(low['level'], 2)
        self.pair(80)
        self.assertEqual(self.submit()['level'], 4)
        self.advance(20)
        self.pair(90)
        self.assertEqual(self.submit()['level'], 5)
        self.advance(45)
        self.pair(80)
        self.assertEqual(self.submit(False)['level'], 3)
        self.assertNotEqual(insights.audit(self.state())[0], insights.VERDICTS[0])

    def test_interview_requires_three_independent_turns(self):
        self.advance()
        for i in range(1, 4):
            question = p.ask(self.db, self.today, interview=True)
            self.assertTrue(question.startswith(str(i)))
            self.assertNotEqual(insights.audit(self.state())[0], insights.VERDICTS[0])
            state = self.submit()
        self.assertEqual(insights.audit(state), (insights.VERDICTS[0], []))
        self.assertEqual(insights.measures(state['history'])['预测配对数'], 0)
        self.assertIn('私有题名', insights.week(self.db, self.today.date()))
        for props, index in [
            ({'role': 'AI主导'}, 3),
            ({'status': '仅讨论'}, 2),
            ({'resume': '普通'}, 4),
            ({'attribution': '有风险'}, 3),
        ]:
            self.assertEqual(
                insights.audit(dict(state, item=dict(state['item'], **props)))[0], insights.VERDICTS[index]
            )

    def test_days_budget_and_idempotent_import(self):
        for k in range(4):
            self.learn(dict(BASE, id=f'id{k}', name=f'主题{k}', minutes=6))
        with self.assertRaises(ValueError):
            self.learn(dict(BASE, id='extra', name='第六个'))
        self.advance()
        states, events = p.book(self.db, self.today.date())
        self.assertLessEqual(
            sum(states[k]['item']['minutes'] for k in p.plan(states, events, self.today.date())), 25
        )
        self.assertEqual(len(p.plan(states, events, self.today.date(), budget=5)), 1)
        for k in range(4):
            self.assertIn('把握', p.ask(self.db, self.today))
            p.predict(self.db, self.today, 55)
        self.assertNotIn(Q, p.ask(self.db, self.today))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM knowledge').fetchone()[0], 5)

    def test_reject_ambiguous_or_sensitive_input(self):
        for bad in [
            dict(requires=['demo']),
            dict(evidence='password=example'),
            dict(id='other'),
            dict(refs=['2026-05-04#absent']),
            dict(tests=[]),
            dict(immediate=101),
        ]:
            with self.assertRaises(ValueError):
                self.learn(dict(BASE, **bad))
        self.assertEqual(self.learn(dict(id='demo', immediate=100)), 1)
        self.assertEqual(self.state()['level'], 0)
        self.advance()
        p.ask(self.db, self.today)
        for prob in (True, 101, -1):
            with self.assertRaises(ValueError):
                p.predict(self.db, self.today, prob)
        p.predict(self.db, self.today, 0)
        self.advance()
        p.ask(self.db, self.today)
        for text in ('', '  ', '跳过', '口令是example123', '12345678901@example.com'):
            with self.assertRaises(ValueError):
                p.answer(self.db, self.today, text, 'fixture')
        self.assertEqual(self.state()['level'], 0)

    def test_metrics_exclude_guidance_and_insufficient_bins(self):
        rows = [
            dict(mode='T2', depth=3, result={'probability': p, 'independent': True, 'pass': y, 'fresh': True})
            for p, y in [(80, True), (20, False)] * 10
        ]
        rows.append(dict(mode='辅导', depth=3, result={'independent': False}))
        report = insights.measures(rows)
        self.assertEqual(report['预测配对数'], 20)
        self.assertEqual(report['Brier'], 0.04)
        self.assertEqual(report['分箱绝对校准误差'], 0.2)
        self.assertEqual(report['区分能力_高减低通过率'], 1)
        self.assertEqual(report['陌生迁移通过率'], 0.5)
        self.assertNotIn('Brier', insights.measures(rows[:19]))
        self.assertEqual(insights.measures(rows[::2] * 2)['区分能力_高减低通过率'], '分组样本不足')

    def test_same_history_replayed_after_later_evidence(self):
        self.advance(2)
        self.learn(dict(id='demo', limit='new limit'))
        self.today = START
        self.assertEqual(self.learn(BASE), 0)
        with self.assertRaises(ValueError):
            self.learn(dict(BASE, limit='different limit'))
        self.assertEqual(kb.catalog(self.db, date.max)['demo']['limit'], 'new limit')
        self.assertEqual(kb.catalog(self.db, date.max)['demo']['rev'], 2)

    def test_t1_recall_is_not_a_test_or_unassisted_prediction(self):
        self.advance()
        p.ask(self.db, self.today)
        with self.assertRaises(ValueError):
            p.answer(self.db, self.today, '看不懂', 'fixture')
        p.answer(self.db, self.today, A, 'fixture')
        with self.assertRaises(ValueError):
            p.rubric(self.db, self.today)
        self.assertEqual(self.state()['level'], 0)
        p.predict(self.db, self.today, 70, True)
        self.assertIn('recall', self.state()['prediction']['response'])
        self.advance()
        p.ask(self.db, self.today)
        self.assertIsNone(self.submit()['last']['result']['probability'])

    def test_actual_cli_two_days_no_future_flags_or_key_leaks(self):
        self.assertIn(Q, self.command('recall.py', 'next', '--preview'))
        self.assertIsNone(p.current(self.db))
        self.assertIn(Q, self.command('recall.py', 'next'))
        self.assertEqual(p.current(self.db)['mode'], 'T1')
        self.command('recall.py', 'predict', '95')
        self.command('recall.py', 'next', '--date', '2999-05-04', ok=False)
        self.assertNotIn(Q, self.command('journal.py', 'review'))
        self.command('recall.py', 'rubric', ok=False)
        self.command('recall.py', 'check')

    def test_independent_answer_and_guidance_are_distinct_events(self):
        self.pair(70)
        self.submit(False)
        p.support(self.db, self.today)
        self.submit(False)
        p.support(self.db, self.today, True)
        state = self.submit()
        self.assertEqual(state['level'], 1)
        self.assertEqual([t['aid'] for t in state['history'][1:]], ['独立', '提示', '看答案'])
        self.assertIn('高估', insights.week(self.db, self.today.date()))
        self.assertIn('私有题名', insights.review_report({'demo': state}, self.today.date(), 'blind'))

    def test_rank_honors_blind_spots_and_business_signals(self):
        self.learn(dict(BASE, id='deferred', name='另一题', resume='已写入', value=3))
        self.advance()
        self.assertEqual(p.rank(p.book(self.db, self.today.date())[0], self.today.date())[0], 'deferred')
        p.ask(self.db, self.today, kid='demo')
        p.predict(self.db, self.today, 90)
        self.advance()
        p.ask(self.db, self.today, kid='demo')
        self.submit(False)
        self.advance()
        state, rows = p.book(self.db, self.today.date())
        self.assertEqual(p.plan(state, rows, self.today.date())[0], 'demo')

    def test_mask_markdown_and_no_synthetic_credential_collection(self):
        for message in ['**密码**：`example000`', '- **新密码**：`example000`', '口令是example000']:
            self.assertNotIn('example000', evidence.clean(message))

    def test_history_and_recall_reject_missing_or_inconsistent_grades(self):
        self.pair()
        self.submit()
        self.db.execute("UPDATE turns SET result=json_set(result,'$.score',12) WHERE mode='T2'")
        with self.assertRaises(ValueError):
            recall.check(self.db, self.cards)

    def test_repeat_transfer_form_is_not_new_proof(self):
        self.pair()
        self.submit()
        self.advance(5)
        self.pair()
        self.assertEqual(self.submit()['level'], 4)
        for index in range(3):
            self.advance(45)
            self.pair()
            result = self.submit()['last']['result']
            self.assertEqual(result['fresh'], index < 2)
        report = insights.measures(self.state()['history'])
        self.assertEqual(report['陌生迁移通过数/尝试数'], '2/2')

    def test_doc_example_and_old_score_do_not_create_mastery(self):
        template = (HERE.parent / 'references/knowledge.md').read_text(encoding='utf8')
        demo = json.loads(template.split('```json\n')[1].split('```')[0])
        demo.update(refs=[REF])
        self.learn(demo)
        state = p.book(self.db, self.today.date())[0]['page-order']
        self.assertEqual(state['level'], 0)
        self.assertEqual(state['item']['role'], '人机协作')
        self.assertEqual(state['item']['project'], '示例工程')
        self.assertEqual(len(kb.material(self.db, 'page-order', 1, with_keys=True)[1]), 3)
        self.assertIn('2 个独立验证主题', self.command('journal.py', 'build'))

    def test_legacy_candidate_and_evidence_are_separate(self):
        card = self.cards[0]
        card.value = '简历候选'
        card.key = 'supporting'
        audit = insights.candidate_audit([card], p.book(self.db, self.today.date())[0])
        self.assertIn(insights.VERDICTS[2], audit[0])
        card.tags.append('AI主导')
        self.assertIn(insights.VERDICTS[3], insights.candidate_audit([card], {})[0])

    def test_source_assisted_result_and_old_level_isolation(self):
        topic = self.root / '04-学习与复习/主题.json'
        topic.write_text(
            json.dumps({'旧主题': {'来源': [REF], '问题': 'old', '要点': 'HIDDEN'}}), encoding='utf8'
        )
        history = topic.with_name('复习记录.jsonl')
        history.write_text(json.dumps([str(self.today.date()), '旧主题', 4, 'legacy']) + '\n', encoding='utf8')
        self.command('journal.py', 'build')
        self.assertIn('L0', (self.root / kb.MAP).read_text('utf8'))
        self.assertNotIn('HIDDEN', (self.root / journal.REVIEW).read_text('utf8'))
        self.pair(95)
        state = self.submit(aid='看答案')
        self.assertEqual(state['level'], 1)
        self.assertIsNone(state['last'])
        self.assertEqual(insights.measures(state['history'])['预测配对数'], 0)

    def test_real_cli_user_message_filter(self):
        self.advance()
        p.ask(self.db, self.today)
        self.db.commit()
        from unittest.mock import patch

        src = self.root / 'fixture.jsonl'

        def msg(role):
            return json.dumps(
                dict(
                    timestamp=(self.today + timedelta(seconds=10)).isoformat(),
                    type='response_item',
                    payload=dict(
                        role=role, type='message', content=[dict(type='input_text', text='fixture response')]
                    ),
                )
            )

        past = self.today.isoformat()
        now = self.today + timedelta(seconds=40)
        with patch.object(evidence, 'sources', return_value=[('Codex', '0123456789', src)]):
            for roles in (['assistant'], ['user', 'user']):
                src.write_text('\n'.join(msg(role) for role in roles), encoding='utf8')
                with self.assertRaises(ValueError):
                    recall.user_message('01234567', past, now)
            src.write_text(msg('user'), encoding='utf8')
            self.assertEqual(recall.user_message('01234567', past, now)[0], 'fixture response')

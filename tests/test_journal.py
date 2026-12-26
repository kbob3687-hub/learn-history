"""End-to-end checks using only synthetic cards under a temporary journal home."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / 'dev-journal/scripts/journal.py'


class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / '学习 目录'
        self.topics = self.root / '04-学习与复习/主题.json'
        self.history = self.topics.with_name('复习记录.jsonl')
        self.outline = self.topics.with_name('待消化清单.md')
        self.home = self.root / '00-个人成长看板.md'
        self.interview = self.root / '02-项目档案/项目面试.md'
        self.sources = []
        for i, project in enumerate(('订单', '活动'), 1):
            day = f'2024-02-0{i}'
            path = self.root / f'01-每日日志/2024/02/{day}.md'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"""<a id="paging"></a>
## 列表翻页
- 项目：{project}
- 标签：#普通记录 #人机协作 #未确认 #P1
- 背景：新增记录
- 处理：调整排序
- 验证：本机复现
- 证据：人工样例
- 复习：原始问题
""", encoding='utf8')
            self.sources.append(f'{day}#paging')
        self.item = {'来源': self.sources, '问题': '重复出现哪一行？', '要点': '偏移量移动', '欠账': '复现并列场景'}

    def save(self, data):
        self.topics.parent.mkdir(exist_ok=True)
        self.topics.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', SCRIPT, *args],
                                env=dict(os.environ, DEV_JOURNAL_HOME=str(self.root), DEV_JOURNAL_UTC_OFFSET='-03:30'),
                                capture_output=True, encoding='utf8')
        self.assertEqual(ok, result.returncode == 0, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result.stdout if ok else result.stderr

    def test_legacy_then_curated_rebuild(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*.md')}
        self.cli('build')
        self.assertEqual(self.outline.read_text('utf8').count('原始问题'), 2)
        self.save({'翻页': self.item})
        self.interview.write_text('[证据](../01-每日日志/2024/02/2024-02-01.md#paging)', encoding='utf8')
        self.cli('check', ok=False)
        self.cli('build')
        page = self.outline.read_text('utf8')
        self.assertEqual(page.count(self.item['问题']), 1)
        self.assertEqual(page.count('.md#paging'), 2)
        self.assertIn('项目面试.md', self.home.read_text('utf8'))
        self.assertIn('更新 0', self.cli('check'))
        self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))
        self.assertFalse(self.history.exists())

    def test_question_budget_group_and_due_date(self):
        self.save({'短题': dict(self.item, 分钟=3, 问题='短？'), '长题': dict(self.item, 分钟=8),
                   '考试': dict(self.item, 分组='课内', 问题='考试？')})
        question = self.cli('review', '--minutes', '5')
        self.assertIn('短？', question)
        for hidden in ('考试？', '短题', '偏移量移动', '复现并列场景', self.item['问题']):
            self.assertNotIn(hidden, question)
        self.assertFalse(self.history.exists())
        self.assertIn('考试？', self.cli('review', '--group', '课内'))
        self.cli('record', '短题', '2', '独立说出原因', '--date', '2024-02-25')
        self.assertIn(self.item['问题'], self.cli('review', '--date', '2024-03-02'))
        self.assertIn('短？', self.cli('review', '--date', '2024-03-03'))
        self.assertNotIn('短？', self.cli('review', '--minutes', '2'))

    def test_grades_repeat_and_reassessment(self):
        self.save({'翻页': self.item})
        day = date(2024, 2, 10)
        for level, interval in [(0, 1), (1, 3), (2, 7), (3, 14), (4, 30), (1, 3)]:
            args = ('record', '翻页', str(level), '本次答题的观察', '--date', str(day))
            self.cli(*args)
            self.cli(*args)
            day += timedelta(days=interval)
            page = self.outline.read_text('utf8')
            self.assertIn(str(day), page)
            self.assertEqual('复现并列场景' in page, level < 3)
        self.assertEqual(len(self.history.read_text('utf8').splitlines()), 6)
        self.cli('record', '翻页', '4', '旧答案', '--date', '2024-02-01', ok=False)
        self.cli('check')
        self.save({})
        self.cli('build', ok=False)

    def test_reject_invalid_sources_and_unverified_progress(self):
        for refs in ([], ['unknown'], self.sources * 2):
            self.save({'翻页': dict(self.item, 来源=refs)})
            self.cli('build', ok=False)
        self.topics.write_text('{"a":{}, "a":{}}', encoding='utf8')
        self.cli('build', ok=False)
        self.save({'翻页': self.item})
        for args in [('翻页', '4', ''), ('翻页', '5', '越界'), ('缺少', '1', '缺题'),
                     ('翻页', '2', 'password=example'), ('翻页', '3', '预填', '--date', '2999-01-01')]:
            self.cli('record', *args, ok=False)
        self.assertFalse(self.history.exists())
        self.assertFalse(self.home.exists())

    def test_protect_user_files_and_check_links(self):
        self.interview.parent.mkdir()
        self.interview.write_text('[记录](../01-每日日志/2024/02/2024-02-01.md#typo)', encoding='utf8')
        self.cli('build', ok=False)
        self.interview.write_text('手写笔记', encoding='utf8')
        self.home.write_text('个人笔记', encoding='utf8')
        self.cli('build', ok=False)
        self.assertEqual(self.home.read_text('utf8'), '个人笔记')
        self.assertFalse(self.outline.exists())

    def test_no_empty_indexes_or_progress_on_first_use(self):
        self.root = self.root / 'fresh'
        self.cli('build')
        self.cli('review')
        self.assertFalse(self.root.exists())
        self.root = self.root.parent
        self.cli('build')
        self.assertFalse(self.history.exists())
        self.assertFalse(self.outline.with_name('已掌握知识.md').exists())
        self.assertFalse((self.root / '05-Bug与踩坑').exists())

    def test_curation_update_retains_progress(self):
        self.save({'翻页': self.item})
        self.cli('record', '翻页', '3', '能独立构造并列时间的反例', '--date', '2024-02-25')
        self.history.write_bytes(self.history.read_bytes().rstrip())
        self.save({'翻页': dict(self.item, 问题='换页时插入数据呢？'), '排序': dict(self.item, 问题='同秒如何排序？')})
        self.cli('record', '排序', '1', '提示后说明次排序字段', '--date', '2024-02-26')
        self.cli('check')
        self.assertIn('L3', self.outline.read_text('utf8'))
        self.assertIn('L1', self.outline.read_text('utf8'))
        self.assertIn('提示后说明次排序字段', self.outline.read_text('utf8'))
        self.assertNotIn('提示后说明次排序字段', self.cli('review', '--date', '2024-03-02'))
        self.assertEqual(len(self.history.read_text('utf8').splitlines()), 2)

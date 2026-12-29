import argparse
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from evidence import SECRET, ZONE
import study
import knowledge as kb


ROOT = Path(os.environ.get('DEV_JOURNAL_HOME') or Path.home() / 'DevJournal').expanduser()
DAILY = '01-每日日志'
HOME = '00-个人成长看板.md'
PROJECT = '02-项目档案/项目时间线.md'
RESUME = '03-简历素材/简历候选池.md'
REVIEW = '04-学习与复习/待消化清单.md'
KNOWN = '04-学习与复习/已掌握知识.md'
BUGS = '05-Bug与踩坑/Bug索引.md'
MARKER = '<!-- dev-journal:generated -->'
ANCHOR = re.compile(r'^<a id="([a-z][a-z0-9-]{1,63})"></a>\s*\n## (.+)$', re.M)


@dataclass
class Card:
    day: str
    key: str
    title: str
    project: str
    tags: list
    value: str
    state: str
    priority: str
    fields: dict
    path: str

    def link(self, home=False):
        prefix = '' if home else '../'
        return f'[{self.day} · {self.title}]({prefix}{self.path}#{self.key})'

    def point(self, home=False):
        details = []
        if self.fields.get('用户追问'):
            details.append('来自本人追问')
        if self.fields.get('参考答案'):
            details.append('附参考答案')
        return (f'**{self.priority} · {self.state}**　{self.fields["复习"]}'
                f'  \n  {" · ".join([self.project, self.link(home), *details])}')

    def resume_entry(self):
        category = self.fields.get('简历用途')
        heading = ' · '.join(filter(None, (self.value, category, self.project, self.title)))
        lines = [f'### {heading}', '', self.fields['简历'], '']
        if self.fields.get('个人贡献'):
            lines.append(f'- 个人贡献：{self.fields["个人贡献"]}')
        lines.append(f'- 待补证据：{self.fields["待补证据"]}')
        lines.append(f'- 记录时：{self.state}　{self.link()}')
        return '\n'.join(lines)


def one(tags, choices, location):
    matches = [tag for tag in tags if tag in choices]
    if len(matches) != 1:
        raise ValueError(f'{location}：必须且只能选择一个标签：{choices}')
    return matches[0]


def parse(path):
    day = date.fromisoformat(path.stem).isoformat()
    relative = path.relative_to(ROOT).as_posix()
    if relative != f'{DAILY}/{day[:4]}/{day[5:7]}/{day}.md':
        raise ValueError(f'日期与路径不一致：{relative}')
    text = path.read_text(encoding='utf-8-sig')
    if SECRET.search(text):
        raise ValueError(f'{relative} 疑似含凭据，先检查脱敏。')
    anchors = list(ANCHOR.finditer(text))
    if not anchors or len(anchors) != len(re.findall(r'^## ', text, re.M)):
        raise ValueError(f'{relative}：每个二级标题前需要独立的任务锚点。')
    keys, names = set(), set()
    for index, match in enumerate(anchors):
        key, title = match.groups()
        location = f'{day}#{key}'
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(text)
        body = text[match.end():end]
        fields = {}
        for name, content in re.findall(r'^- ([^：\n]{1,12})：([^\n]*)$', body, re.M):
            if name in fields:
                raise ValueError(f'{location}：重复字段 {name}')
            fields[name] = content.strip()
        for name in ('项目', '标签', '背景', '处理', '验证', '证据'):
            if not fields.get(name):
                raise ValueError(f'{location}：缺少 {name}')
        project = fields['项目']
        identity = re.sub(r'\s+', '', project + '·' + title).casefold()
        if key in keys or identity in names:
            raise ValueError(f'{location}：同日任务重复，请合并。')
        keys.add(key)
        names.add(identity)
        tags = [word.removeprefix('#') for word in fields['标签'].split()]
        value = one(tags, ('简历核心', '简历候选', '普通记录'), location)
        state = one(tags, ('未确认', '待消化', '初步理解', '已掌握', '无需复习'), location)
        one(tags, ('自主完成', '人机协作', 'AI主导', '参与度未知'), location)
        priority = one(tags, ('P0', 'P1', 'P2', '不排期'), location)
        if value != '普通记录' and not (fields.get('简历') and fields.get('待补证据')):
            raise ValueError(f'{location}：简历条目需要简历、待补证据字段。')
        if '简历用途' in fields and (value == '普通记录' or fields['简历用途'] not in ('独立亮点', '项目支撑')):
            raise ValueError(f'{location}：简历用途仅适用于简历条目，应为独立亮点或项目支撑。')
        if fields.get('参考答案') and not fields.get('复习'):
            raise ValueError(f'{location}：参考答案需要对应的复习问题。')
        if state != '无需复习' and not fields.get('复习'):
            raise ValueError(f'{location}：请填写复习问题。')
        if (state in ('无需复习', '已掌握')) != (priority == '不排期'):
            raise ValueError(f'{location}：待复习需指定 P0/P1/P2，已掌握和无需复习用 #不排期。')
        if state == '已掌握' and not fields.get('掌握依据'):
            raise ValueError(f'{location}：需填写掌握依据。')
        if 'Bug修复' in tags and not fields.get('根因'):
            raise ValueError(f'{location}：Bug 需要根因，未知请标待确认。')
        yield Card(day, key, title, project, tags, value, state, priority, fields, relative)


def render(cards, topics):
    days, projects = defaultdict(list), defaultdict(list)
    for card in cards:
        days[card.day].append(card)
        projects[card.project].append(card)
    rank = {'简历核心': 0, '简历候选': 1, '普通记录': 2}
    resume = sorted([card for card in cards if card.value != '普通记录'], key=lambda card: rank[card.value])
    queue = sorted([card for card in cards if card.priority != '不排期'],
                   key=lambda card: (card.priority, not card.fields.get('用户追问'), rank[card.value]))
    known = [card for card in cards if card.state == '已掌握']
    bugs = [card for card in cards if 'Bug修复' in card.tags]
    pages = {}

    def page(path, title, lines):
        if not lines and not (ROOT / path).exists():
            return
        note = '> 自动生成，请勿直接编辑。'
        if path != HOME:
            note += f'　[返回看板](../{HOME})'
        pages[path] = '\n\n'.join([MARKER, '# ' + title, note, *(lines or ['暂无记录。'])]) + '\n'

    timeline = []
    for project, group in projects.items():
        timeline.append(f'## {project}')
        timeline.extend(f'- {card.link()}　#{card.value}　#{card.state}' for card in group)
    page(PROJECT, '项目时间线', timeline if len(cards) > 1 or (ROOT / PROJECT).exists() else [])
    page(RESUME, '简历候选池', [card.resume_entry() for card in resume])
    upgraded = kb.enabled(ROOT)
    if upgraded:
        import insights
        import practice
        with closing(kb.connect(ROOT)) as db:
            db.execute('BEGIN')
            states, _ = practice.book(db, datetime.now(ZONE).date())
        upgraded = bool(states)
    if upgraded:
        details, checks = insights.markdown(states, cards)
        page(kb.MAP, '知识地图 · 学习时阅读', details)
        page(kb.AUDIT, '面试审计', checks)
        page(REVIEW, '开始独立复习', [
            '直接说「开始今日复习」。一次一道，预测和正式作答分开，题目页不显示答案。',
            f'已整理 {len(states)} 个独立验证主题。旧记录仅保留原始口径。',
            f'结束练习后可以查看[知识地图](知识地图.md)和[既往记录](../{PROJECT})。'
            if PROJECT in pages else '[练习结束后看知识地图](知识地图.md)'])
    else:
        page(REVIEW, '复习主题' if topics else '待消化清单',
             study.outline(topics) if topics else ['- ' + card.point() for card in queue])
    applied = [f'- {name} · L{t["level"]} · {t["last"]}　{t["note"]}'
               for name, t in topics.items() if t.get('level', 0) >= 3]
    if upgraded:
        applied = [f'- [{s["item"]["name"]}](知识地图.md#{k}) · L{s["level"]} · 最近独立验证 {s["last"]["closed"][:10]}'
                   for k, s in states.items() if s['level'] >= 3 and s['last']]
        page(KNOWN, '独立通过业务推理及以上', applied)
    else:
        page(KNOWN, '已掌握知识', applied + [f'- {card.fields["复习"]}　{card.link()}  \n  依据：{card.fields["掌握依据"]}' for card in known])
    page(BUGS, 'Bug 与踩坑', [f'- {card.project} · {card.link()}  \n  根因：{card.fields["根因"]}' for card in bugs])
    focus = ['## 今天只学一件事', queue[0].point(True)] if queue else []
    if upgraded:
        focus = [f'[开始今日复习]({REVIEW})　·　[知识地图 {len(states)}]({kb.MAP})',
                 f'独立复述及以上 {sum(s["level"] >= 2 for s in states.values())}　·　'
                 f'业务推理及以上 {len(applied)}　·　独立迁移 {sum(s["level"] == 5 for s in states.values())}',
                 '说「开始今日复习」。首次先回想、报把握，正式作答从预测次日开始。说「查看本周学习报告」看实际进步。']
        if kb.AUDIT in pages:
            focus.append(f'[简历与三轮追问审计]({kb.AUDIT})')
        if applied:
            focus.append(f'[独立通过记录]({KNOWN})')
    elif topics:
        gaps = [name for name, t in topics.items() if study.pending(t)]
        progress = f'　·　[已验证能应用 {len(applied)}]({KNOWN})' if applied else ''
        focus = [f'[复习主题 {len(topics)}]({REVIEW})　·　技术欠账 {len(gaps)}{progress}',
                 '试试说「我有 10 分钟，拿我的项目考我，答完记进度」。']
        if gaps:
            focus.append('**优先验证**　' + '、'.join(gaps[:2]))
    links = [f'[{label}]({path})' for path, label in [
        (PROJECT, '项目时间线'), (RESUME, f'简历素材 {len(resume)}'), (BUGS, 'Bug 索引')
    ] if path in pages]
    if queue and not topics and not upgraded:
        links.append(f'[待消化清单]({REVIEW})')
    if known and not applied and not upgraded:
        links.append(f'[已掌握知识]({KNOWN})')
    if (ROOT / study.INTERVIEW).exists():
        links.insert(0, f'[项目面试]({study.INTERVIEW})')
    if (ROOT / '使用指南.md').exists():
        links.append('[使用指南](使用指南.md)')
    page(HOME, '个人成长看板', [
        *focus, '　·　'.join(links),
        f'## 最近日志 · 共 {len(days)} 天，{len(cards)} 件事，{len(projects)} 个项目',
        '　·　'.join(f'[{day}]({group[0].path})' for day, group in list(days.items())[:14]),
    ] if cards else [])
    return pages


def load_cards():
    paths = sorted((ROOT / DAILY).glob('*/*/????-??-??.md'), reverse=True)
    return [card for path in paths for card in parse(path)]


def build(check):
    cards = load_cards()
    topics = study.load(ROOT, cards)
    if check and kb.enabled(ROOT):
        from recall import check as verify
        with closing(kb.connect(ROOT, keys=True)) as db:
            db.execute('BEGIN')
            verify(db, cards)
    changes = {}
    for relative, text in render(cards, topics).items():
        path = ROOT / relative
        if path.exists():
            current = path.read_text(encoding='utf-8-sig')
            if current == text:
                continue
            if not current.startswith(MARKER):
                raise ValueError(f'目标不是生成文件，拒绝覆盖：{path}')
        changes[path] = text
    if check and changes:
        raise ValueError(f'{len(changes)} 份索引需要更新，请运行 build。')
    for path, text in changes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8') as output:
            output.write(text)
        os.replace(output.name, path)
    total = f'{len(topics)} 个主题'
    if kb.enabled(ROOT):
        with closing(kb.connect(ROOT)) as db:
            count = db.execute('SELECT COUNT(DISTINCT kid) FROM knowledge').fetchone()[0]
        total = f'{count} 个独立验证主题 · {len(topics)} 个旧主题'
    print(f'{len({c.day for c in cards})} 天 · {len(cards)} 项 · {total} · 更新 {len(changes)} 份索引')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='校验成长日志，生成可重建的 Markdown 索引。')
    commands = parser.add_subparsers(dest='command', required=True)
    today = datetime.now(ZONE).date()
    for command in ('day', 'build', 'check', 'review', 'record'):
        sub = commands.add_parser(command)
        sub.add_argument('--date', type=date.fromisoformat, default=today)
        if command == 'review':
            sub.add_argument('--minutes', type=int, default=10)
            sub.add_argument('--group', default='实践')
        if command == 'record':
            sub.add_argument('topic')
            sub.add_argument('level', type=int, choices=range(5))
            sub.add_argument('evidence')
    args = parser.parse_args()
    try:
        if args.command == 'day':
            target = ROOT / DAILY / args.date.strftime('%Y/%m/%Y-%m-%d.md')
            print(target)
            if target.exists():
                print(target.read_text(encoding='utf-8-sig'))
        elif args.command == 'review':
            if kb.enabled(ROOT):
                import recall
                recall.main(['next', '--minutes', str(args.minutes), '--group', args.group])
                raise SystemExit(0)
            topics = study.load(ROOT, load_cards())
            if args.minutes < 1:
                parser.error('复习时间应为正整数。')
            item = study.select(topics, args.date, args.minutes, args.group)
            if item:
                print(f'{item["分钟"]} 分钟\n{item["问题"]}')
            elif not topics:
                print('尚未提炼主题，可先从已有日报挑一道题。')
            else:
                print('该分组和时长内没有到期题。')
        elif args.command == 'record':
            if kb.enabled(ROOT):
                raise ValueError('独立验证已启用。旧评分仅供回顾，不能直接指定等级。请先作答。')
            if args.date > today:
                parser.error('不能预记未来的答题结果。')
            study.record(ROOT, study.load(ROOT, load_cards()), args.date, args.topic, args.level, args.evidence)
            build(False)
        else:
            build(args.command == 'check')
    except (ValueError, OSError, sqlite3.Error) as error:
        raise SystemExit(str(error))

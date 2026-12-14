import argparse
import os
import re
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from evidence import SECRET, ZONE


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
        lines.append(f'- 掌握：{self.state}　{self.link()}')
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


def render(cards):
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
        note = '> 自动索引，请在原始日志中修改。'
        if path != HOME:
            note += f'　[返回看板](../{HOME})'
        pages[path] = '\n\n'.join([MARKER, '# ' + title, note, *(lines or ['暂无记录。'])]) + '\n'

    timeline = []
    for project, group in projects.items():
        timeline.append(f'## {project}')
        timeline.extend(f'- {card.link()}　#{card.value}　#{card.state}' for card in group)
    page(PROJECT, '项目时间线', timeline)
    page(RESUME, '简历候选池', [card.resume_entry() for card in resume])
    page(REVIEW, '待消化清单', ['- ' + card.point() for card in queue])
    page(KNOWN, '已掌握知识', [f'- {card.fields["复习"]}　{card.link()}  \n  依据：{card.fields["掌握依据"]}' for card in known])
    page(BUGS, 'Bug 与踩坑', [f'- {card.project} · {card.link()}  \n  根因：{card.fields["根因"]}' for card in bugs])
    page(HOME, '个人成长看板', [
        f'[项目时间线]({PROJECT})　·　[Bug 索引]({BUGS})',
        f'**{len(days)}** 天记录，**{len(cards)}** 件事，涉及 **{len(projects)}** 个项目。',
        f'[简历素材 {len(resume)}]({RESUME})　·　[待复习 {len(queue)}]({REVIEW})　·　[已掌握 {len(known)}]({KNOWN})',
        '## 今天只学一件事', queue[0].point(True) if queue else '目前没有待复习的问题。',
        '## 最近日志', *[f'- [{day}]({group[0].path})　{len(group)} 项 · ' + '、'.join(dict.fromkeys(card.project for card in group))
                      for day, group in list(days.items())[:14]],
    ])
    return pages


def build(check):
    paths = sorted((ROOT / DAILY).glob('*/*/????-??-??.md'), reverse=True)
    cards = [card for path in paths for card in parse(path)]
    changes = {}
    for relative, text in render(cards).items():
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
    print(f'{len(paths)} 天 · {len(cards)} 项 · 更新 {len(changes)} 份索引')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='校验成长日志，生成可重建的 Markdown 索引。')
    parser.add_argument('command', choices=['build', 'check', 'day'])
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(ZONE).date())
    args = parser.parse_args()
    try:
        if args.command == 'day':
            target = ROOT / DAILY / args.date.strftime('%Y/%m/%Y-%m-%d.md')
            print(target)
            if target.exists():
                print(target.read_text(encoding='utf-8-sig'))
        else:
            build(args.command == 'check')
    except (ValueError, OSError) as error:
        raise SystemExit(str(error))

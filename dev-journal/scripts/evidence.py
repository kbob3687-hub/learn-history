import argparse
import json
import os
import re
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def journal_timezone():
    offset = os.environ.get('DEV_JOURNAL_UTC_OFFSET', '+08:00')
    match = re.fullmatch(r'([+-])([01][0-9]|2[0-3]):([0-5][0-9])', offset)
    if not match:
        raise SystemExit('DEV_JOURNAL_UTC_OFFSET 必须是 ±HH:MM，例如 +08:00。')
    sign, hours, minutes = match.groups()
    delta = timedelta(hours=int(hours), minutes=int(minutes))
    return timezone(-delta if sign == '-' else delta)


ZONE = journal_timezone()
SECRET = re.compile(
    r'(?i)-----BEGIN [^-\n]*PRIVATE KEY-----|\b(?:bearer|basic)\s+[\w+/=.-]{8,}'
    r'|(?:password|passwd|api[_-]?key|secret(?:id|key)?|token|cookie|authorization|密码|密钥)'
    r'''[\s"']*[:=：]\s*\S+|(?:sk-|gh[pousr]_|github_pat_|AKIA|AKID|AIza)[\w-]{12,}'''
    r'|://[^\s/]+:[^\s/]+@|\beyJ[\w-]+\.[\w-]+\.[\w-]+'
    r'|(?:密码|口令|密钥|secret|password|token)[\s*`"：:＝=为是]+[a-zA-Z0-9!@#$%_-]{5,}'
)


def clean(text):
    if SECRET.search(text) or SECRET.search(re.sub(r'[*`]', '', text)):
        return '〔疑似含凭据，整条隐藏〕'
    text = re.sub(r'```.*?(?:```|$)', '〔省略代码块〕', text, flags=re.S)
    text = re.sub(r'https?://\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]+|\b1[3-9]\d{9}\b', '〔已遮盖〕', text)
    text = re.sub(r'[A-Za-z0-9_+=-]{48,}', '〔长串隐藏〕', text)
    return ' '.join(text.split())


def clip(text, size):
    return text if len(text) <= size else text[:size] + '…〔截断〕'


def decoded(value):
    if isinstance(value, str) and value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def sources(start, stats):
    home = Path.home()
    codex = Path(os.environ.get('CODEX_HOME') or home / '.codex')
    for folder in ('sessions', 'archived_sessions'):
        for path in (codex / folder).rglob('*.jsonl'):
            if path.stat().st_mtime >= start:
                yield 'Codex', path.stem.removeprefix('rollout-')[-36:], path
    for folder in ('antigravity', 'antigravity-cli', 'antigravity-ide'):
        base = home / '.gemini' / folder
        for directory in (base / 'brain').glob('*/.system_generated/logs'):
            path = directory / 'transcript.jsonl'
            if not path.is_file():
                path = directory / 'transcript_full.jsonl'
            if path.is_file() and path.stat().st_mtime >= start:
                yield folder, directory.parents[1].name, path
        for db in (base / 'conversations').glob('*.db'):
            logs = base / 'brain' / db.stem / '.system_generated/logs'
            if db.stat().st_mtime >= start and not any(logs.glob('transcript*.jsonl')):
                stats['有改动但无文本的会话库（自该日起）'] += 1


def visible(row, codex, hints):
    if codex:
        data = row.get('payload') or {}
        if row.get('type') == 'session_meta':
            if data.get('cwd'):
                hints.add(data['cwd'])
            return
        if row.get('type') != 'response_item' or data.get('type') != 'message':
            return
        role = data.get('role')
        if role not in ('user', 'assistant'):
            return
        text = '\n'.join(part['text'] for part in data.get('content', [])
                         if part.get('type') in ('input_text', 'output_text') and part.get('text'))
        if text.lstrip().startswith(('# AGENTS.md instructions', '<environment_context>', '<permissions instructions>', '<skill>', '<INSTRUCTIONS>', '<turn_aborted>')):
            return
        if role == 'assistant' and data.get('phase') == 'commentary':
            role = 'progress'
    else:
        text = row.get('content') or ''
        if row.get('type') == 'USER_INPUT' and row.get('source') in ('USER_EXPLICIT', None):
            role = 'user'
            text = text.split('<ADDITIONAL_METADATA>')[0].split('<USER_REQUEST>')[-1].split('</USER_REQUEST>')[0]
        elif row.get('type') == 'PLANNER_RESPONSE':
            role = 'assistant'
            for call in row.get('tool_calls', []):
                args = call.get('args') or {}
                if isinstance(args, dict) and call.get('name') in ('read_file', 'edit_file', 'write_file', 'run_command'):
                    for key in ('Path', 'Cwd', 'WorkingDirectory'):
                        value = decoded(args.get(key))
                        if isinstance(value, str) and re.match(r'^[A-Za-z]:[\\/]', value):
                            hints.add(str(Path(value).parent if key == 'Path' else Path(value)))
                    command = decoded(args.get('CommandLine'))
                    if isinstance(command, str):
                        for match in re.finditer(r'''(?i)(?:\bcd|\bset-location|\bgit\s+-C)\s+(?:-LiteralPath\s+)?(?:"([A-Z]:[\\/][^"\n]+)"|'([A-Z]:[\\/][^'\n]+)'|([A-Z]:[\\/][^\s;&|]+))''', command):
                            hints.add(next(value for value in match.groups() if value))
        else:
            return
    if isinstance(text, str) and text.strip():
        return role, clean(text)


def read_day(path, codex, day, stats):
    hints, messages = set(), []
    with path.open('rb') as stream:
        for line in stream:
            try:
                row = json.loads(line)
                if codex and row.get('type') == 'session_meta':
                    visible(row, True, hints)
                    continue
                stamp = row.get('timestamp' if codex else 'created_at')
                moment = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                if moment.tzinfo is None:
                    raise ValueError('timezone')
                local = moment.astimezone(ZONE)
                if local.date() != day:
                    continue
                event = visible(row, codex, hints)
                if event:
                    messages.append((local.strftime('%H:%M:%S'), *event))
            except (ValueError, AttributeError, TypeError, KeyError):
                stats['跳过格式异常行'] += 1
    paths = [clean(hint) for hint in sorted(hints) if not re.search(r'(?i)[\\/](?:\.gemini|\.codex|\.agents|node_modules)[\\/]', hint)]
    return messages, paths


def scan(args):
    stats, results, seen = Counter(), [], set()
    start = datetime.combine(args.date, datetime.min.time(), ZONE).timestamp()
    for source, session, path in sources(start, stats):
        if args.session and not session.startswith(args.session):
            continue
        if session in seen:
            continue
        try:
            messages, hints = read_day(path, source == 'Codex', args.date, stats)
        except OSError:
            stats['文件不可读'] += 1
            continue
        if not messages:
            continue
        seen.add(session)
        stats[source] += 1
        item = dict(source=source, id=session, first=messages[0][0], last=messages[-1][0],
                    count=len(messages), paths=hints[:12], more_paths=len(hints[12:]))
        if args.session:
            page = messages[args.offset:args.offset + 20]
            item['messages'] = [(time, role, clip(text, 1200)) for time, role, text in page]
            if len(messages) > args.offset + 20:
                item['next_offset'] = args.offset + 20
        elif not args.counts:
            requests = [text for _, role, text in messages if role == 'user']
            replies = [text for _, role, text in messages if role == 'assistant']
            item['requests'] = [clip(text, 100) for text in requests[:2]]
            item['last_reply'] = clip(replies[-1], 160) if replies else None
        results.append(item)
    if args.session and len(results) != 1:
        raise SystemExit('会话不存在、当日不可读或前缀不唯一，请核对日期及完整 ID。')
    offset = datetime.combine(args.date, datetime.min.time(), ZONE).isoformat()[-6:]
    print(json.dumps(dict(day=str(args.date), timezone=offset, counts=dict(stats), sessions=len(results)), ensure_ascii=False))
    if not args.counts:
        for item in sorted(results, key=lambda item: item['first']):
            print(json.dumps(item, ensure_ascii=False))


def git_report(args):
    if str(args.repo).startswith('\\\\'):
        raise SystemExit('请给出本机可信项目目录。')
    path = args.repo.resolve(strict=True)
    if str(path).startswith('\\\\') or not path.is_dir():
        raise SystemExit('请给出本机可信项目目录。')
    def git(*options):
        proc = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-c',
                               'core.quotePath=false', '-C', str(path), *options], capture_output=True, timeout=30)
        if proc.returncode:
            raise SystemExit('Git 只读查询失败，请核对仓库、权限或是否已有提交。')
        return proc.stdout.decode('utf-8', 'replace').rstrip()
    print('仓库:', clean(git('rev-parse', '--show-toplevel')))
    start = datetime.combine(args.date, datetime.min.time(), ZONE)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    print('当日各分支可达提交（所有作者，按提交时间；不代表本人完成）')
    records = git('log', '--all', '--since-as-filter=' + start.isoformat(), '--until=' + end.isoformat(),
                  '--format=%h %cI %an %s', '--shortstat', '--no-ext-diff', '--no-textconv')
    for line in records.splitlines():
        if line.strip():
            print(clip(clean(line), 220))
    if args.date == datetime.now(ZONE).date():
        print('当前工作区快照（不可推断修改日期或作者；含未跟踪文件）')
        for label, options in [('文件状态', ('status', '--short', '--untracked-files=normal', '--ignore-submodules=all')),
                               ('未暂存', ('diff', '--stat')), ('已暂存', ('diff', '--cached', '--stat'))]:
            if options[0] == 'diff':
                options += ('--no-ext-diff', '--no-textconv', '--ignore-submodules=all')
            lines = git(*options).splitlines()
            if lines:
                print(label + '：')
                for line in lines[:100]:
                    print(clip(clean(line), 220))
                if len(lines) > 100:
                    print(f'另有 {len(lines) - 100} 行未显示')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='开发证据只读查询，不保存原始消息。')
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(ZONE).date())
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--counts', action='store_true')
    group.add_argument('--session')
    group.add_argument('--repo', type=Path)
    parser.add_argument('--offset', type=int, default=0)
    args = parser.parse_args()
    if args.repo:
        git_report(args)
    else:
        scan(args)

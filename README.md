# learn-history

`dev-journal` 是一个开发复盘 Skill。它把 Codex 和 Antigravity 的本地开发记录与 Git 变更整理成 Markdown，方便回顾排查过程、积累简历素材和复习技术问题。

## 用法

| 场景 | 示例 |
| --- | --- |
| 随手记 | 记下刚才这个 Bug，尤其是第一次为什么没修好 |
| 收工 | 汇总今天的双端开发记录，合并已经记过的事项 |
| 补记 | 把昨天下午的验证结果加到对应任务 |
| 复习 | 我有 10 分钟，拿一件最近的工作考我 |
| 准备简历 | 挑三条与后端岗位相关的项目经历，列出还缺的证据 |

每日日志保留背景、排查、处理、验证和证据定位。简历价值、个人参与和掌握程度独立标记。项目时间线、简历候选池、待消化清单和看板由日志重建。

全天日志从三分钟速读开始。当天主动追问的技术问题会链接到对应任务，方便接着看白话解释、项目里的做法和参考答案。待消化清单把本人追问放在同级复习项前面，简历候选池标明哪些成果能独立讲、哪些适合支撑同一个项目亮点。

## 安装

需要 Python 3.12 或更新版本。Git 用于核对项目变更。安装后可以让任一客户端直接读取本机 `dev-journal/SKILL.md`，再提出上表中的请求。

Codex 的 Windows 用户可在 clone 后运行下面的 PowerShell 命令，从用户 Skill 目录发现 `$dev-journal`。

```powershell
git clone https://github.com/kbob3687-hub/learn-history.git
$skillSource = (Resolve-Path -LiteralPath '.\learn-history\dev-journal').Path
$skillInstall = Join-Path $HOME '.agents\skills'
New-Item -ItemType Directory -Path $skillInstall -Force | Out-Null
Copy-Item -LiteralPath $skillSource -Destination $skillInstall -Recurse
```

在 Antigravity 中，可把同一个 `dev-journal` 目录加入客户端的 Skills 目录，也可在对话中直接指定 `SKILL.md` 的本地路径。两个客户端使用相同的归档配置即可共用日志。

## 本地归档

默认将档案保存到用户主目录下的 `DevJournal`。让客户端继承以下环境变量即可更改配置，推荐使用仓库之外的绝对路径。

| 环境变量 | 默认 | 用途 |
| --- | --- | --- |
| `DEV_JOURNAL_HOME` | `~/DevJournal` | 日报与索引目录 |
| `DEV_JOURNAL_UTC_OFFSET` | `+08:00` | 日志归属日期使用的固定 UTC 偏移 |
| `CODEX_HOME` | `~/.codex` | Codex 本地会话目录 |

在仓库根目录运行以下命令，可检查当天可读的会话数和日志路径，并重建索引。

```powershell
python -B -X utf8 dev-journal/scripts/evidence.py --counts
python -B -X utf8 dev-journal/scripts/journal.py day
python -B -X utf8 dev-journal/scripts/journal.py build
python -B -X utf8 dev-journal/scripts/journal.py check
```

指定过去日期时使用 `--date YYYY-MM-DD`。原始日报按[任务卡格式](dev-journal/references/card.md)维护，生成的索引可随时重建。

## 会话范围

采集器读取 Codex 的本机 JSONL 会话，以及 Antigravity 桌面端和 CLI 的可读文本记录。覆盖随客户端版本和记录是否落盘而变化。脚本只读本地来源，目录模式和详情模式的摘录会进入当前 AI 客户端的上下文。隐私要求较高的项目可只总结当前对话或提供脱敏摘要。归档文件为本地 Markdown。

## 许可证

[MIT](LICENSE)

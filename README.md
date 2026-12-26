# learn-history

**把 AI 帮你写过的代码，变成你能自己讲清楚的项目经历。**

`dev-journal` 是一个本地 Skill。收工时把开发过程和证据记下来，复习时一次只问一道题，准备面试时按项目找出你做的判断、AI 参与的部分和经得起追问的结果。

只需 Python 3.12+ 标准库。支持当前对话、Codex 和 Antigravity 本地记录，按需用 Git 核实改动。没有服务、数据库、定时任务或额外模型调用配置。

## 试一次

在支持 Skill 的客户端里说下面任意一句。

| 想做的事 | 可以直接说 |
| --- | --- |
| 记一个坑 | 只记刚才这个 Bug，尤其是第一次为什么没修好 |
| 收工 | 今天收工了，合并重复记录，挑一件值得回头学的事 |
| 整理旧库 | 提炼我过去一个月的日报，按共同原理合并，保留原文 |
| 复习 | 我有 5 分钟，从我的项目里出一道题，先别给答案，答完记进度 |
| 查漏 | 最近哪些关键判断主要是 AI 做的？我怎么验证自己会不会？ |
| 面试 | 按我做过的项目模拟面试，每次追问一个问题 |

例如，相册切换时显示了上一张图，搜索框又出现上一次的结果。两件事可以合成一道题。

> 你先搜红色，再搜蓝色。蓝色的结果先到，红色的结果后到。页面该显示哪一批？怎样稳定复现这个顺序？

先听你回答，再结合两份原记录追问。只听讲和跳过不会升级。有实际作答且要求记录时，按表现安排 1、3、7、14 或 30 天后复习。下次主动练习时优先选到期题。

## 安装

克隆仓库后，将 `dev-journal` 目录放进客户端的 Skills 目录，也可以直接指定本地 `dev-journal/SKILL.md` 试用。

```sh
git clone https://github.com/kbob3687-hub/learn-history.git
```

Codex 首次安装可在 Windows PowerShell 运行

```powershell
$skills = Join-Path $HOME '.agents\skills'
New-Item -ItemType Directory -Path $skills -Force | Out-Null
Copy-Item -LiteralPath '.\learn-history\dev-journal' -Destination $skills -Recurse
```

macOS 或 Linux 可运行

```sh
mkdir -p ~/.agents/skills
cp -R learn-history/dev-journal ~/.agents/skills/
```

已有同名 Skill 时先保留自己的改动。Antigravity 可使用同一份 Skill。两个客户端使用相同的归档目录即可共享记录。

## 数据放在哪里

默认使用 `~/DevJournal`。客户端可继承 `DEV_JOURNAL_HOME` 自定义档案目录，建议放在代码仓库之外。`DEV_JOURNAL_UTC_OFFSET` 控制日期边界（默认 `+08:00`）。`CODEX_HOME` 默认为 `~/.codex`。

平时看 `00-个人成长看板.md` 就够了。原始日报保存在 `01-每日日志`。Skill 按需维护一份项目面试档案和一份主题清单，同一主题可以关联多个项目。复习进度单独追加，不覆盖日报。备份时请保留整个档案目录。

旧用户可以直接升级，让 Skill “提炼旧日报”。AI 负责判断哪些经历值得合并，脚本负责校验、排期和重建索引。仅执行 `build` 不会改写日报或自动生成新的知识结论。详见 [记录格式](dev-journal/references/card.md) 和 [提炼与复习](dev-journal/references/practice.md)。

<details>
<summary>命令行检查与开发测试</summary>

在仓库根目录运行

```sh
python -B -X utf8 dev-journal/scripts/evidence.py --counts
python -B -X utf8 dev-journal/scripts/journal.py day
python -B -X utf8 dev-journal/scripts/journal.py build
python -B -X utf8 dev-journal/scripts/journal.py check
python -B -X utf8 dev-journal/scripts/journal.py review --minutes 5
python -B -X utf8 -m unittest discover -s tests
```

按日期采集时使用 `--date YYYY-MM-DD`。测试用临时目录和虚构数据。

</details>

## 隐私与范围

采集器只读本地可见文本和 Git 信息，覆盖范围受客户端版本及历史是否落盘影响。选中的摘录会进入当前 AI 客户端上下文，脱敏检查无法识别所有敏感内容。敏感项目可指定“只用当前对话”或提供脱敏摘要。本地档案是明文，请勿提交到公开仓库。

[MIT 许可证](LICENSE)

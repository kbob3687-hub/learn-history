# learn-history

**把 AI 帮你写过的代码，变成你能自己讲清楚的项目经历。**

`dev-journal` 是一个本地 Skill。收工时保留排查和决策证据，隔天预测，再用一道变式题检验。项目已经交付与本人能够独立解释分别记录。

只需 Python 3.12+ 标准库（含 SQLite）。支持当前对话、Codex 和 Antigravity 本地记录，按需用 Git 核实改动。不用启动服务、配置模型密钥或定时任务。AI 负责提炼及按证据评阅，脚本负责版本、隔离、计分和调度。

## 试一次

在支持 Skill 的客户端里说下面任意一句。

| 想做的事 | 可以直接说 |
| --- | --- |
| 记一个坑 | 只记刚才这个 Bug，尤其是第一次为什么没修好 |
| 收工 | 今天收工了，合并重复记录，挑一件值得回头学的事 |
| 整理旧库 | 提炼我过去一个月的日报，按共同原理合并，保留原文 |
| 复习 | 开始今日复习，我有 15 分钟 |
| 查漏 | 检查我的知识盲区 |
| 面试 | 用一个实际项目模拟面试，每次追问一个问题 |
| 求职 | 检查哪些内容可以写入简历，指出夸大个人贡献的地方 |
| 项目 | 检查我是否真正理解了某个项目，先看现状 |
| 周报 | 查看本周学习报告 |

例如，相册切换时显示了上一张图，搜索框又出现上一次的结果。两件事可以合成一道题。

> 你先搜红色，再搜蓝色。蓝色的结果先到，红色的结果后到。页面该显示哪一批？怎样稳定复现这个顺序？

### 平时只做三步

1. 今天说“收工”。从真实工作中选最多五个重点，保存原理、链路、取舍、证据和分工。没有证据就保持待验证。
2. 次日说“开始今日复习”。先看一个场景，在心里回想，发一个下次独立通过的概率。不知道可以跳过。
3. 此后再说“开始今日复习”。换题验证，答完再按之前确定的四个判断点评。失败后可先要一点提示。复习默认每天最多 5 项、25 分钟，任务少时提早结束。面试为主动选择的三轮专练。

能力从 L0 待验、L1 辅助后理解、L2 独立复述、L3 业务推理、L4 边界与替代方案，到 L5 陌生场景独立设计。Q1–Q3 是题型。通过线为 75/100，前两个关键项必须完整。预测即使是 100% 也不会升一级。评分只能根据实际作答，区分独立、提示和看过答案，允许降级。

### 判断依据

延迟后只给情境，参考[延迟学习判断研究](https://pubmed.ncbi.nlm.nih.gov/1495399/)。先尝试再反馈，参考[提取练习研究](https://pubmed.ncbi.nlm.nih.gov/16507066/)。把独立表现与辅助表现分开，对应[最近发展区](https://home.fau.edu/musgrove/web/vygotsky1978.pdf#page=24)。具体间隔和分数门槛是产品默认值，未在你的项目上做效度验证。

只有无提示的延迟预测和对应同层独立作答进入校准。令 p 为预测概率，y 为独立通过 1 或失败 0。均值偏差取平均 p−y，分箱校准误差按样本数加权组内绝对差，Brier 取平均 (p−y)²。区分能力取 ≥70% 组与其余组的通过率差。[校准与区分是不同问题](https://vuorre.com/bibliography/files/7NK7WAEM/vuorre-and-metcalfe_2021_measures-of-relative-metacognitive-accur.pdf)，[Brier 同时受多种因素影响](https://scikit-learn.org/stable/modules/calibration)。总样本少于 20 组时只报计数，单箱少于 5 不报该箱通过率。这是保守显示规则，不保证统计显著性。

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

平时看 `00-个人成长看板.md`，独立答题从对话进入。`01-每日日志` 保留原文。`04-学习与复习/知识地图.md` 和 `03-简历素材/面试审计.md` 用于练后回顾。每个知识点具有稳定 ID，新增证据或标准按版本保存，历史作答绑定出题时版本。

`04-学习与复习/独立验证.sqlite3` 内分别存放知识版本、题面和练习记录。`评分库.sqlite3` 仅存按 ID、版本和题型关联的参考要点与提示。出题命令不打开评分库。正在复习时不要预读原文、知识地图或项目面试稿。关闭写入后备份整个档案，两份库需要一起恢复。

旧用户替换 Skill 后说“按新版提炼旧日报”。保留原主题 JSON、旧评分 JSONL 和日报，旧等级不会折算成独立成绩。启用后 `journal.py review` 接入盲测，`record` 不再接受手填等级。仅执行 `build` 不会改写日报或生成新的知识结论。详见 [日志格式](dev-journal/references/card.md)、[知识记录](dev-journal/references/knowledge.md) 和 [独立验证](dev-journal/references/practice.md)。

<details>
<summary>命令行检查与开发测试</summary>

在仓库根目录运行

```sh
python -B -X utf8 dev-journal/scripts/evidence.py --counts
python -B -X utf8 dev-journal/scripts/journal.py day
python -B -X utf8 dev-journal/scripts/journal.py build
python -B -X utf8 dev-journal/scripts/journal.py check
python -B -X utf8 dev-journal/scripts/recall.py plan
python -B -X utf8 dev-journal/scripts/recall.py next --minutes 5 --preview
python -B -X utf8 dev-journal/scripts/recall.py stats
python -B -X utf8 dev-journal/scripts/recall.py week
python -B -X utf8 -m unittest discover -s tests
```

按日期采集时使用 `--date YYYY-MM-DD`。测试用临时目录和虚构数据。

</details>

## 隐私与范围

采集器只读本地可见文本和 Git 信息，覆盖范围受客户端版本及历史是否落盘影响。选中的摘录会进入当前 AI 客户端上下文，脱敏检查无法识别所有敏感内容。敏感项目可指定“只用当前对话”或提供脱敏摘要。验证记录含经脱敏的实际回答、定位、计时和评语，本地明文请勿公开。命令检查评分来源与题目绑定，无法证明作答者没看过资料。要独立测试建议开新对话，只读当前题。

[MIT 许可证](LICENSE)

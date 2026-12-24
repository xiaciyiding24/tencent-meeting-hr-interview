# 腾讯会议 HR 面试 · Tencent Meeting HR Interview

<a id="top"></a>

![封面：腾讯会议 HR 面试 — 七阶段招聘面试流程](assets/cover.png)

> **中文** · 腾讯会议 HR 面试：简历筛选 → 约面 → 会议预约 → 岗位命题 → 多面试官评分 → 加权报告 → 结果通知，七阶段全流程
>
> **English** · Tencent Meeting HR interviews in seven stages: resume screening, scheduling, auto-booking, role-specific questions, multi-interviewer scoring, weighted reports, notifications

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/tencent-meeting-hr-interview/releases/latest/download/tencent-meeting-hr-interview.zip) · [All 29 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**中文** · [⚡ 30 秒上手](#quickstart) · [English ↓](#english) · [完整说明 ↓](#docs) · [下载 ZIP](https://github.com/xiaciyiding24/tencent-meeting-hr-interview/releases/latest/download/tencent-meeting-hr-interview.zip)

<a id="quickstart"></a>
## ⚡ 30 秒上手 · 30-second quickstart

**让 Agent 自己装（推荐）**：把仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），然后直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/tencent-meeting-hr-interview 。请先读 SKILL.md 并安装依赖，运行 `scripts/interview_state.py detect` 看看当前环境。然后用 `scripts/resume_matcher.py` 把一份 Java 后端简历和 JD 做匹配度评估，给我四维得分、A–D 分级和是否推荐面试。

**Install with your agent** — send the repo URL to a `SKILL.md`-compatible agent and say:

> Install this skill: https://github.com/xiaciyiding24/tencent-meeting-hr-interview . Read SKILL.md, install its dependencies, and run `scripts/interview_state.py detect` to check the environment. Then use `scripts/resume_matcher.py` to screen a Java backend resume against the JD and show me the four-dimension scores, the A–D grade and the interview recommendation.

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/tencent-meeting-hr-interview/releases/latest/download/tencent-meeting-hr-interview.zip) [![All_29_Skills](https://img.shields.io/badge/All_29_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/tencent-meeting-hr-interview/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

**手动安装**：下载仓库或 Release ZIP 后，在仓库根目录执行（示例输入为 `resume.txt`、`jd.txt`）：

```bash
# 一条命令安装（推荐，自动识别 SKILL.md）/ one-command install via skills CLI
npx skills@latest add xiaciyiding24/tencent-meeting-hr-interview
# 或者 / or clone the repo
git clone https://github.com/xiaciyiding24/tencent-meeting-hr-interview.git
cd tencent-meeting-hr-interview
python -m pip install -r requirements.txt

python scripts/interview_state.py detect
python scripts/resume_matcher.py match --resume resume.txt --jd jd.txt --name 张三 --position Java后端
```

**环境 / Requires**：Python 3 + pip · `requirements.txt` 含 `python-docx`、`openpyxl`（核心：Word 报告 / Excel）与 `reportlab`、`python-pptx`（可选：PDF / PPT），缺可选包只跳过对应格式 · `.ics` 与腾讯会议 API 仅用标准库，无需 `icalendar` / `requests` · 环境变量可以后配：内置发信需要 `EMAIL_SMTP_HOST` + `EMAIL_USER` + `EMAIL_PASSWORD`（缺则把正文存文件、手动发送）；腾讯会议 API 与腾讯云 ASR 为可选，缺省分别降级为手动会议号 / 链接与面试官手动录入。

**完整说明 / Docs ↓** [English](#english) · [七个阶段](#docs) · [回到顶部 / Top ↑](#top)

---

<a id="docs"></a>
## 七个阶段，从简历到结果通知

**当前版本 v2.1.0。** 把一次招聘从简历筛选到面试结果通知串成一条按需触发的工作流：Phase 0 为可选前置，Phase 1–6 依次推进；每场面试的状态与产物持久化在 `./interviews/<interview-id>/`，支持多轮面试与候选人横向对比。简历提炼、出题、评分判断与报告撰写由 Agent 完成；Skill 负责编排确定性脚本（匹配度计算、加权评分、邮件、腾讯会议 REST API、`.ics`、Word 与多格式导出、候选人对比）。

| 阶段 | 它做什么 | 主要产出 |
|---|---|---|
| **Phase 0 · 简历筛选**（可选前置） | JD + 多份简历 → 技能 / 经验 / 领域 / 亮点四维匹配度（0–100）→ A–D 分级 + 推荐；`match` 单份，`rank` 批量排序并落盘 | `screening.json`、批量排序表 |
| **Phase 1 · 面试日历** | HR 录入候选人、岗位 JD、面试官与时间段，整理为候选人档案、面试官清单和面试日历（默认 60 分钟，形式可选视频 / 现场 / 电话） | `candidate-profile.json`、`interviewers.json`、`interview-calendar.json` |
| **Phase 2 · 通知与会议预定** | 腾讯会议三路径：企业版 API 自动建会 / 手动会议号 / 手动链接；生成候选人、面试官、HR 三份差异化邮件、`.ics` 邀请和提醒计划，预览确认后发送 | `meeting.json`、`notification.json`、`interview-invite.ics`、`reminders.json` |
| **Phase 3 · 面试题目生成** | 题库优先：按岗位、级别、维度检索复用已有题目；再按 JD + 简历定制，缺口补题并自动入库；HR 可增删改 | `questions.json`、`question-bank.json` |
| **Phase 4 · 面试实时评估** | 前置合规确认后采集回答（腾讯云 ASR 转录或面试官手动录入）；多面试官独立打分；分歧检测、共识聚合（默认 mean，可选 median） | `scoring.json`（ASR 时另存 `transcript.txt`） |
| **Phase 5 · 面试分析报告** | 按岗位级别加权 → 4 级 verdict → 硬否决门 → 标注分歧；生成报告并发 HR；可另导 PDF / Excel / PPT | `assessment.json`、`report.md`、`report.docx`、`exports/` |
| **Phase 6 · 面试结果通知** | 录用入职 / 不录用感谢 / 进入下一轮三种模板；预览确认后发候选人，抄送 HR | `result-notification.json` |
| **跨阶段 · 候选人横向对比** | 聚合同岗位候选人的 `screening.json` + `assessment.json` → 按加权得分排名、维度领袖、建议推进名单与分歧标记 | `comparison.json`、可选 Markdown / Excel |

## 评分体系

四个维度均为 1–5 分，维度得分是该维度所有题目（含追问）的算术平均；岗位级别由 Phase 1 录入，未指定时默认 **中级**，决定权重表。展示时四舍五入到 1 位，最终 verdict 使用未四舍五入的原始均分。

| 维度 | 初级 | 中级 | 高级 |
|---|---:|---:|---:|
| 专业技能 / 技术能力 | 35% | 35% | 30% |
| 沟通表达能力 | 25% | 20% | 20% |
| 问题解决 / 逻辑思维 | 25% | 30% | 30% |
| 文化匹配度 | 15% | 15% | 20% |

**4 级 Verdict**：`Strong Hire` 4.0–5.0（强烈推荐录用）· `Lean Hire` 3.5–3.9（倾向录用）· `Lean Pass` 2.5–3.4（倾向不录用）· `Strong Pass` 1.0–2.4（不推荐录用）。

**硬否决门（先于阈值检查，按顺序）**：
1. **诚信问题**：`integrity_flag` 为真 → 强制 `Strong Pass` 并标记。
2. **双维度低分**：文化匹配 ≤ 2 且 专业技能 ≤ 2 → 强制 `Strong Pass`。
3. **单维度极低**：任一维度均分 ≤ 1.0 → verdict 上限为 `Lean Pass`。

**多面试官与多轮**：同一轮多名面试官独立打分，默认按 mean 聚合（`--multi-mode mean|median`）；题目极差 ≥ 1.0 提示分歧、≥ 1.5 强制标记 `disputed`，提醒 HR 人工复核或开共识会。多轮可选简单平均（默认）、轮次权重聚合或「任一轮诚信否决 → 最终 `Strong Pass`」。评分标准、1–5 分锚点与示例见 [references/scoring-rubric.md](references/scoring-rubric.md)。

## 环境与配置

**没有环境变量是启动整个流程的硬前提**，每类凭证缺失都会走降级路径。如果要直接对外发信，下面邮件三变量是必需凭证。

| 能力（`capabilities` 键） | 变量 / 安装 | 用于 | 缺失时 |
|---|---|---|---|
| 邮件 `email` | `EMAIL_SMTP_HOST`、`EMAIL_USER`、`EMAIL_PASSWORD`（邮箱授权码，不是登录密码） | Phase 2/5/6 对外发送 | 把邮件正文保存成文件，提示手动发送 |
| 腾讯会议企业版 API `tm_api` | `TENCENT_MEETING_APP_ID`、`TENCENT_MEETING_SDK_ID`，以及 `TENCENT_MEETING_SECRET_ID` + `TENCENT_MEETING_SECRET_KEY`（旧变量 `TENCENT_MEETING_SECRET` 仍兼容） | Phase 2 路径 A 自动建会 | 改用路径 B：手动会议号 / 入会链接 |
| 腾讯云 ASR `tencent_asr` | `TENCENTCLOUD_SECRETID`、`TENCENTCLOUD_SECRETKEY`、`TENCENT_ASR_APPID` | Phase 4 转录主路径（仍需合规确认） | 面试官手动录入回答要点 |
| 核心 Python 依赖 `py_deps` | `python-docx`、`openpyxl` | Word 报告、Excel 导出 / 对比 | Word 降级为 Markdown；跳过 Excel |
| 可选导出 `py_extras` | `reportlab`、`python-pptx` | Phase 5 的 PDF / PPT 导出 | 跳过对应格式，不阻塞其他阶段 |

`EMAIL_IMAP_HOST` 仅收信需要；本 Skill 默认不读邮件，不计入能力判定。`.ics` 由本地脚本用纯标准库生成，腾讯会议 API 用标准库 `urllib`，**不需要** `icalendar` 或 `requests`。

配置示例（都是占位符，请换成自己的值；不要把真实凭证写进仓库）：

```bash
export EMAIL_SMTP_HOST="smtp.example.com"
export EMAIL_USER="hr@example.com"
export EMAIL_PASSWORD="<mailbox-app-password>"
export TENCENT_MEETING_APP_ID="<app-id>"
export TENCENT_MEETING_SDK_ID="<sdk-id>"
export TENCENT_MEETING_SECRET_ID="<secret-id>"
export TENCENT_MEETING_SECRET_KEY="<secret-key>"
export TENCENTCLOUD_SECRETID="<secret-id>"
export TENCENTCLOUD_SECRETKEY="<secret-key>"
export TENCENT_ASR_APPID="<asr-app-id>"
```

```bash
python scripts/interview_state.py detect          # 人类可读
python scripts/interview_state.py detect --json   # 结构化能力矩阵
```

探测结果写入 `interview-state.json` 的 `capabilities`；后续阶段直接读取，不再重复探测。完整降级决策树与各邮箱配置见 [references/detection.md](references/detection.md)。

## 用法与常用命令

直接用自然语言触发对应阶段；Agent 会读取 / 更新 `./interviews/<interview-id>/interview-state.json` 并路由。例如：

- “帮我筛简历，这岗位收了 20 份，JD 在 jd.txt” · “对比这几个候选人，出排名表”
- “帮我安排张三的 Java 后端中级面试，7月22日14:00-15:00”
- “发面试通知给候选人和面试官，腾讯会议号 123-456-789”
- “根据 JD 和简历出面试题，先从题库里复用”
- “开始面试评分，王技术给 4 分，李 HR 给 3 分”
- “出面试分析报告发给 HR，并导出 PDF 和 Excel”
- “给候选人发录用通知，入职日期 8月1日”

不经过 Agent 时，也可以直接运行脚本：

```bash
python scripts/interview_state.py init --dir ./interviews --name 张三 --email zhangsan@example.com --role Java后端 --level 中级

python scripts/resume_matcher.py match --resume resume.txt --jd jd.txt --name 张三 --position Java后端
python scripts/resume_matcher.py rank --resume-dir ./resumes --jd jd.txt --position Java后端 --out-dir ./interviews

python scripts/interview_scoring.py ./interviews/<interview-id> --level 中级
python scripts/export_reports.py ./interviews/<interview-id> --format all

python scripts/candidate_compare.py --interviews-dir ./interviews --position Java后端 --format all
python scripts/check_interview_reminders.py --interviews-dir ./interviews --dry-run

python scripts/question_bank.py search --position Java后端 --dimension professional
```

`export_reports.py --format` 支持 `docx / pdf / xlsx / pptx / all`；`candidate_compare.py --format` 支持 `json / md / xlsx / all`（默认 `json`）。提醒脚本需要按小时调度（cron / Task Scheduler）才会自动发送提醒；先用 `--dry-run` 检查到期项。完整参数、各阶段 schema 与人工确认流程见 [SKILL.md](SKILL.md) 及 [references/](references/)。

## 产出与导出

运行时数据全部在仓库工作目录下：

```text
interviews/<interview-id>/        # 每场面试的状态、输入摘要与产物
  interview-state.json            # 阶段状态机 + 能力矩阵
  candidate-profile.json / interviewers.json / interview-calendar.json
  screening.json · meeting.json · notification.json · interview-invite.ics · reminders.json
  questions.json · scoring.json · transcript.txt · assessment.json
  report.md · report.docx · report-dispatch.json · result-notification.json · exports/
comparisons/<position>-<timestamp>/comparison.json · comparison.md · comparison.xlsx
question-bank.json                # 可复用全局题库（运行时生成）
```

- Phase 5 默认输出 Markdown + Word。`export_reports.py` 从 `assessment.json` 另导 PDF（reportlab）、Excel（openpyxl）、PPT（python-pptx）；缺依赖只跳过对应格式。
- 候选人对比默认输出 `comparison.json`；`--format md` / `xlsx` / `all` 另导 Markdown / Excel（需 openpyxl）。
- 所有对外邮件在发送前必须预览确认；发送回执写到 `notification.json`、`report-dispatch.json` 与 `result-notification.json`。

## 合规与边界

- **录音转录合规**：Phase 4 启动 ASR 前必须确认已征得候选人同意，建议在 Phase 2 通知里预告“本次面试将录音转写用于评估”。降级为手动录入时无需合规确认。
- **候选人数据**：简历、评分与报告默认只写本地 `./interviews/`，但使用腾讯云 ASR 会把音频上传到腾讯云，使用腾讯会议 API 会向腾讯会议创建会议，邮件会经 SMTP 服务商发送；敏感岗位请评估是否使用或改为手动录入。
- **对外发送不可撤销**：Phase 2/5/6 发邮件前强制预览确认。录用通知具有要约性质，薪酬、入职日期等关键条款需 HR 复核。
- **评分仅作辅助**：verdict 与得分只作内部参考，不能替代 HR / 面试官的最终决定。模型评分可能有偏差；关键岗位建议多面试官独立打分并人工复核分歧题。
- **输入限制**：`resume_matcher.py` 读取文本简历（批量模式支持 `.txt` / `.md`）；PDF 简历请先转成文本。匹配度来自内置技能词典与规则，不等同于对候选人真实能力的判定。
- **能力降级**：没装 `python-docx` 时 Word 报告降级为 Markdown；没装 `openpyxl` 跳过 Excel；没装 `reportlab` / `python-pptx` 跳过 PDF / PPT。无邮件凭证时只生成邮件正文文件，由 HR 手动发送。

## 仓库结构

```text
tencent-meeting-hr-interview/
├── SKILL.md                  # 主编排器：阶段路由、规则与脚本清单
├── references/               # 13 份流程与参考文档：阶段指南、评分标准、邮件与腾讯会议 API
├── scripts/                  # 11 个确定性脚本：匹配、评分、邮件、ICS、导出、对比、提醒、题库、状态
├── tests/                    # pytest 用例
├── requirements.txt          # Python 依赖
├── gitignore_rules.txt       # 打包 / 上传排除规则
└── README.md
```

`interviews/`、`comparisons/` 与 `question-bank.json` 是运行期产物，初始仓库里没有。完整阶段指南见 [SKILL.md](SKILL.md)；评分细则见 [references/scoring-rubric.md](references/scoring-rubric.md)；能力探测与降级决策树见 [references/detection.md](references/detection.md)。测试：`python -m pytest tests -q`（用例在 `tests/`）。

## 版本记录

- **v2.1.0** — 能力探测与脚本实际口径对齐（`tm_api`、`docx` / `openpyxl`、`py_extras`）；新增 `interview_state.py detect`、`phase-0` / `skipped` 状态、提醒脚本 `--json`、`resume_matcher.py rank --out-dir` 批量落盘；文档统一七阶段与题库优先口径，并补充多格式导出说明。
- **v2.0.0** — 新增 Phase 0 简历筛选与 JD 匹配度、多面试官协作、候选人横向对比、面试题库复用。
- **v1.3.0** — 新增 `export_reports.py` 多格式导出（PDF / Excel / PPT），Word 报告支持表格。
- **v1.0.0** — 初版六阶段流程。

<a id="english"></a>
## English

**Tencent Meeting HR Interview is an agent skill that takes a hiring interview from resume to result notice.** It is a [SKILL.md](SKILL.md) playbook for a compatible agent plus deterministic helper scripts. The agent handles extraction, question drafting, scoring judgement and report writing; the scripts handle resume matching, weighted scoring, email, calendar files, Tencent Meeting booking and exports. This is version 2.1.0.

### Who it is for

- **HR teams and hiring managers** who run structured interviews over Tencent Meeting and want one repeatable path for scheduling, invitations, questions, assessment and outcome messages.
- **Recruiters screening in volume** who need an explainable four-dimension match of many resumes against one job description.
- **Interview panels** that want each interviewer to score independently and see disagreement instead of hiding it inside one average.
- **Small teams without an applicant-tracking system**: each interview is a folder of JSON, Markdown and Office files under `./interviews/`, so the workflow is local and inspectable.
- **Agents and skill builders** looking for an operational, phase-based workflow; start with [SKILL.md](SKILL.md) and its [references](references/).
- **Teams that want an evidence trail**: every phase writes inspectable JSON, Markdown and Office artefacts, so question coverage, scores and outcomes can be reviewed afterwards.

### What it does

Seven stages can be triggered independently, with Phase 0 as an optional front door and a cross-stage comparison at the end.

1. **Phase 0 — resume screening (optional).** Match resumes to the JD on skills (50%), experience (20%), domain (20%) and highlights (10%); the weights are configurable. A 0–100 score maps to grade A (≥85), B (70–84), C (55–69) or D (<55). `resume_matcher.py match` handles one resume and `rank` handles a batch, writing `screening.json`.
2. **Phase 1 — interview calendar.** Turn candidate details, JD, interviewers and availability into `candidate-profile.json`, `interviewers.json` and `interview-calendar.json`. The default duration is 60 minutes; video, onsite and phone formats are available.
3. **Phase 2 — notices and meeting booking.** Book a Tencent Meeting through the enterprise API, or use a manually supplied meeting number or link. Draft three different HTML emails (candidate, interviewers, HR), a standard-library `.ics` invite and a reminder plan. `check_interview_reminders.py` supports the 24 h and 1 h reminders and the 15-minute missing-candidate escalation to HR.
4. **Phase 3 — role-based questions.** Search the reusable question bank first by position, level and dimension; customise questions to the JD and resume; add new questions to the bank for gaps; write `questions.json` after HR review.
5. **Phase 4 — live assessment with multiple interviewers.** After recording consent, collect answers through Tencent Cloud ASR or manual interviewer entry. Score each question on a 1–5 scale and let interviewers score independently. A range spread ≥1.0 raises a disagreement hint; spread ≥1.5 force-marks the question `disputed`. Scores aggregate with mean (default) or median.
6. **Phase 5 — analysis report.** Compute the weighted score, verdict and veto gates; write `assessment.json`, `report.md` and `report.docx`; and send the report to HR after preview. `export_reports.py` can additionally export PDF, Excel and PowerPoint from `assessment.json`.
7. **Phase 6 — outcome notice.** Generate acceptance, rejection or next-round email templates, preview them, then send to the candidate with HR copied, recording the receipt in `result-notification.json`.

Each interview has its own folder and state machine (`interview-state.json`). Phases move through `pending`, `in_progress`, `done` and `skipped`; a capability snapshot records whether email, the Tencent Meeting API, ASR and the Python extras are available, so the next stage can pick the primary path or a fallback without re-probing. Outbound actions are staged: the agent shows a preview and waits for the user's confirmation. The playbook routes ambiguous requests by asking which phase is intended, or continues from the saved `current_phase`. Helper CLIs cover state updates, scoring, exports, candidate comparison, the question bank and reminder polling, so a workflow can be resumed from disk in a later session.

**Scoring.** Four 1–5 dimensions are weighted by role level: professional skill 35/35/30%, communication 25/20/20%, problem solving 25/30/30%, and culture fit 15/15/20% for entry/mid/senior level (mid is the default). The weighted score maps to **Strong Hire** (4.0+), **Lean Hire** (3.5+), **Lean Pass** (2.5+) or **Strong Pass**. Veto gates run before thresholds: an integrity flag forces Strong Pass; culture fit ≤2 together with professional skill ≤2 forces Strong Pass; any dimension average ≤1.0 caps the verdict at Lean Pass. Multi-round aggregation supports simple average, weighted rounds or round-veto. The cross-stage **candidate comparison** ranks applicants for one position from screening and assessment data, identifies dimension leaders, flags disputed candidates, recommends a shortlist and exports JSON plus optional Markdown or Excel. The scoring rules are applied by `interview_scoring.py`; the full 1–5 anchors and examples are in the [scoring rubric](references/scoring-rubric.md).

### Quick start

Requires Python 3 and pip. From the repository root:

```bash
git clone https://github.com/xiaciyiding24/tencent-meeting-hr-interview.git
cd tencent-meeting-hr-interview
python -m pip install -r requirements.txt
python scripts/interview_state.py detect
python scripts/resume_matcher.py match --resume resume.txt --jd jd.txt --name ZhangSan --position "Java Backend"
```

`requirements.txt` installs `python-docx` and `openpyxl` for core Word/Excel output, plus the optional `reportlab` and `python-pptx` for PDF/PowerPoint export. `.ics` invites and the Tencent Meeting API helper use the standard library only — no `icalendar` or `requests` is needed. Then give the agent a task in natural language, for example: “Screen this Java backend resume against the JD and show the four-dimension scores, grade and interview recommendation.” The Chinese quickstart above has a matching install prompt.

After the first commands, `screening.json` is written with the match score, grade, recommendation and missing skills. A typical run continues: collect candidate and interviewer details, book a meeting or enter a manual number, generate questions, record scores from each interviewer, export the report, then prepare the outcome email. The [SKILL.md](SKILL.md) playbook documents the per-phase inputs, schemas and exit conditions; the command block in the Chinese section shows the other helper scripts. To try the full workflow, give the agent the candidate name, email and role, interviewer names and emails, a time window and the JD, then ask it to arrange the interview. It creates the per-interview folder, shows each outgoing email for confirmation and pauses at the human decision points.

### Configuration and data boundaries

**No credential is needed to install the skill or start the workflow.** Set only what you use:

- **Email** — `EMAIL_SMTP_HOST`, `EMAIL_USER` and `EMAIL_PASSWORD` (an app password or mailbox authorization code, not your login password) are required for built-in sending in Phases 2, 5 and 6. Without them, the skill writes message bodies to files for manual sending. `EMAIL_IMAP_HOST` is only for receiving mail and is not checked.
- **Tencent Meeting enterprise API (optional)** — `TENCENT_MEETING_APP_ID`, `TENCENT_MEETING_SDK_ID`, and either `TENCENT_MEETING_SECRET_ID` + `TENCENT_MEETING_SECRET_KEY` or the legacy `TENCENT_MEETING_SECRET`. Without it, use the manual meeting-number or link path.
- **Tencent Cloud ASR (optional)** — `TENCENTCLOUD_SECRETID`, `TENCENTCLOUD_SECRETKEY` and `TENCENT_ASR_APPID`. Without it, interviewers enter answer notes manually.
- **Capacity check** — run `python scripts/interview_state.py detect --json` to inspect `py_deps`, `py_extras`, `email`, `tm_api` and `tencent_asr`. Never add real credentials to the README or commit them to the repository.

Interview state is written under `./interviews/<interview-id>/` as JSON, Markdown and Office files; comparisons go to `./comparisons/<position>-<timestamp>/`; the optional shared question bank is `question-bank.json`. Data leaves the machine only when sending an email, creating a meeting through the Tencent Meeting API, or uploading audio to Tencent Cloud ASR. Outbound emails require a preview confirmation, and ASR requires confirming that the candidate agreed to recording. Candidate resumes and assessments are personal data: store and share them accordingly. Every phase has a documented fallback, so a first trial can stay local: notifications and reports are written as files until sending credentials are supplied. For sensitive roles, prefer manual answer entry so that audio is not sent to Tencent Cloud ASR.

### Limitations

- Scores, verdicts and generated reports are internal decision support, not hiring decisions. The final decision belongs to HR or the interviewers. Model judgement can be wrong or biased; use the rubric anchors, calibrate scoring, and review disagreements rather than treating a score as fact.
- Email is irreversible after sending. An offer email can have legal weight, so HR must check compensation, start date and other terms before sending.
- `resume_matcher.py` reads text resumes; the batch mode accepts `.txt` and `.md`. Convert PDF resumes to text first, and expect keyword/rule-based matching rather than a verified judgement of ability.
- Without optional packages, formats degrade: no `python-docx` means Markdown instead of Word; no `openpyxl` skips Excel; no `reportlab` or `python-pptx` skips PDF or PowerPoint. Missing email or API credentials also fall back as described above.
- The skill is a workflow and file layer, not an applicant-tracking system, job board or interview-recording platform. Its test suite is in `tests/`; run `python -m pytest tests -q` to check your environment.
- Interview files are plain JSON, Markdown and Office documents on disk. The skill does not encrypt them or enforce access control; protect the working directory and follow your organisation's retention rules for candidate data.
- Rubric weights, thresholds and veto rules are the shipped defaults. Check them against your own hiring policy before using them in a live process; this README describes the skill, not legal or compliance advice.

---



## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的 `references/`；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 回到顶部 / Back to top</a></sub></p>

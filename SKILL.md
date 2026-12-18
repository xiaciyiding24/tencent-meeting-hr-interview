---
name: tencent-meeting-hr-interview
display_name: 腾讯会议 HR 面试
display_name_en: Tencent Meeting HR Interview
description_zh: "腾讯会议辅助 HR 招聘面试全流程技能，七个阶段：简历筛选与 JD 匹配度、面试日历安排、通知与会议自动预定、按岗位生成面试题、多面试官协作采集打分、分析报告与结果通知，并支持多候选人横向对比。"
description_en: "HR interview assistant on Tencent Meeting across seven stages: resume screening with JD matching, interview calendar arrangement, notifications with auto-booking, per-role question generation, multi-interviewer collaborative scoring, analysis reports and outcome notifications, plus multi-candidate comparison."
description: >
  腾讯会议辅助 HR 招聘面试全流程技能，覆盖简历筛选与 JD 匹配度（Phase 0）、
  面试日历安排（Phase 1）、面试通知与腾讯会议自动预定（Phase 2）、
  按岗位要求与简历生成面试题目（Phase 3，题库优先复用）、面试过程采集答案并多维度打分
  （Phase 4，支持多面试官协作与分歧检测）、面试分析报告生成与发送（Phase 5）、
  录用/不录用/进入下一轮结果通知（Phase 6），以及多候选人横向对比（跨阶段）。
  状态持久化在 ./interviews/<interview-id>/，支持跨阶段衔接与多轮面试。
  智能提取/题目生成/评分判断/报告撰写由 agent 本身完成，skill 负责编排工具调用
  （邮件、腾讯会议 REST API、腾讯云 ASR、icalendar 生成、python-docx、匹配度引擎、题库、对比引擎）。
  Triggers include: HR面试安排、面试日历、面试通知、腾讯会议预定、生成面试题目、
  面试评估打分、候选人评分、面试分析报告、录用通知、面试结果通知、
  多维度评分、简历匹配题目、面试官通知、候选人邮件、面试流程、
  面试轮次安排、不录用感谢信、进入下一轮、offer邮件、
  面试实时评估、面试转录评分、面试报告导出、面试 PPT、
  简历筛选、JD匹配度、批量评估候选人、多候选人对比、横向PK、候选人排名、
  多面试官打分、面试官协作、评分分歧、面试题库、题目复用。
  Use when 用户提到 HR 面试流程、需要安排面试日历、发面试通知、预定腾讯会议、
  生成面试题目、面试中给候选人打分、出面试分析报告、发录用/不录用/下一轮通知、
  导出面试报告（Word/PDF/Excel/PPT）、批量筛选简历、对比多个候选人、
  多面试官协作评分、或检索复用面试题库。
version: 2.1.0
tags: [HR面试, 腾讯会议, 面试评估, 多维度打分, 面试报告, 录用通知, 候选人管理,
       Word导出, PDF导出, Excel导出, PPT导出, 简历筛选, JD匹配度,
       多候选人对比, 多面试官协作, 面试题库]
auto_trigger:
  keywords: [HR面试, 面试安排, 面试日历, 面试通知, 腾讯会议预定, 预定会议,
    面试题目, 出面试题, 面试评估, 面试打分, 候选人评分, 面试报告, 面试分析报告,
    录用通知, offer邮件, 不录用感谢信, 拒绝信, 进入下一轮, 二面通知,
    面试流程, 面试轮次, 简历筛选, 筛简历, JD匹配度, 批量评估候选人,
    多候选人对比, 横向PK, 候选人排名, 候选人看板, 多面试官打分, 面试官协作,
    评分分歧, 面试题库, 题目复用, 面试提醒, 面试未到, 面试报告导出, 面试PPT]
examples_zh:
  - "帮我筛简历，这岗位收了20份，JD 在 jd.txt"
  - "帮我安排张三的 Java 后端中级面试，邮箱 zhangsan@example.com，7月22日14:00-15:00"
  - "发面试通知给候选人和面试官，腾讯会议号 123-456-789"
  - "根据JD和简历出面试题，先从题库里复用"
  - "开始面试评分，王技术给4分，李HR给3分"
  - "出面试分析报告发给HR，并导出 PDF 和 Excel"
  - "对比这几个候选人，出排名表和建议推进名单"
examples_en:
  - "Screen these 20 resumes for this role against the JD"
  - "Schedule Zhang San's mid-level Java backend interview for Jul 22, 14:00-15:00"
  - "Send the interview invite to the candidate and interviewers"
  - "Generate interview questions from the JD and resume, reusing the question bank"
  - "Start scoring the interview with two interviewers"
  - "Produce the interview report for HR and export it as PDF and Excel"
  - "Compare these candidates and rank them"
license: MIT
author: "Skill of Me"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, WebFetch
---

# 腾讯会议辅助 HR 面试全流程

把一次招聘从"简历筛选"到"面试结果通知"的全流程串起来。**七个阶段**按需触发（Phase 0 为可选前置），状态持久化在 `./interviews/<interview-id>/`，支持跨阶段衔接与多轮面试。

智能提取/题目生成/评分判断/报告撰写由 agent 本身完成；skill 负责编排确定性工具调用（邮件、腾讯会议 REST API、腾讯云 ASR、.ics 生成、python-docx、匹配度引擎、题库、对比引擎）。

## 阶段总览

| Phase | 名称 | 触发示例 | 主要产出 |
|---|---|---|---|
| **Phase 0** | 简历筛选与 JD 匹配度（可选前置） | "帮我筛简历"、"这岗位收了20份简历" | `screening.json` + 批量排序表 |
| **Phase 1** | 面试日历安排 | "帮我安排张三的Java面试" | `candidate-profile.json` + `interviewers.json` + `interview-calendar.json` |
| **Phase 2** | 面试通知与会议预定 | "发面试通知给候选人和面试官" | `meeting.json` + `notification.json` + `interview-invite.ics` + `reminders.json` |
| **Phase 3** | 面试题目生成（题库优先） | "根据JD和简历出面试题" | `questions.json` |
| **Phase 4** | 面试实时评估（多面试官协作） | "开始面试评分"、"记录候选人回答" | `scoring.json`（+ `transcript.txt`） |
| **Phase 5** | 面试分析报告 | "出面试分析报告发HR" | `assessment.json` + `report.md` + `report.docx` |
| **Phase 6** | 面试结果通知 | "给候选人发录用通知"、"发不录用感谢信" | `result-notification.json` |
| **跨阶段** | 多候选人横向对比 | "对比这几个候选人"、"出候选人排名表" | `comparison.json` + 可选 Excel/Markdown |

## Step 1: 检测运行环境与凭证

**唯一探测入口**：

```bash
python scripts/interview_state.py detect          # 人类可读
python scripts/interview_state.py detect --json   # 结构化
```

得到五项能力矩阵（写入 `interview-state.json` 的 `capabilities`）：

| 能力键 | 判定条件 | 就绪用途 |
|---|---|---|
| `py_deps` | `docx` + `openpyxl` 可导入 | Phase 5 Word 报告、跨阶段 Excel 对比表 |
| `py_extras` | `reportlab` + `pptx` 可导入 | Phase 5 PDF/PPT 导出（可选） |
| `email` | `EMAIL_SMTP_HOST` + `EMAIL_USER` + `EMAIL_PASSWORD` | Phase 2/5/6 对外发送 |
| `tm_api` | `TENCENT_MEETING_APP_ID` + `SDK_ID` + (`SECRET_ID`+`SECRET_KEY` \| 旧变量 `SECRET`) | Phase 2 路径 A 自动建会 |
| `tencent_asr` | `TENCENTCLOUD_SECRETID` + `SECRETKEY` + `TENCENT_ASR_APPID` | Phase 4 主路径 ASR 转录 |

**状态码处理**：任一缺失 → 按 `references/detection.md` 的安装命令与凭证配置引导用户补齐。**每个阶段都有降级路径，凭证不全不阻塞**。能力矩阵只探测一次，后续阶段直接读取。详细决策树见 `references/detection.md`。

## Step 2: 识别当前阶段并加载面试上下文

根据用户请求路由到七个阶段之一（或跨阶段对比）：

| 用户请求 | 路由到 |
|---|---|
| 批量筛选简历、评估候选人匹配度 | **Phase 0: 简历筛选与 JD 匹配度** |
| 安排面试日历、录入候选人信息 | **Phase 1: 面试日历安排** |
| 发面试通知、预定腾讯会议 | **Phase 2: 面试通知与会议预定** |
| 生成面试题目、出面试问题 | **Phase 3: 面试题目生成**（题库优先） |
| 面试进行中打分、实时评估 | **Phase 4: 面试实时评估**（多面试官协作） |
| 生成面试报告、出评估报告 | **Phase 5: 面试分析报告** |
| 发录用/不录用/下一轮通知 | **Phase 6: 面试结果通知** |
| 多候选人横向对比、排名 | **跨阶段: 候选人横向对比** |

**歧义默认**：无法判断时询问用户当前阶段；若已存在面试目录，默认读 `interview-state.json` 的 `current_phase` 推进到下一阶段。

**面试上下文**：每场面试用 `./interviews/<interview-id>/` 持久化（interview-id 由用户指定或从"候选人姓名-岗位" slugify 生成）。目录含 `interview-state.json`（状态机）与各阶段产出文件。首次进入某面试时创建目录并初始化 `interview-state.json`。

### 全局默认参数表

| 参数 | 默认值 | 说明 |
|---|---|---|
| `interview-id` | 从"候选人名-岗位"slugify | 用户可显式指定 |
| 面试时长 | 60 分钟 | 可在 Phase 1 覆盖 |
| 面试形式 | 视频（腾讯会议） | 可选 视频/现场/电话 |
| 评分量表 | 1-5 分 | 每维度附 Green/Yellow/Red 锚点 |
| 评分维度数 | 4 | 专业技能/沟通表达/问题解决/文化匹配 |
| 岗位级别 | 中级 | 影响维度权重，可选 初级/中级/高级 |
| verdict 判定 | 4 级 | Strong Hire/Lean Hire/Lean Pass/Strong Pass |
| 报告格式（Phase 5） | markdown + word | 可另导出 pdf/xlsx/pptx |
| 腾讯会议入口 | 手动会议号（路径B） | API 凭证齐全时走路径A自动建会 |
| 答案采集模式（Phase 4） | 混合 | ASR 凭证齐全+合规确认走转录，否则手动录入 |
| 提醒提前量 | 24h、1h | 面试前 24 小时 + 1 小时 |
| 未到升级阈值 | 面试开始后 15 分钟 | 候选人未入会则升级通知 HR |
| 发送渠道 | 邮件 | 默认仅邮件（HR+候选人邮箱已知） |
| 发送前预览确认 | 强制开启 | 对外发送不可撤销 |
| 提醒轮询频率 | 每小时整点 | 配合 cron / Task Scheduler 定时任务 |
| 匹配度权重（Phase 0） | 技能50%+经验20%+领域20%+亮点10% | `--weights 0.5,0.2,0.2,0.1` 可调 |
| 匹配度分级（Phase 0） | A(≥85)/B(70-84)/C(55-69)/D(<55) | 推荐：A/B 面试，C 待定，D 淘汰 |
| 多面试官聚合模式（Phase 4/5） | mean（平均） | 可选 mean/median；旧格式评分自动忽略 |
| 分歧检测阈值（Phase 4） | 极差≥1.5 强制 / ≥1.0 提示 | 超阈值标记 disputed，建议共识会议 |
| 面试题库（Phase 3） | 开启（题库文件不存在时退回纯生成） | `question-bank.json` 全局复用 |

## Step 3: 执行目标阶段工作流

路由到对应阶段后，按其 reference 文件执行。每个阶段的输入/产出/工作流/退出条件/降级路径详见对应文件：

- **Phase 0 简历筛选与 JD 匹配度** -> `references/phase-0-screening.md`
  JD + 多份简历(目录批量) -> `resume_matcher.py` 四维匹配(技能/经验/领域/亮点) -> 0-100 匹配度 + 分级 + 推荐 -> 排序表 -> HR 决定哪些进入 Phase 1 -> 写 `screening.json`

- **Phase 1 面试日历安排** -> `references/phase-1-calendar.md`
  HR 提供岗位JD+候选人(姓名/邮箱/简历)+面试官(姓名/邮箱)+候选时间段 -> 结构化整理 -> 写 `candidate-profile.json` + `interviewers.json` + `interview-calendar.json`

- **Phase 2 面试通知与会议预定** -> `references/phase-2-notification.md`
  腾讯会议入口三路径(API建会/手动会议号/手动链接) -> 生成面试通知(时间/岗位/面试官/腾讯会议入口/准备事项) -> 预览确认 -> 邮件发送 HR+面试官+候选人(三份差异化) -> 附 .ics 日历 -> 写 `meeting.json` + `notification.json` + `interview-invite.ics` + `reminders.json`

- **Phase 3 面试题目生成** -> `references/phase-3-questions.md` + `references/question-bank.md`
  岗位JD + 候选人简历 -> **先查题库**(按 position+level+dimension 检索复用) -> 按简历定制(替换项目名等占位符) -> 缺口补充(agent 生成新题自动入库) -> HR 可增删改 -> 写 `questions.json`

- **Phase 4 面试实时评估** -> `references/phase-4-assessment.md`
  **前置合规确认**（已征得候选人录音同意）-> 混合采集(ASR转录 或 面试官手动录入) -> **多面试官独立打分** -> 分歧检测(极差≥1.0提示/≥1.5强制) -> 共识聚合(mean/median) -> 实时累计四维度 -> 写 `scoring.json`

- **Phase 5 面试分析报告** -> `references/phase-5-report.md`
  从 `scoring.json` 按岗位级别加权（多面试官格式自动聚合）-> 4 级 verdict + 硬否决门 + 分歧标注 -> 生成 `assessment.json` + `report.md` + `report.docx` -> 预览确认 -> 邮件发送 HR -> 写 `report-dispatch.json`

- **Phase 6 面试结果通知** -> `references/phase-6-result.md`
  HR 选择 录用入职/不录用感谢/进入下一轮 -> 生成对应邮件模板 -> 预览确认 -> 邮件发送候选人(抄送HR) -> 写 `result-notification.json`

- **跨阶段：多候选人横向对比** -> `references/candidate-comparison.md`
  扫描 `./interviews/*/` 聚合 screening + assessment -> 按 weighted_score 排名 -> 维度领袖 + 建议推进名单 + 分歧标记 -> 输出 `comparison.json` + 可选 Excel/Markdown

**执行原则**：
1. 每阶段开始前读 `interview-state.json` 的 `capabilities`，按能力矩阵走主路径或降级路径
2. 对外发送动作（Phase 2/5/6）必须先预览确认
3. 涉及录音转录（Phase 4 主路径）必须先做合规确认
4. 评分结论（Phase 4/5）仅作辅助参考，提示人工最终确认录用决策

## Step 4: 阶段间交接与持久化

每阶段完成后：
1. 产出文件写入 `./interviews/<interview-id>/` 对应位置
2. 更新 `interview-state.json`：
   ```bash
   python scripts/interview_state.py update --dir ./interviews/<interview-id> \
     --phase phase-4 --status done --outputs scoring.json
   ```
   ```json
   {
     "interview_id": "zhangsan-java-backend",
     "candidate": {"name": "张三", "email": "zhangsan@example.com", "role": "Java后端", "level": "中级"},
     "capabilities": {"py_deps": true, "py_extras": true, "email": true, "tm_api": false, "tencent_asr": false},
     "current_phase": "phase-5",
     "phases": {
       "phase-0": {"status": "skipped", "completed_at": "...", "outputs": []},
       "phase-1": {"status": "done", "completed_at": "...", "outputs": ["candidate-profile.json", "interviewers.json", "interview-calendar.json"]},
       "phase-2": {"status": "done", "outputs": ["meeting.json", "notification.json", "interview-invite.ics", "reminders.json"]},
       "phase-3": {"status": "done", "outputs": ["questions.json"]},
       "phase-4": {"status": "done", "outputs": ["scoring.json"]},
       "phase-5": {"status": "in_progress"},
       "phase-6": {"status": "pending"}
     },
     "round": 1,
     "updated_at": "..."
   }
   ```
   阶段状态：`pending` / `in_progress` / `done` / `skipped`。`done` 与 `skipped` 均推进 `current_phase` 到下一阶段（`skipped` = 有意跳过，如未做简历筛选直接进面试）。
3. 提示用户下一阶段入口（如 Phase 4 完成后提示"可进入 Phase 5 生成面试分析报告，或直接说'出面试报告'"）

**提醒轮询**（独立于七阶段）：扫描所有面试的 `reminders.json`，对到期项通过邮件提醒相关人（面试前 24h+1h 提醒候选人+面试官；面试开始 15min 后候选人未到则升级通知 HR）。配合定时任务定期运行，详见 `references/phase-2-notification.md` 第 2.7-2.8 节。

```bash
python scripts/check_interview_reminders.py --interviews-dir ./interviews
```

实现：`scripts/check_interview_reminders.py`（`--dry-run`/`--board`/`--now`/`--check-reminders`/`--json`）。

## Step 5: 结构化输出

每次执行后输出（编号固定）：

1. **当前阶段与面试ID**：`Phase X - <interview-id>`，能力矩阵状态（主路径/降级）
2. **本次执行摘要**：做了什么、关键结果（如"生成 12 道面试题覆盖 4 维度"、"候选人综合得分 3.8，verdict=Lean Hire"）
3. **产出文件清单**：路径 + 用途
4. **发送/操作回执**：成功 N 条、失败 N 条及原因（对外动作必填）
5. **下一阶段建议**：可推进到哪个阶段、入口提示词
6. **待用户决策项**：需用户确认/补充的内容（如缺失的面试官邮箱、题目调整确认、录用决策）

---

## 合规与风险提示

- **录音转录合规**：Phase 4 启动 ASR 前必须确认已征得候选人同意，建议在 Phase 2 通知中预先告知"本次面试将录音转写用于评估"。降级为手动录入时无需合规确认。
- **候选人数据保护**：简历/评分报告属个人信息，仅存本地 `./interviews/`，不上传第三方。腾讯云 ASR 会上传音频，敏感岗位评估是否使用私有化部署或降级手动录入。
- **对外发送不可撤销**：Phase 2/5/6 的邮件发送不可撤销，发送前强制预览确认。
- **评分仅作辅助**：Phase 4/5 的评分与 verdict 仅作内部参考，最终录用决策由 HR/面试官人工确认；模型评分有偏差风险，关键岗位需多面试官交叉验证。
- **录用通知效力**：Phase 6 的录用通知邮件具有要约性质，发送前需 HR 确认薪酬/入职日期等关键条款，建议 HR 复核后发送。

## 工具脚本清单

确定性操作（API 调用、邮件发送、文件生成、加权计算）已由 `scripts/` 下的脚本实现，agent 编排时**优先调用脚本**而非手写临时代码：

| 脚本 | 功能 | CLI 示例 | 对应阶段 |
|---|---|---|---|
| `scripts/tm_meeting.py` | 腾讯会议 REST API：鉴权头（`build_headers`）、创建会议、查询会议 | `python scripts/tm_meeting.py create --subject "张三-Java面试" --start 2026-07-22T14:00 --duration 60` | Phase 2 |
| `scripts/interview_mailer.py` | HTML 邮件发送（`send_html_mail`，附件/抄送，Outlook 587 STARTTLS 特例），无凭证降级 `save_mail_to_file` | `python scripts/interview_mailer.py --to a@b.com --subject 测试 --html-file body.html [--attach x.pdf] [--cc c@d.com] [--save-only]` | Phase 2/5/6 |
| `scripts/interview_ics.py` | 纯标准库生成 .ics 日历邀请（`build_interview_ics`，VCALENDAR+VEVENT+双 VALARM -24h/-1h） | `python scripts/interview_ics.py --summary "张三-Java面试" --start 2026-07-22T14:00 --duration 60 --organizer hr@company.com --attendee z@example.com --out interview-invite.ics` | Phase 2 |
| `scripts/interview_state.py` | `interview-state.json` 状态机：detect/init/status/update + 能力矩阵读写 | `python scripts/interview_state.py detect --json`；`init --dir ./interviews --name 张三 --email z@x.com --role Java后端 --level 中级` | 全阶段 |
| `scripts/interview_scoring.py` | 评分引擎：权重表/verdict/否决门/多轮聚合 + 多面试官聚合与分歧检测，输出 `assessment.json` | `python scripts/interview_scoring.py ./interviews/<interview-id> [--level 中级] [--mode simple_avg] [--multi-mode mean] [--weights 0.6,0.4]` | Phase 4/5 |
| `scripts/report_docx.py` | Markdown 报告转 Word（`build_report_docx`，python-docx 缺失时降级写 .md） | `python scripts/report_docx.py --md report.md --candidate 张三 --position Java后端 --out report.docx` | Phase 5 |
| `scripts/export_reports.py` | 多格式报告导出（assessment.json → Word/PDF/Excel/PPT） | `python scripts/export_reports.py ./interviews/<id> [--format docx\|pdf\|xlsx\|pptx\|all] [--demo]` | Phase 5 |
| `scripts/check_interview_reminders.py` | 提醒轮询：扫描所有面试的 `reminders.json`，到期项发邮件提醒 | `python scripts/check_interview_reminders.py --interviews-dir ./interviews [--dry-run] [--board] [--now <ISO>] [--json]` | 独立（配合 Phase 2 提醒计划） |
| `scripts/resume_matcher.py` | 简历-JD 匹配度引擎：技能/经验/领域/亮点四维匹配 + 分级 + 推荐 | `python scripts/resume_matcher.py match --resume r.txt --jd j.txt --name 张三 --position Java后端`；批量：`rank --resume-dir ./resumes --jd j.txt --out-dir ./interviews` | Phase 0 |
| `scripts/question_bank.py` | 面试题库管理：CRUD + 按 position/level/dimension 检索 + 批量导入 | `python scripts/question_bank.py search --position Java后端 --dimension professional`；`add`/`import-from-questions`/`stats`/`export`/`bump-usage` | Phase 3 |
| `scripts/candidate_compare.py` | 多候选人横向对比：聚合 screening+assessment，排名 + 维度领袖 + 建议推进 | `python scripts/candidate_compare.py --interviews-dir ./interviews --position Java后端 [--format all]` | 跨阶段 |

脚本均有 `tests/` 下的 pytest 用例覆盖（**共 243 个用例**），运行：`python -m pytest tests -q`。

## 进阶：跨 Skill 联动

本 Skill 可与 `tencent-meeting-CRM`（或 `crm-sales-support`）Skill 配合使用，用其 `infer_customer.py` 对 `transcript.txt` 做 DISC 人格推断：

| 场景 | 使用方式 | 说明 |
|---|---|---|
| Phase 4 候选人行为分析 | OCR/CRM Skill 的 `infer_customer.py` 对 transcript.txt 做 DISC 人格推断 | 面试官可参考候选人的沟通风格（支配/影响/稳健/谨慎）调整提问策略 |
| Phase 5 报告增强 | DISC 结果嵌入 Phase 5 报告 | "文化匹配度"维度增加行为风格参考 |

本 Skill 的 `transcript.txt` 格式（`[HH:MM:SS] 说话人(原文): 内容`）与该脚本兼容（按 `说话人: 内容` 前缀拆分角色），可直接传入分析。

> 若目标 Skill 未安装，跳过本联动，不影响主流程。

## Reference Files

- `references/detection.md` - 五类能力探测、能力矩阵、降级决策树、按平台安装命令
- `references/phase-0-screening.md` - 简历筛选与 JD 匹配度：四维匹配算法、分级阈值、批量排序与落盘、CLI
- `references/phase-1-calendar.md` - 面试日历安排：HR 输入结构化、候选人档案/面试官清单/日历 schema、状态机命令
- `references/phase-2-notification.md` - 面试通知与会议预定：腾讯会议三路径、三份差异化邮件模板、.ics 生成、提醒轮询与定时任务
- `references/phase-3-questions.md` - 面试题目生成：题库优先流程、四维度题目框架、按 JD+简历定制、HR 调整流程、questions.json schema
- `references/question-bank.md` - 面试题库管理：题库 schema、CRUD、检索规则、与 Phase 3 衔接
- `references/phase-4-assessment.md` - 面试实时评估：采集模式决策树、逐题评分流程、多面试官协作、实时累计、scoring.json schema
- `references/phase-5-report.md` - 面试分析报告：加权计算、verdict 判定、硬否决门、python-docx 模板、多格式导出、发送流程
- `references/phase-6-result.md` - 面试结果通知：录用/不录用/下一轮三种邮件模板、发送流程
- `references/candidate-comparison.md` - 多候选人横向对比：聚合 screening+assessment、排序规则、维度领袖、建议推进
- `references/scoring-rubric.md` - 多维度评分标准：4 维度权重表(按岗位级别)、1-5 分锚点、4 级 verdict 阈值、硬否决门
- `references/email-and-calendar.md` - 邮件 SMTP + .ics 生成：邮箱配置表、send_html_mail、build_interview_ics
- `references/tencent-meeting-api.md` - 腾讯会议 REST API：鉴权头、创建会议、查询会议、签名算法

# Phase 2: 面试通知与会议预定

## 目标

根据 Phase 1 的候选人档案、面试官清单、面试日历，预定腾讯会议，生成面试通知（时间/岗位/面试官/腾讯会议入口/准备事项），通过邮件发送给 HR、面试官、候选人（三份差异化内容），附 .ics 日历邀请。

## 输入

- `candidate-profile.json`（候选人信息、岗位）
- `interviewers.json`（HR + 面试官邮箱）
- `interview-calendar.json`（确认的面试时间）
- 能力矩阵：EMAIL_AUTH_OK / TM_API_OK
- 腾讯会议入口（三路径之一，见 2.1）

## 产出

- `./interviews/<interview-id>/meeting.json` -- 会议信息
- `./interviews/<interview-id>/notification.json` -- 发送记录与回执
- `./interviews/<interview-id>/interview-invite.ics` -- 日历邀请附件
- `./interviews/<interview-id>/notification-preview.html` -- 通知正文预览（留档）
- 更新 `interview-state.json` 的 `phase-2` 完成时间戳

## 工作流

### 2.1 确定腾讯会议入口（三路径，按可用性降级）

#### 路径 A：腾讯会议 REST API 自动建会

检测 `TM_API_OK`。齐全时调 `create_interview_meeting(subject, start_dt, duration_minutes)`（见 `tencent-meeting-api.md` 第 2 节）：
- subject = `{候选人姓名}-{岗位}面试`
- start_dt = `interview-calendar.json.confirmed_slot.start`
- duration_minutes = `interview-calendar.json.duration_minutes`

返回的 `meeting_code` 与 `join_url` 写入 `meeting.json`，`entry_source = "api"`，建议开启 `auto_record`（便于 Phase 4 转录）。API 失败则降级路径 B。

#### 路径 B：HR 提供会议号/链接（默认）

HR 在启动 Phase 2 时给出腾讯会议号（如 `123-456-789`）或入会链接（`meeting.tencent.com/dm/xxx`）。`meeting.json` 记录 `entry_source = "manual"`。

#### 路径 C：两者皆无

提示 HR 二选一。**默认引导路径 B**（API 需企业认证门槛）。提示语：

> 请提供腾讯会议入口（二选一）：
> 1. 会议号，如 123-456-789
> 2. 入会链接，如 https://meeting.tencent.com/dm/xxxxxx
> 若你有腾讯会议企业版 API 凭证（TENCENT_MEETING_APP_ID 等），可配置后让我自动创建会议。

### 2.2 准备面试准备事项

agent 根据 `candidate-profile.json` 的岗位与 `resume_summary`，结合 JD，生成候选人面试准备事项建议，例如：
- "请准备自我介绍（3 分钟内）"
- "请准备 1-2 个最能体现技术深度的项目案例"
- "可复习 Spring IOC/AOP 原理、MySQL 索引优化、Redis 持久化"
- "如有代码分享需求，可提前准备屏幕共享"

写入 `meeting.json` 的 `candidate_prep` 字段。HR 可修改。

### 2.3 生成三份差异化通知

通知正文必须包含四要素（用户原始要求）：开会时间、讨论内容（岗位面试）、参会人员、腾讯会议入口。但发送对象不同，内容差异化：

| 收件人 | 主题 | 正文侧重 | 附件 |
|---|---|---|---|
| 候选人 | `【面试通知】{公司} {岗位} - {日期}` | 完整通知（时间/岗位/面试官/腾讯会议入口/准备事项/HR联系方式） | interview-invite.ics |
| 面试官 | `【面试安排】{候选人} {岗位}面试 - {日期}` | 候选人简历摘要、面试重点、评估表入口提示、腾讯会议入口 | interview-invite.ics + resume.txt |
| HR | `【面试已安排】{候选人} {岗位} - {日期}` | 安排确认回执、面试官与候选人清单、腾讯会议入口 | interview-invite.ics |

agent 用 `email-and-calendar.md` 第 3 节 HTML 模板（候选人版）生成正文，面试官版与 HR 版基于同一模板调整内容。三份预览存为 `notification-preview.html`。

### 2.4 生成 .ics 日历邀请

调 `build_interview_ics(interview)`（见 `email-and-calendar.md` 第 4 节）：
- summary = `{候选人姓名} - {岗位名称} 面试`
- start = `confirmed_slot.start`
- duration_minutes = `interview-calendar.json.duration_minutes`
- organizer = HR 邮箱
- attendees = 候选人邮箱 + 面试官邮箱列表
- location = `腾讯会议 {会议号}` 或现场地址
- description = 岗位、轮次、面试官、准备事项、腾讯会议入口
- VALARM: 提前 24h + 1h 两个提醒

输出 `interview-invite.ics`。

### 2.5 发送前预览确认（强制）

> **合规要求**：对外发送不可撤销。发送前必须向用户展示完整预览并等待确认。

预览内容：
- 三份通知的收件人列表（候选人/面试官/HR 各几个人）
- 三份通知正文（HTML 渲染或纯文本摘要）
- 腾讯会议入口
- .ics 附件
- 预计发送时间

用户确认"发送"后才执行。用户可要求修改后重新预览。

### 2.6 执行发送

调 `send_html_mail(to_addrs, subject, html_body, attachments, cc)`（见 `email-and-calendar.md` 第 2 节）：
- 候选人版：to=[候选人邮箱], cc=[HR邮箱], attachments=[interview-invite.ics]
- 面试官版：to=[面试官邮箱列表], cc=[HR邮箱], attachments=[interview-invite.ics, resume.txt]
- HR 版：to=[HR邮箱], attachments=[interview-invite.ics]

每条发送记录写入 `notification.json` 的 `dispatches` 数组。

### 2.7 生成提醒计划（reminders.json）

为 `--check-reminders` 轮询生成提醒计划：

```json
{
  "interview_id": "zhangsan-java-backend",
  "interview_start": "2026-07-22T14:00:00+08:00",
  "reminders": [
    {
      "type": "candidate_remind_24h",
      "to_email": "zhangsan@example.com",
      "remind_at": "2026-07-21T14:00:00+08:00",
      "content": "面试提醒：明天 14:00 您与 {公司} 的 {岗位} 面试，腾讯会议号 {会议号}",
      "fired": [],
      "status": "open"
    },
    {
      "type": "interviewer_remind_24h",
      "to_email": ["wangtech@company.com"],
      "remind_at": "2026-07-21T14:00:00+08:00",
      "content": "面试提醒：明天 14:00 您将面试 {候选人}（{岗位}），简历见附件",
      "fired": [],
      "status": "open"
    },
    {
      "type": "candidate_remind_1h",
      "to_email": "zhangsan@example.com",
      "remind_at": "2026-07-22T13:00:00+08:00",
      "content": "面试提醒：1 小时后开始，请准备入会，腾讯会议号 {会议号}",
      "fired": [],
      "status": "open"
    },
    {
      "type": "interviewer_remind_1h",
      "to_email": ["wangtech@company.com"],
      "remind_at": "2026-07-22T13:00:00+08:00",
      "content": "面试提醒：1 小时后您将面试 {候选人}",
      "fired": [],
      "status": "open"
    },
    {
      "type": "noshow_check",
      "to_email": "hr@company.com",
      "remind_at": "2026-07-22T14:15:00+08:00",
      "content": "未到检查：{候选人} 面试已开始 15 分钟，请确认是否已入会，若未到请联系候选人 {手机}",
      "fired": [],
      "status": "open"
    }
  ],
  "updated_at": "..."
}
```

`scripts/check_interview_reminders.py` 扫描此文件，到点发送邮件。支持 `--dry-run`（仅打印不发送）、`--board`（只读看板）、`--check-reminders`（显式执行检查）、`--now`（覆盖当前时间用于测试）、`--json`（结构化输出，便于程序读取）。配置定时任务（cron/Task Scheduler）定期运行，见第 2.8 节。

**schema 说明**：
- `to_email` 支持 str 或 list：候选人/HR 提醒为 str，面试官提醒可为 list（多面试官同时提醒）
- 脚本写回时可能附加 `last_attempt` 字段，记录最近一次投递结果：`{"at": <ISO时间>, "status": "sent"|"failed"|"skipped", "error": <失败原因>}` 或 `{"at": ..., "status": "skipped", "reason": <跳过原因>}`

### 2.8 定时任务配置

#### Linux/macOS (cron)

```bash
# 每小时整点扫描一次（覆盖 24h 与 1h 两档提醒，无需额外每天 09:00 的条目）
0 * * * * cd /path/to/skill && python3 scripts/check_interview_reminders.py --interviews-dir ./interviews >> ./interviews/reminders.log 2>&1
```

#### Windows (Task Scheduler)

```powershell
# 每小时运行一次（Windows 建议用 python3；若不在 PATH 则改用 py -3）
schtasks /create /tn "HRInterviewReminders" /tr "python3 C:\path\to\check_interview_reminders.py --interviews-dir C:\path\to\interviews" /sc hourly /st 09:00 /f
```

> `st 09:00` 表示首次触发时间，之后每小时重复。若只需每天一次，把 `/sc hourly` 改为 `/sc daily`。

## 退出条件（进入 Phase 3 的前置）

- [ ] `meeting.json` 的 `join_url` 与 `meeting_code` 非空
- [ ] `notification.json` 的 `dispatches` 至少有 1 条 `status=sent`
- [ ] 候选人至少有一个渠道发送成功（或失败已记录并提示 HR 补发）
- [ ] `interview-invite.ics` 已生成
- [ ] `reminders.json` 已生成

## meeting.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "meeting_code": "123-456-789",
  "join_url": "https://meeting.tencent.com/dm/xxx",
  "meeting_id": "...",
  "start_time": "2026-07-22T14:00:00+08:00",
  "duration_minutes": 60,
  "entry_source": "manual",
  "auto_record": false,
  "candidate_prep": ["请准备自我介绍（3分钟内）", "请准备1-2个项目案例", "可复习Spring IOC/AOP原理"],
  "created_at": "2026-07-21T10:30:00+08:00"
}
```

## notification.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "dispatches": [
    {"recipient_type": "candidate", "channel": "email", "to": "zhangsan@example.com", "cc": "hr@company.com", "subject": "【面试通知】...", "status": "sent", "sent_at": "..."},
    {"recipient_type": "interviewer", "channel": "email", "to": "wangtech@company.com", "cc": "hr@company.com", "subject": "【面试安排】...", "status": "sent", "sent_at": "..."},
    {"recipient_type": "hr", "channel": "email", "to": "hr@company.com", "subject": "【面试已安排】...", "status": "sent", "sent_at": "..."}
  ],
  "failures": [],
  "sent_at": "2026-07-21T10:35:00+08:00"
}
```

## 降级路径

- 无邮件凭证：生成三份通知正文存为 `notification-preview.html`，提示 HR 手动复制发送；.ics 与 reminders.json 仍生成
- 腾讯会议 API 建会失败：降级路径 B（要求 HR 提供会议号/链接）
- 面试官邮箱缺失：提示 HR 补充；缺失的面试官不发送，记录到 `failures`
- .ics 生成失败（无 icalendar）：跳过附件，邮件仍发送，提示候选人手动添加日历

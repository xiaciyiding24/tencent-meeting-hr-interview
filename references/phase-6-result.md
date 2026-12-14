# Phase 6: 面试结果通知

## 目标

HR 选择面试结果（录用入职 / 不录用感谢 / 进入下一轮），skill 生成对应邮件模板，预览确认后发送给候选人（抄送 HR）。

## 输入

- `candidate-profile.json`（候选人姓名、邮箱、岗位）
- `interviewers.json`（HR 邮箱，抄送）
- `report.md` / `report-dispatch.json`（verdict，参考但不强制绑定）
- `interview-calendar.json`（轮次信息，下一轮通知需）
- 能力矩阵：EMAIL_AUTH_OK

## 产出

- `./interviews/<interview-id>/result-notification.json` -- 发送记录
- 更新 `interview-state.json` 的 `phase-6` 完成时间戳 + `final_result` 字段

## 工作流

### 6.1 HR 选择结果类型

HR 通过对话选择：

| HR 输入 | 结果类型 | 路由 |
|---|---|---|
| "录用" / "发offer" / "安排入职" | 录用入职 | 6.2a |
| "不录用" / "感谢信" / "拒绝" | 不录用感谢 | 6.2b |
| "下一轮" / "进入二面" / "再安排一轮" | 进入下一轮 | 6.2c |

**verdict 参考**（不强制绑定，HR 最终决策）：
- Strong Hire / Lean Hire -> 默认建议"录用入职"，HR 可改
- Lean Pass -> 默认建议"不录用感谢"，HR 可改
- Strong Pass -> 默认建议"不录用感谢"，HR 可改
- 多轮流程中 -> 可选"进入下一轮"

skill 根据 verdict 给出建议但由 HR 确认，例如：

> 候选人 verdict 为 Lean Hire（加权得分 3.79）。建议发送录用通知。
> 请确认结果类型：
> 1. 录用入职（发offer）
> 2. 不录用感谢
> 3. 进入下一轮

### 6.2a 录用入职邮件

#### HR 需补充信息

| 项目 | 必填 | 默认/示例 |
|---|---|---|
| 入职日期 | 是 | 如 2026-08-01 |
| 入职地点 | 否 | 公司地址 |
| 报到联系人 | 否 | HR 自己 |
| 薪酬待遇 | 否 | 建议面谈或附件另发（敏感信息不入正文） |
| 需准备材料 | 否 | 身份证、学历证、银行卡、体检报告等 |
| 试用期说明 | 否 | 如"试用期3个月，薪资80%" |

#### 邮件模板（HTML，录用版）

```html
<div style="max-width:640px;margin:0 auto;border:1px solid #e0e0e0;border-radius:8px;overflow:hidden;font-family:'Microsoft YaHei',Arial,sans-serif;">
  <div style="background:#0F9D58;color:#fff;padding:24px;">
    <h2 style="margin:0;font-size:20px;">录用通知</h2>
    <p style="margin:8px 0 0;font-size:13px;opacity:0.9;">{{公司名称}} · {{岗位名称}}</p>
  </div>
  <div style="padding:24px;color:#333;line-height:1.7;">
    <p>{{称呼}}，您好：</p>
    <p>恭喜您通过我司 <strong>{{岗位名称}}</strong> 岗位的面试。经过综合评估，我们很高兴地通知您：您已被正式录用。欢迎加入 {{公司名称}}！</p>
    <table style="width:100%;border-collapse:collapse;margin:16px 0;font-size:14px;">
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;width:120px;">入职日期</td><td style="padding:8px 12px;">{{入职日期}}</td></tr>
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">入职地点</td><td style="padding:8px 12px;">{{入职地点}}</td></tr>
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">报到联系人</td><td style="padding:8px 12px;">{{联系人}}（{{联系邮箱}}）</td></tr>
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">需准备材料</td><td style="padding:8px 12px;">{{准备材料}}</td></tr>
    </table>
    <p style="background:#e8f5e9;border-left:3px solid #0F9D58;padding:12px 16px;font-size:13px;">
      <strong>入职须知：</strong>{{试用期/薪酬等说明}}
    </p>
    <p>请在 <strong>{{确认截止日期}}</strong> 前回复本邮件确认是否接受录用。如有疑问，欢迎随时联系。</p>
    <p style="margin-top:24px;">期待您的加入！</p>
    <p style="color:#888;font-size:13px;">{{公司名称}} 人力资源部<br>{{日期}}</p>
  </div>
</div>
```

> **要约性质提醒**：录用通知邮件具有要约性质。发送前需 HR 确认薪酬/入职日期等关键条款，建议 HR 复核后发送。薪酬等敏感信息建议另发加密附件或面谈沟通，不入正文。

### 6.2b 不录用感谢邮件

#### HR 可补充（可选）

- 简短反馈（可选，如"您的技术能力出色，但岗位经验匹配度略有不足"）
- 简历保留说明（默认"我们将保留您的简历X个月，有合适机会再联系"）

#### 邮件模板（HTML，不录用版）

```html
<div style="max-width:640px;margin:0 auto;border:1px solid #e0e0e0;border-radius:8px;overflow:hidden;font-family:'Microsoft YaHei',Arial,sans-serif;">
  <div style="background:#5F6368;color:#fff;padding:24px;">
    <h2 style="margin:0;font-size:20px;">面试结果通知</h2>
    <p style="margin:8px 0 0;font-size:13px;opacity:0.9;">{{公司名称}} · {{岗位名称}}</p>
  </div>
  <div style="padding:24px;color:#333;line-height:1.7;">
    <p>{{称呼}}，您好：</p>
    <p>非常感谢您对我司 <strong>{{岗位名称}}</strong> 岗位的关注，以及抽出时间参加面试。</p>
    <p>经过面试官团队的认真评估，虽然您在{{某维度亮点}}等方面给我们留下了深刻印象，但综合考虑岗位当前需求与候选人匹配度，我们很遗憾地通知您：本次未能为您提供该岗位的录用机会。</p>
    <p>{{可选反馈}}</p>
    <p>我们将保留您的简历 {{保留时长}}，如有更合适的岗位机会，会主动与您联系。也欢迎您继续关注我司的招聘信息。</p>
    <p>再次感谢您的时间与支持，祝您求职顺利，前程似锦！</p>
    <p style="margin-top:24px;color:#888;font-size:13px;">{{公司名称}} 人力资源部<br>{{日期}}</p>
  </div>
</div>
```

**措辞原则**：礼貌、具体（提一两个亮点而非模板套话）、不留歧义（明确不录用）、保留关系（简历保留+未来机会）。避免贬低或过度承诺。

### 6.2c 进入下一轮邮件

#### HR 需补充信息

| 项目 | 必填 | 说明 |
|---|---|---|
| 下一轮时间 | 是 | 候选时间段或确认时间 |
| 下一轮形式 | 否 | 视频/现场，默认视频 |
| 下一轮面试官 | 否 | 可暂不告知 |
| 下一轮重点 | 否 | 如"二面将侧重系统设计" |
| 准备事项 | 否 | 建议复习方向 |

#### 邮件模板（HTML，下一轮版）

```html
<div style="max-width:640px;margin:0 auto;border:1px solid #e0e0e0;border-radius:8px;overflow:hidden;font-family:'Microsoft YaHei',Arial,sans-serif;">
  <div style="background:#1A73E8;color:#fff;padding:24px;">
    <h2 style="margin:0;font-size:20px;">进入下一轮面试通知</h2>
    <p style="margin:8px 0 0;font-size:13px;opacity:0.9;">{{公司名称}} · {{岗位名称}}</p>
  </div>
  <div style="padding:24px;color:#333;line-height:1.7;">
    <p>{{称呼}}，您好：</p>
    <p>感谢您参加我司 <strong>{{岗位名称}}</strong> 岗位的第 {{当前轮次}} 轮面试。经过评估，我们很高兴地通知您：您已通过本轮面试，进入第 {{下一轮次}} 轮。</p>
    <table style="width:100%;border-collapse:collapse;margin:16px 0;font-size:14px;">
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;width:120px;">下一轮时间</td><td style="padding:8px 12px;">{{下一轮时间}}</td></tr>
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">面试形式</td><td style="padding:8px 12px;">{{面试形式}}</td></tr>
      <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">面试重点</td><td style="padding:8px 12px;">{{面试重点}}</td></tr>
    </table>
    <p style="background:#fff8e1;border-left:3px solid #ffb300;padding:12px 16px;font-size:13px;">
      <strong>建议准备：</strong>{{准备事项}}
    </p>
    <p>腾讯会议入口将在面试前 24 小时再次发送。如有时间冲突，请回复本邮件或联系 HR {{HR姓名}}（{{HR邮箱}}）。</p>
    <p style="margin-top:24px;">期待与您再次交流！</p>
    <p style="color:#888;font-size:13px;">{{公司名称}} 人力资源部<br>{{日期}}</p>
  </div>
</div>
```

### 6.3 发送前预览确认（强制）

向 HR 展示：
- 结果类型（录用/不录用/下一轮）
- 收件人（候选人邮箱）、抄送（HR 邮箱）
- 邮件正文（HTML 渲染或纯文本）
- 关键条款确认（录用需确认入职日期/薪酬；下一轮需确认时间）

HR 确认后发送。HR 可修改后重新预览。

### 6.4 执行发送

调 `send_html_mail([candidate_email], subject, html_body, cc=[hr_email])`：
- 录用：subject = `【录用通知】{公司} {岗位} - {候选人姓名}`
- 不录用：subject = `【面试结果通知】{公司} {岗位}`
- 下一轮：subject = `【进入下一轮】{公司} {岗位} - {候选人姓名}`

发送回执写入 `result-notification.json`。

### 6.5 更新面试状态

更新 `interview-state.json`：
- 录用/不录用：标记 `final_result`，面试流程结束
- 下一轮：`round` +1，`current_phase` 回到 `phase-1`（新一轮面试日历安排），保留历史轮次文件

## result-notification.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "result_type": "offer",
  "candidate_email": "zhangsan@example.com",
  "cc": ["hr@company.com"],
  "subject": "【录用通知】...",
  "dispatch": {"channel": "email", "status": "sent", "sent_at": "..."},
  "key_terms": {
    "entry_date": "2026-08-01",
    "position": "Java后端工程师",
    "probation": "试用期3个月"
  },
  "sent_at": "2026-07-22T17:00:00+08:00"
}
```

**字段说明**：`result_type` 枚举：`offer`（录用入职）/ `reject`（不录用感谢）/ `next_round`（进入下一轮）。

## 退出条件

- [ ] `result-notification.json` 已生成
- [ ] 邮件已发送给候选人（或失败已记录并提示 HR 手动补发）
- [ ] `interview-state.json` 已更新 `final_result` 或 `round`

## 降级路径

- 无邮件凭证：生成邮件正文存为 `.html` 文件，提示 HR 手动复制发送
- 录用关键条款缺失：强制要求 HR 补充入职日期后再发送（要约性质，不可缺关键字段）
- 下一轮时间未定：提示 HR 与候选人协商后再发送，或先发"通过本轮"通知另约时间
- 候选人邮箱缺失：从 `candidate-profile.json` 读取，仍缺失则提示 HR 补充

# Phase 1: 面试日历安排

## 目标

HR 提供岗位信息、候选人资料、面试官清单、候选时间段，skill 结构化整理为候选人档案、面试官清单、面试日历，为后续阶段（通知预定、题目生成、评估）提供输入。

## 输入

HR 通过对话提供以下信息（不必一次给全，skill 逐项询问缺失项）：

| 项目 | 必填 | 说明 |
|---|---|---|
| 候选人姓名 | 是 | |
| 候选人邮箱 | 是 | 用于发面试通知与结果通知 |
| 候选人简历 | 是 | 文件路径或粘贴文本 |
| 应聘岗位名称 | 是 | 如"Java 后端工程师" |
| 岗位 JD | 是 | 文件路径或粘贴文本，含职责与要求 |
| 岗位级别 | 否 | 初级/中级/高级，默认中级，影响评分权重 |
| 面试官 | 是 | 姓名 + 邮箱（可多人） |
| HR 姓名 + 邮箱 | 是 | 发件人 |
| 候选时间段 | 是 | 至少 1 个，格式如 `2026-07-22 14:00-15:00` |
| 面试时长 | 否 | 默认 60 分钟 |
| 面试形式 | 否 | 视频(腾讯会议)/现场/电话，默认视频 |
| 面试轮次 | 否 | 当前第几轮/共几轮，默认第1轮/共1轮 |
| 公司名称 | 否 | 默认从 EMAIL_USER 域名推断 |

## 产出

- `./interviews/<interview-id>/candidate-profile.json` -- 候选人档案
- `./interviews/<interview-id>/interviewers.json` -- 面试官清单
- `./interviews/<interview-id>/interview-calendar.json` -- 确认的面试时间
- `./interviews/<interview-id>/resume.txt`（或保留原文件路径） -- 简历文本
- `./interviews/<interview-id>/jd.txt` -- JD 文本
- 初始化 `interview-state.json`

## 工作流

### 1.1 生成 interview-id

从"候选人姓名-岗位"slugify 生成 interview-id，如 `zhangsan-java-backend`。若用户显式指定则用用户的。slugify 规则：中文姓名保留或转拼音首字母，岗位关键词小写连字符。若目录已存在则复用（支持多轮面试，按 `round` 区分）。

### 1.2 逐项采集 HR 输入

按"输入"表逐项核对。缺失必填项时主动询问，例如：

> 请补充候选人邮箱（用于发送面试通知）。
> 请提供岗位 JD（文件路径或直接粘贴）。
> 请提供至少一个候选面试时间段（格式如 2026-07-22 14:00-15:00）。

**歧义默认**：
- 岗位级别未指定 -> 中级
- 面试形式未指定 -> 视频（腾讯会议）
- 面试时长未指定 -> 60 分钟
- 公司名称未指定 -> 从 `EMAIL_USER` 邮箱域名推断（如 hr@company.com -> company）

### 1.3 解析简历与 JD

- 若 HR 提供文件路径（.pdf/.docx/.txt）：读取文本内容存为 `resume.txt` / `jd.txt`。PDF 用 `pdf` skill 或 `PyPDF2`；docx 用 `python-docx`。
- 若 HR 直接粘贴文本：存为对应 .txt 文件。
- agent 提取简历关键信息：教育背景、工作经历、技能清单、项目经验，写入 `candidate-profile.json` 的 `resume_summary` 字段。

### 1.4 整理候选时间段

HR 提供的候选时间段解析为结构化 datetime。若提供多个，全部记录到 `interview-calendar.json` 的 `time_slots`，并标记 `confirmed_slot` 为第一个（或 HR 指定的）。时间格式统一为 ISO 8601 带时区：`2026-07-22T14:00:00+08:00`。

**时区处理**：默认东八区（+08:00）。若 HR 明确指定其他时区则按指定。

### 1.5 写入三个 JSON 文件

#### candidate-profile.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "candidate": {
    "name": "张三",
    "email": "zhangsan@example.com",
    "phone": "13800138000",
    "resume_path": "./interviews/zhangsan-java-backend/resume.txt"
  },
  "position": {
    "title": "Java 后端工程师",
    "level": "中级",
    "jd_path": "./interviews/zhangsan-java-backend/jd.txt"
  },
  "resume_summary": {
    "education": "浙江大学 计算机科学 本科 2018-2022",
    "experience_years": 4,
    "companies": ["ABC科技", "XYZ互联网"],
    "skills": ["Java", "Spring", "MySQL", "Redis", "Kafka"],
    "key_projects": ["订单系统重构", "支付网关开发"],
    "highlights": ["主导订单系统重构，QPS 提升 3 倍"]
  },
  "collected_at": "2026-07-21T10:00:00+08:00"
}
```

#### interviewers.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "hr": {"name": "李HR", "email": "hr@company.com"},
  "interviewers": [
    {"name": "王技术", "email": "wangtech@company.com", "role": "技术面试官", "round": 1},
    {"name": "赵总监", "email": "zhaodirector@company.com", "role": "部门负责人", "round": 2}
  ],
  "collected_at": "2026-07-21T10:00:00+08:00"
}
```

#### interview-calendar.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "time_slots": [
    {"start": "2026-07-22T14:00:00+08:00", "end": "2026-07-22T15:00:00+08:00", "label": "候选1"},
    {"start": "2026-07-23T10:00:00+08:00", "end": "2026-07-23T11:00:00+08:00", "label": "候选2"}
  ],
  "confirmed_slot": {
    "start": "2026-07-22T14:00:00+08:00",
    "end": "2026-07-22T15:00:00+08:00"
  },
  "duration_minutes": 60,
  "format": "video",
  "round": 1,
  "total_rounds": 1,
  "timezone": "Asia/Shanghai",
  "collected_at": "2026-07-21T10:00:00+08:00"
}
```

#### interview-state.json 初始化

```json
{
  "interview_id": "zhangsan-java-backend",
  "candidate": {"name": "张三", "email": "zhangsan@example.com", "role": "Java后端", "level": "中级"},
  "capabilities": {"py_deps": true, "py_extras": true, "email": true, "tm_api": false, "tencent_asr": false},
  "current_phase": "phase-1",
  "phases": {
    "phase-0": {"status": "skipped", "completed_at": "...", "outputs": []},
    "phase-1": {"status": "done", "completed_at": "...", "outputs": ["candidate-profile.json","interviewers.json","interview-calendar.json","resume.txt","jd.txt"]},
    "phase-2": {"status": "pending"},
    "phase-3": {"status": "pending"},
    "phase-4": {"status": "pending"},
    "phase-5": {"status": "pending"},
    "phase-6": {"status": "pending"}
  },
  "round": 1,
  "updated_at": "..."
}
```

`phase-0` 状态说明：做了简历筛选则为 `done`（`outputs` 含 `screening.json`）；HR 未要求筛简历则为 `skipped`。两者都表示该阶段已处理完毕。

## 退出条件（进入 Phase 2 的前置）

- [ ] `candidate-profile.json` 的 `candidate.email` 与 `resume_path` 非空
- [ ] `interviewers.json` 至少有 1 个面试官（含邮箱）+ 1 个 HR（含邮箱）
- [ ] `interview-calendar.json` 的 `confirmed_slot` 非空
- [ ] `resume.txt` 与 `jd.txt` 已生成且非空
- [ ] `interview-state.json` 已初始化且 `capabilities` 已填充（来自 Step 1 探测）

## 状态机命令

```bash
# 初始化（Phase 1 完成后执行；缺省由 --name/--role 生成 interview-id）
python scripts/interview_state.py init --dir ./interviews \
  --name 张三 --email z@x.com --role Java后端 --level 中级

# 查看状态摘要
python scripts/interview_state.py status --dir ./interviews/zhangsan-java-backend

# 标记阶段完成（done / skipped 均推进到下一阶段）
python scripts/interview_state.py update --dir ./interviews/zhangsan-java-backend \
  --phase phase-1 --status done \
  --outputs candidate-profile.json interviewers.json interview-calendar.json
```

## 降级路径

- 简历为 PDF 但无 PDF 解析能力：提示 HR 直接粘贴简历文本
- JD 缺失：提示 HR 提供，或基于岗位名称生成通用 JD 模板供 HR 修改
- 候选时间段格式无法解析：提示标准格式并请 HR 重新提供
- 岗位级别未指定：默认中级，Phase 5 前可修改

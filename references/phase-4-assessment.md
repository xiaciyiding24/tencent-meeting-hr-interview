# Phase 4: 面试实时评估

## 目标

面试进行中，按混合模式采集候选人回答（ASR 转录 或 面试官手动录入），agent 逐题评分（1-5 分 + 证据），实时累计四维度得分。面试官可随时查看当前分数。

**多面试官协作**：多位面试官对同一题独立评分，系统自动检测分歧（极差/标准差超阈值），并提供共识聚合（mean/median）。向后兼容：单面试官评分行为不变。

## 输入

- `questions.json`（题目库，含每题评分锚点）
- `candidate-profile.json`（岗位级别，决定评分权重）
- `meeting.json`（腾讯会议信息，ASR 模式需）
- 能力矩阵：TENCENT_ASR_OK / PY_DEPS
- 合规确认状态（ASR 模式需）

## 产出

- `./interviews/<interview-id>/scoring.json` -- 逐题评分 + 维度汇总
- `./interviews/<interview-id>/transcript.txt`（ASR 模式） -- 转录全文
- 更新 `interview-state.json` 的 `phase-4` 完成时间戳

## 工作流

### 4.1 选择采集模式（决策树）

```
TENCENT_ASR_OK?
 ├─ 否 -> 走降级路径(手动录入), 跳到 4.3
 └─ 是 -> 合规确认?
          ├─ 未确认 -> 提示确认"已征得候选人录音同意", 等待确认; 拒绝则降级手动
          └─ 已确认 -> 走主路径(ASR实时转录), 进入 4.2
```

**合规确认话术**：
> 即将启动实时转录用于面试评估。请确认：
> 1. 已在面试通知中告知候选人本次面试将录音转写，或面试开始时已口头征得同意
> 2. 候选人未表示反对
> 确认后开始转录。若未征得同意，建议改用"手动录入"模式（面试官记录关键回答要点）。

### 4.2 主路径：ASR 转录

#### 4.2.1 音频接入

候选人通过腾讯会议发言，音频经**腾讯会议云录制**接入腾讯云 ASR。两种方式：

**方式一：FlashRecognition（事后模式，落地默认）**
- 面试全程开启云录制（Phase 2 建会时 `auto_record=true`）
- 面试结束后下载录制文件，送 ASR 整段转录
- 评分延后至转录完成后进行
- 建议面试官同步记录题号时间点，便于转录后对应题目

**方式二：RealTimeASR WebSocket（实时模式）**
- 面试进行中，把音频流实时推送至 ASR，实时返回识别文本
- agent 可实时标注"当前回答对应哪道题"，边面边评
- 需自行实现音频流接入（推送环节），实现成本高
- 引擎：`16k_zh`（普通话）或 `16k_zh_dialect`（含方言自动识别）

> **落地建议**：默认走方式一（云录制 → 事后转录），链路更短更稳定；HR 明确要求"边面边评"且具备实时音频推送能力时，再走方式二。两种方式都**必须先完成合规确认**。

#### 4.2.2 转录与题号对应

agent 读取转录文本，根据面试官的提问与候选人回答的语义，将回答对应到 `questions.json` 的题目 ID。无法确定对应时，标注 `unmatched` 并提示面试官确认。

转录全文写入 `transcript.txt`，格式：
```
[14:00:03] 面试官(Q01): 你简历提到订单系统重构，请讲解分库分表方案...
[14:00:15] 候选人: 好的，我们的订单系统当时日单量从 50 万涨到 500 万...
[14:08:42] 面试官(Q02): ...
```

#### 4.2.3 实时评分

每题回答结束后（面试官切换下一题或候选人明显停顿），agent 基于回答文本 + `evaluation_anchors` 给出 1-5 分，附证据摘录（候选人回答中的关键句）。评分实时写入 `scoring.json`。

> **注意**：实时评分仅作初步判断，面试官可在 Phase 4 结束前调整任何题目的分数。agent 评分有偏差风险，面试官的现场观察（表情、语气、追问表现）应作为重要参考。

### 4.3 降级路径：面试官手动录入

面试官在每题后通过对话向 skill 录入候选人回答要点：

> **面试官输入示例**：
> "Q01 回答：候选人讲了分片键用用户ID，中间件用ShardingSphere，迁移用双写方案，但没讲扩容预热。表达清楚，思路完整。"

agent 基于录入要点 + `evaluation_anchors` 给出建议分值，面试官确认或修改：

> **agent 响应**：
> Q01 建议评分：4 分（良好）
> 证据：分片键选择正确、中间件选型合理、双写迁移方案清楚，但扩容预热未提及。
> 参考 Q01 锚点：4 分="讲清分片键与中间件，能说明迁移基本方案，但对扩容预热等细节略有欠缺"
> 确认此分？或输入新分值（1-5）。

面试官确认后写入 `scoring.json`。若面试官直接给分（如"Q01 给4分"），agent 直接记录并附简要理由。

### 4.4 实时累计四维度得分

每题评分写入后，agent 实时计算各维度当前平均分并展示：

```
当前评分进度（已完成 8/15 题）
| 维度 | 已答题数 | 当前均分 | 满分题数 |
|---|---|---|---|
| 专业技能 | 3 | 3.7 | 0 |
| 沟通表达 | 2 | 4.0 | 1 |
| 问题解决 | 2 | 3.5 | 0 |
| 文化匹配 | 1 | 4.0 | 1 |
```

面试官可随时说"查看当前分数"触发展示。

### 4.5 追问题与动态评分

若候选人回答触发深挖点（如提到某技术但未讲清），面试官可说"追问"或直接提追问题。agent 生成追问题（属于原题维度），评分时作为该维度的额外题项参与平均。

追问题记录在 `scoring.json.followup_questions`，不修改 `questions.json`（保持主题库稳定）。

### 4.6 面试官调整评分

面试结束前，面试官可调整任何已评分题目：

> "把 Q03 改成 3 分，候选人其实对缓存击穿理解有误。"

agent 更新 `scoring.json` 并重新计算维度均分。所有调整记录在 `scoring.json.adjustments`（含原分、新分、调整理由、调整时间）。

### 4.7 诚信问题标注

若面试官发现诚信问题（简历造假、回答前后矛盾无法解释），说"标记诚信问题"并说明情况。agent 在 `scoring.json` 设置 `integrity_flag = true` 并记录详情。Phase 5 将触发否决门 3，强制 verdict = Strong Pass。

### 4.8 结束评估

面试官说"结束评分"或所有题目已评分，agent 汇总最终 `scoring.json`，展示四维度最终得分，提示可进入 Phase 5 生成报告。

## scoring.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "round": 1,
  "collection_mode": "manual",
  "compliance_confirmed": false,
  "transcript_path": null,
  "position_level": "中级",
  "question_scores": [
    {
      "question_id": "Q01",
      "dimension": "professional",
      "score": 4,
      "evidence": "分片键选择正确（用户ID）、中间件选型合理（ShardingSphere）、双写迁移方案清楚，但扩容预热未提及",
      "answer_summary": "候选人讲了分库分表用用户ID分片，ShardingSphere中间件，双写迁移，日单量50万到500万场景",
      "scored_by": "agent_suggested+interviewer_confirmed",
      "scored_at": "2026-07-22T14:09:00+08:00"
    }
  ],
  "followup_questions": [
    {
      "parent_question_id": "Q01",
      "dimension": "professional",
      "question": "你提到双写迁移，迁移过程中如何保证数据一致性？",
      "score": 3,
      "evidence": "提到对账机制但未讲清最终一致性保障",
      "scored_at": "..."
    }
  ],
  "dimension_scores": {
    "professional": {"avg": 3.8, "count": 5, "scores": [4, 4, 3, 4, 4]},
    "communication": {"avg": 4.0, "count": 3, "scores": [4, 4, 4]},
    "problem_solving": {"avg": 3.5, "count": 4, "scores": [4, 3, 4, 3]},
    "cultural_fit": {"avg": 4.3, "count": 3, "scores": [5, 4, 4]}
  },
  "integrity_flag": false,
  "integrity_details": null,
  "adjustments": [
    {"question_id": "Q03", "from": 4, "to": 3, "reason": "候选人对缓存击穿理解有误", "adjusted_at": "..."}
  ],
  "interviewer_notes": "候选人技术基础扎实，但分布式经验略有不足，文化匹配度好",
  "started_at": "2026-07-22T14:00:00+08:00",
  "ended_at": "2026-07-22T15:02:00+08:00"
}
```

**字段说明**：
- `collection_mode`：`asr`（ASR 转录）/ `manual`（面试官手动录入）；转录中断后混合时可标注 `mixed`
- `position_level`：与 `candidate-profile.json` 的 `position.level` 双处存储，以 candidate-profile.json 为准，scoring.json 中冗余存储便于单文件评估
- `dimension_scores.avg`：该维度所有题（含追问题）得分的算术平均，保留 1 位小数（Phase 5 加权计算时用原始值不四舍五入）
- `scored_by`：`agent_suggested+interviewer_confirmed`（手动模式）/ `agent_auto`（ASR 模式，面试官可后续调整）
- `evidence_source`（`question_scores` 各项可选）：`interviewer_provided`（面试官提供，默认）/ `agent_inferred`（面试官未给证据时 agent 基于回答摘要自动生成）
- `integrity_flag`：诚信问题标记，触发 Phase 5 否决门 3

## 多面试官协作评分

### 触发条件

当面试现场有 2 位及以上面试官，且 HR/面试官希望多人独立打分时，启用多面试官模式。单面试官场景仍用上述标准 schema，行为不变。

### 多面试官 schema（新增字段）

在 scoring.json 顶层新增 `interviewers_present`，每题改用 `scores_by_interviewer`：

```json
{
  "interviewers_present": [
    {"id": "wang_tech", "name": "王技术", "email": "wang@co.com", "role": "技术面试官"},
    {"id": "li_hr", "name": "李HR", "email": "li@co.com", "role": "HR"}
  ],
  "question_scores": [
    {
      "question_id": "Q01",
      "dimension": "professional",
      "scores_by_interviewer": {
        "wang_tech": {"score": 4, "evidence": "分片键选择正确...", "scored_at": "2026-08-11T14:09:00+08:00"},
        "li_hr": {"score": 3, "evidence": "技术细节清楚但表达略乱", "scored_at": "2026-08-11T14:09:30+08:00"}
      }
    }
  ]
}
```

### 分歧检测阈值

| 条件 | 标记 | 影响 |
|---|---|---|
| 极差 ≥ 1.5 | 强制 flagged（force_flagged） | verdict 标注 disputed，建议共识会议 |
| 极差 ≥ 1.0 | 提示 flagged | 实时高亮提示面试官 |
| 标准差 ≥ 0.8 | 提示分歧 | 实时提示 |

### 共识聚合模式

Phase 5 评分引擎（`interview_scoring.py`）处理多面试官格式时，按 `--multi-mode` 聚合：

- **mean**（默认）：各面试官分数平均
- **median**（中位数）：抗极端值，适合面试官评分风格差异大的场景

聚合后的 consensus_score 作为该题最终得分，进入四维度均分计算。

### 多面试官工作流步骤

1. **录入在场面试官**：从 `interviewers.json` 读取或现场添加，写入 `scoring.interviewers_present`
2. **逐题评分**：每题各面试官分别给分（可顺序录入"王技术给4分，李HR给3分"，或并行表单）
3. **实时分歧告警**：某题两位面试官分差 ≥ 1.0 → 高亮提示"⚠️ 分歧"，≥ 1.5 → 强制标记
4. **面试结束**：若存在 force_flagged 题，提示"建议面试官简短共识会议后再定"
5. **Phase 5 评估**：`interview_scoring.py` 自动检测多面试官格式并聚合

### 向后兼容

- scoring.json 无 `scores_by_interviewer` 字段 → 视为单面试官，走原路径
- 混合格式（部分题多面试官、部分题单面试官）→ 仅多面试官题做聚合，单面试官题原样保留
- `evaluate_scoring_multi()` 对旧格式返回结果与 `evaluate_scoring()` 完全一致

## 退出条件（进入 Phase 5 的前置）

- [ ] `scoring.json` 已生成且 `question_scores` 非空
- [ ] 四维度均有至少 1 题评分
- [ ] `dimension_scores` 四个维度均计算完成
- [ ] 面试官已确认结束评分（或所有题目已评分）

## 降级路径

- 无 ASR 凭证：走手动录入模式，`collection_mode = "manual"`
- 有 ASR 但未合规确认：走手动录入模式，提示"如需实时转录请先征得候选人同意"
- ASR 转录中断：已转录部分继续用于评分，未转录部分切换手动录入，`collection_mode` 标注混合
- 面试官未给证据：agent 基于回答摘要自动生成证据，标注 `evidence_source = "agent_inferred"`
- 某维度无评分：Phase 5 提示该维度数据不足，verdict 标注 `insufficient_data`

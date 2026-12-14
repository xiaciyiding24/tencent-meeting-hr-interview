# Phase 3: 面试题目生成

## 目标

根据岗位 JD 与候选人简历，生成面试题目库，每题附考察维度、参考答案要点、1-5 分评分锚点。**题库优先**：先检索复用 `question-bank.json` 中的现成题，按简历定制，缺口再补充生成并自动入库。HR 可增删改题目。

题库管理的完整说明见 `question-bank.md`。

## 输入

- `candidate-profile.json`（岗位、级别、resume_summary）
- `jd.txt`（岗位职责与要求）
- `resume.txt`（候选人简历全文）
- `screening.json`（可选，Phase 0 产出：缺失技能优先深挖、风险标记出情境题）
- 题库文件 `question-bank.json`（可选，不存在时退回纯生成）
- 能力矩阵：无外部依赖（agent 直接生成）

## 产出

- `./interviews/<interview-id>/questions.json` -- 题目库
- 更新 `interview-state.json` 的 `phase-3` 完成时间戳

## 工作流

### 3.1 分析 JD 与简历匹配度

agent 读取 `jd.txt` 与 `resume.txt`，提取：
- JD 的核心职责与硬性要求（技能、经验年限、领域）
- 简历的技能清单、项目经验、工作经历
- 匹配点（候选人已具备的）与差距点（候选人缺失或需深挖的）

匹配分析写入 `questions.json` 的 `match_analysis` 字段，作为题目定制依据。差距点优先出题深挖。

若存在 `screening.json`，一并读取其 `missing_skills`（优先深挖）、`highlights`（量化成果 → 出项目追问题验证深度）、`risk_flags`（频繁跳槽等 → 文化匹配维度出情境题）。

### 3.2 题库优先检索（v2.0 默认）

**先查题库，再生成新题**：

```bash
python scripts/question_bank.py search \
  --position "<岗位>" --dimension professional --level "<级别>" --limit 10
```

1. **检索**：按 `position_tags` + `level_tags` + `dimension` 检索，结果按 `usage_count` 降序（高频题优先）
2. **筛选复用**：从检索结果挑与候选人简历匹配、难度合适的题
3. **定制**：替换项目名/公司名等占位符，使题目贴合该候选人的真实经历
4. **补缺**：某维度题库不足 3 题 → agent 生成新题，并用 `question_bank.py add` 自动入库（`usage_count=0`）
5. **用后回填**：面试结束后用 `question_bank.py bump-usage --qids QB-0001,QB-0002` 增加使用次数

**向后兼容**：题库文件不存在时退回纯生成（agent 直接按 3.3 框架出题），不阻塞流程。

### 3.3 按四维度生成题目

agent 按下表生成题目，每维度 3-5 题，总计 12-20 题。题目需结合候选人简历的具体项目（而非通用题库），体现定制化。

| 维度 | 题目类型 | 示例（Java 后端中级岗） | 数量 |
|---|---|---|---|
| 专业技能/技术能力 | 技术原理深挖、项目追问、设计题 | "你简历提到订单系统重构，请讲解你如何设计分库分表方案，遇到的数据迁移问题怎么解决？" | 4-5 |
| 沟通表达能力 | 自我介绍、项目讲解、情境沟通 | "请用 3 分钟介绍你最有挑战的一个项目，包括背景、你的角色、技术方案、成果。" | 3-4 |
| 问题解决/逻辑思维 | 案例题、白板题、突发情境 | "如果线上 MySQL 突然慢查询激增 10 倍，你的排查思路是什么？请逐步说明。" | 4-5 |
| 文化匹配度 | 价值观、工作风格、团队冲突 | "讲述一次你与同事/上级意见冲突的经历，你是如何处理的？" | 3-4 |

### 3.4 每题附评分锚点

每道题必须包含 `evaluation_anchors` 字段，给出 1-5 分的回答特征，供 Phase 4 评分参考。锚点参考 `scoring-rubric.md` 第 2 节的 Green/Yellow/Red 信号，但需针对具体题目定制。

示例（"订单系统分库分表方案"题）：
```json
{
  "evaluation_anchors": {
    "5": "能讲清分片键选择依据（如用户ID避免热点）、分库分表中间件选型（ShardingSphere vs MyCat权衡）、数据迁移双写方案、扩容预热",
    "4": "讲清分片键与中间件，能说明迁移基本方案，但对扩容预热等细节略有欠缺",
    "3": "能给出分库分表基本思路，但对分片键热点、迁移方案考虑不全面",
    "2": "思路有但明显不完整，如未考虑分片键选择或数据迁移",
    "1": "无法给出可行方案，或对分库分表概念理解有误"
  }
}
```

**题库复用题目**同样需要 `evaluation_anchors`；题库中缺失锚点的题目，补齐后再写入 `questions.json`。

### 3.5 HR 调整流程

题目生成后，skill 向 HR 展示题目清单（按维度分组），并提供调整入口：

> 已生成 15 道面试题（4 维度）。请查看：
> 【专业技能】1. ... 2. ... 3. ... 4. ...
> 【沟通表达】5. ... 6. ... 7. ...
> 【问题解决】8. ... 9. ... 10. ... 11. ...
> 【文化匹配】12. ... 13. ... 14. ... 15. ...
>
> 可调整：
> - 增加题目：告诉我维度与考察点，我补充
> - 删除题目：说题号
> - 修改题目：说题号与新内容
> - 调整顺序：说新顺序
> - 确认使用：回复"确认"

HR 调整后，skill 更新 `questions.json`。HR 确认后进入下一阶段。

### 3.6 支持追问题（动态生成）

主题库为预设题目。Phase 4 评估时，若候选人回答触发深挖点（如提到某技术但未讲清），agent 可基于回答动态生成追问题，追加到 `scoring.json` 的 `followup_questions`。追问题不写入 `questions.json`（保持主题库稳定）。

## questions.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "position": {"title": "Java 后端工程师", "level": "中级"},
  "match_analysis": {
    "matched": ["Java", "Spring", "MySQL", "Redis", "订单系统经验"],
    "gaps": ["Kafka 深度（简历提到但项目简单）", "微服务架构（JD 要求但简历未体现）"],
    "deep_dive_targets": ["订单系统重构细节", "支付网关方案"]
  },
  "questions": [
    {
      "id": "Q01",
      "dimension": "professional",
      "type": "项目追问",
      "question": "你简历提到订单系统重构，请讲解你如何设计分库分表方案，遇到的数据迁移问题怎么解决？",
      "target": "考察分库分表设计能力与数据迁移经验",
      "reference_points": "分片键选择（用户ID避免热点）、中间件选型（ShardingSphere）、双写迁移、扩容预热",
      "evaluation_anchors": {
        "5": "...",
        "4": "...",
        "3": "...",
        "2": "...",
        "1": "..."
      },
      "expected_duration_minutes": 8
    },
    {
      "id": "Q05",
      "dimension": "communication",
      "type": "项目讲解",
      "question": "请用 3 分钟介绍你最有挑战的一个项目，包括背景、你的角色、技术方案、成果。",
      "target": "考察表达条理性与项目深度",
      "reference_points": "背景清晰、角色明确、方案有技术细节、成果有量化指标",
      "evaluation_anchors": {"5": "...", "4": "...", "3": "...", "2": "...", "1": "..."},
      "expected_duration_minutes": 5
    }
  ],
  "total_questions": 15,
  "dimensions_covered": ["professional", "communication", "problem_solving", "cultural_fit"],
  "bank_refs": ["QB-0001", "QB-0007"],
  "bank_generated": 8,
  "hr_adjusted": false,
  "generated_at": "2026-07-21T11:00:00+08:00"
}
```

**字段说明**：
- `dimension`：`professional` / `communication` / `problem_solving` / `cultural_fit`
- `reference_points`：参考答案要点（agent 提示，非标准答案，候选人可有不同合理回答）
- `expected_duration_minutes`：预计答题时长，用于面试节奏控制
- `bank_refs`：本次复用自题库的题目 qid 列表（供面试后 `bump-usage` 回填使用次数）
- `bank_generated`：本次新生成的题目数（等于 `total_questions - len(bank_refs)`）
- `hr_adjusted`：HR 是否调整过，调整后置 true

## 退出条件（进入 Phase 4 的前置）

- [ ] `questions.json` 已生成且 `questions` 数组非空
- [ ] 每题包含 `dimension` / `question` / `evaluation_anchors`（5 档完整）
- [ ] 四维度均有题目覆盖
- [ ] HR 已确认（或明确跳过确认）

## 降级路径

- 题库文件不存在：跳过检索，直接按 3.3 框架纯生成，不阻塞流程
- 题库检索结果不足某维度 3 题：该维度补生成并自动入库
- JD 缺失：基于岗位名称生成通用题目框架，提示 HR 补充 JD 后可重新生成
- 简历缺失：生成通用面试题（不针对项目定制），提示 HR 补充简历后可重新生成
- `screening.json` 缺失：跳过 Phase 0 联动（缺失技能深挖），按 JD + 简历正常出题
- HR 未调整：直接使用生成的题目，`hr_adjusted = false`
- 某维度题目不足：agent 补充生成至每维度至少 3 题

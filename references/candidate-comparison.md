# 多候选人横向对比（跨阶段）

## 目标

把同一岗位下多名候选人的匹配度（Phase 0 screening）与面试评分（Phase 5 assessment）聚合到一张对比表，按综合表现排名，标记各维度最强者、分歧候选人、建议推进名单，帮助 HR 做"面 N 选 1"的终选决策。

**这是跨阶段能力**，不属于七个阶段中的任何一环：在 Phase 0 之后（仅按匹配度排）或 Phase 5 之后（按综合评分排）都可随时触发。

## 何时触发

- "对比这几个候选人"
- "出候选人排名表"
- "这几个面试完了，谁更合适"
- "横向 PK 一下"
- "哪些人建议推进"

## 输入

- `./interviews/<interview-id>/` 下各候选人的 `candidate-profile.json` / `screening.json` / `assessment.json` / `interview-state.json`
- 可选过滤条件：岗位（`--position`）、指定候选人列表（`--ids`）

## 产出

`./comparisons/<position>-<timestamp>/` 目录：

### comparison.json

```json
{
  "position": "Java 后端工程师",
  "generated_at": "2026-08-11T15:00:00+08:00",
  "total_candidates": 5,
  "candidates": [
    {
      "rank": 1,
      "interview_id": "zhangsan-java-backend",
      "candidate_name": "张三",
      "position_title": "Java 后端工程师",
      "match_score": 82,
      "match_grade": "B+",
      "weighted_score": 3.8,
      "verdict": "Lean Hire",
      "integrity_flag": false,
      "any_force_disputed": false,
      "dimension_scores": {"professional": 3.9, "communication": 3.5, ...},
      "has_screening": true,
      "has_assessment": true
    }, ...
  ],
  "ranking": [{"rank": 1, "candidate_name": "张三", ...}, ...],
  "dimension_leaders": {"professional": "张三", "communication": "李四", ...},
  "shortlist": [{"candidate_name": "张三", "verdict": "Lean Hire", ...}, ...],
  "disputed_candidates": [],
  "summary": "共 5 名候选人，3 名已完成面试评估，建议推进 2 名：张三、李四。"
}
```

### comparison.md（`--format md` 或 `all`）

Markdown 对比表，含：综合排名表、各维度最强、建议推进名单、分歧候选人。

### comparison.xlsx（`--format xlsx` 或 `all`，需 openpyxl）

Excel 对比表，含：verdict 染色（Strong Hire 绿 / Lean Hire 浅绿 / Lean Pass 黄 / Strong Pass 红）、诚信标红、冻结首行、列宽优化。

## 排序规则

候选人按以下优先级排序（对应 `candidate_compare._sort_key`）：

1. **已面试 > 未面试**：有 `assessment.json` 的优先（已评估的候选人决策依据更充分）
2. **verdict 等级**：Strong Hire > Lean Hire > Lean Pass > Strong Pass
3. **weighted_score 降序**：综合评分高的优先
4. **match_score 降序**：未面试的按匹配度排

缺失值（`weighted_score` / `match_score` 为 null）按 `-1` 处理，即排到该组末尾。

## 决策辅助

### 维度领袖（dimension_leaders）

各维度得分最高的候选人（须已完成面试评估）。帮助 HR 识别"专业技能最强""沟通最好"等单项突出者，在综合得分接近时作为差异化决策依据。

### 建议推进名单（shortlist）

自动筛选标准：
- `verdict ≥ Lean Hire`（Strong Hire 或 Lean Hire）
- **且无诚信问题**（integrity_flag=false）

有诚信问题的候选人即使评分高也不进名单（触发否决门 3）。

### 分歧候选人（disputed_candidates）

多面试官评分存在强制分歧（极差 ≥ 1.5）的候选人，标记提醒"建议面试官共识会议后再定"。

## CLI

```bash
# 对比同岗位所有候选人
python scripts/candidate_compare.py \
  --interviews-dir ./interviews \
  --position "Java后端"

# 指定候选人 ID 列表对比
python scripts/candidate_compare.py \
  --interviews-dir ./interviews \
  --ids zhangsan-java,lisi-java,wangwu-java

# 导出全部格式（JSON + MD + Excel）
python scripts/candidate_compare.py \
  --interviews-dir ./interviews \
  --position "Java后端" \
  --format all
```

## 数据兼容性

对比引擎兼容候选人处于不同阶段的情况：

| 候选人状态 | 可用字段 | 排序依据 |
|---|---|---|
| 已完成 Phase 5（面试评估） | match_score + weighted_score + verdict + 四维度 | 综合评分优先 |
| 仅完成 Phase 0（简历筛选） | match_score + match_grade | 按匹配度排（在已面试之后） |
| 仅完成 Phase 1（建档） | 基本信息 | 排末尾 |

这使 HR 可以在招聘中途随时做对比：还没面试时看匹配度排名，面试完后看综合排名。

## 降级路径

- **无任何候选人数据**：提示"未找到匹配的候选人数据"，不报错
- **候选人缺 screening**：match_score 为 null，排序时按 -1 处理（排后面）
- **候选人缺 assessment**：weighted_score 为 null，排未面试组
- **无 openpyxl**：Excel 导出跳过，提示安装（JSON + MD 仍正常产出）

## 合规与风险

- **对比仅作辅助**：排名基于量化分数，无法完全反映候选人潜力、团队契合度等定性因素，最终决策由 HR/面试官做
- **避免分数崇拜**：综合评分 3.8 vs 3.7 的差距可能在评分误差范围内，相近时建议结合维度领袖、面试官备注综合判断
- **分歧优先讨论**：有分歧标记的候选人，不要简单按平均分定论，应开共识会议
- **数据保护**：对比表含候选人姓名与评分，属招聘敏感信息，仅存本地 `./comparisons/`，发邮件前脱敏

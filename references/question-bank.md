# 面试题库管理

## 目标

把面试题目从"一次性生成"升级为"沉淀复用"。每次面试生成的题目入库，后续同岗位面试先检索题库复用，缺口再补充生成，避免重复造轮子，逐步沉淀出公司专属的面试题资产。

## 何时使用

- **Phase 3 出题前**：先查题库，看是否有同岗位/同维度的现成题可复用
- **面试后归档**：把本次用过的题导入题库（`import-from-questions`）
- **题库维护**：HR 主动添加好题、检索复用、统计题库分布

## 题库文件

`question-bank.json` 位于 skill 根目录（与 `scripts/` 同级），运行时按需创建。

### schema

```json
{
  "version": "1.0",
  "questions": [
    {
      "qid": "QB-0001",
      "dimension": "professional",
      "position_tags": ["Java后端", "后端"],
      "level_tags": ["中级", "高级"],
      "difficulty": 3,
      "type": "项目追问",
      "question": "讲解分库分表方案...",
      "reference_points": "分片键选择、中间件选型、双写迁移",
      "evaluation_anchors": {"5": "...", "4": "...", "3": "...", "2": "...", "1": "..."},
      "usage_count": 5,
      "avg_score": 3.6,
      "created_at": "2026-08-11T10:00:00+08:00",
      "source": "zhangsan-java-backend"
    }
  ],
  "stats": {"total": 50, "by_dimension": {...}, "by_position": {...}}
}
```

### 字段说明

| 字段 | 说明 |
|---|---|
| `qid` | 题库唯一 ID（QB-NNNN，自动分配，递增） |
| `dimension` | 考察维度：professional / communication / problem_solving / cultural_fit |
| `position_tags` | 适用岗位标签列表（支持子串匹配检索） |
| `level_tags` | 适用级别（初级/中级/高级）；空列表视为通用题 |
| `difficulty` | 难度 1-5，默认 3 |
| `type` | 题型（项目追问/情境题/设计题/自我介绍等） |
| `question` | 题目正文 |
| `reference_points` | 参考答案要点 |
| `evaluation_anchors` | 1-5 分评分锚点 |
| `usage_count` | 被引用次数（高频题优先检索） |
| `avg_score` | 历史平均分（Phase 4 评分后可回填，用于识别难题/易题） |
| `source` | 来源面试 ID |

## Phase 3 与题库的衔接

### 题库优先策略（v2.0 默认）

1. **检索**：按 `position_tags + level_tags + dimension` 调用 `search`
2. **定制**：从检索结果筛选与候选人简历匹配的题，替换项目名/公司名等占位符
3. **补缺**：某维度题库不足 3 题 → agent 生成新题，**自动入库**（`add`，usage_count=0）
4. **HR 调整**：HR 可"收藏好题"（标记高频）、"标记废题"（删除）
5. **用后回填**：面试结束后，用过的题 `usage_count += 1`（`bump-usage`）

### 向后兼容

题库文件不存在时，Phase 3 退回纯生成（agent 直接按四维度框架出题），不阻塞流程。

## CLI

```bash
# 添加单题
python scripts/question_bank.py add \
  --question "讲解分库分表方案" \
  --dimension professional \
  --position "Java后端,后端" \
  --level "中级,高级" \
  --difficulty 4 \
  --type "项目追问" \
  --reference "分片键、中间件、双写迁移" \
  --source "zhangsan-java-backend"

# 检索题库
python scripts/question_bank.py search \
  --position "Java后端" \
  --dimension professional \
  --level "中级" \
  --limit 10 [--json]

# 从 Phase 3 产出的 questions.json 批量导入
python scripts/question_bank.py import-from-questions \
  --questions-json ./interviews/<id>/questions.json \
  --position "Java后端" --level "中级"

# 题库统计
python scripts/question_bank.py stats

# 导出题库（可按岗位过滤）
python scripts/question_bank.py export [--position "Java后端"] [--out bank-export.json]

# 批量增加使用次数（面试结束后回填）
python scripts/question_bank.py bump-usage --qids QB-0001,QB-0002,QB-0003
```

## 检索匹配规则

| 条件 | 匹配方式 |
|---|---|
| `position` | 题目的 `position_tags` 任一包含该关键词（子串匹配，大小写不敏感） |
| `dimension` | 精确匹配 |
| `level` | 题目的 `level_tags` 包含该级别，或 `level_tags` 为空（通用题） |
| `difficulty_max` | 题目 difficulty ≤ 该值 |

所有给定条件取交集。结果按 `usage_count` 降序（高频题优先），频次相同按 qid 升序。

## 内置技能词典

`resume_matcher.py` 的技能词典与题库的 `position_tags` 配合使用：HR 用标准化岗位名（如"Java后端"）标注题目，检索时用同义词也能命中（如"Java"、"后端"）。

## 合规与风险

- **题目保密**：题库含面试题，属招聘敏感资产，仅存本地，不上传第三方
- **避免题库泄露**：题库文件 `question-bank.json` 已列入 `gitignore_rules.txt` 的排除规则，避免提交到公共仓库导致题目泄露给候选人
- **定期更新**：题库长期不更新会导致题目固化，建议每季度审视一次，淘汰过时题、补充新技术题
- **定制优先**：题库题是起点，仍需按候选人简历定制（替换项目名、调整情境），避免千人一面

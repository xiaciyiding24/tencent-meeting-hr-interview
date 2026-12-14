# Phase 0: 简历筛选与 JD 匹配度

## 目标

在正式安排面试前，批量评估候选人简历与岗位 JD 的匹配度，输出 0-100 分 + 分级 + 推荐结论，帮助 HR 快速筛掉明显不匹配的简历，把面试资源集中在值得面的人选上。

Phase 0 是**可选前置阶段**：补上"收简历 → 定人选"这一环，不改变 Phase 1→6 的既有流程。

## 何时触发

| 用户请求 | 触发 |
|---|---|
| "帮我筛简历"、"批量评估候选人"、"这岗位收了 20 份简历" | Phase 0 |
| "安排 XX 面试"（单个候选人，已确定要面） | 直接 Phase 1（跳过 Phase 0，向后兼容） |
| "先筛一遍再决定面谁" | Phase 0 → 筛完进入 Phase 1 |

**默认行为**：Phase 0 是可选前置，不破坏现有 Phase 1→6 流程。HR 没明确要求筛简历时，仍直接走 Phase 1（并把 `phase-0` 标记为 `skipped`）。

## 输入

- `jd.txt`（岗位 JD 文本）— 必需
- 简历文本（.txt 或 .md）— 单份或多份（目录批量）
- 候选人姓名（可选，单份时由 HR 提供；批量时从文件名推导）
- 自定义权重（可选，默认 技能50% + 经验20% + 领域20% + 亮点10%）

## 产出

### 单份评估：`./interviews/<interview-id>/screening.json`

```json
{
  "interview_id": "zhangsan-java-backend",
  "candidate_name": "张三",
  "position_title": "Java 后端工程师",
  "match_score": 78,
  "match_grade": "B+",
  "recommendation": "recommend_interview",
  "matched_skills": ["Java", "Kafka", "MySQL", "Redis", "微服务"],
  "missing_skills": [],
  "matched_domains": ["电商"],
  "matched_experience": ["工作年限达标（6 年 >= JD 要求 3 年）"],
  "experience_gap": null,
  "highlights": ["电商", "有量化成果"],
  "risk_flags": [],
  "component_scores": {"skill": 92.0, "experience": 100.0, "domain": 80.0, "highlight": 78.0},
  "weights": {"skill": 0.5, "experience": 0.2, "domain": 0.2, "highlight": 0.1},
  "jd_extracted": {"skills": ["Java", "MySQL", "Redis", "Kafka", "微服务"], "domains": ["电商"], "years": 3},
  "resume_extracted": {"skills": [...], "domains": [...], "years": 6},
  "analyzed_at": "2026-08-11T10:00:00+08:00"
}
```

### 批量评估：排序表（stdout，可选 `--json` 导出）

```
[批量筛选] 共 8 名候选人，岗位=Java 后端工程师
排名  候选人        匹配度  等级  推荐                  缺失关键技能
------------------------------------------------------------------------------------------
1     张三          82      B+    recommend interview
2     李四          71      B     recommend interview   Kafka
3     王五          65      C+    borderline            Kafka, 微服务
4     赵六          58      C     borderline            Java, Kafka, 微服务
5     孙七          42      D     not recommended       Java, Spring, MySQL...
```

## 匹配度算法

### 四维加权（默认权重，HR 可调）

| 维度 | 默认权重 | 计算方式 |
|---|---|---|
| 技能匹配 | 50% | JD 提取技能关键词 → 简历命中数 / JD 技能总数 × 100 |
| 经验匹配 | 20% | 简历体现年限 / JD 要求年限 × 100（达标满分，不足按比例） |
| 领域匹配 | 20% | JD 行业/业务领域关键词 → 简历命中数 / JD 领域总数 × 100 |
| 亮点加成 | 10% | 量化成果（百分比/万级数据）+ JD 深度关键词（架构/主导/重构）命中 |

### 内置技能词典

`resume_matcher.py` 内置覆盖常见技术栈的技能词典（Java/Python/Go/前端/数据库/大数据/云运维/架构中间件/测试/AI），每个技能含多个匹配变体（如 Java 命中 `java`/`jdk`/`jvm`/`spring`/`springboot`）。英文技能用词边界匹配避免误命中（如 `es` 不命中 `yes`）。词典可在脚本中扩展。

### 领域词典

内置 10 个领域（电商/金融/广告/社交/游戏/教育/医疗/物流/SaaS/内容），每个含多个业务关键词。HR 可按业务扩展。

### 分级与推荐

| 匹配度 | 等级 | 推荐结论 |
|---|---|---|
| ≥85 | A | recommend_interview（强烈推荐面试） |
| 75-84 | B+ | recommend_interview |
| 70-74 | B | recommend_interview |
| 60-69 | C+ | borderline（可选面试） |
| 55-59 | C | borderline |
| 50-54 | D+ | not_recommended |
| <50 | D | not_recommended |

推荐结论由等级推导（`recommend_for_grade`）：A/B → `recommend_interview`，C → `borderline`，D → `not_recommended`。等级后缀 `+` 表示同档位上半段。

## 工作流

### 0.1 单份评估

1. HR 提供简历文件 + JD 文件 + 候选人姓名
2. skill 调用 `python scripts/resume_matcher.py match --resume <简历> --jd <JD> --name <姓名> --position <岗位> --out-dir ./interviews/<interview-id>/`
3. 生成 `screening.json`，展示匹配度/等级/推荐/缺失技能
4. 若 recommend_interview → 提示 HR 可进入 Phase 1 安排面试
5. 若 borderline → 提示 HR 综合考虑（可能值得聊聊，或等更好的）
6. 若 not_recommended → 提示 HR 可直接淘汰（建议二次确认避免漏掉潜力人选）

### 0.2 批量筛选（推荐）

1. HR 把所有简历放到一个目录（每份一个 .txt 文件，文件名 = 候选人姓名）
2. skill 调用 `python scripts/resume_matcher.py rank --resume-dir <简历目录> --jd <JD> --position <岗位> --out-dir ./interviews`
3. 输出排序表（见上），并为每名候选人落盘 `./interviews/<候选人名>-<岗位slug>/screening.json`
4. HR 根据排序表决定：
   - 前 N 名（recommend_interview）→ 批量进入 Phase 1 安排面试
   - borderline → 暂缓，等前面面试完再决定
   - not_recommended → 归档，发感谢信（可选走 Phase 6 reject）
5. 每个进入面试的候选人，其 `screening.json` 作为 Phase 3 出题的输入（缺失技能优先出题深挖）

### 0.3 与 Phase 3 出题的联动

Phase 3 生成面试题时，读取 `screening.json`：
- `missing_skills` → 优先出题深挖（确认是真不会还是简历没写）
- `matched_skills` 但 `highlights` 含"量化成果" → 出项目追问题验证深度
- `risk_flags`（频繁跳槽等）→ 文化匹配维度出情境题

### 0.4 与多候选人对比的联动

Phase 0 产出的 `screening.json` 是**跨阶段：多候选人横向对比**（见 `candidate-comparison.md`）的重要输入：
- 还没面试时：仅按 match_score 排序（预筛选）
- 面试后：match_score + assessment 的 weighted_score 联合排序（综合匹配度 + 实际表现）

## CLI

```bash
# 单份评估
python scripts/resume_matcher.py match \
  --resume resume.txt --jd jd.txt \
  --name 张三 --position "Java后端" \
  --out-dir ./interviews/zhangsan-java-backend/

# 批量筛选排序（仅输出排序表）
python scripts/resume_matcher.py rank \
  --resume-dir ./resumes/ --jd jd.txt \
  --position "Java后端" [--json]

# 批量筛选排序 + 落盘 screening.json（推荐，供 Phase 3 出题与多候选人对比消费）
python scripts/resume_matcher.py rank \
  --resume-dir ./resumes/ --jd jd.txt \
  --position "Java后端" \
  --out-dir ./interviews

# 自定义权重（技能60% + 经验20% + 领域10% + 亮点10%）
python scripts/resume_matcher.py match \
  --resume r.txt --jd j.txt \
  --weights 0.6,0.2,0.1,0.1
```

**批量落盘约定**：`rank --out-dir ./interviews` 会为每名候选人写入 `./interviews/<候选人名>-<岗位slug>/screening.json`（如 `./interviews/张三-java后端/screening.json`）。这使 Phase 0 的产出可直接被 Phase 3（读 `missing_skills` 深挖）与跨阶段对比（读 `match_score` 排名）消费，无需手工搬运。

## 退出条件

- [ ] `screening.json` 已生成（单份）或排序表已输出（批量）
- [ ] HR 已查看匹配结果
- [ ] HR 已决定哪些候选人进入 Phase 1（或标记淘汰）

## 降级路径

- **JD 为空**：技能/领域维度给中性分 60，仍可输出匹配度（基于简历亮点），但推荐结论可信度低，提示 HR 补 JD
- **简历为空/格式异常**：匹配度趋近 0，自动判 not_recommended，不报错
- **无技能关键词命中**：技能维度 60 分中性，不阻塞流程
- **PDF 简历**：当前仅支持 .txt/.md，PDF 需 HR 先转文本（未来可集成 pdf 解析）

## 合规与风险提示

- **匹配度仅作辅助**：算法基于关键词，无法判断简历真实性（简历包装/夸大），关键岗位仍需 Phase 4 面试验证
- **避免漏选**：not_recommended 的候选人建议 HR 二次确认，特别是转行/跨领域人才，词典可能未覆盖其技能表述
- **词典局限**：内置词典覆盖常见技术栈，冷门技能/小众行业需 HR 扩展词典或人工复核
- **数据保护**：简历文本仅存本地 `./interviews/`，不上传第三方
- **不替代人工**：匹配度 ≥85 不等于一定录用，<55 不等于一定淘汰，最终决策由 HR/面试官做

# Phase 5: 面试分析报告

## 目标

从 `scoring.json` 按岗位级别加权计算综合得分，套用 verdict 阈值与硬否决门，生成 `report.md` + `report.docx` 面试分析报告，邮件发送给 HR。

## 输入

- `scoring.json`（逐题评分 + 维度汇总）
- `candidate-profile.json`（候选人信息、岗位级别）
- `interviewers.json`（HR 邮箱，报告接收人）
- `references/scoring-rubric.md`（权重表、锚点、verdict 阈值、否决门）
- 能力矩阵：PY_DEPS(docx) / EMAIL_AUTH_OK

## 产出

- `./interviews/<interview-id>/report.md` -- Markdown 报告
- `./interviews/<interview-id>/report.docx` -- Word 报告（docx 可用时）
- `./interviews/<interview-id>/report-dispatch.json` -- 发送回执
- 更新 `interview-state.json` 的 `phase-5` 完成时间戳

## 工作流

### 5.1 读取评分与岗位级别

从 `scoring.json` 读取四维度均分与诚信标记。从 `candidate-profile.json.position.level` 读取岗位级别（初级/中级/高级），决定权重表。未指定时默认中级。

### 5.2 加权得分计算

按 `scoring-rubric.md` 第 1 节权重表计算：

```
权重表（中级）：专业35% / 沟通20% / 问题解决30% / 文化15%
加权得分 = 专业均分×0.35 + 沟通均分×0.20 + 问题解决均分×0.30 + 文化均分×0.15
```

用原始均分（不四舍五入）计算，最终展示保留 2 位小数。加权计算、verdict 判定与否决门检查的实现见 `scripts/interview_scoring.py`（CLI：`python scripts/interview_scoring.py ./interviews/<interview-id> [--level 中级] [--mode simple_avg] [--weights 0.6,0.4] [--multi-mode mean|median]`，输出 `assessment.json`）。

### 5.3 Verdict 判定（按否决门顺序）

严格按 `scoring-rubric.md` 第 5 节顺序：

```
1. 否决门3（诚信）: integrity_flag==true -> verdict=Strong Pass, 标记 integrity_flag
2. 否决门2（双低）: 文化<=2 且 专业<=2 -> verdict=Strong Pass
3. 否决门1（单维=1）: 任一维度均分<=1.0 -> verdict=min(阈值verdict, Lean Pass)
4. 都不触发 -> 按加权得分套阈值表:
   4.0-5.0 -> Strong Hire
   3.5-3.9 -> Lean Hire
   2.5-3.4 -> Lean Pass
   1.0-2.4 -> Strong Pass
```

记录触发的否决门到 `report` 的 `veto_gates_triggered`。

### 5.4 多轮面试聚合（可选）

若同一 interview-id 有多轮评分文件（`scoring-round-1.json` / `scoring-round-2.json`），HR 在启动 Phase 5 时指定 `aggregate_mode`：
- `simple_avg`（默认）：各轮加权得分算术平均，套 verdict 阈值
- `weighted`：按轮次权重聚合（HR 指定，如 0.3/0.4/0.3）
- `round_veto`：任一轮诚信问题 -> 最终 Strong Pass

聚合后 verdict 判定仍走 5.3 的否决门顺序（基于聚合后的维度均分）。

### 5.5 生成报告内容

报告结构（Markdown，编号固定）：

```markdown
# 面试分析报告：{候选人姓名} - {岗位名称}

## 1. 基本信息
| 项目 | 内容 |
|---|---|
| 候选人 | {姓名}（{邮箱}） |
| 应聘岗位 | {岗位名称}（{级别}） |
| 面试时间 | {开始}-{结束} |
| 面试官 | {面试官姓名列表} |
| 面试轮次 | 第{N}轮/共{M}轮 |
| 采集模式 | {ASR实时转录/面试官手动录入} |

## 2. 综合评估
**Verdict：{Strong Hire / Lean Hire / Lean Pass / Strong Pass}**
**加权得分：{X.XX} / 5.00**（{级别}岗权重：专业{A}% / 沟通{B}% / 问题解决{C}% / 文化{D}%）

{2-3句总体评价，说明 verdict 的核心理由}

## 3. 维度评分明细
| # | 维度 | 权重 | 均分 | 加权 | 评价 |
|---|---|---|---|---|---|
| 1 | 专业技能/技术能力 | 35% | 3.7 | 1.30 | {一句话评价} |
| 2 | 沟通表达能力 | 20% | 4.0 | 0.80 | {一句话评价} |
| 3 | 问题解决/逻辑思维 | 30% | 3.5 | 1.05 | {一句话评价} |
| 4 | 文化匹配度 | 15% | 4.3 | 0.65 | {一句话评价} |
| **合计** | | 100% | | **3.79** | |

## 4. 逐题评分
### 专业技能
| 题号 | 题目（摘要） | 分值 | 关键证据 |
|---|---|---|---|
| Q01 | {题目摘要} | 4/5 | {证据摘要} |
| Q02 | ... | ... | ... |

### 沟通表达
（同上结构）

### 问题解决
（同上结构）

### 文化匹配
（同上结构）

## 5. 亮点与风险
### 亮点
- {亮点1，引用具体题目与回答}
- {亮点2}

### 风险点
- {风险1，引用具体题目与回答}
- {风险2}

## 6. 发展建议（若录用）
- {建议1，针对薄弱维度的提升方向}
- {建议2}

## 7. 否决门检查
| 否决门 | 是否触发 | 说明 |
|---|---|---|
| 诚信问题 | 否 | 无诚信问题标记 |
| 双维度低分 | 否 | 专业3.7>2，文化4.3>2 |
| 单维度极低 | 否 | 最低维度均分3.5>1 |

## 8. 面试官备注
{interviewer_notes 原文}

## 9. 结论与建议
{基于 verdict 的最终建议}
- Strong Hire: 优先推进发offer，候选人能力与岗位高度匹配
- Lean Hire: 可录用，建议{补充参考意见/下一轮验证弱项}
- Lean Pass: 不推荐，但{岗位急缺时可酌情}
- Strong Pass: 明确不推进，{主要原因}

---
*本报告由腾讯会议辅助HR面试skill自动生成，评分仅作辅助参考，最终录用决策由HR/面试官人工确认。*
*生成时间：{timestamp}*
```

### 5.6 生成 Word 报告（python-docx）

用 `python-docx` 将 Markdown 报告转为 `.docx`，便于 HR 归档与编辑：

```python
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

def build_report_docx(report_md, candidate_name, position, out_path):
    doc = Document()
    # 标题
    h = doc.add_heading(f'面试分析报告：{candidate_name} - {position}', level=0)
    # 设置正文字体
    style = doc.styles['Normal']
    style.font.name = 'Microsoft YaHei'
    style.font.size = Pt(10.5)
    # 逐段写入（简化版，实际按 Markdown 结构解析）
    for line in report_md.split('\n'):
        if line.startswith('# '):
            doc.add_heading(line[2:], level=1)
        elif line.startswith('## '):
            doc.add_heading(line[3:], level=2)
        elif line.startswith('| ') and '---' not in line:
            # 表格行（简化处理，实际需完整表格解析）
            doc.add_paragraph(line)
        elif line.strip():
            doc.add_paragraph(line)
    doc.save(out_path)
```

> **注意**：实际实现需完整解析 Markdown 表格为 Word 表格（`doc.add_table`），标题层级、列表、加粗等格式。建议用 `python-docx` 直接构建而非依赖 markdown 库，以控制格式。完整实现见 `scripts/report_docx.py`（`build_report_docx(report_md, candidate_name, position, out_path)`，python-docx 缺失时降级写 .md；CLI：`python scripts/report_docx.py --md report.md --candidate 张三 --position Java后端 --out report.docx`）。

### 5.7 多格式导出（可选）

`report.md` / `report.docx` 之外，可用 `export_reports.py` 从 `assessment.json` 一键导出 PDF/Excel/PPT：

```bash
# 全部格式（Word/PDF/Excel/PPT）
python scripts/export_reports.py ./interviews/<interview-id> --format all

# 指定格式
python scripts/export_reports.py ./interviews/<interview-id> --format pdf

# 试跑（无需面试目录，用内置示例数据）
python scripts/export_reports.py --demo --format all
```

| 格式 | 依赖 | 输出 |
|---|---|---|
| `.docx` | `python-docx` | 双字体（Calibri + 宋体/微软雅黑）+ 真表格斑马纹 + 表头深蓝底白字 |
| `.pdf` | `reportlab` | A4 版式，中文字体（STSong-Light 回退） |
| `.xlsx` | `openpyxl` | 评分表，verdict 染色、冻结首行、列宽优化；多人时附团队排名 sheet |
| `.pptx` | `python-pptx` | 候选人复盘（封面 + 评分图 + 结论），图表中文字体 |

默认输出到 `<面试目录>/exports/<候选人>_<岗位>_评估报告.<格式>`。

**降级**：缺 `reportlab` → PDF 跳过；缺 `python-pptx` → PPT 跳过；缺 `openpyxl` → Excel 跳过。缺任一依赖都不影响 `report.md` / `report.docx` 的正常产出。

### 5.8 发送前预览确认（强制）

向 HR 展示：
- 报告摘要（verdict + 加权得分 + 四维度均分）
- 报告全文（Markdown 渲染）
- Word 附件路径
- 收件人（HR 邮箱）

HR 确认后发送。HR 可要求修改报告内容（如调整评价措辞），agent 修改后重新预览。

### 5.9 执行发送

调 `send_html_mail([hr_email], subject, html_body, attachments=[report.docx, report.md])`：
- subject = `【面试报告】{候选人姓名} {岗位} - verdict={Strong Hire/...}`
- html_body = 报告摘要的 HTML 版本（含"详见附件完整报告"提示）
- attachments = report.docx + report.md

发送回执写入 `report-dispatch.json`。

## report-dispatch.json schema

```json
{
  "interview_id": "zhangsan-java-backend",
  "subject": "【面试报告】张三 Java后端工程师 - verdict=Lean Hire",
  "to": "hr@company.com",
  "attachments": ["report.docx", "report.md"],
  "dispatch": {"channel": "email", "status": "sent", "sent_at": "..."},
  "verdict": "Lean Hire",
  "weighted_score": 3.79,
  "sent_at": "2026-07-22T16:00:00+08:00"
}
```

## 退出条件（进入 Phase 6 的前置）

- [ ] `report.md` 已生成
- [ ] `report.docx` 已生成（docx 可用时；不可用时仅 md）
- [ ] `assessment.json` 已生成（verdict 与加权得分的机器可读结果）
- [ ] verdict 与加权得分已计算
- [ ] 报告已发送给 HR（或失败已记录并提示 HR 查看本地文件）

## 降级路径

- 无 docx 库：仅生成 `report.md`，提示 HR 可安装 python-docx 生成 Word
- 无 reportlab / python-pptx：跳过 PDF / PPT 导出，Word 与 Markdown 正常产出
- 无邮件凭证：报告存本地，提示 HR 手动查看 `report.md` / `report.docx`
- scoring.json 数据不足（某维度无评分）：报告标注 `insufficient_data`，verdict 标注 `数据不足，建议人工评估`
- 多轮面试但仅 1 轮评分：按单轮处理，`aggregate_mode = single`

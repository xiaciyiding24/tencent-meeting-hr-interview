#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试评估多格式报告导出（export_reports.py，v1.3 新增）

从 assessment.json + scoring.json 渲染为：
  - Word (.docx)  评估报告（双字体 + 真表格 + 斑马纹）
  - PDF  (.pdf)   reportlab + 中文字体
  - Excel (.xlsx) 评分表 + 团队排名（列宽自适应 + 冻结 + 染色）
  - PPT  (.pptx)  候选人复盘（封面 + 评分雷达/柱状图 + 结论）

设计要点：
- 中文字体双设置（ASCII + EastAsia），避免方块
- 字体优先级：Microsoft YaHei（中文标题）+ 宋体（中文正文）
- 缺失依赖时返回 {"error": "..."}，不抛异常
- CLI：python export_reports.py <interview-dir> [--format x] [--output path]
"""

import argparse
import json
import os
import sys
from datetime import datetime as _dt
from pathlib import Path


try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# 兼容旧代码中的 datetime.now() 调用
datetime = _dt


# ── 字体常量 ──
CN_TITLE_FONT = "Microsoft YaHei"   # 标题用雅黑
CN_BODY_FONT = "宋体"                # 正文用宋体
EN_FONT = "Arial"                    # 英文/数字用 Arial


# ============= 数据加载 =============

def load_interview_data(interview_dir):
    """从面试目录加载所有评估数据

    返回 dict 包含:
      - candidate: {name, email, role, level}
      - assessment: 从 assessment.json
      - scoring: 单轮或多轮评分
      - report_md: Phase 5 报告 markdown（可选）
    """
    interview_dir = Path(interview_dir)
    if not interview_dir.exists():
        return None

    data = {"interview_dir": str(interview_dir)}

    # 读取 interview-state.json
    state_path = interview_dir / "interview-state.json"
    if state_path.exists():
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            data["state"] = state
            data["candidate"] = state.get("candidate", {})
        except (OSError, json.JSONDecodeError):
            pass

    # 读取 assessment.json
    assessment_path = interview_dir / "assessment.json"
    if assessment_path.exists():
        try:
            with open(assessment_path, "r", encoding="utf-8") as f:
                data["assessment"] = json.load(f)
        except (OSError, json.JSONDecodeError):
            pass

    # 读取 scoring.json（单轮）
    scoring_path = interview_dir / "scoring.json"
    if scoring_path.exists():
        try:
            with open(scoring_path, "r", encoding="utf-8") as f:
                data["scoring"] = json.load(f)
        except (OSError, json.JSONDecodeError):
            pass

    # 读取多轮
    round_files = sorted(interview_dir.glob("scoring-round-*.json"))
    if round_files:
        data["rounds"] = []
        for f in round_files:
            try:
                with open(f, "r", encoding="utf-8") as rf:
                    data["rounds"].append(json.load(rf))
            except (OSError, json.JSONDecodeError):
                pass

    # 读取 Phase 5 报告
    report_path = interview_dir / "report.md"
    if report_path.exists():
        try:
            with open(report_path, "r", encoding="utf-8") as f:
                data["report_md"] = f.read()
        except OSError:
            pass

    return data


# ============= Word 导出 =============

def export_assessment_to_word(data, output_path):
    """把 assessment.json 渲染为 Word 评估报告"""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        return {"error": "需要安装 python-docx: pip install python-docx"}

    doc = Document()
    _set_doc_default_fonts(doc)

    candidate = data.get("candidate", {})
    name = candidate.get("name", "候选人")
    role = candidate.get("role", "岗位")
    level = candidate.get("level", "")

    # 标题
    p = doc.add_heading(f"面试评估报告 - {name} - {role}", level=0)
    _add_para_spacing(p, before=0, after=8)

    # 元信息
    p = doc.add_paragraph()
    p.add_run(f"生成时间：{_dt.now().strftime('%Y-%m-%d %H:%M')}")
    if level:
        p.add_run(f"   岗位级别：{level}")
    _add_para_spacing(p, before=0, after=12)

    # 评估结果
    assessment = data.get("assessment", {})
    if assessment:
        _render_assessment_in_word(doc, assessment)

    # 各维度得分
    if "dimension_scores" in assessment:
        doc.add_heading("维度评分明细", level=2)
        rows = [["维度", "均分", "题目数", "进度"]]
        for dim, info in assessment.get("dimension_scores", {}).items():
            avg = info.get("avg_display") or (
                round(info["avg"], 1) if info.get("avg") is not None else "—"
            )
            count = info.get("count", 0)
            score = info.get("avg", 0) or 0
            bar_filled = int(score / 5 * 20)
            bar = "█" * bar_filled + "░" * (20 - bar_filled)
            rows.append([_dim_name_cn(dim), str(avg), str(count), bar])
        _add_word_table(doc, rows)

    # 多轮详情
    rounds = data.get("rounds", [])
    if rounds and len(rounds) > 1:
        doc.add_heading("多轮面试详情", level=2)
        for i, r in enumerate(rounds, 1):
            p = doc.add_paragraph()
            run = p.add_run(f"第 {i} 轮")
            run.bold = True
            run.font.color.rgb = RGBColor(0, 51, 102)
            _set_run_font(run, cn_font=CN_TITLE_FONT, bold=True,
                          color=RGBColor(0, 51, 102))
            verdict = r.get("verdict", "—")
            weighted = r.get("weighted_score_display", "—")
            integrity = "诚信" if r.get("integrity_flag") else "正常"
            _add_para_spacing(p, before=8, after=2)
            doc.add_paragraph(f"加权得分：{weighted}  结论：{verdict}  诚信：{integrity}",
                              style="Normal")

    # 原始数据（如有）
    if data.get("report_md"):
        doc.add_heading("面试分析报告", level=2)
        _render_md_in_word(doc, data["report_md"])

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx"}


def _render_assessment_in_word(doc, assessment):
    """在 Word 中渲染 assessment 关键信息"""
    from docx.shared import RGBColor
    doc.add_heading("综合评估", level=2)

    # 总分 + verdict
    total = assessment.get("weighted_score_display", assessment.get("weighted_score", "—"))
    verdict = assessment.get("verdict", "—")
    integrity = assessment.get("integrity_flag", False)
    veto = assessment.get("veto_gates_triggered", [])

    p = doc.add_paragraph()
    run = p.add_run(f"加权得分：{total}  ")
    _set_run_font(run, bold=True, size_pt=14, color=RGBColor(0, 51, 102),
                  cn_font=CN_TITLE_FONT)
    run2 = p.add_run(f"  结论：{verdict}")
    # verdict 颜色
    if "Hire" in verdict and "Pass" not in verdict:
        color = RGBColor(0, 102, 0)  # 绿色
    elif "Pass" in verdict:
        color = RGBColor(192, 0, 0)  # 红色
    else:
        color = RGBColor(255, 153, 0)  # 橙色
    _set_run_font(run2, bold=True, size_pt=14, color=color, cn_font=CN_TITLE_FONT)

    # 诚信 + 否决门
    if integrity:
        p = doc.add_paragraph()
        run = p.add_run("⚠ 诚信标记：存在诚信问题")
        _set_run_font(run, bold=True, color=RGBColor(192, 0, 0))
    if veto:
        p = doc.add_paragraph()
        run = p.add_run(f"触发的否决门：{', '.join(veto)}")
        _set_run_font(run, bold=True, color=RGBColor(192, 0, 0))


def _render_md_in_word(doc, md):
    """把 markdown 简单渲染到 Word（沿用 report_docx 风格）"""
    import re
    for line in md.split("\n"):
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("|") and "|" in line[1:]:
            # 简单表格 - 跳到 _flush 处理
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith("- "):
            p = doc.add_paragraph(line[2:], style="List Bullet")
            _add_para_spacing(p, before=0, after=2)
        else:
            doc.add_paragraph(line)


# ============= PDF 导出 =============

def export_assessment_to_pdf(data, output_path):
    """把 assessment.json 渲染为 PDF 报告"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    except ImportError:
        return {"error": "需要安装 reportlab: pip install reportlab"}

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        cn_font = "STSong-Light"
    except Exception:
        cn_font = "Helvetica"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    candidate = data.get("candidate", {})
    name = candidate.get("name", "候选人")
    role = candidate.get("role", "岗位")
    level = candidate.get("level", "")
    assessment = data.get("assessment", {})

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=18, leading=24,
                                   textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=13, leading=18,
                               textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10, leading=15,
                                 textColor=HexColor("#222222"), spaceAfter=2)
    cell_style = ParagraphStyle("Cell", fontName=cn_font, fontSize=9.5, leading=13, spaceAfter=0)
    header_style = ParagraphStyle("Header", fontName=cn_font, fontSize=10, leading=13,
                                   textColor=HexColor("#FFFFFF"), spaceAfter=0)
    meta_style = ParagraphStyle("Meta", fontName=cn_font, fontSize=9, leading=12,
                                 textColor=HexColor("#888888"), alignment=1, spaceAfter=12)

    story = []
    story.append(Paragraph(_pdf_escape(f"面试评估报告 - {name} - {role}"), title_style))
    meta = f"生成时间：{_dt.now().strftime('%Y-%m-%d %H:%M')}"
    if level:
        meta += f"   岗位级别：{level}"
    story.append(Paragraph(_pdf_escape(meta), meta_style))

    # 综合评估
    if assessment:
        story.append(Paragraph("综合评估", h2_style))
        total = assessment.get("weighted_score_display", assessment.get("weighted_score", "—"))
        verdict = assessment.get("verdict", "—")
        verdict_color = ("#006600" if "Hire" in verdict and "Pass" not in verdict
                         else "#C00000" if "Pass" in verdict else "#FF9900")
        story.append(Paragraph(
            f"<b>加权得分：</b><font size='14' color='#003366'>{total}</font> "
            f"&nbsp;&nbsp;<b>结论：</b><font size='14' color='{verdict_color}'>{_pdf_escape(verdict)}</font>",
            body_style,
        ))
        if assessment.get("integrity_flag"):
            story.append(Paragraph(
                "<font color='#C00000'>⚠ 诚信标记：存在诚信问题</font>", body_style,
            ))
        if assessment.get("veto_gates_triggered"):
            story.append(Paragraph(
                f"<font color='#C00000'>触发的否决门：{_pdf_escape(', '.join(assessment['veto_gates_triggered']))}</font>",
                body_style,
            ))

        # 维度明细表
        dim_scores = assessment.get("dimension_scores", {})
        if dim_scores:
            story.append(Paragraph("维度评分明细", h2_style))
            rows = [["维度", "均分", "题目数", "进度"]]
            for dim, info in dim_scores.items():
                avg = info.get("avg_display") or (
                    round(info["avg"], 1) if info.get("avg") is not None else "—"
                )
                count = info.get("count", 0)
                score = info.get("avg", 0) or 0
                bar_filled = int(score / 5 * 20)
                bar = "█" * bar_filled + "░" * (20 - bar_filled)
                rows.append([_dim_name_cn(dim), str(avg), str(count), bar])

            tbl = _build_pdf_table(rows, cn_font, cell_style, header_style)
            if tbl:
                story.append(tbl)
                story.append(Spacer(1, 8))

        # 多轮
        rounds = data.get("rounds", [])
        if rounds and len(rounds) > 1:
            story.append(Paragraph("多轮面试详情", h2_style))
            for i, r in enumerate(rounds, 1):
                story.append(Paragraph(
                    f"<b>第 {i} 轮：</b>加权得分 {r.get('weighted_score_display', '—')} "
                    f"&nbsp;&nbsp;结论 {_pdf_escape(str(r.get('verdict', '—')))}",
                    body_style,
                ))

    # 报告 markdown
    if data.get("report_md"):
        story.append(Paragraph("面试分析报告", h2_style))
        for line in data["report_md"].split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("# "):
                story.append(Paragraph(_pdf_escape(line[2:]), h2_style))
            elif line.startswith("## "):
                story.append(Paragraph(_pdf_escape(line[3:]), h2_style))
            elif line.startswith("### "):
                story.append(Paragraph(_pdf_escape(line[4:]), body_style))
            elif line.startswith("|"):
                continue  # 表格行单独处理
            elif line.startswith("- "):
                story.append(Paragraph("• " + _pdf_escape(line[2:]), body_style))
            else:
                story.append(Paragraph(_pdf_escape(line), body_style))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}
    return {"file": str(output_path), "format": "pdf"}


def _build_pdf_table(rows, cn_font, cell_style, header_style):
    """构造 PDF 表格（双字体 + 斑马纹）"""
    from reportlab.platypus import Table, TableStyle, Paragraph
    from reportlab.lib.units import cm
    from reportlab.lib.colors import HexColor
    if not rows:
        return None
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]

    data = []
    for ri, row in enumerate(rows):
        new_row = []
        for c in row:
            style = header_style if ri == 0 else cell_style
            new_row.append(Paragraph(_pdf_escape(c) or " ", style))
        data.append(new_row)

    # 列宽
    page_width = 17 * cm
    col_widths = []
    for ci in range(n_cols):
        max_w = 0
        for row in rows:
            if ci < len(row):
                w = sum(2 if ord(ch) > 127 else 1 for ch in row[ci])
                max_w = max(max_w, w)
        col_widths.append(max(1.5, max_w * 0.4) * cm)

    total = sum(col_widths)
    if total > page_width:
        scale = page_width / total
        col_widths = [max(1.0 * cm, w * scale) for w in col_widths]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#003366")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        *[("BACKGROUND", (0, r), (-1, r), HexColor("#F0F4FA"))
          for r in range(2, len(rows), 2)],
    ]))
    return tbl


# ============= Excel 导出 =============

def export_assessment_to_excel(data, output_path):
    """把 assessment.json 渲染为 Excel 评分表（多人时附团队排名）"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return {"error": "需要安装 openpyxl: pip install openpyxl"}

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "评估结果"

    assessment = data.get("assessment", {})
    rounds = data.get("rounds", [])

    headers = ["候选人", "岗位", "级别", "加权得分", "结论", "诚信",
               "否决门", "专业", "沟通", "问题解决", "文化匹配", "维度数"]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(1, col_idx, h)
        cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="003366")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    candidate = data.get("candidate", {})
    name = candidate.get("name", "—")
    role = candidate.get("role", "—")
    level = candidate.get("level", "—")
    dim_scores = assessment.get("dimension_scores", {})

    verdict = assessment.get("verdict", "—")
    verdict_color_map = {
        "Strong Hire": "FFD700", "Lean Hire": "4CAF50",
        "Lean Pass": "FFC107", "Strong Pass": "F44336",
    }

    row_data = [
        name, role, level,
        assessment.get("weighted_score_display", "—"),
        verdict,
        "是" if assessment.get("integrity_flag") else "否",
        ", ".join(assessment.get("veto_gates_triggered", [])) or "—",
        _dim_display(dim_scores.get("professional")),
        _dim_display(dim_scores.get("communication")),
        _dim_display(dim_scores.get("problem_solving")),
        _dim_display(dim_scores.get("cultural_fit")),
        sum(d.get("count", 0) for d in dim_scores.values()),
    ]
    for ci, v in enumerate(row_data, start=1):
        cell = ws.cell(2, ci, v)
        cell.font = Font(name=EN_FONT, size=10)
        cell.alignment = Alignment(
            horizontal="left" if ci in (1, 2, 7) else "center",
            vertical="center", wrap_text=True,
        )
        # 结论染色
        if ci == 5 and v in verdict_color_map:
            cell.fill = PatternFill("solid", fgColor=verdict_color_map[v])
            cell.font = Font(name=EN_FONT, size=10, bold=True, color="FFFFFF")

    # 列宽
    col_widths = [12, 14, 8, 12, 12, 8, 16, 8, 8, 10, 10, 10]
    for ci, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 26
    ws.row_dimensions[2].height = 24

    # 边框
    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in ws.iter_rows(min_row=1, max_row=2, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = border

    # 多轮 sheet
    if rounds and len(rounds) > 1:
        _add_rounds_sheet(wb, rounds)

    # 团队排名（如果有多位候选人，单个面试不会触发，但接口预留）
    # 跳过

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return {"file": str(output_path), "format": "xlsx"}


def _add_rounds_sheet(wb, rounds):
    """添加多轮对比 sheet"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet("多轮对比")
    headers = ["轮次", "加权得分", "结论", "诚信", "专业", "沟通", "问题解决", "文化匹配"]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(1, col_idx, h)
        cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="003366")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for ri, r in enumerate(rounds, start=2):
        dim_scores = r.get("dimension_scores", {})
        row_data = [
            f"第{r.get('round', ri-1)}轮",
            r.get("weighted_score_display", "—"),
            r.get("verdict", "—"),
            "是" if r.get("integrity_flag") else "否",
            _dim_display(dim_scores.get("professional")),
            _dim_display(dim_scores.get("communication")),
            _dim_display(dim_scores.get("problem_solving")),
            _dim_display(dim_scores.get("cultural_fit")),
        ]
        for ci, v in enumerate(row_data, start=1):
            cell = ws.cell(ri, ci, v)
            cell.font = Font(name=EN_FONT, size=10)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if ri % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F0F4FA")

    col_widths = [10, 12, 14, 8, 8, 8, 10, 10]
    for ci, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24

    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in ws.iter_rows(min_row=1, max_row=len(rounds)+1, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = border


# ============= PPT 导出 =============

def export_assessment_to_ppt(data, output_path):
    """把 assessment.json 渲染为 PPT 候选人复盘（封面 + 评分图 + 结论）"""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
    except ImportError:
        return {"error": "需要安装 python-pptx: pip install python-pptx"}

    candidate = data.get("candidate", {})
    name = candidate.get("name", "候选人")
    role = candidate.get("role", "岗位")
    level = candidate.get("level", "")
    assessment = data.get("assessment", {})

    tmpl = {
        "title_size": 32, "body_size": 16,
        "accent_rgb": (0, 51, 102), "secondary_rgb": (240, 244, 250),
        "title_font": CN_TITLE_FONT, "body_font": CN_BODY_FONT,
    }

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 1. 封面
    _ppt_cover(prs, f"面试评估 · {name}",
                f"岗位：{role}  |  级别：{level or '—'}",
                tmpl)

    # 2. 综合结论
    if assessment:
        _ppt_verdict_slide(prs, assessment, name, tmpl)

        # 3. 维度评分（柱状图）
        dim_scores = assessment.get("dimension_scores", {})
        if dim_scores:
            _ppt_dimensions_slide(prs, dim_scores, tmpl)

    # 4. 多轮对比
    rounds = data.get("rounds", [])
    if rounds and len(rounds) > 1:
        _ppt_rounds_slide(prs, rounds, tmpl)

    # 5. 结束页
    _ppt_ending(prs, f"面试官：{name}", tmpl)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "slides": len(prs.slides)}


def _ppt_cover(prs, title, subtitle, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(*tmpl["accent_rgb"])
    tb = slide.shapes.add_textbox(Inches(1), Inches(2.3), Inches(11.3), Inches(2))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = title
    _ppt_set_font(run, tmpl["title_font"], tmpl["title_size"], bold=True,
                   color_rgb=RGBColor(255, 255, 255))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = subtitle
    _ppt_set_font(run2, tmpl["body_font"], 18, color_rgb=RGBColor(220, 220, 220))


def _ppt_verdict_slide(prs, assessment, name, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "综合结论", tmpl)

    total = assessment.get("weighted_score_display", "—")
    verdict = assessment.get("verdict", "—")
    integrity = assessment.get("integrity_flag", False)
    veto = assessment.get("veto_gates_triggered", [])

    tb = slide.shapes.add_textbox(Inches(2), Inches(2), Inches(9.3), Inches(3))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = f"加权得分 {total}"
    _ppt_set_font(run, tmpl["title_font"], 48, bold=True,
                   color_rgb=RGBColor(*tmpl["accent_rgb"]))

    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = f"结论：{verdict}"
    if "Hire" in verdict and "Pass" not in verdict:
        color = RGBColor(0, 102, 0)
    elif "Pass" in verdict:
        color = RGBColor(192, 0, 0)
    else:
        color = RGBColor(255, 153, 0)
    _ppt_set_font(run2, tmpl["title_font"], 32, bold=True, color_rgb=color)

    if integrity or veto:
        p3 = tf.add_paragraph()
        p3.alignment = PP_ALIGN.CENTER
        msg = []
        if integrity:
            msg.append("⚠ 诚信标记")
        if veto:
            msg.append("触发否决门：" + ", ".join(veto))
        run3 = p3.add_run()
        run3.text = "  |  ".join(msg)
        _ppt_set_font(run3, tmpl["body_font"], 16, bold=True,
                       color_rgb=RGBColor(192, 0, 0))


def _ppt_dimensions_slide(prs, dim_scores, tmpl):
    """维度评分柱状图"""
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "维度评分", tmpl)

    labels = []
    values = []
    for dim in ("professional", "communication", "problem_solving", "cultural_fit"):
        if dim in dim_scores:
            info = dim_scores[dim]
            if info.get("avg") is not None:
                labels.append(_dim_name_cn(dim))
                values.append(round(info["avg"], 2))

    if not labels:
        return

    data = CategoryChartData()
    data.categories = labels
    data.add_series("评分", values)

    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(2), Inches(1.8), Inches(9.3), Inches(5),
        data,
    )
    chart = chart_shape.chart
    chart.has_title = False
    try:
        chart.has_legend = False
    except Exception:
        pass
    _ppt_apply_chart_fonts(chart, tmpl)


def _ppt_rounds_slide(prs, rounds, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "多轮对比", tmpl)

    labels = [f"第{r.get('round', i+1)}轮" for i, r in enumerate(rounds)]
    values = [r.get("weighted_score", 0) or 0 for r in rounds]

    data = CategoryChartData()
    data.categories = labels
    data.add_series("加权得分", values)

    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(2), Inches(1.8), Inches(9.3), Inches(5),
        data,
    )
    chart = chart_shape.chart
    chart.has_title = False
    try:
        chart.has_legend = False
    except Exception:
        pass
    _ppt_apply_chart_fonts(chart, tmpl)


def _ppt_ending(prs, signature, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(*tmpl["accent_rgb"])
    tb = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(11.3), Inches(2))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "谢谢"
    _ppt_set_font(run, tmpl["title_font"], 60, bold=True,
                   color_rgb=RGBColor(255, 255, 255))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = signature
    _ppt_set_font(run2, tmpl["body_font"], 16, color_rgb=RGBColor(220, 220, 220))


def _ppt_add_title(slide, text, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    _ppt_set_font(run, tmpl["title_font"], 26, bold=True,
                   color_rgb=RGBColor(*tmpl["accent_rgb"]))


def _ppt_set_font(run, cn_font, size_pt, bold=None, color_rgb=None):
    """设置 PPT run 的双字体"""
    from pptx.util import Pt
    from pptx.oxml.ns import qn
    run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb
    run.font.name = EN_FONT
    try:
        rPr = run._r.get_or_add_rPr()
        for ea in rPr.findall(qn("a:ea")):
            rPr.remove(ea)
        ea = rPr.makeelement(qn("a:ea"), {"typeface": cn_font})
        rPr.append(ea)
        for hint in rPr.findall(qn("a:hint")):
            rPr.remove(hint)
        hint = rPr.makeelement(qn("a:hint"), {"val": "eastAsia"})
        rPr.append(hint)
    except Exception:
        pass


def _ppt_apply_chart_fonts(chart, tmpl):
    """PPT 图表中文字体注入（c:txPr + a:rPr）"""
    from pptx.oxml.ns import qn
    try:
        cn_font = tmpl["title_font"]
        en_font = EN_FONT
        chart_xml = chart._chartSpace

        # 注入/更新 c:txPr
        txPr = chart_xml.find(qn("c:txPr"))
        if txPr is None:
            txPr = chart_xml.makeelement(qn("c:txPr"), {})
            chart_xml.append(txPr)
        for child_tag in ("a:bodyPr", "a:lstStyle", "a:p"):
            child = txPr.find(qn(child_tag))
            if child is None:
                child = txPr.makeelement(qn(child_tag), {})
                txPr.append(child)
        p_elem = txPr.find(qn("a:p"))
        for tag in ("a:pPr", "a:defRPr", "a:endParaRPr"):
            el = p_elem.find(qn(tag))
            if el is not None:
                p_elem.remove(el)
        pPr = p_elem.makeelement(qn("a:pPr"), {})
        defRPr = pPr.makeelement(qn("a:defRPr"), {"sz": "1800"})
        for tag in ("a:latin", "a:ea", "a:hint"):
            for el in defRPr.findall(qn(tag)):
                defRPr.remove(el)
        defRPr.append(defRPr.makeelement(qn("a:latin"), {"typeface": en_font}))
        defRPr.append(defRPr.makeelement(qn("a:ea"), {"typeface": cn_font}))
        defRPr.append(defRPr.makeelement(qn("a:hint"), {"val": "eastAsia"}))
        pPr.append(defRPr)
        p_elem.insert(0, pPr)
        endParaRPr = p_elem.makeelement(qn("a:endParaRPr"), {"lang": "en-US"})
        endParaRPr.append(endParaRPr.makeelement(qn("a:latin"), {"typeface": en_font}))
        endParaRPr.append(endParaRPr.makeelement(qn("a:ea"), {"typeface": cn_font}))
        endParaRPr.append(endParaRPr.makeelement(qn("a:hint"), {"val": "eastAsia"}))
        p_elem.append(endParaRPr)

        # 同步所有 a:rPr
        for rPr in chart_xml.iter(qn("a:rPr")):
            for tag in ("a:latin", "a:ea"):
                for el in rPr.findall(qn(tag)):
                    rPr.remove(el)
            rPr.append(rPr.makeelement(qn("a:latin"), {"typeface": en_font}))
            rPr.append(rPr.makeelement(qn("a:ea"), {"typeface": cn_font}))
            for hint in rPr.findall(qn("a:hint")):
                rPr.remove(hint)
            rPr.append(rPr.makeelement(qn("a:hint"), {"val": "eastAsia"}))
    except Exception:
        pass


# ============= 内部辅助 =============

def _set_doc_default_fonts(doc):
    """设置 Word 默认字体 + 标题样式"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    try:
        normal = doc.styles["Normal"]
        normal.font.name = EN_FONT
        normal.font.size = Pt(11)
        rpr = normal.element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), CN_BODY_FONT)
        rfonts.set(qn("w:cs"), EN_FONT)
        rpr.append(rfonts)
    except Exception:
        pass

    for h_idx, h_size, h_color in [(1, 18, (0, 51, 102)),
                                     (2, 14, (0, 51, 102)),
                                     (3, 12, (51, 51, 51))]:
        try:
            heading = doc.styles[f"Heading {h_idx}"]
            from docx.shared import RGBColor
            heading.font.name = EN_FONT
            heading.font.size = Pt(h_size)
            heading.font.bold = True
            heading.font.color.rgb = RGBColor(*h_color)
            rpr = heading.element.get_or_add_rPr()
            for ea in rpr.findall(qn("w:rFonts")):
                rpr.remove(ea)
            rfonts = OxmlElement("w:rFonts")
            rfonts.set(qn("w:ascii"), EN_FONT)
            rfonts.set(qn("w:hAnsi"), EN_FONT)
            rfonts.set(qn("w:eastAsia"), CN_TITLE_FONT)
            rfonts.set(qn("w:cs"), EN_FONT)
            rpr.append(rfonts)
        except KeyError:
            pass


def _set_run_font(run, size_pt=None, bold=None, color=None, cn_font=None):
    """设置 run 的双字体"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    if cn_font is None:
        cn_font = CN_BODY_FONT
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    run.font.name = EN_FONT
    try:
        rpr = run._element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), cn_font)
        rpr.append(rfonts)
    except Exception:
        pass


def _add_para_spacing(paragraph, before=0, after=0):
    """段落间距"""
    from docx.shared import Pt
    try:
        pf = paragraph.paragraph_format
        if before:
            pf.space_before = Pt(before)
        if after:
            pf.space_after = Pt(after)
    except Exception:
        pass


def _set_cell_bg(cell, hex_color):
    """Word 单元格底色"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    try:
        tcPr = cell._tc.get_or_add_tcPr()
        for sh in tcPr.findall(qn("w:shd")):
            tcPr.remove(sh)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        tcPr.append(shd)
    except Exception:
        pass


def _add_word_table(doc, rows, header_color="003366", stripe_color="F0F4FA"):
    """添加 Word 真表格（双字体 + 斑马纹）"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor
    if not rows:
        return
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]
    n_rows = len(rows)

    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.style = "Light Grid Accent 1"

    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            cell.text = ""
            p = cell.paragraphs[0]
            run = p.add_run(str(val))
            run.font.size = Pt(10)
            _set_run_font(run)
            if ri == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(255, 255, 255)
                _set_cell_bg(cell, header_color)
            elif ri % 2 == 0:
                _set_cell_bg(cell, stripe_color)


def _dim_name_cn(dim):
    """维度中文名"""
    return {
        "professional": "专业技能/技术能力",
        "communication": "沟通表达能力",
        "problem_solving": "问题解决/逻辑思维",
        "cultural_fit": "文化匹配度",
    }.get(dim, dim)


def _dim_display(info):
    """维度展示值"""
    if not info:
        return "—"
    if info.get("avg_display") is not None:
        return info["avg_display"]
    avg = info.get("avg")
    if avg is None:
        return "—"
    return round(avg, 1)


def _pdf_escape(text):
    """reportlab Paragraph 特殊字符转义"""
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


# ============= CLI =============

def main():
    parser = argparse.ArgumentParser(
        description="面试评估多格式报告导出（Word/PDF/Excel/PPT）",
    )
    parser.add_argument("interview_dir", nargs="?", default=None,
                        help="面试目录（含 assessment.json）。--demo 时可省略")
    parser.add_argument("--format", choices=["docx", "pdf", "xlsx", "pptx", "all"],
                        default="all", help="输出格式（默认 all）")
    parser.add_argument("--output", "-o", help="输出文件名前缀（默认: <dir>/exports/<name>）")
    parser.add_argument("--demo", action="store_true",
                        help="用内置示例数据演示（无需 interview 目录）")
    args = parser.parse_args()

    if args.demo:
        data = _demo_data()
    else:
        data = load_interview_data(args.interview_dir)
        if not data:
            print(f"错误: 面试目录不存在或为空: {args.interview_dir}", file=sys.stderr)
            return 2

    candidate = data.get("candidate", {})
    name = candidate.get("name", "candidate")
    role = candidate.get("role", "interview")
    if args.output:
        base = str(args.output)
    elif args.demo or not args.interview_dir:
        # --demo 可不带 interview_dir，落到当前目录，避免 Path(None) 崩溃
        base = str(Path.cwd() / "exports" / f"{name}_{role}_评估报告")
    else:
        base = str(Path(args.interview_dir) / "exports" / f"{name}_{role}_评估报告")
    base = base.rsplit(".", 1)[0] if "." in base else base
    Path(base).parent.mkdir(parents=True, exist_ok=True)

    formats = (["docx", "pdf", "xlsx", "pptx"] if args.format == "all"
               else [args.format])
    results = []
    for fmt in formats:
        out = f"{base}.{fmt}"
        if fmt == "docx":
            r = export_assessment_to_word(data, out)
        elif fmt == "pdf":
            r = export_assessment_to_pdf(data, out)
        elif fmt == "xlsx":
            r = export_assessment_to_excel(data, out)
        elif fmt == "pptx":
            r = export_assessment_to_ppt(data, out)
        else:
            continue
        results.append(r)

    for r in results:
        if "error" in r:
            print(f"❌ {r['error']}")
        else:
            print(f"✅ {r.get('format', '?').upper()}: {r.get('file', '?')}")
    return 0


def _demo_data():
    """内置示例数据"""
    return {
        "interview_dir": "(demo)",
        "candidate": {
            "name": "张三",
            "email": "zhangsan@example.com",
            "role": "Java后端",
            "level": "中级",
        },
        "assessment": {
            "round": 1,
            "position_level": "中级",
            "weights": {"professional": 0.35, "communication": 0.20,
                         "problem_solving": 0.30, "cultural_fit": 0.15},
            "dimension_scores": {
                "professional": {"avg": 4.2, "avg_display": 4.2,
                                   "count": 5, "scores": [4, 4, 5, 4, 4]},
                "communication": {"avg": 3.8, "avg_display": 3.8,
                                    "count": 3, "scores": [4, 3, 4]},
                "problem_solving": {"avg": 4.0, "avg_display": 4.0,
                                      "count": 4, "scores": [4, 4, 4, 4]},
                "cultural_fit": {"avg": 4.5, "avg_display": 4.5,
                                   "count": 2, "scores": [5, 4]},
            },
            "weighted_score": 4.07,
            "weighted_score_display": 4.07,
            "verdict": "Lean Hire",
            "threshold_verdict": "Lean Hire",
            "veto_gates_triggered": [],
            "integrity_flag": False,
        },
        "report_md": """# 张三 面试分析报告

## 1. 基本信息

| 项目 | 内容 |
|------|------|
| 候选人 | 张三 |
| 应聘岗位 | Java后端 |
| 面试轮次 | 1 |

## 2. 综合评估

- 专业知识扎实，5 年 Java 后端经验
- 沟通清晰，逻辑严谨
- 问题解决能力强，能快速定位问题

## 3. 改进建议

- 建议加强分布式系统设计经验
- 可以多参与跨部门沟通项目
""",
    }


if __name__ == "__main__":
    sys.exit(main())

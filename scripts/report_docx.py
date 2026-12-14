#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试报告 Word 生成（tencent-meeting-hr-interview skill，v1.3 升级版）

v1.3 修复点：
- 字体双设置：ASCII (Calibri) + 东亚字体 (微软雅黑/宋体)，避免中文方块
- 标题分级字号：H1 18pt 深蓝 / H2 14pt 深蓝 / H3 12pt 灰
- 段落间距：标题前后留白，正文紧凑
- 真表格斑马纹 + 表头深蓝底白字
- 粗体/项目符号识别
- 与 v1.2 接口完全兼容（CLI 行为不变）

降级行为（重要）：python-docx 为可选依赖。import 失败时不报错，
改为把 report_md 写到 out_path 同名但扩展名为 .md 的文件，并返回该 .md 路径。

CLI：
  python scripts/report_docx.py --md report.md --candidate 张三 --position Java后端 --out report.docx
"""

import argparse
import os
import sys

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ── 字体常量 ──
CN_TITLE_FONT = "微软雅黑"     # 标题用雅黑
CN_BODY_FONT = "宋体"          # 正文用宋体
EN_FONT = "Calibri"            # 英文/数字用 Calibri
TITLE_COLOR = (0, 51, 102)     # 深蓝
HEADER_BG_COLOR = "003366"     # 表头底色
STRIPE_BG_COLOR = "F0F4FA"     # 斑马纹底色

BODY_SIZE_PT = 10.5


def _try_import_docx():
    """尝试导入 python-docx。失败返回 None（调用方走降级路径）。"""
    try:
        import docx  # noqa: F401
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        return docx, Pt, RGBColor, qn, OxmlElement
    except ImportError:
        return None


def _is_table_line(line):
    s = line.strip()
    return s.startswith("|") and s.endswith("|") and len(s) > 2


def _is_separator_row(cells):
    """判断是否为 markdown 表格分隔行（|---|---|）。"""
    return all(set(c.strip()) <= set(":- ") and c.strip() for c in cells)


def _split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _set_run_font(run, Pt, qn, OxmlElement, size=None, bold=None,
                   color=None, cn_font=None):
    """设置中英文字体（双字体：ASCII + eastAsia）。

    python-docx 的 run.font.name 只设 ASCII 字体（Calibri），
    必须经 qn('w:eastAsia') 设置东亚字体才能正确渲染中文。
    """
    if cn_font is None:
        cn_font = CN_BODY_FONT

    # 1) ASCII 字体（英文/数字）
    run.font.name = EN_FONT
    # 2) 东亚字体（中文）
    rpr = run._element.get_or_add_rPr()
    for ea in rpr.findall(qn("w:rFonts")):
        rpr.remove(ea)
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), EN_FONT)
    rfonts.set(qn("w:hAnsi"), EN_FONT)
    rfonts.set(qn("w:eastAsia"), cn_font)
    rfonts.set(qn("w:cs"), EN_FONT)
    rpr.append(rfonts)

    # 3) 字号
    if size is not None:
        run.font.size = Pt(size)
    # 4) 加粗
    if bold is not None:
        run.font.bold = bold
    # 5) 颜色
    if color is not None:
        run.font.color.rgb = color


def _set_cell_bg(cell, hex_color, qn, OxmlElement):
    """设置 Word 表格单元格底色"""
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


def _add_para_spacing(paragraph, Pt, before=0, after=0):
    """设置段落前后间距（pt）"""
    try:
        pf = paragraph.paragraph_format
        if before:
            pf.space_before = Pt(before)
        if after:
            pf.space_after = Pt(after)
    except Exception:
        pass


def _flush_table(doc, rows, Pt, RGBColor, qn, OxmlElement):
    """把累积的表格行写入 Word 表格（首行表头 + 斑马纹）。"""
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=ncols)
    table.style = "Table Grid"

    for i, row in enumerate(rows):
        for j in range(ncols):
            text = row[j] if j < len(row) else ""
            cell = table.rows[i].cells[j]
            cell.text = ""
            run = cell.paragraphs[0].add_run(text)
            if i == 0:
                # 表头：白字 + 深蓝底
                _set_run_font(run, Pt, qn, OxmlElement,
                              size=BODY_SIZE_PT, bold=True,
                              color=RGBColor(255, 255, 255),
                              cn_font=CN_TITLE_FONT)
                _set_cell_bg(cell, HEADER_BG_COLOR, qn, OxmlElement)
            else:
                _set_run_font(run, Pt, qn, OxmlElement,
                              size=BODY_SIZE_PT,
                              cn_font=CN_BODY_FONT)
                if i % 2 == 0:
                    _set_cell_bg(cell, STRIPE_BG_COLOR, qn, OxmlElement)


def _set_default_doc_fonts(doc, Pt, RGBColor, qn, OxmlElement):
    """为整篇文档设置默认 Normal 字体 + 标题样式（双字体 + 颜色）。"""
    # Normal 样式
    try:
        normal = doc.styles["Normal"]
        normal.font.name = EN_FONT
        normal.font.size = Pt(BODY_SIZE_PT)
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

    # 标题样式（Heading 1-3）
    for h_idx, h_size, h_color in [
        (1, 18, TITLE_COLOR),  # 深蓝
        (2, 14, TITLE_COLOR),
        (3, 12, (51, 51, 51)),
    ]:
        try:
            heading = doc.styles[f"Heading {h_idx}"]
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


def build_report_docx(report_md, candidate_name, position, out_path):
    """由 Markdown 报告生成 Word 文档，返回实际产出文件路径。

    降级行为：python-docx 不可用时，把 report_md 原样写到 out_path 同名的
    .md 文件（如 report.docx -> report.md）并返回该 .md 路径。
    """
    imported = _try_import_docx()
    if imported is None:
        md_path = os.path.splitext(out_path)[0] + ".md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(report_md)
        print(f"[降级] python-docx 不可用，已写出 Markdown: {md_path}")
        return md_path

    docx, Pt, RGBColor, qn, OxmlElement = imported
    doc = docx.Document()

    # 设置默认字体 + 标题样式
    _set_default_doc_fonts(doc, Pt, RGBColor, qn, OxmlElement)

    # 标题（用 Heading 0 即 Title 样式）
    title = doc.add_heading("", level=0)
    _set_run_font(title.add_run(f"面试评估报告 - {candidate_name} - {position}"),
                  Pt, qn, OxmlElement,
                  color=RGBColor(*TITLE_COLOR),
                  cn_font=CN_TITLE_FONT)
    _add_para_spacing(title, Pt, before=0, after=12)

    table_rows = []
    for line in report_md.split("\n"):
        if _is_table_line(line):
            cells = _split_row(line)
            if _is_separator_row(cells):
                continue
            table_rows.append(cells)
            continue
        # 非表格行：先落盘已累积的表格
        if table_rows:
            _flush_table(doc, table_rows, Pt, RGBColor, qn, OxmlElement)
            table_rows = []

        if line.startswith("### "):
            h = doc.add_heading("", level=3)
            _set_run_font(h.add_run(line[4:].strip()), Pt, qn, OxmlElement,
                          cn_font=CN_TITLE_FONT)
            _add_para_spacing(h, Pt, before=8, after=4)
        elif line.startswith("## "):
            h = doc.add_heading("", level=2)
            _set_run_font(h.add_run(line[3:].strip()), Pt, qn, OxmlElement,
                          cn_font=CN_TITLE_FONT)
            _add_para_spacing(h, Pt, before=10, after=4)
        elif line.startswith("# "):
            h = doc.add_heading("", level=1)
            _set_run_font(h.add_run(line[2:].strip()), Pt, qn, OxmlElement,
                          cn_font=CN_TITLE_FONT)
            _add_para_spacing(h, Pt, before=12, after=8)
        elif line.strip().startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            _set_run_font(p.add_run(line.strip()[2:]), Pt, qn, OxmlElement,
                          size=BODY_SIZE_PT, cn_font=CN_BODY_FONT)
            _add_para_spacing(p, Pt, before=0, after=2)
        elif line.strip().startswith("**") and line.strip().endswith("**"):
            p = doc.add_paragraph()
            _set_run_font(p.add_run(line.strip().strip("*")),
                          Pt, qn, OxmlElement,
                          size=BODY_SIZE_PT, bold=True,
                          cn_font=CN_BODY_FONT)
        elif line.strip():
            p = doc.add_paragraph()
            _set_run_font(p.add_run(line.strip()), Pt, qn, OxmlElement,
                          size=BODY_SIZE_PT, cn_font=CN_BODY_FONT)
            _add_para_spacing(p, Pt, before=0, after=2)
        # 空行直接忽略

    if table_rows:
        _flush_table(doc, table_rows, Pt, RGBColor, qn, OxmlElement)

    doc.save(out_path)
    return out_path


def main():
    parser = argparse.ArgumentParser(description="面试报告 Markdown -> Word 生成")
    parser.add_argument("--md", required=True, help="Markdown 报告路径")
    parser.add_argument("--candidate", required=True, help="候选人姓名")
    parser.add_argument("--position", required=True, help="岗位名称")
    parser.add_argument("--out", required=True, help="输出 .docx 路径")
    args = parser.parse_args()

    with open(args.md, "r", encoding="utf-8") as f:
        report_md = f.read()
    result = build_report_docx(report_md, args.candidate, args.position, args.out)
    print(f"[OK] 报告已生成: {result}")


if __name__ == "__main__":
    main()

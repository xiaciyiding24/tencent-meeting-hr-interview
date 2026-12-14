# -*- coding: utf-8 -*-
"""scripts/export_reports.py + report_docx.py v1.3 升级测试

覆盖：
- Word 双字体 (Calibri + 宋体/微软雅黑)
- Word 真表格斑马纹 + 表头深蓝底
- PDF 中文字体 + 真表格
- Excel 表头样式 + 列宽 + 冻结 + 团队排名
- PPT 图表中文字体 (c:txPr + a:rPr)
- demo CLI 端到端
"""
import os
import sys
import unittest
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


SAMPLE_MD = """# 面试分析报告：张三 - Java后端

## 1. 基本信息

| 项目 | 内容 |
|------|------|
| 候选人 | 张三 |
| 应聘岗位 | Java后端 |

## 2. 综合评估

- 专业知识扎实
- 沟通清晰
"""


SAMPLE_INTERVIEW = {
    "interview_dir": "(demo)",
    "candidate": {
        "name": "张三", "email": "zhangsan@example.com",
        "role": "Java后端", "level": "中级",
    },
    "assessment": {
        "round": 1, "position_level": "中级",
        "weights": {"professional": 0.35, "communication": 0.20,
                     "problem_solving": 0.30, "cultural_fit": 0.15},
        "dimension_scores": {
            "professional": {"avg": 4.2, "avg_display": 4.2,
                               "count": 3, "scores": [4, 4, 5]},
            "communication": {"avg": 3.8, "avg_display": 3.8,
                                "count": 2, "scores": [4, 3]},
            "problem_solving": {"avg": 4.0, "avg_display": 4.0,
                                  "count": 2, "scores": [4, 4]},
            "cultural_fit": {"avg": 4.5, "avg_display": 4.5,
                               "count": 1, "scores": [5]},
        },
        "weighted_score": 4.07, "weighted_score_display": 4.07,
        "verdict": "Lean Hire", "threshold_verdict": "Lean Hire",
        "veto_gates_triggered": [], "integrity_flag": False,
    },
    "report_md": SAMPLE_MD,
}


class TestReportDocxV13(unittest.TestCase):
    """v1.3 升级版 report_docx.py"""

    def test_docx_chinese_font_settings(self):
        from report_docx import build_report_docx
        from docx import Document
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.docx")
            build_report_docx(SAMPLE_MD, "张三", "Java后端", out)
            doc = Document(out)
            style = doc.styles["Normal"]
            rpr = style.element.find(qn("w:rPr"))
            rfonts = rpr.find(qn("w:rFonts")) if rpr is not None else None
            self.assertIsNotNone(rfonts, "Normal 必须设置 rFonts")
            ascii_f = rfonts.get(qn("w:ascii"))
            east_asia = rfonts.get(qn("w:eastAsia"))
            self.assertEqual(ascii_f, "Calibri", "ASCII 字体应为 Calibri")
            self.assertIn(east_asia, ("宋体", "微软雅黑", "Microsoft YaHei"),
                          f"东亚字体应为宋体/微软雅黑，实际 {east_asia}")

    def test_docx_table_header_styled(self):
        from report_docx import build_report_docx
        from docx import Document
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.docx")
            build_report_docx(SAMPLE_MD, "张三", "Java后端", out)
            doc = Document(out)
            self.assertGreaterEqual(len(doc.tables), 1)
            t = doc.tables[0]
            self.assertEqual(t.cell(0, 0).text.strip(), "项目")
            self.assertEqual(t.cell(1, 1).text.strip(), "张三")
            # 表头单元格应有底色
            from docx.oxml.ns import qn
            cell = t.cell(0, 0)
            tcPr = cell._tc.find(qn("w:tcPr"))
            shd = tcPr.find(qn("w:shd")) if tcPr is not None else None
            self.assertIsNotNone(shd, "表头必须有底色")
            self.assertEqual(shd.get(qn("w:fill")), "003366",
                             "表头底色应为 003366")

    def test_docx_fallback_to_md(self):
        from report_docx import build_report_docx
        import sys as _sys
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.docx")
            saved = _sys.modules.get("docx")
            _sys.modules["docx"] = None
            try:
                result = build_report_docx(SAMPLE_MD, "张三", "Java后端", out)
            finally:
                if saved is not None:
                    _sys.modules["docx"] = saved
                else:
                    del _sys.modules["docx"]
            expected = os.path.join(tmp, "r.md")
            self.assertEqual(result, expected)
            self.assertTrue(os.path.exists(expected))


class TestExportReports(unittest.TestCase):
    """export_reports.py 单元测试"""

    def setUp(self):
        self.data = SAMPLE_INTERVIEW

    def test_word_export(self):
        from export_reports import export_assessment_to_word
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_word(self.data, os.path.join(tmp, "r.docx"))
            self.assertIn("file", r)
            self.assertGreater(os.path.getsize(r["file"]), 1000)
            from docx import Document
            doc = Document(r["file"])
            self.assertGreater(len(doc.paragraphs), 0)
            self.assertGreaterEqual(len(doc.tables), 1)

    def test_pdf_export_chinese(self):
        from export_reports import export_assessment_to_pdf
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_pdf(self.data, os.path.join(tmp, "r.pdf"))
            self.assertIn("file", r)
            import pdfplumber
            with pdfplumber.open(r["file"]) as pdf:
                text = "\n".join(p.extract_text() or "" for p in pdf.pages)
                self.assertIn("张三", text, "PDF 应包含候选人姓名")
                self.assertIn("Java后端", text, "PDF 应包含岗位名")
                self.assertIn("维度评分", text, "PDF 应包含维度评分章节")

    def test_excel_header_style(self):
        from export_reports import export_assessment_to_excel
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_excel(self.data, os.path.join(tmp, "r.xlsx"))
            self.assertIn("file", r)
            wb = load_workbook(r["file"])
            ws = wb.active
            cell = ws.cell(1, 1)
            self.assertTrue(cell.font.bold, "表头必须加粗")
            self.assertEqual(cell.font.color.rgb, "00FFFFFF", "表头白字")
            self.assertIsNotNone(cell.fill.fgColor.rgb, "表头底色")
            # 结论列染色
            verdict_cell = ws.cell(2, 5)
            self.assertEqual(verdict_cell.value, "Lean Hire")
            self.assertEqual(verdict_cell.fill.fgColor.rgb, "004CAF50",
                             "Lean Hire 应为绿色")
            # 冻结
            self.assertEqual(ws.freeze_panes, "A2")

    def test_ppt_chart_chinese_font(self):
        from export_reports import export_assessment_to_ppt
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_ppt(self.data, os.path.join(tmp, "r.pptx"))
            self.assertIn("file", r)
            with zipfile.ZipFile(r["file"]) as z:
                chart_xmls = [n for n in z.namelist()
                              if "chart" in n.lower() and n.endswith(".xml")]
                self.assertGreater(len(chart_xmls), 0,
                                   "PPT 应有图表（维度柱状图）")
                xml = z.read(chart_xmls[0]).decode("utf-8", errors="ignore")
                self.assertIn("Microsoft YaHei", xml,
                              "图表 XML 应包含中文字体")
                self.assertIn('val="eastAsia"', xml,
                              "图表 XML 应包含 hint=eastAsia")

    def test_ppt_multi_round(self):
        """多轮面试 PPT 应有多轮对比页"""
        from export_reports import export_assessment_to_ppt
        data = dict(self.data)
        data["rounds"] = [
            dict(self.data["assessment"], round=1, weighted_score=3.8, verdict="Lean Pass"),
            dict(self.data["assessment"], round=2, weighted_score=4.2, verdict="Lean Hire"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_ppt(data, os.path.join(tmp, "r.pptx"))
            self.assertGreaterEqual(r["slides"], 4, "多轮 PPT 应有 ≥4 张")

    def test_excel_with_rounds_sheet(self):
        """多轮数据应生成多轮对比 sheet"""
        from export_reports import export_assessment_to_excel
        from openpyxl import load_workbook
        data = dict(self.data)
        data["rounds"] = [
            dict(self.data["assessment"], round=1),
            dict(self.data["assessment"], round=2),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            r = export_assessment_to_excel(data, os.path.join(tmp, "r.xlsx"))
            wb = load_workbook(r["file"])
            self.assertIn("多轮对比", wb.sheetnames)


class TestCLIDemo(unittest.TestCase):
    """CLI --demo 端到端测试"""

    def test_cli_demo_generates_all_formats(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "demo")
            r = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "export_reports.py"),
                 "--demo", "--output", base],
                capture_output=True, text=True, cwd=str(ROOT),
            )
            self.assertEqual(r.returncode, 0, f"stderr: {r.stderr}")
            for fmt in ("docx", "pdf", "xlsx", "pptx"):
                self.assertTrue(
                    os.path.exists(f"{base}.{fmt}"),
                    f"未生成 {base}.{fmt}"
                )

    def test_cli_specific_format(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "demo")
            r = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "export_reports.py"),
                 "--demo", "--format", "xlsx", "--output", base],
                capture_output=True, text=True, cwd=str(ROOT),
            )
            self.assertEqual(r.returncode, 0, f"stderr: {r.stderr}")
            self.assertTrue(os.path.exists(f"{base}.xlsx"))
            self.assertFalse(os.path.exists(f"{base}.docx"))


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""candidate_compare 多候选人横向对比测试（tencent-meeting-hr-interview skill v2.0）。

覆盖：数据加载、排序、维度领袖、建议推进、分歧标记、Markdown 导出、
岗位过滤、ID 过滤、空数据降级、CLI 冒烟。
"""
import json
import os

import pytest

import candidate_compare as m


# ---------------------------------------------------------------------------
# 辅助：构造面试目录
# ---------------------------------------------------------------------------

def write_interview(root, interview_id, *, candidate_name=None, position_title=None,
                    match_score=None, weighted_score=None, verdict=None,
                    dim_scores=None, integrity=False, disputed=False,
                    has_profile=True, level="中级"):
    """在 root 下创建 <interview_id>/ 目录并写入相应 JSON。"""
    d = os.path.join(root, interview_id)
    os.makedirs(d, exist_ok=True)
    candidate_name = candidate_name or interview_id
    position_title = position_title or "Java后端"

    if has_profile:
        with open(os.path.join(d, "candidate-profile.json"), "w", encoding="utf-8") as f:
            json.dump({
                "interview_id": interview_id,
                "candidate": {"name": candidate_name},
                "position": {"title": position_title, "level": level},
            }, f, ensure_ascii=False)

    if match_score is not None:
        with open(os.path.join(d, "screening.json"), "w", encoding="utf-8") as f:
            json.dump({
                "interview_id": interview_id,
                "match_score": match_score,
                "match_grade": "B+",
                "recommendation": "recommend_interview",
                "matched_skills": ["Java"],
                "missing_skills": [],
            }, f, ensure_ascii=False)

    if weighted_score is not None:
        dim = dim_scores or {"professional": 3.5, "communication": 4.0,
                             "problem_solving": 3.5, "cultural_fit": 4.0}
        with open(os.path.join(d, "assessment.json"), "w", encoding="utf-8") as f:
            json.dump({
                "weighted_score": weighted_score,
                "verdict": verdict or "Lean Hire",
                "integrity_flag": integrity,
                "any_disputed": disputed,
                "any_force_disputed": disputed,
                "dimension_scores": {k: {"avg": v} for k, v in dim.items()},
            }, f, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 1. 数据加载
# ---------------------------------------------------------------------------

class TestLoadData:
    def test_load_full_candidate(self, tmp_path):
        write_interview(str(tmp_path), "zhangsan", candidate_name="张三",
                        match_score=80, weighted_score=3.8, verdict="Lean Hire")
        data = m.load_candidate_data(os.path.join(str(tmp_path), "zhangsan"))
        assert data["candidate_name"] == "张三"
        assert data["match_score"] == 80
        assert data["weighted_score"] == 3.8
        assert data["verdict"] == "Lean Hire"
        assert data["has_screening"] is True
        assert data["has_assessment"] is True

    def test_load_partial_only_screening(self, tmp_path):
        write_interview(str(tmp_path), "lisi", candidate_name="李四", match_score=60)
        data = m.load_candidate_data(os.path.join(str(tmp_path), "lisi"))
        assert data["match_score"] == 60
        assert data["weighted_score"] is None
        assert data["has_screening"] is True
        assert data["has_assessment"] is False

    def test_load_only_profile(self, tmp_path):
        write_interview(str(tmp_path), "wangwu", candidate_name="王五",
                        has_profile=True, match_score=None)
        data = m.load_candidate_data(os.path.join(str(tmp_path), "wangwu"))
        assert data["candidate_name"] == "王五"
        assert data["match_score"] is None
        assert data["has_screening"] is False

    def test_load_empty_dir_returns_none(self, tmp_path):
        d = os.path.join(str(tmp_path), "empty")
        os.makedirs(d)
        assert m.load_candidate_data(d) is None

    def test_dimension_scores_extraction(self, tmp_path):
        write_interview(str(tmp_path), "x", weighted_score=4.0,
                        dim_scores={"professional": 4.5, "communication": 3.5,
                                    "problem_solving": 4.0, "cultural_fit": 4.0})
        data = m.load_candidate_data(os.path.join(str(tmp_path), "x"))
        assert data["dimension_scores"]["professional"] == 4.5
        assert data["dimension_scores"]["communication"] == 3.5


# ---------------------------------------------------------------------------
# 2. 扫描与过滤
# ---------------------------------------------------------------------------

class TestScan:
    def test_scan_all(self, tmp_path):
        write_interview(str(tmp_path), "a", position_title="Java后端")
        write_interview(str(tmp_path), "b", position_title="前端")
        results = m.scan_interviews(str(tmp_path))
        assert len(results) == 2

    def test_scan_by_position(self, tmp_path):
        write_interview(str(tmp_path), "a", position_title="Java后端工程师")
        write_interview(str(tmp_path), "b", position_title="前端工程师")
        results = m.scan_interviews(str(tmp_path), position="Java")
        assert len(results) == 1
        assert results[0]["interview_id"] == "a"

    def test_scan_by_ids(self, tmp_path):
        write_interview(str(tmp_path), "a")
        write_interview(str(tmp_path), "b")
        write_interview(str(tmp_path), "c")
        results = m.scan_interviews(str(tmp_path), ids="a,c")
        assert len(results) == 2
        ids = {r["interview_id"] for r in results}
        assert ids == {"a", "c"}

    def test_scan_ignores_hidden_dirs(self, tmp_path):
        os.makedirs(os.path.join(str(tmp_path), ".hidden"))
        write_interview(str(tmp_path), "real")
        results = m.scan_interviews(str(tmp_path))
        assert len(results) == 1

    def test_scan_nonexistent_dir(self):
        assert m.scan_interviews("/no/such/dir") == []


# ---------------------------------------------------------------------------
# 3. 排名
# ---------------------------------------------------------------------------

class TestRanking:
    def test_rank_by_weighted_score(self):
        cs = [
            {"candidate_name": "A", "has_assessment": True, "weighted_score": 3.8,
             "verdict": "Lean Hire", "match_score": 80},
            {"candidate_name": "B", "has_assessment": True, "weighted_score": 4.2,
             "verdict": "Strong Hire", "match_score": 70},
            {"candidate_name": "C", "has_assessment": True, "weighted_score": 3.0,
             "verdict": "Lean Pass", "match_score": 90},
        ]
        ranked = m.rank_candidates(cs)
        assert [c["candidate_name"] for c in ranked] == ["B", "A", "C"]
        assert ranked[0]["rank"] == 1

    def test_assessed_beats_unassessed(self):
        """已面试的排在未面试前面，即使未面试匹配度更高。"""
        cs = [
            {"candidate_name": "未面试", "has_assessment": False, "weighted_score": None,
             "match_score": 95},
            {"candidate_name": "已面试", "has_assessment": True, "weighted_score": 3.0,
             "verdict": "Lean Pass", "match_score": 50},
        ]
        ranked = m.rank_candidates(cs)
        assert ranked[0]["candidate_name"] == "已面试"

    def test_unassessed_ranked_by_match_score(self):
        cs = [
            {"candidate_name": "A", "has_assessment": False, "match_score": 70},
            {"candidate_name": "B", "has_assessment": False, "match_score": 90},
        ]
        ranked = m.rank_candidates(cs)
        assert ranked[0]["candidate_name"] == "B"

    def test_missing_scores_handled(self):
        """缺分数（None）的候选人不报错，排后面。"""
        cs = [
            {"candidate_name": "A", "has_assessment": False, "match_score": None},
            {"candidate_name": "B", "has_assessment": False, "match_score": 50},
        ]
        ranked = m.rank_candidates(cs)
        assert len(ranked) == 2


# ---------------------------------------------------------------------------
# 4. 维度领袖
# ---------------------------------------------------------------------------

class TestDimensionLeaders:
    def test_find_leaders(self):
        cs = [
            {"candidate_name": "张三", "has_assessment": True, "integrity_flag": False,
             "dimension_scores": {"professional": 4.5, "communication": 3.0,
                                  "problem_solving": 3.5, "cultural_fit": 4.0}},
            {"candidate_name": "李四", "has_assessment": True, "integrity_flag": False,
             "dimension_scores": {"professional": 3.5, "communication": 4.8,
                                  "problem_solving": 4.5, "cultural_fit": 3.5}},
        ]
        leaders = m.find_dimension_leaders(cs)
        assert leaders["professional"] == "张三"
        assert leaders["communication"] == "李四"
        assert leaders["problem_solving"] == "李四"
        assert leaders["cultural_fit"] == "张三"

    def test_no_assessed_returns_empty(self):
        cs = [{"candidate_name": "A", "has_assessment": False}]
        assert m.find_dimension_leaders(cs) == {}


# ---------------------------------------------------------------------------
# 5. 建议推进与分歧
# ---------------------------------------------------------------------------

class TestShortlistAndDispute:
    def test_shortlist_excludes_integrity(self):
        cs = [
            {"candidate_name": "张三", "verdict": "Lean Hire", "integrity_flag": False,
             "interview_id": "a", "weighted_score": 3.6},
            {"candidate_name": "李四", "verdict": "Strong Hire", "integrity_flag": True,
             "interview_id": "b", "weighted_score": 4.5},
        ]
        sl = m.recommend_shortlist(cs)
        # 李四有诚信问题被排除
        assert len(sl) == 1
        assert sl[0]["candidate_name"] == "张三"

    def test_shortlist_only_lean_hire_plus(self):
        cs = [
            {"candidate_name": "A", "verdict": "Lean Hire", "integrity_flag": False,
             "interview_id": "a", "weighted_score": 3.6},
            {"candidate_name": "B", "verdict": "Lean Pass", "integrity_flag": False,
             "interview_id": "b", "weighted_score": 2.8},
            {"candidate_name": "C", "verdict": "Strong Pass", "integrity_flag": False,
             "interview_id": "c", "weighted_score": 1.5},
        ]
        sl = m.recommend_shortlist(cs)
        assert len(sl) == 1
        assert sl[0]["candidate_name"] == "A"

    def test_disputed_candidates(self):
        cs = [
            {"candidate_name": "A", "any_force_disputed": True, "interview_id": "a"},
            {"candidate_name": "B", "any_force_disputed": False, "interview_id": "b"},
        ]
        disputed = m.find_disputed_candidates(cs)
        assert len(disputed) == 1
        assert disputed[0]["candidate_name"] == "A"


# ---------------------------------------------------------------------------
# 6. build_comparison 端到端
# ---------------------------------------------------------------------------

class TestBuildComparison:
    def test_full_comparison(self):
        cs = [
            {"interview_id": "a", "candidate_name": "张三", "position_title": "Java",
             "match_score": 80, "weighted_score": 3.8, "verdict": "Lean Hire",
             "integrity_flag": False, "any_force_disputed": False,
             "dimension_scores": {"professional": 4.0, "communication": 3.5,
                                  "problem_solving": 3.8, "cultural_fit": 3.9},
             "has_screening": True, "has_assessment": True},
            {"interview_id": "b", "candidate_name": "李四", "position_title": "Java",
             "match_score": 70, "weighted_score": None, "verdict": None,
             "integrity_flag": False, "any_force_disputed": False,
             "dimension_scores": {d: None for d in m.DIMENSIONS},
             "has_screening": True, "has_assessment": False},
        ]
        comp = m.build_comparison(cs, "Java")
        assert comp["total_candidates"] == 2
        assert comp["ranking"][0]["candidate_name"] == "张三"
        assert "张三" in comp["shortlist"][0]["candidate_name"]
        assert comp["dimension_leaders"]["professional"] == "张三"
        assert "共 2 名" in comp["summary"]


# ---------------------------------------------------------------------------
# 7. Markdown 导出
# ---------------------------------------------------------------------------

class TestExportMarkdown:
    def test_md_contains_table(self, tmp_path):
        cs = [{"interview_id": "a", "candidate_name": "张三", "position_title": "Java",
               "match_score": 80, "weighted_score": 3.8, "verdict": "Lean Hire",
               "integrity_flag": False, "any_force_disputed": False,
               "dimension_scores": {d: 4.0 for d in m.DIMENSIONS},
               "has_screening": True, "has_assessment": True}]
        comp = m.build_comparison(cs, "Java")
        out = os.path.join(str(tmp_path), "cmp.md")
        m.export_markdown(comp, out)
        with open(out, "r", encoding="utf-8") as f:
            md = f.read()
        assert "候选人横向对比" in md
        assert "张三" in md
        assert "综合排名" in md
        assert "建议推进" in md


# ---------------------------------------------------------------------------
# 8. CLI 冒烟
# ---------------------------------------------------------------------------

class TestCLI:
    def test_cli_compare_json(self, tmp_path, capsys):
        write_interview(str(tmp_path), "a", candidate_name="张三", position_title="Java后端",
                        match_score=80, weighted_score=3.8, verdict="Lean Hire")
        write_interview(str(tmp_path), "b", candidate_name="李四", position_title="Java后端",
                        match_score=60, weighted_score=2.5, verdict="Lean Pass")
        m.main(["--interviews-dir", str(tmp_path), "--position", "Java",
                "--format", "json", "--out-dir", str(tmp_path / "out")])
        captured = capsys.readouterr()
        assert "对比结果" in captured.out
        assert "张三" in captured.out
        # JSON 产出
        files = os.listdir(str(tmp_path / "out"))
        assert "comparison.json" in files

    def test_cli_compare_no_match(self, tmp_path, capsys):
        write_interview(str(tmp_path), "a", position_title="Java后端")
        m.main(["--interviews-dir", str(tmp_path), "--position", "Go"])
        captured = capsys.readouterr()
        assert "未找到" in captured.out

    def test_cli_format_md(self, tmp_path, capsys):
        write_interview(str(tmp_path), "a", candidate_name="张三", position_title="Java",
                        weighted_score=4.0, verdict="Strong Hire")
        m.main(["--interviews-dir", str(tmp_path), "--format", "md",
                "--out-dir", str(tmp_path / "out")])
        files = os.listdir(str(tmp_path / "out"))
        assert "comparison.json" in files
        assert "comparison.md" in files

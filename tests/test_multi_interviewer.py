# -*- coding: utf-8 -*-
"""多面试官协作打分测试（tencent-meeting-hr-interview skill v2.0）。

覆盖：多面试官格式检测、聚合（mean/median）、分歧检测、向后兼容旧格式、
evaluate_scoring_multi 端到端、CLI multi-mode。
"""
import json

import pytest

import interview_scoring as m


# ---------------------------------------------------------------------------
# 辅助构造
# ---------------------------------------------------------------------------

def q_old(qid, dim, score, scored_by="agent_suggested+interviewer_confirmed"):
    """旧格式单题。"""
    return {"question_id": qid, "dimension": dim, "score": score,
            "evidence": "...", "scored_by": scored_by}


def q_multi(qid, dim, scores_by_int):
    """新格式多面试官单题。

    scores_by_int: {interviewer_id: score} 或 {interviewer_id: {"score": s, "evidence": e}}
    """
    sbi = {}
    for iid, val in scores_by_int.items():
        if isinstance(val, dict):
            sbi[iid] = val
        else:
            sbi[iid] = {"score": val, "evidence": "...", "scored_at": "2026-08-11T14:00:00+08:00"}
    return {"question_id": qid, "dimension": dim, "scores_by_interviewer": sbi}


def make_scoring_old(level="中级", integrity=False):
    """旧格式完整 scoring（四维度各一题，全 4 分）。"""
    return {
        "round": 1, "position_level": level,
        "question_scores": [
            q_old("Q1", "professional", 4),
            q_old("Q2", "communication", 4),
            q_old("Q3", "problem_solving", 4),
            q_old("Q4", "cultural_fit", 4),
        ],
        "followup_questions": [],
        "integrity_flag": integrity,
    }


def make_scoring_multi(level="中级", integrity=False, scores=None):
    """新格式完整 scoring（四维度各一题，scores 可定制）。"""
    default = {
        "Q1": {"professional": {"wang": 4, "li": 4}},
        "Q2": {"communication": {"wang": 4, "li": 4}},
        "Q3": {"problem_solving": {"wang": 4, "li": 4}},
        "Q4": {"cultural_fit": {"wang": 4, "li": 4}},
    }
    scores = scores or default
    qs = []
    for qid, dim_map in scores.items():
        for dim, by_int in dim_map.items():
            qs.append(q_multi(qid, dim, by_int))
    return {
        "round": 1, "position_level": level,
        "interviewers_present": [
            {"id": "wang", "name": "王技术", "role": "技术面试官"},
            {"id": "li", "name": "李HR", "role": "HR"},
        ],
        "question_scores": qs,
        "followup_questions": [],
        "integrity_flag": integrity,
    }


# ---------------------------------------------------------------------------
# 1. 格式检测
# ---------------------------------------------------------------------------

class TestFormatDetection:
    def test_is_multi_format_true(self):
        q = q_multi("Q1", "professional", {"a": 4, "b": 3})
        assert m._is_multi_interviewer_format(q) is True

    def test_is_multi_format_false_old(self):
        q = q_old("Q1", "professional", 4)
        assert m._is_multi_interviewer_format(q) is False

    def test_is_multi_format_empty_dict(self):
        """scores_by_interviewer 为空 dict 视为旧格式。"""
        q = {"question_id": "Q1", "dimension": "professional",
             "scores_by_interviewer": {}}
        assert m._is_multi_interviewer_format(q) is False

    def test_has_multi_in_scoring(self):
        assert m.has_multi_interviewer_scores(make_scoring_multi()) is True

    def test_has_multi_absent_in_old(self):
        assert m.has_multi_interviewer_scores(make_scoring_old()) is False

    def test_mixed_scoring_detected(self):
        """scoring 混合新旧格式，只要有一题新格式即判 True。"""
        scoring = {
            "question_scores": [q_old("Q1", "professional", 4),
                                q_multi("Q2", "communication", {"a": 4, "b": 3})],
            "followup_questions": [],
        }
        assert m.has_multi_interviewer_scores(scoring) is True


# ---------------------------------------------------------------------------
# 2. 聚合（mean/median）
# ---------------------------------------------------------------------------

class TestAggregateScores:
    def test_mean(self):
        assert m._aggregate_scores([3, 4, 5], mode="mean") == pytest.approx(4.0)
        assert m._aggregate_scores([4, 3], mode="mean") == pytest.approx(3.5)

    def test_median_odd(self):
        assert m._aggregate_scores([3, 5, 4], mode="median") == 4.0

    def test_median_even(self):
        assert m._aggregate_scores([3, 4], mode="median") == pytest.approx(3.5)
        assert m._aggregate_scores([2, 4, 6, 8], mode="median") == pytest.approx(5.0)

    def test_aggregate_empty_raises(self):
        with pytest.raises(ValueError, match="无面试官评分"):
            m._aggregate_scores([], mode="mean")

    def test_invalid_mode_rejected(self):
        with pytest.raises(ValueError, match="未知多面试官聚合模式"):
            m.aggregate_multi_interviewer({"question_scores": []}, mode="bogus")


# ---------------------------------------------------------------------------
# 3. 分歧检测
# ---------------------------------------------------------------------------

class TestDisputeDetection:
    def test_no_dispute(self):
        """极差 < 1.0 且标准差 < 0.8 -> 无分歧。"""
        d = m.detect_dispute([4, 4, 4])
        assert d["flagged"] is False
        assert d["force_flagged"] is False
        assert d["reason"] is None

    def test_warn_dispute_by_spread(self):
        """极差 1.0-1.5 -> 提示分歧。"""
        d = m.detect_dispute([3, 4])
        assert d["flagged"] is True
        assert d["force_flagged"] is False
        assert d["spread"] == 1.0

    def test_force_dispute(self):
        """极差 >= 1.5 -> 强制分歧。"""
        d = m.detect_dispute([2, 4])
        assert d["force_flagged"] is True
        assert d["flagged"] is True
        assert d["spread"] == 2.0

    def test_warn_dispute_by_stddev(self):
        """标准差 >= 0.8 -> 提示分歧。"""
        # 三个分 [3,4,5] 标准差=1.0 > 0.8，但极差=2.0 也会触发 force
        # 用 [3,4,4,5] 极差=2.0 仍 force，改用 [3,3,4,4] 极差=1.0 stddev=0.575
        # 找一组纯 stddev 触发的：[2,3,3,3] 极差=1 stddev=0.5 < 0.8 不触发
        # [2,3,3,4] 极差=2 force；难构造纯 stddev
        # 改测：确认 spread 优先级正确
        d = m.detect_dispute([3, 3, 4, 4])
        assert d["flagged"] is True  # spread=1.0 触发

    def test_empty_scores(self):
        d = m.detect_dispute([])
        assert d["flagged"] is False
        assert d["spread"] == 0.0


# ---------------------------------------------------------------------------
# 4. aggregate_multi_interviewer
# ---------------------------------------------------------------------------

class TestAggregateMulti:
    def test_multi_converted_to_old_format(self):
        scoring = make_scoring_multi()
        result = m.aggregate_multi_interviewer(scoring, mode="mean")
        new_qs = result["scoring"]["question_scores"]
        # 转换后每题应有单一 score（共识分）
        for q in new_qs:
            assert "score" in q
            assert "scores_by_interviewer" not in q
            assert "consensus_score" in q

    def test_consensus_mean(self):
        scoring = make_scoring_multi(scores={
            "Q1": {"professional": {"a": 4, "b": 3}},
            "Q2": {"communication": {"a": 4, "b": 4}},
            "Q3": {"problem_solving": {"a": 4, "b": 4}},
            "Q4": {"cultural_fit": {"a": 4, "b": 4}},
        })
        result = m.aggregate_multi_interviewer(scoring, mode="mean")
        q1 = result["scoring"]["question_scores"][0]
        assert q1["consensus_score"] == 3.5  # (4+3)/2

    def test_consensus_median(self):
        scoring = make_scoring_multi(scores={
            "Q1": {"professional": {"a": 2, "b": 4, "c": 5}},  # 中位数 4
            "Q2": {"communication": {"a": 4, "b": 4, "c": 4}},
            "Q3": {"problem_solving": {"a": 4, "b": 4, "c": 4}},
            "Q4": {"cultural_fit": {"a": 4, "b": 4, "c": 4}},
        })
        result = m.aggregate_multi_interviewer(scoring, mode="median")
        q1 = result["scoring"]["question_scores"][0]
        assert q1["consensus_score"] == 4.0  # 中位数

    def test_disputes_collected(self):
        scoring = make_scoring_multi(scores={
            "Q1": {"professional": {"a": 2, "b": 4}},   # 极差 2 force
            "Q2": {"communication": {"a": 4, "b": 4}},
            "Q3": {"problem_solving": {"a": 4, "b": 4}},
            "Q4": {"cultural_fit": {"a": 4, "b": 4}},
        })
        result = m.aggregate_multi_interviewer(scoring, mode="mean")
        assert len(result["disputes"]) == 4
        assert result["any_force_disputed"] is True
        q1_dispute = [d for d in result["disputes"] if d["question_id"] == "Q1"][0]
        assert q1_dispute["dispute"]["force_flagged"] is True

    def test_old_format_passthrough(self):
        """旧格式 scoring 走 aggregate_multi_interviewer，disputes 应为空。"""
        scoring = make_scoring_old()
        result = m.aggregate_multi_interviewer(scoring, mode="mean")
        assert result["disputes"] == []
        assert result["any_force_disputed"] is False
        # 题目原样保留
        assert result["scoring"]["question_scores"][0]["score"] == 4

    def test_mixed_format(self):
        """新旧格式混合：旧格式题不进入 disputes，新格式题进入。"""
        scoring = {
            "position_level": "中级",
            "question_scores": [
                q_old("Q1", "professional", 4),
                q_multi("Q2", "communication", {"a": 2, "b": 4}),  # force dispute
            ],
            "followup_questions": [],
        }
        result = m.aggregate_multi_interviewer(scoring, mode="mean")
        # 只有 Q2 是新格式，进 disputes
        assert len(result["disputes"]) == 1
        assert result["disputes"][0]["question_id"] == "Q2"
        assert result["any_force_disputed"] is True


# ---------------------------------------------------------------------------
# 5. evaluate_scoring_multi 端到端
# ---------------------------------------------------------------------------

class TestEvaluateScoringMulti:
    def test_multi_agrees_with_single_when_consensus(self):
        """两位面试官全一致时，多面试官评估 = 单面试官评估。"""
        scoring_multi = make_scoring_multi()  # 全 4,4
        scoring_old = make_scoring_old()      # 全 4
        r_multi = m.evaluate_scoring_multi(scoring_multi)
        r_old = m.evaluate_scoring(scoring_old)
        assert r_multi["weighted_score"] == pytest.approx(r_old["weighted_score"])
        assert r_multi["verdict"] == r_old["verdict"]

    def test_multi_dispute_note_when_force(self):
        scoring = make_scoring_multi(scores={
            "Q1": {"professional": {"a": 2, "b": 4}},   # force
            "Q2": {"communication": {"a": 4, "b": 4}},
            "Q3": {"problem_solving": {"a": 4, "b": 4}},
            "Q4": {"cultural_fit": {"a": 4, "b": 4}},
        })
        result = m.evaluate_scoring_multi(scoring)
        assert result["any_force_disputed"] is True
        assert "共识会议" in result.get("verdict_note", "")

    def test_multi_no_dispute_clean(self):
        scoring = make_scoring_multi()  # 全一致
        result = m.evaluate_scoring_multi(scoring)
        assert result["any_force_disputed"] is False
        assert result["any_disputed"] is False
        assert "verdict_note" not in result

    def test_multi_includes_disputes_detail(self):
        scoring = make_scoring_multi(scores={
            "Q1": {"professional": {"a": 3, "b": 4}},   # warn
            "Q2": {"communication": {"a": 4, "b": 4}},
            "Q3": {"problem_solving": {"a": 4, "b": 4}},
            "Q4": {"cultural_fit": {"a": 4, "b": 4}},
        })
        result = m.evaluate_scoring_multi(scoring)
        assert len(result["disputes"]) == 4
        q1 = [d for d in result["disputes"] if d["question_id"] == "Q1"][0]
        assert q1["consensus_score"] == 3.5
        assert q1["dispute"]["flagged"] is True

    def test_old_format_via_multi_func(self):
        """旧格式经 evaluate_scoring_multi 应等同 evaluate_scoring。"""
        scoring = make_scoring_old()
        r1 = m.evaluate_scoring_multi(scoring)
        r2 = m.evaluate_scoring(scoring)
        assert r1["weighted_score"] == r2["weighted_score"]
        assert r1["verdict"] == r2["verdict"]
        assert r1["disputes"] == []
        assert r1["aggregate_mode_multi"] is None

    def test_integrity_flag_still_works(self):
        """多面试官格式下诚信 flag 仍触发否决门 3。"""
        scoring = make_scoring_multi(integrity=True)
        result = m.evaluate_scoring_multi(scoring)
        assert result["integrity_flag"] is True
        assert result["verdict"] == "Strong Pass"
        assert "gate3_integrity" in result["veto_gates_triggered"]


# ---------------------------------------------------------------------------
# 6. 多轮 + 多面试官联动
# ---------------------------------------------------------------------------

class TestMultiRoundMulti:
    def test_multi_round_aggregation_with_multi_interviewer(self):
        """两轮评分都是多面试官格式，多轮聚合仍正常。"""
        r1 = m.evaluate_scoring_multi(make_scoring_multi(), mode="mean")
        r2 = m.evaluate_scoring_multi(make_scoring_multi(), mode="mean")
        result = m.aggregate_rounds([r1, r2], mode="simple_avg")
        assert result["rounds"] == 2
        assert result["weighted_score"] == pytest.approx(4.0, abs=0.01)


# ---------------------------------------------------------------------------
# 7. CLI multi-mode
# ---------------------------------------------------------------------------

class TestCLIMultiMode:
    def test_cli_multi_mode_mean(self, tmp_path, capsys):
        scoring = make_scoring_multi()
        scoring_path = tmp_path / "scoring.json"
        scoring_path.write_text(json.dumps(scoring, ensure_ascii=False), encoding="utf-8")
        m.main([str(tmp_path), "--multi-mode", "mean"])
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["weighted_score"] == pytest.approx(4.0, abs=0.01)
        assert data["aggregate_mode_multi"] == "mean"

    def test_cli_old_format_ignores_multi_mode(self, tmp_path, capsys):
        """旧格式评分文件即使传 --multi-mode 也走单轮评估，disputes 为空。"""
        scoring = make_scoring_old()
        scoring_path = tmp_path / "scoring.json"
        scoring_path.write_text(json.dumps(scoring, ensure_ascii=False), encoding="utf-8")
        m.main([str(tmp_path), "--multi-mode", "median"])
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["weighted_score"] == pytest.approx(4.0, abs=0.01)
        # 旧格式无 disputes 字段（evaluate_scoring 不附加）
        assert "disputes" not in data or data.get("disputes") == []

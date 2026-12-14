# -*- coding: utf-8 -*-
"""interview_scoring 评分引擎测试（tencent-meeting-hr-interview skill）。

规则来源：references/scoring-rubric.md / phase-5-report.md。
"""
import json

import pytest

import interview_scoring as m


# ---------------------------------------------------------------------------
# 辅助构造
# ---------------------------------------------------------------------------

def make_scoring(question_scores, followups=None, level="中级", integrity=False):
    return {
        "round": 1,
        "position_level": level,
        "question_scores": question_scores,
        "followup_questions": followups or [],
        "integrity_flag": integrity,
    }


def q(qid, dim, score):
    return {"question_id": qid, "dimension": dim, "score": score, "evidence": "..."}


def followup(parent, dim, score):
    return {"parent_question_id": parent, "dimension": dim, "score": score,
            "question": "追问？", "evidence": "..."}


def flat_avgs(prof, comm, ps, cf):
    return {"professional": prof, "communication": comm,
            "problem_solving": ps, "cultural_fit": cf}


# ---------------------------------------------------------------------------
# 1. 权重表三档正确性
# ---------------------------------------------------------------------------

def test_weight_tables():
    assert m.LEVEL_WEIGHTS["初级"] == {
        "professional": 0.35, "communication": 0.25,
        "problem_solving": 0.25, "cultural_fit": 0.15}
    assert m.LEVEL_WEIGHTS["中级"] == {
        "professional": 0.35, "communication": 0.20,
        "problem_solving": 0.30, "cultural_fit": 0.15}
    assert m.LEVEL_WEIGHTS["高级"] == {
        "professional": 0.30, "communication": 0.20,
        "problem_solving": 0.30, "cultural_fit": 0.20}
    for level in ("初级", "中级", "高级"):
        assert sum(m.LEVEL_WEIGHTS[level].values()) == pytest.approx(1.0)


def test_unknown_level_falls_back_to_middle():
    avgs = flat_avgs(4, 4, 4, 4)
    assert m.weighted_score(avgs, "专家级") == m.weighted_score(avgs, "中级")
    assert m.weighted_score(avgs, None) == m.weighted_score(avgs, "中级")
    # evaluate_scoring 缺省读 position_level，缺省时也是中级
    scoring = make_scoring([q("Q1", "professional", 4), q("Q2", "communication", 4),
                            q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 4)],
                           level=None)
    scoring.pop("position_level")
    assert m.evaluate_scoring(scoring)["position_level"] == "中级"


# ---------------------------------------------------------------------------
# 2. 维度均分（含追问题）
# ---------------------------------------------------------------------------

def test_aggregate_dimension_scores_with_followups():
    scoring = make_scoring(
        [q("Q01", "professional", 4), q("Q02", "professional", 2),
         q("Q03", "communication", 5)],
        followups=[followup("Q01", "professional", 3)],
    )
    dims = m.aggregate_dimension_scores(scoring)
    # professional: (4+2+3)/3 = 3.0，追问题计入
    assert dims["professional"]["scores"] == [4, 2, 3]
    assert dims["professional"]["count"] == 3
    assert dims["professional"]["avg"] == pytest.approx(3.0)
    assert dims["communication"]["avg"] == pytest.approx(5.0)
    assert dims["communication"]["count"] == 1
    # 无题维度：avg None / count 0
    assert dims["problem_solving"]["avg"] is None
    assert dims["problem_solving"]["count"] == 0
    assert dims["cultural_fit"]["avg"] is None


def test_aggregate_ignores_preset_dimension_scores():
    """dimension_scores 字段不可信，一律从逐题分重新计算。"""
    scoring = make_scoring([q("Q01", "professional", 4)])
    scoring["dimension_scores"] = {"professional": {"avg": 1.0, "count": 1, "scores": [1]}}
    dims = m.aggregate_dimension_scores(scoring)
    assert dims["professional"]["avg"] == pytest.approx(4.0)


# ---------------------------------------------------------------------------
# 3. weighted_score 数值（rubric 第 3 节示例）
# ---------------------------------------------------------------------------

def test_weighted_score_rubric_example():
    # 中级：4×0.35 + 3×0.20 + 4×0.30 + 5×0.15 = 3.95
    avgs = flat_avgs(4, 3, 4, 5)
    assert m.weighted_score(avgs, "中级") == pytest.approx(3.95)


def test_weighted_score_accepts_aggregate_result_shape():
    dims = m.aggregate_dimension_scores(make_scoring([
        q("Q1", "professional", 4), q("Q2", "communication", 3),
        q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 5),
    ]))
    assert m.weighted_score(dims, "中级") == pytest.approx(3.95)


def test_weighted_score_missing_dimension_raises():
    with pytest.raises(ValueError, match="cultural_fit"):
        m.weighted_score({"professional": 4, "communication": 3,
                          "problem_solving": 4}, "中级")


# ---------------------------------------------------------------------------
# 4. 阈值边界：4.0 / 3.5 / 2.5 恰好压线
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("weighted,expected", [
    (4.0, "Strong Hire"),
    (3.5, "Lean Hire"),
    (3.49, "Lean Pass"),
    (2.5, "Lean Pass"),
    (2.49, "Strong Pass"),
])
def test_threshold_boundaries(weighted, expected):
    avgs = flat_avgs(weighted, weighted, weighted, weighted)
    assert m.determine_verdict(avgs, weighted)["verdict"] == expected


# ---------------------------------------------------------------------------
# 5. 否决门
# ---------------------------------------------------------------------------

def test_gate3_integrity_forces_strong_pass():
    avgs = flat_avgs(5, 5, 5, 5)
    r = m.determine_verdict(avgs, 5.0, integrity_flag=True)
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate3_integrity"]


def test_gate2_double_low_forces_strong_pass():
    # 文化 2 且 专业 2，其他满分拉高加权分也不影响
    avgs = flat_avgs(2, 5, 5, 2)
    r = m.determine_verdict(avgs, 3.85)
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate2_double_low"]


def test_gate3_beats_gate2():
    # 诚信门优先于双低门：同时满足时只记 gate3
    avgs = flat_avgs(2, 5, 5, 2)
    r = m.determine_verdict(avgs, 3.85, integrity_flag=True)
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate3_integrity"]


def test_gate1_caps_at_lean_pass():
    # 单维极低：加权 4.6（阈值 Strong Hire）也只能 Lean Pass
    avgs = flat_avgs(1, 5, 5, 5)
    r = m.determine_verdict(avgs, 4.6)
    assert r["verdict"] == "Lean Pass"
    assert r["threshold_verdict"] == "Strong Hire"
    assert r["veto_gates_triggered"] == ["gate1_single_low"]


def test_gate1_keeps_lower_threshold_verdict():
    # min(阈值verdict, Lean Pass)：阈值本来就是 Strong Pass 时不再上调
    avgs = flat_avgs(1, 2.5, 2.5, 2.5)
    r = m.determine_verdict(avgs, 2.2)
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate1_single_low"]


# ---------------------------------------------------------------------------
# 6. evaluate_scoring 单轮一条龙
# ---------------------------------------------------------------------------

def test_evaluate_scoring_end_to_end():
    scoring = make_scoring([
        q("Q1", "professional", 4), q("Q2", "communication", 3),
        q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 5),
    ])
    r = m.evaluate_scoring(scoring)
    assert r["position_level"] == "中级"
    assert r["weighted_score"] == pytest.approx(3.95)
    assert r["weighted_score_display"] == 3.95
    assert r["verdict"] == "Lean Hire"
    assert r["veto_gates_triggered"] == []
    assert r["dimension_scores"]["professional"]["avg_display"] == 4.0


def test_evaluate_scoring_integrity_flag():
    scoring = make_scoring([
        q("Q1", "professional", 5), q("Q2", "communication", 5),
        q("Q3", "problem_solving", 5), q("Q4", "cultural_fit", 5),
    ], integrity=True)
    r = m.evaluate_scoring(scoring)
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate3_integrity"]


# ---------------------------------------------------------------------------
# 7. 多轮聚合三种模式
# ---------------------------------------------------------------------------

def make_round(all_score, rnd, integrity=False):
    """构造四维度各 1 题、分值相同的单轮评估结果。"""
    return m.evaluate_scoring(make_scoring(
        [q("Q1", "professional", all_score), q("Q2", "communication", all_score),
         q("Q3", "problem_solving", all_score), q("Q4", "cultural_fit", all_score)],
        integrity=integrity))


def make_round_avgs(avgs, rnd, integrity=False):
    """按指定维度分值构造单轮评估结果。avgs: (prof, comm, ps, cf)"""
    return m.evaluate_scoring(make_scoring(
        [q("Q1", "professional", avgs[0]), q("Q2", "communication", avgs[1]),
         q("Q3", "problem_solving", avgs[2]), q("Q4", "cultural_fit", avgs[3])],
        integrity=integrity))


def test_aggregate_simple_avg():
    rounds = [make_round(4, 1), make_round(2, 2)]
    r = m.aggregate_rounds(rounds, mode="simple_avg")
    assert r["aggregate_mode"] == "simple_avg"
    assert r["rounds"] == 2
    # 各维度聚合均分 (4+2)/2 = 3 -> 加权 3.0 -> Lean Pass
    assert r["weighted_score"] == pytest.approx(3.0)
    assert r["verdict"] == "Lean Pass"


def test_aggregate_simple_avg_is_default():
    rounds = [make_round(4, 1), make_round(2, 2)]
    assert m.aggregate_rounds(rounds)["verdict"] == "Lean Pass"


def test_aggregate_weighted():
    rounds = [make_round(5, 1), make_round(2, 2)]
    r = m.aggregate_rounds(rounds, mode="weighted", weights=[0.75, 0.25])
    # 各维度 (5*0.75 + 2*0.25)/1.0 = 4.25 -> Strong Hire
    assert r["weighted_score"] == pytest.approx(4.25)
    assert r["verdict"] == "Strong Hire"
    assert r["round_weights"] == [0.75, 0.25]


def test_aggregate_weighted_requires_matching_weights():
    rounds = [make_round(5, 1), make_round(2, 2)]
    with pytest.raises(ValueError, match="权重"):
        m.aggregate_rounds(rounds, mode="weighted", weights=[1.0])
    with pytest.raises(ValueError, match="权重"):
        m.aggregate_rounds(rounds, mode="weighted")


def test_aggregate_round_veto_integrity():
    rounds = [make_round(5, 1), make_round(5, 2, integrity=True)]
    r = m.aggregate_rounds(rounds, mode="round_veto")
    assert r["verdict"] == "Strong Pass"
    assert r["veto_gates_triggered"] == ["gate3_integrity"]
    assert r["integrity_flag"] is True


def test_aggregate_round_veto_without_integrity():
    rounds = [make_round(4, 1), make_round(5, 2)]
    r = m.aggregate_rounds(rounds, mode="round_veto")
    # 无诚信问题 -> 同 simple_avg 聚合，(4+5)/2=4.5 -> Strong Hire
    assert r["verdict"] == "Strong Hire"
    assert r["veto_gates_triggered"] == []


def test_aggregate_accepts_raw_scoring_dicts():
    raw = make_scoring([q("Q1", "professional", 4), q("Q2", "communication", 4),
                        q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 4)])
    r = m.aggregate_rounds([raw], mode="simple_avg")
    assert r["weighted_score"] == pytest.approx(4.0)
    assert r["verdict"] == "Strong Hire"


def test_aggregate_unknown_mode_raises():
    with pytest.raises(ValueError, match="聚合模式"):
        m.aggregate_rounds([make_round(4, 1)], mode="bogus")


# ---------------------------------------------------------------------------
# 8. 非法输入
# ---------------------------------------------------------------------------

def test_score_out_of_range_raises():
    scoring = make_scoring([q("Q1", "professional", 6)])
    with pytest.raises(ValueError, match="1-5"):
        m.aggregate_dimension_scores(scoring)
    scoring = make_scoring([q("Q1", "professional", 0)])
    with pytest.raises(ValueError, match="1-5"):
        m.aggregate_dimension_scores(scoring)


def test_unknown_dimension_raises():
    scoring = make_scoring([q("Q1", "leadership", 4)])
    with pytest.raises(ValueError, match="未知评分维度"):
        m.aggregate_dimension_scores(scoring)


def test_empty_questions_raise():
    with pytest.raises(ValueError, match="没有任何题目评分"):
        m.aggregate_dimension_scores(make_scoring([], followups=[]))
    with pytest.raises(ValueError, match="没有任何题目评分"):
        m.aggregate_dimension_scores({})


# ---------------------------------------------------------------------------
# 9. CLI 端到端
# ---------------------------------------------------------------------------

def test_cli_single_round(tmp_path):
    scoring = make_scoring([
        q("Q1", "professional", 4), q("Q2", "communication", 3),
        q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 5),
    ])
    (tmp_path / "scoring.json").write_text(
        json.dumps(scoring, ensure_ascii=False), encoding="utf-8")

    result = m.main([str(tmp_path)])

    out = tmp_path / "assessment.json"
    assert out.exists()
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["verdict"] == "Lean Hire"
    assert saved["weighted_score"] == pytest.approx(3.95)
    assert saved["aggregate_mode"] == "single"
    assert saved == result


def test_cli_multi_round(tmp_path, capsys):
    r1 = make_scoring([q("Q1", "professional", 4), q("Q2", "communication", 4),
                       q("Q3", "problem_solving", 4), q("Q4", "cultural_fit", 4)])
    r1["round"] = 1
    r2 = make_scoring([q("Q1", "professional", 5), q("Q2", "communication", 5),
                       q("Q3", "problem_solving", 5), q("Q4", "cultural_fit", 5)])
    r2["round"] = 2
    (tmp_path / "scoring-round-1.json").write_text(
        json.dumps(r1, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "scoring-round-2.json").write_text(
        json.dumps(r2, ensure_ascii=False), encoding="utf-8")

    m.main([str(tmp_path), "--mode", "simple_avg"])

    saved = json.loads((tmp_path / "assessment.json").read_text(encoding="utf-8"))
    assert saved["aggregate_mode"] == "simple_avg"
    assert saved["rounds"] == 2
    assert saved["weighted_score"] == pytest.approx(4.5)
    assert saved["verdict"] == "Strong Hire"
    # stdout 也打印了同样的 JSON
    printed = json.loads(capsys.readouterr().out)
    assert printed["verdict"] == "Strong Hire"


def test_cli_multi_round_weighted(tmp_path):
    for i, score in enumerate((5, 2), start=1):
        r = make_scoring([q("Q1", "professional", score), q("Q2", "communication", score),
                          q("Q3", "problem_solving", score), q("Q4", "cultural_fit", score)])
        r["round"] = i
        (tmp_path / f"scoring-round-{i}.json").write_text(
            json.dumps(r, ensure_ascii=False), encoding="utf-8")

    m.main([str(tmp_path), "--mode", "weighted", "--weights", "0.75,0.25"])

    saved = json.loads((tmp_path / "assessment.json").read_text(encoding="utf-8"))
    assert saved["aggregate_mode"] == "weighted"
    assert saved["weighted_score"] == pytest.approx(4.25)
    assert saved["verdict"] == "Strong Hire"

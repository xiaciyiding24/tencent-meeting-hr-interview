#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试评分引擎（tencent-meeting-hr-interview skill，Phase 5）

从 Phase 4 产出的 scoring.json（逐题评分）计算：
  1. 四维度均分（professional / communication / problem_solving / cultural_fit，
     含追问题 followup_questions，原始值不四舍五入，展示保留 1 位小数）
  2. 按岗位级别（初级/中级/高级，默认中级，未知级别回退中级）加权的综合得分
     （原始值不四舍五入，展示保留 2 位小数）
  3. verdict 判定（先否决门后阈值，顺序固定）：
       否决门3（诚信）integrity_flag=true            -> 强制 Strong Pass
       否决门2（双低）cultural_fit<=2 且 professional<=2 -> 强制 Strong Pass
       否决门1（单维极低）任一维度均分<=1.0           -> verdict 上限 Lean Pass
       阈值表: >=4.0 Strong Hire / >=3.5 Lean Hire / >=2.5 Lean Pass / 其余 Strong Pass
  4. 多轮聚合（aggregate_mode）：
       simple_avg（默认，各轮维度均分再平均）/ weighted（HR 提供每轮权重）/
       round_veto（任一轮 integrity_flag=true -> Strong Pass）

规则来源：references/scoring-rubric.md 与 references/phase-5-report.md，必须保持一致。

用法（CLI）：
  python scripts/interview_scoring.py <interview-dir>
  python scripts/interview_scoring.py <interview-dir> --level 中级
  python scripts/interview_scoring.py <interview-dir> --mode weighted --weights 0.6,0.4

  目录中存在 scoring-round-*.json 时按多轮聚合，否则读取 scoring.json 单轮评估。
  评估结果 JSON 打印到 stdout，并原子写入 <interview-dir>/assessment.json。

用法（库）：
  from interview_scoring import (
      aggregate_dimension_scores, weighted_score, determine_verdict,
      evaluate_scoring, aggregate_rounds,
  )

仅依赖标准库。Windows 控制台 UTF-8 修复参照 check_interview_reminders.py。
"""

import argparse
import glob
import json
import os
import re
import sys
import tempfile

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ---------------------------------------------------------------------------
# 常量：四维度与岗位级别权重表（scoring-rubric.md 第 1 节）
# ---------------------------------------------------------------------------

DIMENSIONS = ["professional", "communication", "problem_solving", "cultural_fit"]

DIMENSION_NAMES = {
    "professional": "专业技能/技术能力",
    "communication": "沟通表达能力",
    "problem_solving": "问题解决/逻辑思维",
    "cultural_fit": "文化匹配度",
}

LEVEL_WEIGHTS = {
    "初级": {"professional": 0.35, "communication": 0.25, "problem_solving": 0.25, "cultural_fit": 0.15},
    "中级": {"professional": 0.35, "communication": 0.20, "problem_solving": 0.30, "cultural_fit": 0.15},
    "高级": {"professional": 0.30, "communication": 0.20, "problem_solving": 0.30, "cultural_fit": 0.20},
}

DEFAULT_LEVEL = "中级"  # 未指定或未知级别回退中级

# verdict 严重度排序（索引越小越差），用于否决门 1 的 min(阈值verdict, Lean Pass)
VERDICT_ORDER = ["Strong Pass", "Lean Pass", "Lean Hire", "Strong Hire"]

# verdict 阈值（scoring-rubric.md 第 4 节）
THRESHOLDS = [(4.0, "Strong Hire"), (3.5, "Lean Hire"), (2.5, "Lean Pass")]

AGGREGATE_MODES = ["simple_avg", "weighted", "round_veto"]


# ---------------------------------------------------------------------------
# 输入校验与维度均分
# ---------------------------------------------------------------------------

def _validate_score(score, context):
    """校验单题分值必须在 1-5，否则抛 ValueError。"""
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise ValueError(f"{context}: score 必须是数字（1-5），实际为 {score!r}")
    if not (1 <= score <= 5):
        raise ValueError(f"{context}: score 必须在 1-5 之间，实际为 {score!r}")
    return score


def _validate_dimension(dimension, context):
    """校验维度名合法，未知维度抛 ValueError（消息含有效维度列表）。"""
    if dimension not in DIMENSIONS:
        raise ValueError(
            f"{context}: 未知评分维度 {dimension!r}，有效维度为 {DIMENSIONS}"
        )
    return dimension


def aggregate_dimension_scores(scoring):
    """从 scoring.json 计算四维度均分。

    维度得分 = 该维度所有题（question_scores + followup_questions 追问题）的
    算术平均，原始值不四舍五入。

    返回 {dimension: {"avg": float|None, "count": int, "scores": [...]}}，
    四个维度始终齐全；无题维度 avg 为 None、count 为 0。
    注意：不轻信 scoring["dimension_scores"]，一律从逐题分重新计算。

    异常：
      - 题目总数为 0（question_scores 与 followup_questions 均空）-> ValueError
      - score 不在 1-5 -> ValueError
      - 未知 dimension -> ValueError
    """
    if not isinstance(scoring, dict):
        raise ValueError(f"scoring 必须是 dict，实际为 {type(scoring).__name__}")

    result = {d: {"avg": None, "count": 0, "scores": []} for d in DIMENSIONS}

    entries = []
    for q in scoring.get("question_scores") or []:
        qid = q.get("question_id", "<unknown>")
        entries.append((f"题目 {qid}", q))
    for q in scoring.get("followup_questions") or []:
        qid = q.get("parent_question_id", "<unknown>")
        entries.append((f"追问题(父题 {qid})", q))

    if not entries:
        raise ValueError(
            "scoring 中没有任何题目评分：question_scores 与 followup_questions 均为空"
        )

    for context, q in entries:
        dim = _validate_dimension(q.get("dimension"), context)
        score = _validate_score(q.get("score"), context)
        result[dim]["scores"].append(score)

    for dim in DIMENSIONS:
        scores = result[dim]["scores"]
        result[dim]["count"] = len(scores)
        if scores:
            result[dim]["avg"] = sum(scores) / len(scores)  # 原始值，不四舍五入
    return result


# ---------------------------------------------------------------------------
# 加权得分
# ---------------------------------------------------------------------------

def _resolve_level(level):
    """岗位级别归一化：未知/空级别回退中级。"""
    return level if level in LEVEL_WEIGHTS else DEFAULT_LEVEL


def _dim_avg_value(dim_avgs, dim):
    """从维度均分 dict 取某维度原始均分；兼容 {dim: float} 与
    aggregate_dimension_scores 返回的 {dim: {"avg": ...}} 两种形态。"""
    v = dim_avgs.get(dim)
    if isinstance(v, dict):
        return v.get("avg")
    return v


def weighted_score(dim_avgs, level):
    """按岗位级别权重表计算加权得分（原始值，不四舍五入）。

    dim_avgs: {dimension: avg} 或 aggregate_dimension_scores 的返回结构。
    level: 初级/中级/高级，未知级别回退中级。
    任一维度缺评分数据（avg 为 None）时抛 ValueError（数据不足，无法加权）。
    """
    weights = LEVEL_WEIGHTS[_resolve_level(level)]
    total = 0.0
    for dim, w in weights.items():
        avg = _dim_avg_value(dim_avgs, dim)
        if avg is None:
            raise ValueError(
                f"维度 {dim}（{DIMENSION_NAMES[dim]}）无评分数据，无法计算加权得分"
            )
        total += avg * w
    return total


# ---------------------------------------------------------------------------
# Verdict 判定（先否决门后阈值，顺序固定）
# ---------------------------------------------------------------------------

def _threshold_verdict(weighted):
    """按阈值表判定：>=4.0 Strong Hire / >=3.5 Lean Hire / >=2.5 Lean Pass / 其余 Strong Pass。"""
    for threshold, verdict in THRESHOLDS:
        if weighted >= threshold:
            return verdict
    return "Strong Pass"


def determine_verdict(dim_avgs, weighted, integrity_flag=False):
    """按否决门顺序 + 阈值表判定 verdict。

    判定顺序（scoring-rubric.md 第 5 节，固定）：
      1. 否决门3（诚信）integrity_flag=true -> 强制 Strong Pass
      2. 否决门2（双低）cultural_fit<=2 且 professional<=2 -> 强制 Strong Pass
      3. 否决门1（单维极低）任一维度均分<=1.0 -> verdict 上限 Lean Pass
      4. 都不触发 -> 按加权得分套阈值表

    返回 dict：
      verdict                 最终结论
      threshold_verdict       仅按阈值表的结论（供报告对照）
      weighted_score          加权得分原始值
      weighted_score_display  展示值（保留 2 位小数）
      veto_gates_triggered    触发的否决门（按触发顺序，如 ["gate3_integrity"]）
      dimension_scores        各维度均分展示值（保留 1 位小数）
      integrity_flag          诚信标记
    """
    avgs = {d: _dim_avg_value(dim_avgs, d) for d in DIMENSIONS}
    veto_gates = []

    # 否决门 3：诚信问题，一票否决
    if integrity_flag:
        veto_gates.append("gate3_integrity")
        verdict = "Strong Pass"
    # 否决门 2：双维度低分（文化匹配<=2 且 专业技能<=2）
    elif (avgs["cultural_fit"] is not None and avgs["professional"] is not None
          and avgs["cultural_fit"] <= 2 and avgs["professional"] <= 2):
        veto_gates.append("gate2_double_low")
        verdict = "Strong Pass"
    else:
        verdict = _threshold_verdict(weighted)
        # 否决门 1：任一维度均分 <= 1.0 -> verdict 上限 Lean Pass
        if any(a is not None and a <= 1.0 for a in avgs.values()):
            veto_gates.append("gate1_single_low")
            cap = VERDICT_ORDER.index("Lean Pass")
            if VERDICT_ORDER.index(verdict) > cap:
                verdict = "Lean Pass"

    return {
        "verdict": verdict,
        "threshold_verdict": _threshold_verdict(weighted),
        "weighted_score": weighted,
        "weighted_score_display": round(weighted, 2),
        "veto_gates_triggered": veto_gates,
        "dimension_scores": {
            d: (round(a, 1) if a is not None else None) for d, a in avgs.items()
        },
        "integrity_flag": bool(integrity_flag),
    }


# ---------------------------------------------------------------------------
# 单轮评估（一条龙）
# ---------------------------------------------------------------------------

def evaluate_scoring(scoring, level=None):
    """单轮评估：维度均分 -> 加权得分 -> verdict 判定。

    level 缺省时读取 scoring["position_level"]，未指定/未知回退中级。
    返回完整评估结果 dict（含原始值与展示值）。
    """
    level = _resolve_level(level if level is not None else scoring.get("position_level"))
    dim_scores = aggregate_dimension_scores(scoring)
    weighted = weighted_score(dim_scores, level)
    integrity_flag = bool(scoring.get("integrity_flag", False))
    verdict_info = determine_verdict(dim_scores, weighted, integrity_flag)

    return {
        "round": scoring.get("round", 1),
        "position_level": level,
        "weights": LEVEL_WEIGHTS[level],
        "dimension_scores": {
            d: {
                "avg": dim_scores[d]["avg"],
                "avg_display": (round(dim_scores[d]["avg"], 1)
                                if dim_scores[d]["avg"] is not None else None),
                "count": dim_scores[d]["count"],
                "scores": dim_scores[d]["scores"],
            }
            for d in DIMENSIONS
        },
        "weighted_score": weighted,
        "weighted_score_display": round(weighted, 2),
        "verdict": verdict_info["verdict"],
        "threshold_verdict": verdict_info["threshold_verdict"],
        "veto_gates_triggered": verdict_info["veto_gates_triggered"],
        "integrity_flag": integrity_flag,
    }


# ---------------------------------------------------------------------------
# 多轮聚合
# ---------------------------------------------------------------------------

def aggregate_rounds(round_results, mode="simple_avg", weights=None):
    """多轮面试聚合。

    round_results: 各轮 evaluate_scoring 的返回 dict（或直接给 scoring 原始
                   dict，此时先按各轮自身 position_level 评估）。
    mode:
      simple_avg（默认）各轮维度均分再平均
      weighted          按 weights（每轮权重列表，长度须等于轮数）加权平均
      round_veto        任一轮 integrity_flag=true -> 最终 Strong Pass，
                        否则同 simple_avg 聚合
    聚合后 verdict 仍走否决门顺序（基于聚合后的维度均分）。
    """
    if mode not in AGGREGATE_MODES:
        raise ValueError(f"未知聚合模式 {mode!r}，有效模式为 {AGGREGATE_MODES}")
    if not round_results:
        raise ValueError("round_results 为空，无法聚合")

    # 兼容直接传入 scoring 原始 dict
    evaluated = [
        evaluate_scoring(r) if "question_scores" in r else r
        for r in round_results
    ]
    n = len(evaluated)

    if mode == "weighted":
        if weights is None or len(weights) != n:
            raise ValueError(
                f"weighted 模式需要提供与轮数（{n}）等长的权重列表，实际为 {weights!r}"
            )
        weights = [float(w) for w in weights]
        if any(w < 0 for w in weights) or sum(weights) <= 0:
            raise ValueError(f"权重列表非法（需非负且总和>0）：{weights!r}")

    level = _resolve_level(evaluated[0].get("position_level"))

    # 聚合各维度均分（各轮维度均分 -> 简单平均 / 加权平均）
    agg_avgs = {}
    for dim in DIMENSIONS:
        vals = [r["dimension_scores"][dim]["avg"] for r in evaluated]
        if any(v is None for v in vals):
            raise ValueError(f"存在维度 {dim} 无评分数据的轮次，无法聚合")
        if mode == "weighted":
            agg_avgs[dim] = sum(v * w for v, w in zip(vals, weights)) / sum(weights)
        else:  # simple_avg / round_veto
            agg_avgs[dim] = sum(vals) / len(vals)

    any_integrity = any(r.get("integrity_flag") for r in evaluated)
    weighted = weighted_score(agg_avgs, level)
    # round_veto：任一轮诚信问题 -> 否决门 3 强制 Strong Pass
    integrity_for_verdict = any_integrity if mode == "round_veto" else False
    verdict_info = determine_verdict(agg_avgs, weighted, integrity_for_verdict)

    return {
        "aggregate_mode": mode,
        "rounds": n,
        "position_level": level,
        "weights": LEVEL_WEIGHTS[level],
        "round_weights": weights if mode == "weighted" else None,
        "dimension_scores": {
            d: {"avg": agg_avgs[d], "avg_display": round(agg_avgs[d], 1)}
            for d in DIMENSIONS
        },
        "weighted_score": weighted,
        "weighted_score_display": round(weighted, 2),
        "verdict": verdict_info["verdict"],
        "threshold_verdict": verdict_info["threshold_verdict"],
        "veto_gates_triggered": verdict_info["veto_gates_triggered"],
        "integrity_flag": any_integrity,
        "rounds_detail": [
            {
                "round": r.get("round", i + 1),
                "weighted_score": r["weighted_score"],
                "verdict": r["verdict"],
                "integrity_flag": r.get("integrity_flag", False),
            }
            for i, r in enumerate(evaluated)
        ],
    }


# ---------------------------------------------------------------------------
# 多面试官协作打分（v2.0 新增，向后兼容）
# ---------------------------------------------------------------------------
#
# 新 scoring.json schema（多面试官）：
#   "interviewers_present": [
#     {"id": "wang_tech", "name": "王技术", "role": "技术面试官"},
#     {"id": "li_hr", "name": "李HR", "role": "HR"}
#   ],
#   "question_scores": [
#     {
#       "question_id": "Q01",
#       "dimension": "professional",
#       "scores_by_interviewer": {
#         "wang_tech": {"score": 4, "evidence": "...", "scored_at": "..."},
#         "li_hr": {"score": 3, "evidence": "...", "scored_at": "..."}
#       }
#     }
#   ]
#
# 旧 schema（单面试官，仍完全支持）：
#   "question_scores": [
#     {"question_id": "Q01", "dimension": "professional", "score": 4, "scored_by": "..."}
#   ]
#
# 策略：新增函数处理多面试官聚合 + 分歧检测；旧函数完全不改，
#       旧格式检测到时直接走原路径，行为零变化。

MULTI_INTERVIEWER_MODES = ["mean", "median"]

# 分歧检测阈值
DISPUTE_SPREAD_FORCE = 1.5    # 极差 >= 1.5 强制 flagged
DISPUTE_SPREAD_WARN = 1.0     # 极差 >= 1.0 提示 flagged
DISPUTE_STDDEV_WARN = 0.8     # 标准差 >= 0.8 提示分歧


def _is_multi_interviewer_format(question_score):
    """判断单题是否为多面试官格式（含 scores_by_interviewer dict）。"""
    sbi = question_score.get("scores_by_interviewer")
    return isinstance(sbi, dict) and len(sbi) > 0


def has_multi_interviewer_scores(scoring):
    """判断 scoring.json 是否含多面试官格式题目（任一题为新格式即 True）。"""
    for q in scoring.get("question_scores") or []:
        if _is_multi_interviewer_format(q):
            return True
    return False


def _aggregate_scores(scores, mode="mean"):
    """聚合一组分数（来自不同面试官对同一题的评分）。

    mode: mean（平均）/ median（中位数，抗极端值）
    返回 float。
    """
    if not scores:
        raise ValueError("无面试官评分可聚合")
    vals = [float(s) for s in scores]
    if mode == "median":
        vals_sorted = sorted(vals)
        n = len(vals_sorted)
        mid = n // 2
        if n % 2 == 1:
            return vals_sorted[mid]
        return (vals_sorted[mid - 1] + vals_sorted[mid]) / 2
    # mean
    return sum(vals) / len(vals)


def _median(values):
    """求中位数。"""
    s = sorted(values)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2


def _stddev(values):
    """求样本标准差（n-1 分母，n=1 时返回 0）。"""
    n = len(values)
    if n <= 1:
        return 0.0
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    return var ** 0.5


def detect_dispute(scores):
    """检测一组面试官评分的分歧情况。

    scores: 各面试官分数列表
    返回 dict：
      flagged       是否标记分歧（极差 >= 1.0 或 标准差 >= 0.8）
      force_flagged 是否强制标记（极差 >= 1.5，影响 verdict 标 disputed）
      spread        极差（max - min）
      stddev        标准差
      reason        标记原因（未标记时为 None）
    """
    if not scores:
        return {"flagged": False, "force_flagged": False, "spread": 0.0,
                "stddev": 0.0, "reason": None}
    spread = max(scores) - min(scores)
    sd = _stddev([float(s) for s in scores])

    force = spread >= DISPUTE_SPREAD_FORCE
    warn = spread >= DISPUTE_SPREAD_WARN or sd >= DISPUTE_STDDEV_WARN

    if force:
        reason = f"极差 {spread:.1f} >= {DISPUTE_SPREAD_FORCE}（强制分歧）"
    elif warn:
        if spread >= DISPUTE_SPREAD_WARN:
            reason = f"极差 {spread:.1f} >= {DISPUTE_SPREAD_WARN}"
        else:
            reason = f"标准差 {sd:.2f} >= {DISPUTE_STDDEV_WARN}"
    else:
        reason = None

    return {
        "flagged": bool(force or warn),
        "force_flagged": force,
        "spread": round(spread, 2),
        "stddev": round(sd, 2),
        "reason": reason,
    }


def aggregate_multi_interviewer(scoring, mode="mean"):
    """把多面试官格式的 scoring 转换为旧引擎可消费的标准格式。

    对每题：
      - 多面试官格式：按 mode（mean/median）聚合 scores_by_interviewer -> 单一 score
      - 旧格式：保持不变
    返回新的 scoring dict（不修改原对象），同时附加 dispute_info。

    返回结构：
      {
        "scoring": <标准格式 scoring dict，可直接喂给 aggregate_dimension_scores>,
        "disputes": [
          {"question_id": "Q01", "dimension": "...", "consensus_score": 3.5,
           "scores": {"wang_tech": 4, "li_hr": 3}, "dispute": {...}}
        ],
        "any_force_disputed": bool,   # 是否有强制分歧题
        "any_disputed": bool,         # 是否有任何分歧题
        "mode": mode,
      }
    """
    if mode not in MULTI_INTERVIEWER_MODES:
        raise ValueError(f"未知多面试官聚合模式 {mode!r}，有效模式为 {MULTI_INTERVIEWER_MODES}")

    new_question_scores = []
    disputes = []
    any_force = False
    any_warn = False

    for q in scoring.get("question_scores") or []:
        if not _is_multi_interviewer_format(q):
            # 旧格式，原样保留
            new_question_scores.append(dict(q))
            continue

        sbi = q["scores_by_interviewer"]
        # 取每位面试官的分数
        scores_by_id = {iid: entry["score"] for iid, entry in sbi.items()
                        if isinstance(entry, dict) and "score" in entry}
        if not scores_by_id:
            raise ValueError(f"题目 {q.get('question_id')}: scores_by_interviewer 无有效评分")

        score_values = list(scores_by_id.values())
        consensus = _aggregate_scores(score_values, mode=mode)
        dispute = detect_dispute(score_values)

        if dispute["force_flagged"]:
            any_force = True
        if dispute["flagged"]:
            any_warn = True

        # 构造旧格式题目（带聚合后的 score）
        new_q = {
            "question_id": q.get("question_id"),
            "dimension": q.get("dimension"),
            "score": round(consensus, 2),
            "evidence": sbi[next(iter(scores_by_id))].get("evidence", ""),
            "scored_by": f"multi_{mode}_of_{len(scores_by_id)}_interviewers",
            "consensus_score": round(consensus, 2),
        }
        new_question_scores.append(new_q)

        disputes.append({
            "question_id": q.get("question_id"),
            "dimension": q.get("dimension"),
            "consensus_score": round(consensus, 2),
            "scores": scores_by_id,
            "dispute": dispute,
        })

    # followup_questions 保持原样（追问题通常单面试官）
    new_scoring = dict(scoring)
    new_scoring["question_scores"] = new_question_scores

    return {
        "scoring": new_scoring,
        "disputes": disputes,
        "any_force_disputed": any_force,
        "any_disputed": any_warn,
        "mode": mode,
    }


def evaluate_scoring_multi(scoring, level=None, mode="mean"):
    """多面试官评分评估：聚合 -> 标准评估 -> 附加分歧信息。

    向后兼容：若 scoring 为旧格式（无多面试官题），行为等同 evaluate_scoring，
    disputes 为空，any_disputed=False。

    返回 evaluate_scoring 的结果 + 多面试官专属字段：
      aggregate_mode_multi: mean/median（多面试官聚合模式，旧格式时为 None）
      disputes: 分歧详情列表
      any_force_disputed: 是否有强制分歧
      any_disputed: 是否有任何分歧
      verdict disputed 标注：force_flagged 时 verdict 追加 " (disputed)" 标记
    """
    aggregated = aggregate_multi_interviewer(scoring, mode=mode)
    result = evaluate_scoring(aggregated["scoring"], level=level)

    result["aggregate_mode_multi"] = mode if aggregated["disputes"] else None
    result["disputes"] = aggregated["disputes"]
    result["any_force_disputed"] = aggregated["any_force_disputed"]
    result["any_disputed"] = aggregated["any_disputed"]

    # 强制分歧时在 verdict 上标注（不改 verdict 本身的录用判定，仅作提示）
    if aggregated["any_force_disputed"]:
        result["verdict_note"] = "存在面试官强制分歧题目（极差>=1.5），建议面试官共识会议后再定"

    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path, data):
    """原子写 JSON（tempfile + os.replace，防中断损坏）。"""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _find_round_files(interview_dir):
    """查找 scoring-round-{N}.json，按轮次 N 升序返回路径列表。"""
    files = glob.glob(os.path.join(interview_dir, "scoring-round-*.json"))

    def round_no(p):
        m = re.search(r"scoring-round-(\d+)\.json$", os.path.basename(p))
        return int(m.group(1)) if m else 0

    return sorted([p for p in files if re.search(r"scoring-round-\d+\.json$",
                                                 os.path.basename(p))],
                  key=round_no)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="面试评分引擎：从 scoring.json 计算加权得分与 verdict"
    )
    parser.add_argument("interview_dir", help="面试目录（含 scoring.json 或 scoring-round-*.json）")
    parser.add_argument("--level", default=None,
                        help="岗位级别（初级/中级/高级），缺省读 scoring 的 position_level，未知回退中级")
    parser.add_argument("--mode", default="simple_avg", choices=AGGREGATE_MODES,
                        help="多轮聚合模式（默认 simple_avg）")
    parser.add_argument("--weights", default=None,
                        help="weighted 模式的每轮权重，逗号分隔，如 0.6,0.4")
    parser.add_argument("--multi-mode", default="mean", choices=MULTI_INTERVIEWER_MODES,
                        help="多面试官聚合模式（mean/median，默认 mean）；旧格式评分自动忽略")
    args = parser.parse_args(argv)

    round_files = _find_round_files(args.interview_dir)
    if round_files:
        # 多轮聚合
        round_results = [
            evaluate_scoring_multi(load_json(p), level=args.level, mode=args.multi_mode)
            if has_multi_interviewer_scores(load_json(p))
            else evaluate_scoring(load_json(p), level=args.level)
            for p in round_files
        ]
        weights = None
        if args.weights:
            weights = [float(w) for w in args.weights.split(",")]
        result = aggregate_rounds(round_results, mode=args.mode, weights=weights)
    else:
        # 单轮评估
        scoring_path = os.path.join(args.interview_dir, "scoring.json")
        if not os.path.exists(scoring_path):
            print(f"[ERROR] 未找到评分文件：{scoring_path}（也无 scoring-round-*.json）",
                  file=sys.stderr)
            sys.exit(1)
        scoring = load_json(scoring_path)
        if has_multi_interviewer_scores(scoring):
            result = evaluate_scoring_multi(scoring, level=args.level, mode=args.multi_mode)
        else:
            result = evaluate_scoring(scoring, level=args.level)
            result["aggregate_mode"] = "single"

    out_path = os.path.join(args.interview_dir, "assessment.json")
    atomic_write_json(out_path, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()

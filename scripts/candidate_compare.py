#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多候选人横向对比引擎（tencent-meeting-hr-interview skill，v2.0 新增）

把同一岗位下多名候选人的 screening.json（Phase 0 匹配度）与 assessment.json
（Phase 5 评分）聚合到一张对比表，按综合得分排名，标记维度领袖、分歧候选人、
建议推进名单，帮助 HR 做"面 N 选 1"的终选决策。

输入：扫描 ./interviews/*/ 下的 candidate-profile.json + screening.json + assessment.json
输出：./comparisons/<position>-<timestamp>/comparison.json + 可选 Excel/Markdown

对比维度：
  - match_score（Phase 0 匹配度，可能缺失）
  - weighted_score（Phase 5 加权评分，可能缺失）
  - verdict（Strong Hire / Lean Hire / Lean Pass / Strong Pass）
  - 四维度得分（professional / communication / problem_solving / cultural_fit）
  - integrity_flag（诚信问题）
  - dispute（多面试官分歧）

排序规则：
  1. 有 assessment 的优先（已面试 > 未面试）
  2. weighted_score 降序
  3. match_score 降序（未面试的按匹配度排）

用法（CLI）：
  python scripts/candidate_compare.py --interviews-dir ./interviews --position "Java后端"
  python scripts/candidate_compare.py --interviews-dir ./interviews --ids id1,id2,id3
  python scripts/candidate_compare.py --interviews-dir ./interviews --position "Java后端" --format all

仅依赖标准库（openpyxl 可选，缺失则跳过 Excel 导出）。
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone, timedelta

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CST = timezone(timedelta(hours=8))

DIMENSIONS = ["professional", "communication", "problem_solving", "cultural_fit"]
DIMENSION_NAMES = {
    "professional": "专业技能",
    "communication": "沟通表达",
    "problem_solving": "问题解决",
    "cultural_fit": "文化匹配",
}

# verdict 严重度（用于排序：Strong Hire 最好）
VERDICT_RANK = {"Strong Hire": 4, "Lean Hire": 3, "Lean Pass": 2, "Strong Pass": 1}


def now_cst():
    return datetime.now(CST).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def timestamp_slug():
    return datetime.now(CST).strftime("%Y%m%d-%H%M%S")


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

def _load_json_safe(path):
    """安全加载 JSON，失败返回 None。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def load_candidate_data(interview_dir):
    """从单个面试目录加载候选人综合数据。

    读取 candidate-profile.json / screening.json / assessment.json / interview-state.json
    任一缺失则对应字段为 None。返回 dict 或 None（无任何数据时）。
    """
    profile = _load_json_safe(os.path.join(interview_dir, "candidate-profile.json"))
    screening = _load_json_safe(os.path.join(interview_dir, "screening.json"))
    assessment = _load_json_safe(os.path.join(interview_dir, "assessment.json"))
    state = _load_json_safe(os.path.join(interview_dir, "interview-state.json"))

    if not any([profile, screening, assessment, state]):
        return None

    # 候选人姓名/岗位优先从 profile，回退 state
    candidate = (profile or {}).get("candidate", {}) if profile else {}
    position = (profile or {}).get("position", {}) if profile else {}
    interview_id = (profile or {}).get("interview_id") or os.path.basename(interview_dir)

    # 状态机里的候选信息兜底
    state_candidate = (state or {}).get("candidate", {}) if state else {}

    # 候选人姓名优先级：profile > screening > state > interview_id
    # screening.json 的 candidate_name 是 Phase 0 落盘时的真实姓名（不含岗位后缀）
    screening_name = (screening or {}).get("candidate_name") if screening else None

    return {
        "interview_id": interview_id,
        "candidate_name": (candidate.get("name") or screening_name
                           or state_candidate.get("name") or interview_id),
        "position_title": position.get("title") or state_candidate.get("role") or "",
        "position_level": position.get("level") or state_candidate.get("level") or "",
        "match_score": screening.get("match_score") if screening else None,
        "match_grade": screening.get("match_grade") if screening else None,
        "recommendation": screening.get("recommendation") if screening else None,
        "matched_skills": screening.get("matched_skills", []) if screening else [],
        "missing_skills": screening.get("missing_skills", []) if screening else [],
        "weighted_score": assessment.get("weighted_score") if assessment else None,
        "verdict": assessment.get("verdict") if assessment else None,
        "integrity_flag": assessment.get("integrity_flag", False) if assessment else False,
        "any_disputed": assessment.get("any_disputed", False) if assessment else False,
        "any_force_disputed": assessment.get("any_force_disputed", False) if assessment else False,
        "dimension_scores": _extract_dim_scores(assessment),
        "has_screening": screening is not None,
        "has_assessment": assessment is not None,
        "current_phase": (state or {}).get("current_phase") if state else None,
    }


def _extract_dim_scores(assessment):
    """从 assessment.json 提取四维度均分（兼容多种 schema）。"""
    if not assessment:
        return {d: None for d in DIMENSIONS}
    dim = assessment.get("dimension_scores", {})
    result = {}
    for d in DIMENSIONS:
        v = dim.get(d)
        if isinstance(v, dict):
            result[d] = v.get("avg")
        elif isinstance(v, (int, float)):
            result[d] = v
        else:
            result[d] = None
    return result


def scan_interviews(interviews_dir, position=None, ids=None):
    """扫描面试目录，加载候选人数据。

    position：按岗位过滤（子串匹配 position_title，大小写不敏感）
    ids：限定 interview-id 列表（逗号分隔或列表）
    返回候选人数据列表。
    """
    if not os.path.isdir(interviews_dir):
        return []

    id_filter = None
    if ids:
        id_filter = set(ids.split(",") if isinstance(ids, str) else ids)
        id_filter = {x.strip() for x in id_filter if x.strip()}

    pos_kw = position.strip().lower() if isinstance(position, str) and position.strip() else None

    results = []
    for name in sorted(os.listdir(interviews_dir)):
        d = os.path.join(interviews_dir, name)
        if not os.path.isdir(d) or name.startswith("."):
            continue
        if id_filter and name not in id_filter:
            continue
        data = load_candidate_data(d)
        if not data:
            continue
        # 岗位过滤
        if pos_kw:
            title = (data.get("position_title") or "").lower()
            if pos_kw not in title and pos_kw not in data["interview_id"].lower():
                continue
        results.append(data)
    return results


# ---------------------------------------------------------------------------
# 排名与分析
# ---------------------------------------------------------------------------

def _sort_key(c):
    """排序键：已面试 > 未面试；weighted_score 降序；match_score 降序。"""
    has_a = 1 if c.get("has_assessment") else 0
    ws = c.get("weighted_score")
    ws_val = ws if isinstance(ws, (int, float)) else -1
    ms = c.get("match_score")
    ms_val = ms if isinstance(ms, (int, float)) else -1
    verdict_rank = VERDICT_RANK.get(c.get("verdict"), 0)
    # 降序用负值
    return (-has_a, -verdict_rank, -ws_val, -ms_val)


def rank_candidates(candidates):
    """候选人排序并打 rank 编号，返回新列表（不修改原对象）。"""
    ranked = sorted(candidates, key=_sort_key)
    for i, c in enumerate(ranked, 1):
        c["rank"] = i
    return ranked


def find_dimension_leaders(candidates):
    """找出各维度得分最高的候选人（须有 assessment）。"""
    leaders = {}
    for d in DIMENSIONS:
        best_name, best_score = None, -1
        for c in candidates:
            if not c.get("has_assessment"):
                continue
            score = c["dimension_scores"].get(d)
            if isinstance(score, (int, float)) and score > best_score:
                best_score = score
                best_name = c["candidate_name"]
        if best_name:
            leaders[d] = best_name
    return leaders


def recommend_shortlist(candidates):
    """生成建议推进名单：verdict >= Lean Hire 且无诚信问题。"""
    shortlist = []
    for c in candidates:
        if c.get("integrity_flag"):
            continue  # 诚信问题不进名单
        verdict = c.get("verdict")
        if VERDICT_RANK.get(verdict, 0) >= VERDICT_RANK["Lean Hire"]:
            shortlist.append({
                "interview_id": c["interview_id"],
                "candidate_name": c["candidate_name"],
                "verdict": verdict,
                "weighted_score": c.get("weighted_score"),
                "match_score": c.get("match_score"),
            })
    return shortlist


def find_disputed_candidates(candidates):
    """标记分歧大的候选人（多面试官 force_disputed）。"""
    return [{
        "interview_id": c["interview_id"],
        "candidate_name": c["candidate_name"],
        "any_force_disputed": c.get("any_force_disputed", False),
    } for c in candidates if c.get("any_force_disputed")]


def generate_summary(candidates, position):
    """生成自然语言摘要。"""
    total = len(candidates)
    assessed = sum(1 for c in candidates if c.get("has_assessment"))
    screened = sum(1 for c in candidates if c.get("has_screening"))
    shortlist = recommend_shortlist(candidates)
    integrity = sum(1 for c in candidates if c.get("integrity_flag"))

    parts = [f"共 {total} 名候选人（岗位：{position or '未指定'}）"]
    if screened:
        parts.append(f"{screened} 名已完成简历筛选")
    if assessed:
        parts.append(f"{assessed} 名已完成面试评估")
    if shortlist:
        names = "、".join(s["candidate_name"] for s in shortlist[:5])
        parts.append(f"建议推进 {len(shortlist)} 名：{names}")
    if integrity:
        parts.append(f"{integrity} 名标记诚信问题")
    return "，".join(parts) + "。"


def build_comparison(candidates, position):
    """构建完整对比结果 dict。"""
    ranked = rank_candidates(candidates)
    return {
        "position": position or "",
        "generated_at": now_cst(),
        "total_candidates": len(ranked),
        "candidates": ranked,
        "ranking": [{
            "rank": c["rank"],
            "interview_id": c["interview_id"],
            "candidate_name": c["candidate_name"],
            "match_score": c.get("match_score"),
            "weighted_score": c.get("weighted_score"),
            "verdict": c.get("verdict"),
            "has_assessment": c.get("has_assessment", False),
        } for c in ranked],
        "dimension_leaders": find_dimension_leaders(ranked),
        "shortlist": recommend_shortlist(ranked),
        "disputed_candidates": find_disputed_candidates(ranked),
        "summary": generate_summary(ranked, position),
    }


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------

def atomic_write_json(path, data):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d or ".", suffix=".tmp")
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


def export_markdown(comparison, out_path):
    """导出 Markdown 对比表。"""
    lines = []
    lines.append(f"# 候选人横向对比 - {comparison.get('position') or '未指定岗位'}\n")
    lines.append(f"> 生成时间：{comparison.get('generated_at')}  ")
    lines.append(f"> {comparison.get('summary')}\n")

    # 排名表
    lines.append("## 综合排名\n")
    lines.append("| 排名 | 候选人 | 匹配度 | 综合评分 | Verdict | 诚信 | 状态 |")
    lines.append("|---|---|---|---|---|---|---|")
    for c in comparison["candidates"]:
        ms = c.get("match_score")
        ms_str = f"{ms}" if ms is not None else "-"
        ws = c.get("weighted_score")
        ws_str = f"{ws}" if ws is not None else "-"
        verdict = c.get("verdict") or "-"
        integrity = "⚠️" if c.get("integrity_flag") else "✓"
        if c.get("has_assessment"):
            status = "已评估"
        elif c.get("has_screening"):
            status = "已筛选"
        else:
            status = "已建档"
        lines.append(f"| {c['rank']} | {c['candidate_name']} | {ms_str} | {ws_str} | {verdict} | {integrity} | {status} |")

    # 维度领袖
    leaders = comparison.get("dimension_leaders", {})
    if leaders:
        lines.append("\n## 各维度最强\n")
        for d in DIMENSIONS:
            if d in leaders:
                lines.append(f"- **{DIMENSION_NAMES[d]}**：{leaders[d]}")

    # 建议推进
    shortlist = comparison.get("shortlist", [])
    if shortlist:
        lines.append("\n## 建议推进名单\n")
        for s in shortlist:
            lines.append(f"- {s['candidate_name']}（{s['verdict']}，综合 {s.get('weighted_score', '-')}）")

    # 分歧候选人
    disputed = comparison.get("disputed_candidates", [])
    if disputed:
        lines.append("\n## ⚠️ 分歧候选人（建议共识会议）\n")
        for d in disputed:
            lines.append(f"- {d['candidate_name']}")

    md = "\n".join(lines) + "\n"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(md)
    return out_path


def export_excel(comparison, out_path):
    """导出 Excel 对比表（需 openpyxl）。"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        print("[提示] openpyxl 未安装，跳过 Excel 导出（pip install openpyxl）")
        return None

    wb = Workbook()
    ws = wb.active
    ws.title = "候选人对比"

    # 表头
    headers = ["排名", "候选人", "岗位", "匹配度", "等级", "综合评分", "Verdict",
               "专业技能", "沟通表达", "问题解决", "文化匹配", "诚信", "分歧", "状态"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")

    # verdict 染色
    verdict_fills = {
        "Strong Hire": PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"),
        "Lean Hire": PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid"),
        "Lean Pass": PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid"),
        "Strong Pass": PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid"),
    }

    for c in comparison["candidates"]:
        ms = c.get("match_score")
        ws_val = c.get("weighted_score")
        ds = c.get("dimension_scores", {})
        if c.get("has_assessment"):
            status = "已评估"
        elif c.get("has_screening"):
            status = "已筛选"
        else:
            status = "已建档"
        row = [
            c["rank"],
            c["candidate_name"],
            c.get("position_title", ""),
            ms if ms is not None else "",
            c.get("match_grade", ""),
            ws_val if ws_val is not None else "",
            c.get("verdict", ""),
            ds.get("professional", ""),
            ds.get("communication", ""),
            ds.get("problem_solving", ""),
            ds.get("cultural_fit", ""),
            "是" if c.get("integrity_flag") else "",
            "是" if c.get("any_force_disputed") else "",
            status,
        ]
        ws.append(row)
        row_idx = ws.max_row
        # verdict 染色
        vf = verdict_fills.get(c.get("verdict"))
        if vf:
            ws.cell(row=row_idx, column=7).fill = vf
        # 诚信标红
        if c.get("integrity_flag"):
            ws.cell(row=row_idx, column=12).fill = verdict_fills["Strong Pass"]

    # 冻结首行 + 列宽
    ws.freeze_panes = "A2"
    for i, w in enumerate([6, 12, 16, 8, 6, 10, 14, 10, 10, 10, 10, 6, 6, 10], 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w

    wb.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cli_compare(args):
    candidates = scan_interviews(args.interviews_dir, position=args.position, ids=args.ids)
    if not candidates:
        print(f"[警告] 未找到匹配的候选人数据（目录={args.interviews_dir}, 岗位={args.position}, ids={args.ids}）")
        return

    comparison = build_comparison(candidates, args.position)

    # 输出目录
    pos_slug = (args.position or "all").replace(" ", "-")
    out_dir = args.out_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "comparisons",
        f"{pos_slug}-{timestamp_slug()}",
    )
    os.makedirs(out_dir, exist_ok=True)

    # 始终输出 JSON
    json_path = os.path.join(out_dir, "comparison.json")
    atomic_write_json(json_path, comparison)

    fmt = args.format or "json"
    exported = [json_path]
    if fmt in ("md", "all"):
        md_path = os.path.join(out_dir, "comparison.md")
        export_markdown(comparison, md_path)
        exported.append(md_path)
    if fmt in ("xlsx", "all"):
        xlsx_path = os.path.join(out_dir, "comparison.xlsx")
        if export_excel(comparison, xlsx_path):
            exported.append(xlsx_path)

    # 打印摘要
    print(f"[对比结果] {comparison['summary']}")
    print(f"{'排名':<4} {'候选人':<10} {'匹配度':<6} {'综合':<6} {'Verdict':<14} {'状态'}")
    print("-" * 60)
    for r in comparison["ranking"]:
        ms = r.get("match_score")
        ws = r.get("weighted_score")
        ms_str = str(ms) if ms is not None else "-"
        ws_str = str(ws) if ws is not None else "-"
        status = "已评估" if r.get("has_assessment") else ("已筛选" if ms is not None else "已建档")
        print(f"{r['rank']:<4} {r['candidate_name']:<10} {ms_str:<6} {ws_str:<6} "
              f"{r.get('verdict') or '-':<14} {status}")
    print(f"\n产出文件：{', '.join(exported)}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="多候选人横向对比：聚合 screening + assessment，排名 + 维度领袖 + 建议推进"
    )
    parser.add_argument("--interviews-dir", required=True, help="面试数据根目录")
    parser.add_argument("--position", help="按岗位过滤（子串匹配）")
    parser.add_argument("--ids", help="限定 interview-id 列表，逗号分隔")
    parser.add_argument("--format", choices=["json", "md", "xlsx", "all"], default="json",
                        help="导出格式（默认 json）")
    parser.add_argument("--out-dir", help="输出目录（默认 ./comparisons/<position>-<timestamp>/）")
    parser.set_defaults(func=cli_compare)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

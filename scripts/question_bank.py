#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试题库管理（tencent-meeting-hr-interview skill，v2.0 Phase 3 增强）

全局题库沉淀 + 按岗位/维度/难度检索复用，避免每次面试从零生成题目。

题库结构（question-bank.json，位于 skill 根目录）：
  {
    "version": "1.0",
    "questions": [
      {
        "qid": "QB-0001",
        "dimension": "professional",          # professional/communication/problem_solving/cultural_fit
        "position_tags": ["Java后端", "后端"],
        "level_tags": ["中级", "高级"],
        "difficulty": 3,                       # 1-5
        "type": "项目追问",
        "question": "...",
        "reference_points": "...",
        "evaluation_anchors": {"5": "...", "4": "...", "3": "...", "2": "...", "1": "..."},
        "usage_count": 0,
        "avg_score": null,                     # 历史平均分（可选，Phase 4 回填）
        "created_at": "...",
        "source": "zhangsan-java-backend"
      }
    ],
    "stats": {"total": N, "by_dimension": {...}, "by_position": {...}}
  }

用法（CLI）：
  python scripts/question_bank.py add --question "..." --dimension professional --position Java后端 --level 中级
  python scripts/question_bank.py search --position Java后端 [--dimension professional] [--level 中级] [--limit 10]
  python scripts/question_bank.py import-from-questions --questions-json ./interviews/<id>/questions.json --position Java后端
  python scripts/question_bank.py stats
  python scripts/question_bank.py export [--position Java后端] [--out bank-export.json]
  python scripts/question_bank.py bump-usage --qids QB-0001,QB-0002

用法（库）：
  from question_bank import load_bank, save_bank, add_question, search_questions, ...

仅依赖标准库。Windows 控制台 UTF-8 修复参照 check_interview_reminders.py。
"""

import argparse
import json
import os
import re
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

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

DIMENSIONS = ["professional", "communication", "problem_solving", "cultural_fit"]

DEFAULT_BANK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "question-bank.json",
)

CST = timezone(timedelta(hours=8))


def now_cst():
    """东八区当前 ISO 时间。"""
    return datetime.now(CST).strftime("%Y-%m-%dT%H:%M:%S+08:00")


# ---------------------------------------------------------------------------
# 题库读写（原子写，防中断损坏）
# ---------------------------------------------------------------------------

def load_bank(path=None):
    """加载题库。文件不存在时返回空题库结构（不创建文件）。"""
    path = path or DEFAULT_BANK_PATH
    if not os.path.exists(path):
        return {"version": "1.0", "questions": [], "stats": {}}
    with open(path, "r", encoding="utf-8") as f:
        bank = json.load(f)
    # 兼容缺失字段
    bank.setdefault("questions", [])
    bank.setdefault("version", "1.0")
    bank.setdefault("stats", {})
    return bank


def save_bank(bank, path=None):
    """原子写题库（tempfile + os.replace）。"""
    path = path or DEFAULT_BANK_PATH
    bank["stats"] = compute_stats(bank["questions"])
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(bank, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def compute_stats(questions):
    """计算题库统计：总数 + 按维度/岗位分布。"""
    by_dim = {d: 0 for d in DIMENSIONS}
    by_position = {}
    for q in questions:
        dim = q.get("dimension")
        if dim in by_dim:
            by_dim[dim] += 1
        for pos in q.get("position_tags") or []:
            by_position[pos] = by_position.get(pos, 0) + 1
    return {"total": len(questions), "by_dimension": by_dim, "by_position": by_position}


# ---------------------------------------------------------------------------
# qid 分配
# ---------------------------------------------------------------------------

def next_qid(questions):
    """分配下一个 qid（QB-NNNN，4 位补零，取现有最大 +1）。"""
    max_n = 0
    for q in questions:
        m = re.match(r"QB-(\d+)$", q.get("qid", ""))
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"QB-{max_n + 1:04d}"


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def _validate_dimension(dimension, context="题目"):
    if dimension not in DIMENSIONS:
        raise ValueError(f"{context}: 未知维度 {dimension!r}，有效维度为 {DIMENSIONS}")
    return dimension


def _validate_difficulty(difficulty, context="题目"):
    if difficulty is None:
        return 3  # 默认中等
    if isinstance(difficulty, bool) or not isinstance(difficulty, (int, float)):
        raise ValueError(f"{context}: difficulty 必须是数字（1-5），实际为 {difficulty!r}")
    if not (1 <= difficulty <= 5):
        raise ValueError(f"{context}: difficulty 必须在 1-5 之间，实际为 {difficulty!r}")
    return int(difficulty)


def _normalize_tags(tags):
    """标签归一化：None/字符串/列表 -> 去空去重的列表。"""
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,，;；]", tags) if t.strip()]
    if not isinstance(tags, list):
        raise ValueError(f"标签必须是字符串或列表，实际为 {type(tags).__name__}")
    # 去空 + 去重（保序）
    seen, out = set(), []
    for t in tags:
        t = str(t).strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


# ---------------------------------------------------------------------------
# 增删改查
# ---------------------------------------------------------------------------

def add_question(bank, question, dimension, position_tags=None, level_tags=None,
                 difficulty=3, qtype=None, reference_points=None,
                 evaluation_anchors=None, source=None, path=None):
    """向题库追加一道题，返回新题目 dict（含分配的 qid）。

    会就地修改 bank["questions"]，但不会写文件——调用方需 save_bank()。
    """
    _validate_dimension(dimension)
    difficulty = _validate_difficulty(difficulty)
    if not question or not isinstance(question, str):
        raise ValueError("题目内容 question 必须是非空字符串")

    entry = {
        "qid": next_qid(bank["questions"]),
        "dimension": dimension,
        "position_tags": _normalize_tags(position_tags),
        "level_tags": _normalize_tags(level_tags),
        "difficulty": difficulty,
        "type": qtype or "通用",
        "question": question,
        "reference_points": reference_points or "",
        "evaluation_anchors": evaluation_anchors or {},
        "usage_count": 0,
        "avg_score": None,
        "created_at": now_cst(),
        "source": source,
    }
    bank["questions"].append(entry)
    return entry


def search_questions(bank, position=None, dimension=None, level=None,
                     difficulty_max=None, limit=None):
    """检索题目。

    匹配规则：
      - position：题目的 position_tags 任一包含该岗位（子串匹配，大小写不敏感）-> 命中
      - dimension：精确匹配
      - level：题目的 level_tags 包含该级别，或 level_tags 为空（通用题）
      - difficulty_max：题目 difficulty <= 该值
    所有给定条件取交集。按 usage_count 降序（高频题优先）。
    """
    results = []
    pos_kw = position.strip() if isinstance(position, str) and position.strip() else None

    for q in bank["questions"]:
        if dimension and q.get("dimension") != dimension:
            continue
        if pos_kw:
            tags = q.get("position_tags") or []
            if not any(pos_kw.lower() in str(t).lower() for t in tags):
                continue
        if level:
            ltags = q.get("level_tags") or []
            # level_tags 为空视为通用题，匹配所有级别
            if ltags and level not in ltags:
                continue
        if difficulty_max is not None and q.get("difficulty", 3) > difficulty_max:
            continue
        results.append(q)

    # 按使用频次降序，频次相同按 qid 升序（稳定）
    results.sort(key=lambda x: (-x.get("usage_count", 0), x.get("qid", "")))
    if limit is not None and limit > 0:
        results = results[:limit]
    return results


def find_by_qid(bank, qid):
    """按 qid 查找单题，返回题目 dict 或 None。"""
    for q in bank["questions"]:
        if q.get("qid") == qid:
            return q
    return None


def remove_question(bank, qid):
    """按 qid 删除，返回是否删除成功。"""
    before = len(bank["questions"])
    bank["questions"] = [q for q in bank["questions"] if q.get("qid") != qid]
    return len(bank["questions"]) < before


def bump_usage(bank, qids):
    """批量增加 usage_count（题目被使用时调用）。

    qids 可为字符串（逗号分隔）或列表。返回实际命中的 qid 列表。
    """
    if isinstance(qids, str):
        qids = [t.strip() for t in qids.split(",") if t.strip()]
    hit = []
    qid_set = set(qids)
    for q in bank["questions"]:
        if q.get("qid") in qid_set:
            q["usage_count"] = q.get("usage_count", 0) + 1
            hit.append(q["qid"])
    return hit


def update_avg_score(bank, qid, score):
    """回填历史平均分（Phase 4 评分后可选调用，滚动平均）。

    采用增量更新：avg = avg + (score - avg) / (usage_count) 的简化形式。
    这里用累积均值：维护 avg_score 与隐含的评分次数（usage_count）。
    """
    q = find_by_qid(bank, qid)
    if not q:
        return False
    n = q.get("usage_count", 0) or 1  # 至少 1 次（本次评分）
    old = q.get("avg_score")
    if old is None:
        q["avg_score"] = round(float(score), 2)
    else:
        q["avg_score"] = round((old * (n - 1) + score) / n, 2)
    return True


def import_from_questions_json(bank, questions_json_path, position=None, level=None):
    """从 Phase 3 产出的 questions.json 批量导入题目。

    position/level 为导入时强制标注的岗位/级别标签（questions.json 本身可能不含）。
    返回导入条数。重复题目（question 文本相同）会跳过。
    """
    with open(questions_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    questions = data.get("questions") or []
    existing_texts = {q.get("question", "") for q in bank["questions"]}
    imported = 0

    for q in questions:
        text = q.get("question", "").strip()
        if not text or text in existing_texts:
            continue  # 空题或重复跳过
        add_question(
            bank,
            question=text,
            dimension=q.get("dimension", "professional"),
            position_tags=position or q.get("position_tags") or [],
            level_tags=level or q.get("level_tags") or [],
            difficulty=q.get("difficulty", 3),
            qtype=q.get("type"),
            reference_points=q.get("reference_points"),
            evaluation_anchors=q.get("evaluation_anchors"),
            source=data.get("interview_id"),
        )
        existing_texts.add(text)
        imported += 1
    return imported


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------

def export_bank(bank, position=None, out_path=None):
    """导出题库（可按岗位过滤）为 JSON。"""
    if position:
        subset = {
            "version": bank.get("version", "1.0"),
            "questions": search_questions(bank, position=position),
        }
        subset["stats"] = compute_stats(subset["questions"])
    else:
        subset = bank
    out_path = out_path or "bank-export.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(subset, f, ensure_ascii=False, indent=2)
    return out_path, len(subset["questions"])


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _print_question_summary(q):
    """单题摘要（一行，便于检索结果展示）。"""
    pos = "/".join(q.get("position_tags") or []) or "通用"
    lvl = "/".join(q.get("level_tags") or []) or "通用"
    text = q.get("question", "")
    if len(text) > 60:
        text = text[:57] + "..."
    print(f"  [{q.get('qid')}] [{q.get('dimension')}] [{pos}|{lvl}] "
          f"难度{q.get('difficulty', 3)} 用过{q.get('usage_count', 0)}次 "
 f"均分{q.get('avg_score', '-')}")
    print(f"       {text}")


def cli_add(args):
    bank = load_bank(args.bank)
    entry = add_question(
        bank,
        question=args.question,
        dimension=args.dimension,
        position_tags=args.position,
        level_tags=args.level,
        difficulty=args.difficulty,
        qtype=args.type,
        reference_points=args.reference,
        evaluation_anchors=json.loads(args.anchors) if args.anchors else None,
        source=args.source,
    )
    save_bank(bank, args.bank)
    print(f"[OK] 已添加题目 {entry['qid']}，题库共 {len(bank['questions'])} 题")
    _print_json(entry)


def cli_search(args):
    bank = load_bank(args.bank)
    results = search_questions(
        bank,
        position=args.position,
        dimension=args.dimension,
        level=args.level,
        difficulty_max=args.difficulty_max,
        limit=args.limit,
    )
    print(f"[检索结果] 共 {len(results)} 题（岗位={args.position or '全部'}, "
          f"维度={args.dimension or '全部'}, 级别={args.level or '全部'}）")
    for q in results:
        _print_question_summary(q)
    if args.json:
        _print_json(results)


def cli_import(args):
    bank = load_bank(args.bank)
    n = import_from_questions_json(
        bank, args.questions_json, position=args.position, level=args.level
    )
    save_bank(bank, args.bank)
    print(f"[OK] 导入 {n} 题，题库共 {len(bank['questions'])} 题")


def cli_stats(args):
    bank = load_bank(args.bank)
    stats = bank.get("stats") or compute_stats(bank["questions"])
    print(f"题库统计（共 {stats.get('total', 0)} 题）")
    print("按维度：")
    for d in DIMENSIONS:
        print(f"  {d}: {stats.get('by_dimension', {}).get(d, 0)}")
    by_pos = stats.get("by_position", {})
    if by_pos:
        print("按岗位（Top 10）：")
        for pos, n in sorted(by_pos.items(), key=lambda x: -x[1])[:10]:
            print(f"  {pos}: {n}")


def cli_export(args):
    bank = load_bank(args.bank)
    out_path, n = export_bank(bank, position=args.position, out_path=args.out)
    print(f"[OK] 导出 {n} 题 -> {out_path}")


def cli_bump(args):
    bank = load_bank(args.bank)
    hit = bump_usage(bank, args.qids)
    save_bank(bank, args.bank)
    print(f"[OK] 已对 {len(hit)} 题增加使用次数：{hit}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="面试题库管理：题库沉淀 + 按岗位/维度/难度检索复用"
    )
    parser.add_argument("--bank", default=DEFAULT_BANK_PATH,
                        help=f"题库 JSON 路径（默认 {DEFAULT_BANK_PATH}）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # add
    p_add = sub.add_parser("add", help="添加单题")
    p_add.add_argument("--question", required=True, help="题目正文")
    p_add.add_argument("--dimension", required=True, choices=DIMENSIONS)
    p_add.add_argument("--position", help="岗位标签，逗号分隔")
    p_add.add_argument("--level", help="级别标签，逗号分隔")
    p_add.add_argument("--difficulty", type=int, default=3, help="难度 1-5，默认 3")
    p_add.add_argument("--type", help="题目类型（如 项目追问/情境题）")
    p_add.add_argument("--reference", help="参考答案要点")
    p_add.add_argument("--anchors", help="评分锚点 JSON 字符串")
    p_add.add_argument("--source", help="来源面试 ID")
    p_add.set_defaults(func=cli_add)

    # search
    p_search = sub.add_parser("search", help="检索题目")
    p_search.add_argument("--position", help="岗位关键词")
    p_search.add_argument("--dimension", choices=DIMENSIONS)
    p_search.add_argument("--level", help="级别（初级/中级/高级）")
    p_search.add_argument("--difficulty-max", type=int, help="最高难度")
    p_search.add_argument("--limit", type=int, default=20, help="返回上限，默认 20")
    p_search.add_argument("--json", action="store_true", help="同时输出 JSON")
    p_search.set_defaults(func=cli_search)

    # import-from-questions
    p_import = sub.add_parser("import-from-questions", help="从 Phase 3 questions.json 批量导入")
    p_import.add_argument("--questions-json", required=True, help="questions.json 路径")
    p_import.add_argument("--position", help="导入时标注的岗位标签")
    p_import.add_argument("--level", help="导入时标注的级别")
    p_import.set_defaults(func=cli_import)

    # stats
    p_stats = sub.add_parser("stats", help="题库统计")
    p_stats.set_defaults(func=cli_stats)

    # export
    p_export = sub.add_parser("export", help="导出题库")
    p_export.add_argument("--position", help="按岗位过滤")
    p_export.add_argument("--out", default="bank-export.json", help="输出路径")
    p_export.set_defaults(func=cli_export)

    # bump-usage
    p_bump = sub.add_parser("bump-usage", help="批量增加使用次数")
    p_bump.add_argument("--qids", required=True, help="逗号分隔的 qid 列表")
    p_bump.set_defaults(func=cli_bump)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

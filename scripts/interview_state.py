#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试状态机助手（tencent-meeting-hr-interview skill）

管理每个面试目录下的 interview-state.json，schema：
{
  "interview_id": "...",
  "candidate": {"name","email","role","level"},
  "capabilities": {"py_deps","py_extras","email","tm_api","tencent_asr"},
  "current_phase": "phase-1",
  "phases": {"phase-0".."phase-6": {"status","completed_at","outputs"}},
  "round": 1,
  "updated_at": "东八区 ISO"
}

阶段（phase-0 为可选前置，phase-6 封顶）：
  phase-0 简历筛选与JD匹配度 / phase-1 面试日历安排 / phase-2 通知与会议预定
  phase-3 面试题目生成 / phase-4 面试实时评估 / phase-5 面试分析报告
  phase-6 面试结果通知

阶段状态：pending / in_progress / done / skipped
  done 与 skipped 均推进 current_phase 到下一阶段（skipped = 有意跳过该阶段）。

能力探测规则对应 references/detection.md：
  py_deps    : 核心依赖 docx + openpyxl 全部可导入
  py_extras  : 可选导出依赖 reportlab + pptx 全部可导入（缺则 PDF/PPT 导出降级）
  email      : EMAIL_SMTP_HOST + EMAIL_USER + EMAIL_PASSWORD 三变量齐全
               （EMAIL_IMAP_HOST 可选，仅影响收信）
  tm_api     : TENCENT_MEETING_APP_ID + SDK_ID + (SECRET_ID+SECRET_KEY | 旧变量 SECRET)
               口径与 tm_meeting.load_credentials() 一致
  tencent_asr: TENCENTCLOUD_SECRETID + TENCENTCLOUD_SECRETKEY + TENCENT_ASR_APPID

用法：
  python scripts/interview_state.py detect [--json]
  python scripts/interview_state.py init --dir ./interviews --id zhangsan-java \
      --name 张三 --email z@x.com --role Java后端 --level 中级
  python scripts/interview_state.py status --dir ./interviews/zhangsan-java
  python scripts/interview_state.py update --dir ./interviews/zhangsan-java \
      --phase phase-3 --status done --outputs questions.json

风格参照 check_interview_reminders.py：Windows 控制台 UTF-8 修复、
原子写（tempfile+os.replace）、异常不向外抛（CLI 以退出码表达）。
"""

import argparse
import importlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# 东八区时区
CST = timezone(timedelta(hours=8))

PHASES = ["phase-0"] + [f"phase-{i}" for i in range(1, 7)]
PHASE_STATUSES = ("pending", "in_progress", "done", "skipped")
STATE_FILENAME = "interview-state.json"

# 阶段中文名（用于 CLI 输出与状态摘要）
PHASE_LABELS = {
    "phase-0": "简历筛选与JD匹配度",
    "phase-1": "面试日历安排",
    "phase-2": "面试通知与会议预定",
    "phase-3": "面试题目生成",
    "phase-4": "面试实时评估",
    "phase-5": "面试分析报告",
    "phase-6": "面试结果通知",
}


def slugify_id(name, role):
    """候选人姓名+岗位生成面试目录 ID：中文保留、空格转 -、去特殊字符、全小写。

    例: ("张三", "Java后端") -> "张三-java后端"
    """
    def _slug(part):
        s = str(part or "").strip().lower()
        # 空白（含连续）转单个 -
        s = re.sub(r"\s+", "-", s)
        # 去掉中英文特殊字符，保留中文、字母、数字、-、_
        s = re.sub(r"[^\w一-鿿\-]", "", s)
        # 折叠连续 -
        s = re.sub(r"-{2,}", "-", s).strip("-")
        return s

    parts = [p for p in (_slug(name), _slug(role)) if p]
    return "-".join(parts)


def now_cst_iso():
    """当前东八区 ISO 时间字符串。"""
    return datetime.now(CST).isoformat()


def _save_json_atomic(path, data):
    """原子写回：先写临时文件再 os.replace，防中断损坏。"""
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


def _importable(mods):
    """返回 mods 中全部可导入的模块名列表。"""
    ok = []
    for mod in mods:
        try:
            importlib.import_module(mod)
            ok.append(mod)
        except ImportError:
            pass
    return ok


# 核心必装依赖：scripts/ 实际 import 的第三方库
#   docx    -> report_docx.py / export_reports.py 生成 Word 报告
#   openpyxl-> export_reports.py 导出 Excel、candidate_compare.py 导出对比表
# 注：icalendar 与 requests 未被任何脚本 import（.ics 用纯标准库生成、
#     腾讯会议 API 用 urllib 调用），因此不计入依赖探测。
CORE_PY_DEPS = ("docx", "openpyxl")

# 可选依赖：仅影响多格式导出，不阻塞任何阶段
#   reportlab -> export_reports.py 导出 PDF
#   pptx      -> export_reports.py 导出 PPT
OPTIONAL_PY_DEPS = ("reportlab", "pptx")


def detect_capabilities():
    """按 references/detection.md 规则探测五项能力，返回 dict。

    返回键：py_deps（核心依赖就绪）/ py_extras（可选导出依赖就绪）/
            email / tm_api / tencent_asr
    """
    # py_deps：核心依赖全部可导入
    py_deps = len(_importable(CORE_PY_DEPS)) == len(CORE_PY_DEPS)

    # py_extras：可选导出依赖全部可导入（缺任一则 PDF/PPT 导出降级）
    py_extras = len(_importable(OPTIONAL_PY_DEPS)) == len(OPTIONAL_PY_DEPS)

    # email：SMTP 三变量齐全（EMAIL_IMAP_HOST 可选，仅影响收信）
    email_ok = all(os.environ.get(k)
                   for k in ("EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD"))

    # tm_api：APP_ID + SDK_ID + (SECRET_ID + SECRET_KEY | 旧变量 SECRET)
    # 口径与 tm_meeting.load_credentials() 严格一致，避免能力矩阵误报"就绪"却建会失败
    has_app_sdk = all(os.environ.get(k) for k in (
        "TENCENT_MEETING_APP_ID", "TENCENT_MEETING_SDK_ID"))
    has_new_secret = all(os.environ.get(k) for k in (
        "TENCENT_MEETING_SECRET_ID", "TENCENT_MEETING_SECRET_KEY"))
    has_legacy_secret = bool(os.environ.get("TENCENT_MEETING_SECRET"))
    tm_ok = has_app_sdk and (has_new_secret or has_legacy_secret)

    # tencent_asr：腾讯云三变量
    asr_ok = all(os.environ.get(k) for k in (
        "TENCENTCLOUD_SECRETID", "TENCENTCLOUD_SECRETKEY", "TENCENT_ASR_APPID"))

    return {
        "py_deps": py_deps,
        "py_extras": py_extras,
        "email": email_ok,
        "tm_api": tm_ok,
        "tencent_asr": asr_ok,
    }


def init_state(interviews_dir, interview_id, candidate, capabilities=None):
    """创建 ./interviews/<id>/ 目录 + 初始 interview-state.json（七阶段全 pending）。

    candidate: dict {"name","email","role","level"}
    capabilities: dict，缺省则现场探测（detect_capabilities）。
    返回初始 state dict，同时已原子写盘。

    说明：phase-0（简历筛选）是可选前置阶段，默认 current_phase 从 phase-1 开始；
    HR 未要求筛简历时，把 phase-0 标记为 skipped 即可。
    """
    if capabilities is None:
        capabilities = detect_capabilities()

    interview_dir = os.path.join(interviews_dir, interview_id)
    os.makedirs(interview_dir, exist_ok=True)

    state = {
        "interview_id": interview_id,
        "candidate": {
            "name": candidate.get("name", ""),
            "email": candidate.get("email", ""),
            "role": candidate.get("role", ""),
            "level": candidate.get("level", ""),
        },
        "capabilities": capabilities,
        "current_phase": "phase-1",
        "phases": {
            p: {"status": "pending", "completed_at": None, "outputs": []}
            for p in PHASES
        },
        "round": 1,
        "updated_at": now_cst_iso(),
    }
    _save_json_atomic(os.path.join(interview_dir, STATE_FILENAME), state)
    return state


def load_state(interview_dir):
    """读取 interview-state.json，不存在或损坏返回 None。"""
    path = os.path.join(interview_dir, STATE_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] 读取 {path} 失败: {e}", file=sys.stderr)
        return None


def save_state(interview_dir, state):
    """原子写回 interview-state.json，自动更新 updated_at（东八区 ISO）。"""
    state["updated_at"] = now_cst_iso()
    _save_json_atomic(os.path.join(interview_dir, STATE_FILENAME), state)
    return state


def update_phase(interview_dir, phase, status, outputs=None):
    """更新某阶段状态（pending/in_progress/done/skipped），返回更新后的 state。

    status=done 时写 completed_at，并把 current_phase 推进到下一阶段（phase-6 封顶）。
    status=skipped 表示该阶段被有意跳过（如未做简历筛选直接进入面试），同样推进 current_phase。
    outputs: str 或 list[str]，记录该阶段产物文件名。
    """
    if phase not in PHASES:
        raise ValueError(f"未知阶段: {phase}（应为 {'/'.join(PHASES)}）")
    if status not in PHASE_STATUSES:
        raise ValueError(f"未知状态: {status}（应为 {'/'.join(PHASE_STATUSES)}）")

    state = load_state(interview_dir)
    if state is None:
        raise FileNotFoundError(f"未找到状态文件: {interview_dir}/{STATE_FILENAME}")

    entry = state["phases"].setdefault(
        phase, {"status": "pending", "completed_at": None, "outputs": []})
    entry["status"] = status

    if outputs is not None:
        if isinstance(outputs, str):
            outputs = [outputs]
        entry["outputs"] = list(entry.get("outputs") or []) + list(outputs)

    if status in ("done", "skipped"):
        entry["completed_at"] = now_cst_iso()
        idx = PHASES.index(phase)
        if idx + 1 < len(PHASES):
            state["current_phase"] = PHASES[idx + 1]
        else:
            state["current_phase"] = phase  # phase-6 封顶
    elif status == "in_progress":
        state["current_phase"] = phase

    return save_state(interview_dir, state)


def set_capabilities(interview_dir, capabilities):
    """更新 capabilities 字段（合并写入，不覆盖未提及的键），返回更新后的 state。"""
    state = load_state(interview_dir)
    if state is None:
        raise FileNotFoundError(f"未找到状态文件: {interview_dir}/{STATE_FILENAME}")
    state.setdefault("capabilities", {}).update(capabilities)
    return save_state(interview_dir, state)


def _print_status(interview_dir):
    """只读打印某面试的状态摘要。"""
    state = load_state(interview_dir)
    if state is None:
        sys.exit(1)
    c = state.get("candidate", {})
    cur = state.get("current_phase")
    print(f"面试ID: {state.get('interview_id')}")
    print(f"候选人: {c.get('name')} ({c.get('email')})  岗位: {c.get('role')} / {c.get('level')}")
    print(f"当前阶段: {cur}（{PHASE_LABELS.get(cur, '')}）  轮次: {state.get('round')}")
    caps = state.get("capabilities", {})
    print(f"能力矩阵: py_deps={caps.get('py_deps')} py_extras={caps.get('py_extras')} "
          f"email={caps.get('email')} tm_api={caps.get('tm_api')} "
          f"tencent_asr={caps.get('tencent_asr')}")
    print("阶段状态:")
    for p in PHASES:
        ph = state.get("phases", {}).get(p, {})
        outputs = ", ".join(ph.get("outputs") or [])
        print(f"  {p} {PHASE_LABELS.get(p, ''):<22} {ph.get('status', '?'):<12} "
              f"completed_at={ph.get('completed_at') or '-'} outputs={outputs or '-'}")
    print(f"updated_at: {state.get('updated_at')}")


def _print_capabilities(as_json=False):
    """探测四项能力并输出（供 Step 1 一次性探测使用）。"""
    caps = detect_capabilities()
    if as_json:
        print(json.dumps(caps, ensure_ascii=False, indent=2))
        return
    labels = {
        "py_deps": "Python 核心依赖 (docx, openpyxl)",
        "py_extras": "可选导出依赖 (reportlab=PDF, pptx=PPT)",
        "email": "邮件凭证 (EMAIL_SMTP_HOST/USER/PASSWORD)",
        "tm_api": "腾讯会议 API (APP_ID/SDK_ID/SECRET)",
        "tencent_asr": "腾讯云 ASR (SECRETID/SECRETKEY/ASR_APPID)",
    }
    print("=== 能力矩阵 ===")
    for k, v in caps.items():
        mark = "READY" if v else "MISSING"
        print(f"  {k:<12} {mark:<8} {labels.get(k, '')}")
    missing = [k for k, v in caps.items() if not v]
    if missing:
        print(f"\n缺失能力: {', '.join(missing)}")
        print("各阶段会走降级路径，详见 references/detection.md 第 4 节。")
    else:
        print("\n全部能力就绪，各阶段均可走主路径。")


def main():
    parser = argparse.ArgumentParser(description="面试状态机助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="初始化面试目录与状态文件")
    p_init.add_argument("--dir", required=True, help="面试根目录（如 ./interviews）")
    p_init.add_argument("--id", help="面试ID（缺省由 --name/--role 生成）")
    p_init.add_argument("--name", required=True, help="候选人姓名")
    p_init.add_argument("--email", default="", help="候选人邮箱")
    p_init.add_argument("--role", default="", help="岗位")
    p_init.add_argument("--level", default="", help="级别（如 中级）")

    p_status = sub.add_parser("status", help="打印面试状态摘要")
    p_status.add_argument("--dir", required=True, help="面试目录（如 ./interviews/<id>）")

    p_detect = sub.add_parser("detect", help="探测四项能力（py_deps/email/tm_api/tencent_asr）")
    p_detect.add_argument("--json", action="store_true", help="以 JSON 输出能力矩阵")

    p_update = sub.add_parser("update", help="更新某阶段状态")
    p_update.add_argument("--dir", required=True, help="面试目录（如 ./interviews/<id>）")
    p_update.add_argument("--phase", required=True, choices=PHASES)
    p_update.add_argument("--status", required=True, choices=PHASE_STATUSES)
    p_update.add_argument("--outputs", nargs="*", default=None, help="产物文件名（可多个）")

    args = parser.parse_args()

    if args.cmd == "init":
        interview_id = args.id or slugify_id(args.name, args.role)
        if not interview_id:
            print("[ERROR] 无法生成面试ID，请显式指定 --id", file=sys.stderr)
            sys.exit(2)
        try:
            state = init_state(
                args.dir, interview_id,
                {"name": args.name, "email": args.email,
                 "role": args.role, "level": args.level},
            )
        except Exception as e:
            print(f"[ERROR] 初始化失败: {e}", file=sys.stderr)
            sys.exit(1)
        d = os.path.join(args.dir, interview_id)
        print(f"[OK] 已初始化面试目录: {d}")
        print(f"     interview_id={state['interview_id']} current_phase={state['current_phase']}")
        caps = state["capabilities"]
        print(f"     capabilities: py_deps={caps['py_deps']} py_extras={caps['py_extras']} "
              f"email={caps['email']} tm_api={caps['tm_api']} "
              f"tencent_asr={caps['tencent_asr']}")

    elif args.cmd == "status":
        _print_status(args.dir)

    elif args.cmd == "detect":
        _print_capabilities(as_json=args.json)

    elif args.cmd == "update":
        try:
            state = update_phase(args.dir, args.phase, args.status, outputs=args.outputs)
        except (ValueError, FileNotFoundError) as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"[ERROR] 更新失败: {e}", file=sys.stderr)
            sys.exit(1)
        print(f"[OK] {args.phase} -> {args.status}, current_phase={state['current_phase']}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试提醒独立轮询脚本（tencent-meeting-hr-interview skill）

扫描 --interviews-dir 下所有面试目录的 reminders.json，对到期项通过邮件提醒。
支持五种提醒类型：
  - candidate_remind_24h: 面试前 24h 提醒候选人
  - interviewer_remind_24h: 面试前 24h 提醒面试官
  - candidate_remind_1h: 面试前 1h 提醒候选人
  - interviewer_remind_1h: 面试前 1h 提醒面试官
  - noshow_check: 面试开始后 15min 候选人未到检查（通知 HR）

用法：
  python check_interview_reminders.py --interviews-dir ./interviews
  python check_interview_reminders.py --interviews-dir ./interviews --dry-run
  python check_interview_reminders.py --interviews-dir ./interviews --board
  python check_interview_reminders.py --interviews-dir ./interviews --json
  python check_interview_reminders.py --interviews-dir ./interviews --now 2026-07-22T14:00:00+08:00

配合 cron (Linux/macOS) 或 Task Scheduler (Windows) 定期运行，建议每小时整点 + 每天 09:00。

环境变量（邮件发送所需，缺失则仅打印不发送）：
  EMAIL_SMTP_HOST / EMAIL_USER / EMAIL_PASSWORD

设计参考 tencent-meeting-followup 的 check_reminders.py：
  - 原子写回（tempfile + os.replace，防中断损坏）
  - 触发语义：发送成功 -> 追加 fired；失败 -> 不追加（下轮重试）；无凭证 -> 追加 fired 但保持 open
  - 异常隔离：单个面试目录异常不影响其他
  - Windows 控制台 UTF-8 修复
"""

import argparse
import json
import os
import smtplib
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# 东八区时区
CST = timezone(timedelta(hours=8))

# 测试钩子：--now 覆盖当前时间（None 表示用真实时间）
_NOW_OVERRIDE = None


def now_cst():
    """当前东八区时间（naive -> aware 统一处理）。可被 --now 覆盖（测试用）。"""
    if _NOW_OVERRIDE is not None:
        return _NOW_OVERRIDE
    return datetime.now(CST)


def parse_dt(s):
    """解析 ISO 8601 时间字符串为 aware datetime。支持带时区与无时区（默认 CST）。"""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        # 尝试去 Z 后缀
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CST)
    return dt


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] 读取 {path} 失败: {e}", file=sys.stderr)
        return None


def save_json_atomic(path, data):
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


def email_creds_ready():
    return all(os.environ.get(k) for k in ["EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD"])


def send_plain_mail(to_addrs, subject, body):
    """发送纯文本邮件。to_addrs 可为 str 或 list。"""
    if isinstance(to_addrs, str):
        to_addrs = [to_addrs]
    msg = MIMEMultipart("mixed")
    msg["From"] = os.environ["EMAIL_USER"]
    msg["To"] = ", ".join(to_addrs)
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))
    try:
        with smtplib.SMTP_SSL(os.environ["EMAIL_SMTP_HOST"], 465, timeout=30) as s:
            s.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASSWORD"])
            s.sendmail(os.environ["EMAIL_USER"], to_addrs, msg.as_string())
        return {"status": "sent", "error": None}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


def build_subject(interview, reminder_type):
    candidate = interview.get("candidate", {})
    name = candidate.get("name", "候选人")
    role = candidate.get("role", "")
    if "remind" in reminder_type:
        return f"【面试提醒】{name} {role}面试"
    elif "noshow" in reminder_type:
        return f"【面试未到提醒】{name} {role}面试"
    return f"【面试提醒】{name} {role}"


def check_interview(interview_dir, dry_run=False, events=None):
    """检查单个面试目录的 reminders.json，触发到期提醒。返回 (triggered, failed, skipped)。

    events: 可选列表，传入时把每条提醒的处理结果以结构化 dict 追加进去（供 --json 输出）。
    """
    rid = os.path.basename(interview_dir.rstrip(os.sep))
    reminders_path = os.path.join(interview_dir, "reminders.json")
    data = load_json(reminders_path)
    if not data:
        return 0, 0, 0

    # 加载面试上下文（候选人/岗位信息，用于邮件内容）
    profile = load_json(os.path.join(interview_dir, "candidate-profile.json")) or {}
    candidate = profile.get("candidate", {})
    position = profile.get("position", {})

    now = now_cst()
    triggered = failed = skipped = 0
    reminders = data.get("reminders", [])
    changed = False

    for r in reminders:
        if r.get("status") != "open":
            skipped += 1
            continue
        remind_at = parse_dt(r.get("remind_at"))
        if not remind_at:
            skipped += 1
            continue
        if remind_at > now:
            skipped += 1
            continue

        # 到期，尝试发送
        to_email = r.get("to_email")
        if isinstance(to_email, list):
            recipients = to_email
        elif isinstance(to_email, str):
            recipients = [to_email]
        else:
            recipients = []
        # 过滤空串/空白收件人，避免空地址进入发送流程
        recipients = [e for e in recipients if isinstance(e, str) and e.strip()]

        content = r.get("content", "面试提醒")
        # 补充上下文
        content_full = (
            f"{content}\n\n"
            f"候选人：{candidate.get('name', '')}\n"
            f"岗位：{position.get('title', '')}\n"
            f"面试时间：{data.get('interview_start', '')}\n"
        )
        subject = build_subject({"candidate": {**candidate, "role": position.get("title", "")}}, r.get("type", ""))

        def _record(status, error=None, reason=None):
            """把本条提醒的处理结果记入 events（--json 模式）。"""
            if events is None:
                return
            item = {
                "interview_id": rid,
                "reminder_type": r.get("type", ""),
                "status": status,
                "recipients": recipients,
                "subject": subject,
                "remind_at": r.get("remind_at"),
                "at": now.isoformat(),
            }
            if error:
                item["error"] = error
            if reason:
                item["reason"] = reason
            events.append(item)

        if not recipients:
            # 无收件人，标记 fired 避免重复尝试，但保持 open
            r.setdefault("fired", []).append(now.isoformat())
            r["last_attempt"] = {"at": now.isoformat(), "status": "skipped", "reason": "no_recipient"}
            changed = True
            skipped += 1
            _record("skipped", reason="no_recipient")
            continue

        if dry_run:
            print(f"[DRY-RUN] {rid} {r.get('type')} -> {recipients}: {subject}")
            _record("dry_run")
            triggered += 1
            continue

        if not email_creds_ready():
            # 无邮件凭证，标记 fired 避免日志刷屏，但保持 open
            r.setdefault("fired", []).append(now.isoformat())
            r["last_attempt"] = {"at": now.isoformat(), "status": "skipped", "reason": "no_email_creds"}
            changed = True
            skipped += 1
            print(f"[SKIP] {rid} {r.get('type')}: 无邮件凭证，仅打印")
            _record("skipped", reason="no_email_creds")
            continue

        result = send_plain_mail(recipients, subject, content_full)
        ts = now.isoformat()
        if result["status"] == "sent":
            r.setdefault("fired", []).append(ts)
            r["last_attempt"] = {"at": ts, "status": "sent"}
            # 候选人/面试官提醒发送成功后关闭；noshow_check 也关闭（一次性）
            r["status"] = "done"
            changed = True
            triggered += 1
            print(f"[OK] {rid} {r.get('type')} -> {recipients}")
            _record("sent")
        else:
            # 发送失败，不追加 fired，下轮重试
            r["last_attempt"] = {"at": ts, "status": "failed", "error": result["error"]}
            changed = True
            failed += 1
            print(f"[FAIL] {rid} {r.get('type')} -> {recipients}: {result['error']}", file=sys.stderr)
            _record("failed", error=result["error"])

    if changed and not dry_run:
        data["updated_at"] = now.isoformat()
        try:
            save_json_atomic(reminders_path, data)
        except Exception as e:
            print(f"[ERROR] 写回 {reminders_path} 失败: {e}", file=sys.stderr)

    return triggered, failed, skipped


def show_board(interviews_dir):
    """只读全局状态看板：列出所有面试的提醒状态。"""
    print(f"\n=== 面试提醒看板 ({interviews_dir}) ===")
    print(f"扫描时间：{now_cst().isoformat()}\n")
    print(f"{'面试ID':<30} {'面试时间':<22} {'待发':<6} {'已发':<6} {'跳过':<6}")
    print("-" * 80)
    total_pending = total_done = total_skip = 0
    for name in sorted(os.listdir(interviews_dir)):
        d = os.path.join(interviews_dir, name)
        if not os.path.isdir(d):
            continue
        rp = os.path.join(d, "reminders.json")
        data = load_json(rp)
        if not data:
            continue
        reminders = data.get("reminders", [])
        now = now_cst()
        pending = done = skip = 0
        for r in reminders:
            remind_at = parse_dt(r.get("remind_at"))
            if r.get("status") == "done":
                done += 1
            elif remind_at and remind_at <= now and r.get("status") == "open":
                pending += 1
            else:
                skip += 1
        start = data.get("interview_start", "N/A")[:19]
        print(f"{name:<30} {start:<22} {pending:<6} {done:<6} {skip:<6}")
        total_pending += pending
        total_done += done
        total_skip += skip
    print("-" * 80)
    print(f"{'合计':<30} {'':<22} {total_pending:<6} {total_done:<6} {total_skip:<6}\n")


def main():
    global _NOW_OVERRIDE
    parser = argparse.ArgumentParser(description="面试提醒轮询脚本")
    parser.add_argument("--interviews-dir", default="./interviews", help="面试根目录")
    parser.add_argument("--dry-run", action="store_true", help="仅打印不发送不写回")
    parser.add_argument("--board", action="store_true", help="只读看板模式")
    parser.add_argument("--check-reminders", action="store_true",
                        help="显式执行提醒扫描（默认行为，为与文档命令兼容而提供）")
    parser.add_argument("--now", default=None, help="覆盖当前时间（测试用，ISO格式）")
    parser.add_argument("--json", action="store_true",
                        help="以 JSON 输出扫描结果（events + 汇总），便于程序读取")
    args = parser.parse_args()

    if args.now:
        override = parse_dt(args.now)
        if override is None:
            print(f"[ERROR] --now 时间格式无法解析: {args.now}", file=sys.stderr)
            sys.exit(2)
        _NOW_OVERRIDE = override

    if args.board:
        show_board(args.interviews_dir)
        return

    if not os.path.isdir(args.interviews_dir):
        print(f"[ERROR] 面试目录不存在: {args.interviews_dir}", file=sys.stderr)
        sys.exit(1)

    # --json 模式：把人类可读日志静音，仅输出结构化结果
    events = []
    quiet = args.json
    if quiet:
        import io
        import contextlib
        _buf = io.StringIO()
        _ctx = contextlib.redirect_stdout(_buf)
        _ctx.__enter__()

    total_t = total_f = total_s = 0
    errors = []
    try:
        for name in sorted(os.listdir(args.interviews_dir)):
            d = os.path.join(args.interviews_dir, name)
            if not os.path.isdir(d):
                continue
            rp = os.path.join(d, "reminders.json")
            if not os.path.isfile(rp):
                continue
            try:
                t, f, s = check_interview(d, dry_run=args.dry_run, events=events)
                total_t += t
                total_f += f
                total_s += s
            except Exception as e:
                errors.append({"interview_id": name, "error": str(e)})
                if not quiet:
                    print(f"[ERROR] 处理 {name} 异常: {e}", file=sys.stderr)
    finally:
        if quiet:
            _ctx.__exit__(None, None, None)

    if quiet:
        print(json.dumps({
            "scanned_at": now_cst().isoformat(),
            "interviews_dir": args.interviews_dir,
            "dry_run": bool(args.dry_run),
            "summary": {"triggered": total_t, "failed": total_f, "skipped": total_s},
            "events": events,
            "errors": errors,
        }, ensure_ascii=False, indent=2))
        return

    print(f"\n汇总：触发 {total_t}，失败 {total_f}，跳过 {total_s}")


if __name__ == "__main__":
    main()

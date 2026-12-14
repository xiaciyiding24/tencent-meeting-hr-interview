#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试日历邀请 .ics 生成模块（tencent-meeting-hr-interview skill）

对应 references/email-and-calendar.md 的 build_interview_ics，但纯标准库手写 ICS，
不依赖 icalendar 包（避免 py_deps 缺失时 Phase 2 日历生成被阻塞）。

输出规范：
  - VCALENDAR（PRODID: -//TencentMeetingHRInterview//ZCode//CN, VERSION: 2.0）
  - VEVENT（SUMMARY 加 [面试] 前缀，DTSTART/DTEND/DTSTAMP 均为 UTC 的 YYYYMMDDTHHMMSSZ）
  - 两个 VALARM：TRIGGER -PT24H 与 -PT1H，ACTION:DISPLAY
  - 行尾 CRLF；物理行按 RFC5545 75 字节折行（续行以单个空格开头），
    UTF-8 多字节字符不在字节中间断开
  - 文本值按 RFC5545 转义：\\ ; , 与换行

用法：
  python scripts/interview_ics.py --summary "张三 - Java后端 面试" \
      --start 2026-07-25T14:00:00+08:00 --duration 60 \
      --organizer hr@x.com --attendee a@x.com --attendee b@x.com \
      --location "腾讯会议 123456789" --out invite.ics
"""

import argparse
import hashlib
import os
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

PRODID = "-//TencentMeetingHRInterview//ZCode//CN"
UID_DOMAIN = "tencent-meeting-hr"
FOLD_LIMIT = 75  # RFC5545: 物理行（含 CRLF 前内容）不应超过 75 字节


def _escape_text(value):
    """RFC5545 文本转义：反斜杠、分号、逗号、换行。"""
    s = str(value)
    s = s.replace("\\", "\\\\")
    s = s.replace(";", "\\;")
    s = s.replace(",", "\\,")
    s = s.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    return s


def _fold_line(line):
    """按 RFC5545 折行：每物理行 <= 75 字节（UTF-8 计），续行以空格开头。

    折行点按字节计算，但保证不切断 UTF-8 多字节序列（回退到字符边界）。
    返回 str（含 \\r\\n 分隔的多行）。
    """
    raw = line.encode("utf-8")
    if len(raw) <= FOLD_LIMIT:
        return line

    chunks = []
    first = True
    pos = 0
    while pos < len(raw):
        # 首行 75 字节；续行占 1 字节前导空格，内容 74 字节
        budget = FOLD_LIMIT if first else FOLD_LIMIT - 1
        end = min(pos + budget, len(raw))
        # 不在 UTF-8 多字节中间断开：若 end 处是续字节(10xxxxxx)，回退
        while end > pos and end < len(raw) and (raw[end] & 0xC0) == 0x80:
            end -= 1
        chunk = raw[pos:end].decode("utf-8")
        chunks.append(("" if first else " ") + chunk)
        first = False
        pos = end
    return "\r\n".join(chunks)


def _fmt_utc(dt):
    """aware datetime -> UTC 的 YYYYMMDDTHHMMSSZ。"""
    if dt.tzinfo is None:
        raise ValueError("start 必须是带时区的 aware datetime")
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_interview_ics(interview, dtstamp=None):
    """生成面试日历 .ics（含 24h 与 1h 两个 VALARM 提醒）。

    interview: dict，键：
      summary(必填) / start(aware datetime, 必填) / duration_minutes(默认 60)
      organizer(必填) / attendees(list) / location / description / uid(可选)
    dtstamp: datetime，可注入（测试用），缺省取当前 UTC 时间。
    返回: bytes (.ics 文件内容，CRLF 行尾)
    """
    summary = interview["summary"]
    start = interview["start"]
    duration = interview.get("duration_minutes", 60)
    organizer = interview.get("organizer", "")
    attendees = interview.get("attendees", [])
    if isinstance(attendees, str):
        attendees = [attendees]

    uid = interview.get("uid")
    if not uid:
        # 缺省 UID：summary+start 的 sha1，保证同一场面试稳定可复现
        seed = f"{summary}|{start.isoformat()}"
        uid = f"{hashlib.sha1(seed.encode('utf-8')).hexdigest()}@{UID_DOMAIN}"

    if dtstamp is None:
        dtstamp = datetime.now(timezone.utc)
    elif dtstamp.tzinfo is None:
        dtstamp = dtstamp.replace(tzinfo=timezone.utc)

    end = start + timedelta(minutes=duration)

    lines = [
        "BEGIN:VCALENDAR",
        f"PRODID:{PRODID}",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{_fmt_utc(dtstamp)}",
        f"DTSTART:{_fmt_utc(start)}",
        f"DTEND:{_fmt_utc(end)}",
        f"SUMMARY:{_escape_text('[面试] ' + summary)}",
        f"DESCRIPTION:{_escape_text(interview.get('description', ''))}",
        f"LOCATION:{_escape_text(interview.get('location', '腾讯会议'))}",
        "STATUS:CONFIRMED",
        f"ORGANIZER:mailto:{organizer}",
    ]
    for att in attendees:
        lines.append(f"ATTENDEE:mailto:{att}")
    # VALARM 1: 提前 24 小时
    lines += [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape_text('面试提醒：' + summary + ' 将于 24 小时后开始')}",
        "TRIGGER:-PT24H",
        "END:VALARM",
    ]
    # VALARM 2: 提前 1 小时
    lines += [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape_text('面试提醒：' + summary + ' 将于 1 小时后开始')}",
        "TRIGGER:-PT1H",
        "END:VALARM",
    ]
    lines += [
        "END:VEVENT",
        "END:VCALENDAR",
    ]

    body = "\r\n".join(_fold_line(l) for l in lines) + "\r\n"
    return body.encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description="生成面试日历邀请 .ics")
    parser.add_argument("--summary", required=True, help="如: 张三 - Java后端 面试")
    parser.add_argument("--start", required=True,
                        help="开始时间 ISO 格式（需含时区），如 2026-07-25T14:00:00+08:00")
    parser.add_argument("--duration", type=int, default=60, help="时长（分钟，默认 60）")
    parser.add_argument("--organizer", required=True, help="组织者（HR）邮箱")
    parser.add_argument("--attendee", action="append", default=[],
                        help="参与人邮箱（可多次指定）")
    parser.add_argument("--location", default="腾讯会议", help="地点，如: 腾讯会议 123456789")
    parser.add_argument("--description", default="", help="描述（岗位/轮次/准备事项等）")
    parser.add_argument("--uid", default=None, help="自定义 UID（缺省自动生成）")
    parser.add_argument("--out", required=True, help="输出 .ics 文件路径")
    args = parser.parse_args()

    try:
        start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    except ValueError:
        print(f"[ERROR] --start 时间格式无法解析: {args.start}", file=sys.stderr)
        sys.exit(2)
    if start.tzinfo is None:
        print("[ERROR] --start 必须包含时区（如 +08:00）", file=sys.stderr)
        sys.exit(2)

    interview = {
        "summary": args.summary,
        "start": start,
        "duration_minutes": args.duration,
        "organizer": args.organizer,
        "attendees": args.attendee,
        "location": args.location,
        "description": args.description,
    }
    if args.uid:
        interview["uid"] = args.uid

    try:
        data = build_interview_ics(interview)
    except Exception as e:
        print(f"[ERROR] 生成 ICS 失败: {e}", file=sys.stderr)
        sys.exit(1)

    # 原子写：先写临时文件再 os.replace
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, args.out)
    except Exception as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        print(f"[ERROR] 写入 {args.out} 失败: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"[OK] 已生成日历邀请: {args.out}")


if __name__ == "__main__":
    main()

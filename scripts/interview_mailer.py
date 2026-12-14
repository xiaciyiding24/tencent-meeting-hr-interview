#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
面试邮件发送模块（tencent-meeting-hr-interview skill）

对应 references/email-and-calendar.md 的 SMTP 发送函数：
  - send_html_mail: HTML 正文 + 附件 + 抄送，Outlook 自动切 587 STARTTLS
  - save_mail_to_file: 无凭证降级，把邮件正文存为 .html 文件提示手动发送
  - email_creds_ready: 邮件凭证探测

环境变量（缺失时 send_html_mail 返回 {"status":"failed","error":"no_email_creds"}，不抛异常）：
  EMAIL_SMTP_HOST / EMAIL_USER / EMAIL_PASSWORD
  EMAIL_IMAP_HOST 可选，仅影响收信，不影响发送

用法：
  python scripts/interview_mailer.py --to a@b.com --subject 测试 --html-file body.html \
      [--attach x.pdf] [--cc c@d.com] [--save-only]
  --save-only: 不发送，仅将邮件存为 .html 文件（无凭证降级路径）

风格参照 check_interview_reminders.py：Windows 控制台 UTF-8 修复、
凭证缺失优雅降级不抛异常、异常隔离。
"""

import argparse
import os
import smtplib
import sys
import tempfile
from email import encoders
from email.header import Header
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

EMAIL_CRED_KEYS = ["EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD"]


def email_creds_ready():
    """邮件发送凭证是否齐全（EMAIL_SMTP_HOST/EMAIL_USER/EMAIL_PASSWORD 三者）。"""
    return all(os.environ.get(k) for k in EMAIL_CRED_KEYS)


def _attach_file(msg, path):
    """把单个文件作为 base64 附件挂到 MIMEMultipart 上，中文文件名用 Header 编码。"""
    with open(path, "rb") as f:
        payload = f.read()
    part = MIMEBase("application", "octet-stream")
    part.set_payload(payload)
    encoders.encode_base64(part)
    # RFC 2047 编码中文文件名，避免非 ASCII 直接进 header 报错/乱码
    filename = Header(os.path.basename(path), "utf-8").encode()
    part.add_header("Content-Disposition", "attachment", filename=filename)
    msg.attach(part)


def send_html_mail(to_addrs, subject, html_body, attachments=None, cc=None):
    """发送 HTML 邮件，支持附件与抄送。

    to_addrs: str 或 list[str] 收件人
    subject: str 主题
    html_body: str HTML 正文
    attachments: list[str] 附件文件路径列表（可选）
    cc: str 或 list[str] 抄送（可选）
    返回: dict {"status": "sent"|"failed", "error": str|None}，永不抛异常。
    Outlook（SMTP host 含 "outlook"）自动改用 587 + STARTTLS，其余 465 SSL。
    """
    if not email_creds_ready():
        return {"status": "failed", "error": "no_email_creds"}

    if isinstance(to_addrs, str):
        to_addrs = [to_addrs]
    if isinstance(cc, str):
        cc = [cc]

    host = os.environ["EMAIL_SMTP_HOST"]
    user = os.environ["EMAIL_USER"]
    password = os.environ["EMAIL_PASSWORD"]

    try:
        msg = MIMEMultipart("mixed")
        msg["From"] = user
        msg["To"] = ", ".join(to_addrs)
        if cc:
            msg["Cc"] = ", ".join(cc)
            to_all = to_addrs + cc
        else:
            to_all = to_addrs
        msg["Subject"] = subject
        msg.attach(MIMEText(html_body, "html", "utf-8"))
        for path in (attachments or []):
            _attach_file(msg, path)

        if "outlook" in host.lower():
            # Outlook 特例：587 STARTTLS
            with smtplib.SMTP(host, 587, timeout=30) as s:
                s.ehlo()
                s.starttls()
                s.ehlo()
                s.login(user, password)
                s.sendmail(user, to_all, msg.as_string())
        else:
            with smtplib.SMTP_SSL(host, 465, timeout=30) as s:
                s.login(user, password)
                s.sendmail(user, to_all, msg.as_string())
        return {"status": "sent", "error": None}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


def save_mail_to_file(subject, html_body, out_dir, name_hint="mail"):
    """无凭证降级：把邮件存成 out_dir 下的 .html 文件，返回文件路径。

    对应 references/email-and-calendar.md 第 6 节降级路径：
    无邮件凭证时生成正文存文件，提示 HR 手动复制发送。
    """
    os.makedirs(out_dir, exist_ok=True)
    # 文件名清洗：去掉路径分隔符与特殊字符
    safe_subject = "".join(c if c not in '\\/:*?"<>|' else "_" for c in subject).strip()
    if not safe_subject:
        safe_subject = name_hint
    filename = f"{name_hint}-{safe_subject}.html"
    path = os.path.join(out_dir, filename)

    content = (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">\n"
        f"<title>{subject}</title></head><body>\n"
        f"<!-- 主题: {subject} -->\n"
        f"{html_body}\n</body></html>\n"
    )
    # 原子写：先写临时文件再 os.replace
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def main():
    parser = argparse.ArgumentParser(description="面试邮件发送 / 降级存文件")
    parser.add_argument("--to", required=True, nargs="+", help="收件人邮箱（可多个）")
    parser.add_argument("--subject", required=True, help="邮件主题")
    parser.add_argument("--html-file", required=True, help="HTML 正文文件路径")
    parser.add_argument("--attach", nargs="*", default=None, help="附件路径（可多个）")
    parser.add_argument("--cc", nargs="*", default=None, help="抄送邮箱（可多个）")
    parser.add_argument("--save-only", action="store_true",
                        help="不发送，仅把邮件存为 .html 文件（无凭证降级路径）")
    parser.add_argument("--out-dir", default=".", help="--save-only 输出目录")
    args = parser.parse_args()

    try:
        with open(args.html_file, "r", encoding="utf-8") as f:
            html_body = f.read()
    except Exception as e:
        print(f"[ERROR] 读取 HTML 正文失败 {args.html_file}: {e}", file=sys.stderr)
        sys.exit(1)

    if args.save_only:
        path = save_mail_to_file(args.subject, html_body, args.out_dir)
        print(f"[SAVE] 已存为文件（请手动发送）: {path}")
        return

    if not email_creds_ready():
        # 凭证缺失自动降级存文件，不报错退出
        path = save_mail_to_file(args.subject, html_body, args.out_dir)
        print(f"[SKIP] 无邮件凭证，已降级存为文件（请手动发送）: {path}")
        return

    result = send_html_mail(args.to, args.subject, html_body,
                            attachments=args.attach, cc=args.cc)
    if result["status"] == "sent":
        print(f"[OK] 已发送 -> {args.to}")
    else:
        print(f"[FAIL] 发送失败: {result['error']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

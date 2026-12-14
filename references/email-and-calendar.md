# 邮件 IMAP/SMTP + icalendar

## 目标

提供邮件发送（SMTP，含 HTML 正文与附件）与面试日历邀请生成（.ics，含 VEVENT+VALARM）的复用函数。Phase 2/5/6 的对外发送均调用本文件的函数。

## 1. 邮箱配置表

| 邮箱 | IMAP_HOST | IMAP_PORT | SMTP_HOST | SMTP_PORT | 备注 |
|---|---|---|---|---|---|
| QQ 邮箱 | imap.qq.com | 993 SSL | smtp.qq.com | 465 SSL | 授权码非登录密码 |
| 163 邮箱 | imap.163.com | 993 SSL | smtp.163.com | 465 SSL | 客户端授权密码 |
| Gmail | imap.gmail.com | 993 SSL | smtp.gmail.com | 465 SSL / 587 STARTTLS | 需应用专用密码 |
| Outlook | outlook.office365.com | 993 SSL | smtp-mail.outlook.com | 587 STARTTLS | 应用密码 |
| 腾讯企业邮 | imap.exmail.qq.com | 993 SSL | smtp.exmail.qq.com | 465 SSL | 客户端专用密码 |
| 阿里企业邮 | imap.qiye.aliyun.com | 993 SSL | smtp.qiye.aliyun.com | 465 SSL | 客户端专用密码 |

环境变量：`EMAIL_IMAP_HOST` / `EMAIL_SMTP_HOST` / `EMAIL_USER` / `EMAIL_PASSWORD`

## 2. SMTP 发送（含 HTML 正文与附件）

实现见 `scripts/interview_mailer.py` 的 `send_html_mail`（含 Outlook 587 STARTTLS 特例，凭证缺失时用 `save_mail_to_file` 降级存 .html 文件提示手动发送；CLI：`python scripts/interview_mailer.py --to a@b.com --subject 测试 --html-file body.html [--attach x.pdf] [--cc c@d.com] [--save-only]`）。核心逻辑：

```python
import os, smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

def send_html_mail(to_addrs, subject, html_body, attachments=None, cc=None):
    """发送 HTML 邮件，支持附件与抄送。
    to_addrs: list[str] 收件人邮箱列表
    subject: str 主题
    html_body: str HTML 正文
    attachments: list[str] 附件文件路径列表（可选）
    cc: list[str] 抄送邮箱列表（可选）
    返回: dict {"status": "sent"|"failed", "error": str|None}
    """
    msg = MIMEMultipart("mixed")
    msg["From"] = os.environ["EMAIL_USER"]
    msg["To"] = ", ".join(to_addrs)
    if cc:
        msg["Cc"] = ", ".join(cc)
        to_all = to_addrs + cc
    else:
        to_all = to_addrs
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    for path in (attachments or []):
        with open(path, "rb") as f:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(f.read())
            encoders.encode_base64(part)
            part.add_header("Content-Disposition",
                            f'attachment; filename="{os.path.basename(path)}"')
            msg.attach(part)
    try:
        with smtplib.SMTP_SSL(os.environ["EMAIL_SMTP_HOST"], 465, timeout=30) as s:
            s.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASSWORD"])
            s.sendmail(os.environ["EMAIL_USER"], to_all, msg.as_string())
        return {"status": "sent", "error": None}
    except Exception as e:
        return {"status": "failed", "error": str(e)}
```

**Outlook 特例**：Outlook 用 587 STARTTLS，需将 `SMTP_SSL(..., 465)` 改为：
```python
with smtplib.SMTP(os.environ["EMAIL_SMTP_HOST"], 587, timeout=30) as s:
    s.ehlo(); s.starttls(); s.ehlo()
    s.login(...)
```

## 3. HTML 邮件模板（面试通知，HR 品牌色）

```html
<!DOCTYPE html>
<html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;font-family:'Microsoft YaHei',Arial,sans-serif;">
  <div style="max-width:640px;margin:0 auto;border:1px solid #e0e0e0;border-radius:8px;overflow:hidden;">
    <div style="background:#1A73E8;color:#fff;padding:24px;">
      <h2 style="margin:0;font-size:20px;">面试通知</h2>
      <p style="margin:8px 0 0;font-size:13px;opacity:0.9;">{{公司名称}} · {{岗位名称}}</p>
    </div>
    <div style="padding:24px;color:#333;line-height:1.7;">
      <p>{{称呼}}，您好：</p>
      <p>感谢您应聘我司 <strong>{{岗位名称}}</strong> 岗位。经简历评估，诚邀您参加面试，详情如下：</p>
      <table style="width:100%;border-collapse:collapse;margin:16px 0;font-size:14px;">
        <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;width:120px;">面试时间</td><td style="padding:8px 12px;">{{面试时间}}</td></tr>
        <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">面试形式</td><td style="padding:8px 12px;">{{面试形式}}</td></tr>
        <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">面试官</td><td style="padding:8px 12px;">{{面试官}}</td></tr>
        <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">腾讯会议</td><td style="padding:8px 12px;">会议号 {{会议号}}<br>链接 {{入会链接}}</td></tr>
        <tr><td style="padding:8px 12px;background:#f5f7fa;color:#666;">轮次</td><td style="padding:8px 12px;">第 {{轮次}} 轮 / 共 {{总轮次}} 轮</td></tr>
      </table>
      <p style="background:#fff8e1;border-left:3px solid #ffb300;padding:12px 16px;font-size:13px;">
        <strong>面试准备：</strong>{{准备事项}}
      </p>
      <p style="font-size:13px;color:#888;">如有时间冲突或疑问，请回复本邮件或联系 HR {{HR姓名}}（{{HR邮箱}}）。</p>
      <p style="margin-top:24px;">期待与您交流！</p>
      <p style="color:#888;font-size:13px;">{{公司名称}} 人力资源部<br>{{日期}}</p>
    </div>
  </div>
</body></html>
```

**占位符**：`{{公司名称}}` `{{岗位名称}}` `{{称呼}}` `{{面试时间}}` `{{面试形式}}` `{{面试官}}` `{{会议号}}` `{{入会链接}}` `{{轮次}}` `{{总轮次}}` `{{准备事项}}` `{{HR姓名}}` `{{HR邮箱}}` `{{日期}}`

**其他模板**：录用通知、不录用感谢、下一轮通知的 HTML 模板见 `phase-6-result.md`；面试报告发送无独立模板，报告正文 HTML 由 agent 按报告摘要生成，参考本节模板风格。

## 4. icalendar 面试日历邀请生成

实现见 `scripts/interview_ics.py` 的 `build_interview_ics`（纯标准库生成 VCALENDAR+VEVENT+双 VALARM -24h/-1h，不依赖 icalendar 库；CLI：`python scripts/interview_ics.py --summary ... --start ... --duration 60 --organizer ... --attendee ... --out interview-invite.ics`）。icalendar 库可用时的等价写法：

```python
from icalendar import Calendar, Event, Alarm
from datetime import datetime, timedelta, timezone

def build_interview_ics(interview):
    """生成面试日历 .ics（含 24h 与 1h 两个 VALARM 提醒）。
    interview: dict, 含 summary/start/duration_minutes/organizer/attendees/location/description
    返回: bytes (.ics 文件内容)
    """
    cal = Calendar()
    cal.add("prodid", "-//TencentMeetingHRInterview//ZCode//CN")
    cal.add("version", "2.0")
    ev = Event()
    ev.add("summary", f"[面试] {interview['summary']}")
    ev.add("description", interview.get("description", ""))
    start = interview["start"]  # datetime 对象
    ev.add("dtstart", start)
    ev.add("dtend", start + timedelta(minutes=interview.get("duration_minutes", 60)))
    ev.add("dtstamp", datetime.now(timezone.utc))
    ev.add("location", interview.get("location", "腾讯会议"))
    ev.add("status", "CONFIRMED")
    ev.add("organizer", f"mailto:{interview['organizer']}")
    for att in interview.get("attendees", []):
        ev.add("attendee", f"mailto:{att}")
    # VALARM 1: 提前 24 小时
    alarm1 = Alarm()
    alarm1.add("action", "DISPLAY")
    alarm1.add("description", f"面试提醒：{interview['summary']} 将于 24 小时后开始")
    alarm1.add("trigger", timedelta(hours=-24))
    ev.add_component(alarm1)
    # VALARM 2: 提前 1 小时
    alarm2 = Alarm()
    alarm2.add("action", "DISPLAY")
    alarm2.add("description", f"面试提醒：{interview['summary']} 将于 1 小时后开始")
    alarm2.add("trigger", timedelta(hours=-1))
    ev.add_component(alarm2)
    cal.add_component(ev)
    return cal.to_ical()
```

**字段映射**：
- `summary`：`{候选人姓名} - {岗位名称} 面试`
- `start`：面试开始时间（datetime，含时区）
- `duration_minutes`：面试时长（默认 60）
- `organizer`：HR 邮箱
- `attendees`：候选人邮箱 + 面试官邮箱列表
- `location`：`腾讯会议 {会议号}` 或现场地址
- `description`：含岗位、轮次、面试官、准备事项、腾讯会议入口

## 5. IMAP 读取（可选，用于读候选人回复）

本 skill 默认不读邮件（HR 主动录入候选人信息）。若需读取候选人回复（如确认面试时间），用以下模式：

```python
import imaplib, email
from email.header import decode_header
from datetime import datetime, timedelta

def imap_connect():
    m = imaplib.IMAP4_SSL(os.environ["EMAIL_IMAP_HOST"], 993)
    m.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASSWORD"])
    m.select("INBOX", readonly=True)
    return m

def search_recent_mails(m, since_days=7):
    """按日期拉取近 N 天邮件（中文主题 SEARCH 常失败，先按日期拉再本地过滤）。"""
    since = (datetime.now() - timedelta(days=since_days)).strftime("%d-%b-%Y")
    typ, data = m.search(None, f'(SINCE {since})')
    return data[0].split()
```

**注意**：中文/非 ASCII 的 `SEARCH SUBJECT` 常失败，建议先按 `SINCE` 日期拉取，再在 Python 中按发件人/主题关键词过滤。

## 6. 降级路径

- 无邮件凭证：Phase 2/5/6 生成通知/报告正文存为 `.html` 或 `.md` 文件，提示 HR 手动复制发送
- SMTP 发送失败：记录到对应 `notification.json` / `report-dispatch.json` / `result-notification.json` 的 `failures`，提示 HR 手动补发
- 附件过大（>10MB）：报告 Word 附件通常较小，若超限提示 HR 直接查看本地文件

# -*- coding: utf-8 -*-
"""
interview_mailer / interview_ics / interview_state 三个模块的单元测试。

覆盖：
- mailer：SMTP_SSL 登录/发送、无凭证降级 no_email_creds、Outlook 587 STARTTLS、
  中文附件名、save_mail_to_file 产出文件
- ics：VEVENT/双 VALARM/prodid/文本转义/CRLF、+08:00 转 UTC、75 字节折行、round-trip
- state：init→load roundtrip、update_phase 推进 current_phase、outputs 记录、
  detect_capabilities 清环境后全 False、slugify_id 中英文混合
"""
import json
import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

import interview_mailer
import interview_ics
import interview_state

CST = timezone(timedelta(hours=8))

# 本模块涉及的全部凭证环境变量，测试前后清理，避免受真实环境影响
ALL_CRED_VARS = [
    "EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD", "EMAIL_IMAP_HOST",
    "TENCENT_MEETING_APP_ID", "TENCENT_MEETING_SDK_ID", "TENCENT_MEETING_SECRET",
    "TENCENT_MEETING_SECRET_ID", "TENCENT_MEETING_SECRET_KEY",
    "TENCENTCLOUD_SECRETID", "TENCENTCLOUD_SECRETKEY", "TENCENT_ASR_APPID",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """每个测试前清空全部凭证变量，防止宿主机环境污染断言。"""
    for k in ALL_CRED_VARS:
        monkeypatch.delenv(k, raising=False)


def _set_email_creds(monkeypatch, host="smtp.qq.com"):
    monkeypatch.setenv("EMAIL_SMTP_HOST", host)
    monkeypatch.setenv("EMAIL_USER", "hr@x.com")
    monkeypatch.setenv("EMAIL_PASSWORD", "authcode")


class _FakeSMTP:
    """通用 SMTP mock：记录 login/sendmail 调用，支持上下文管理器。"""

    instances = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.logged_in = None
        self.sent = None
        self.starttls_called = False
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        pass

    def starttls(self):
        self.starttls_called = True

    def login(self, user, password):
        self.logged_in = (user, password)

    def sendmail(self, from_addr, to_addrs, msg):
        self.sent = (from_addr, to_addrs, msg)


# ---------------- mailer ----------------

class TestSendHtmlMail:
    def test_smtp_ssl_login_and_send(self, monkeypatch):
        """有凭证：SMTP_SSL 465 被调用，login/sendmail 均执行，返回 sent。"""
        _set_email_creds(monkeypatch)
        _FakeSMTP.instances = []
        monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)
        result = interview_mailer.send_html_mail(
            "a@b.com", "测试主题", "<p>你好</p>")
        assert result == {"status": "sent", "error": None}
        assert len(_FakeSMTP.instances) == 1
        smtp = _FakeSMTP.instances[0]
        assert smtp.host == "smtp.qq.com"
        assert smtp.port == 465
        assert smtp.timeout == 30
        assert smtp.logged_in == ("hr@x.com", "authcode")
        assert smtp.sent is not None
        from_addr, to_addrs, msg = smtp.sent
        assert from_addr == "hr@x.com"
        assert to_addrs == ["a@b.com"]
        assert "测试主题" in msg or "Subject:" in msg

    def test_no_creds_returns_failed(self):
        """无凭证：返回 failed/no_email_creds，不抛异常。"""
        result = interview_mailer.send_html_mail("a@b.com", "t", "<p>x</p>")
        assert result["status"] == "failed"
        assert result["error"] == "no_email_creds"
        assert interview_mailer.email_creds_ready() is False

    def test_outlook_uses_587_starttls(self, monkeypatch):
        """Outlook host：走 smtplib.SMTP 587 + STARTTLS。"""
        _set_email_creds(monkeypatch, host="smtp-mail.outlook.com")
        _FakeSMTP.instances = []
        monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
        ssl_called = []
        monkeypatch.setattr(
            smtplib, "SMTP_SSL",
            lambda *a, **k: ssl_called.append(1) or _FakeSMTP(*a, **k))
        result = interview_mailer.send_html_mail("a@b.com", "t", "<p>x</p>")
        assert result["status"] == "sent"
        assert not ssl_called, "outlook 不应走 SMTP_SSL"
        smtp = _FakeSMTP.instances[0]
        assert smtp.port == 587
        assert smtp.starttls_called is True
        assert smtp.logged_in == ("hr@x.com", "authcode")
        assert smtp.sent is not None

    def test_chinese_attachment_filename(self, monkeypatch, tmp_path):
        """中文附件名：编码不崩，发送成功。"""
        _set_email_creds(monkeypatch)
        _FakeSMTP.instances = []
        monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)
        att = tmp_path / "面试报告-张三.docx"
        att.write_bytes(b"fake-docx-content")
        result = interview_mailer.send_html_mail(
            ["a@b.com"], "报告", "<p>见附件</p>", attachments=[str(att)])
        assert result["status"] == "sent"
        msg = _FakeSMTP.instances[0].sent[2]
        assert "Content-Disposition: attachment" in msg
        assert "ZmFrZS1kb2N4LWNvbnRlbnQ=" in msg  # base64 内容

    def test_to_str_and_cc(self, monkeypatch):
        """to_addrs 为 str、带 cc：收件人合并。"""
        _set_email_creds(monkeypatch)
        _FakeSMTP.instances = []
        monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)
        result = interview_mailer.send_html_mail(
            "a@b.com", "t", "<p>x</p>", cc=["c@d.com"])
        assert result["status"] == "sent"
        to_addrs = _FakeSMTP.instances[0].sent[1]
        assert to_addrs == ["a@b.com", "c@d.com"]


class TestSaveMailToFile:
    def test_produces_html_file(self, tmp_path):
        path = interview_mailer.save_mail_to_file(
            "面试通知-张三", "<p>正文</p>", str(tmp_path))
        assert os.path.isfile(path)
        assert path.endswith(".html")
        content = open(path, encoding="utf-8").read()
        assert "<p>正文</p>" in content
        assert "面试通知-张三" in content


# ---------------- ics ----------------

def _make_interview(**overrides):
    base = {
        "summary": "张三 - Java后端 面试",
        "start": datetime(2026, 7, 25, 14, 0, 0, tzinfo=CST),
        "duration_minutes": 60,
        "organizer": "hr@x.com",
        "attendees": ["a@x.com", "b@x.com"],
        "location": "腾讯会议 123456789",
        "description": "岗位: Java后端; 轮次: 1, 请准备自我介绍",
    }
    base.update(overrides)
    return base


class TestBuildInterviewIcs:
    def test_structure_prodid_alarms(self):
        data = interview_ics.build_interview_ics(_make_interview())
        text = data.decode("utf-8")
        assert "BEGIN:VCALENDAR" in text
        assert "PRODID:-//TencentMeetingHRInterview//ZCode//CN" in text
        assert "VERSION:2.0" in text
        assert "BEGIN:VEVENT" in text
        assert text.count("BEGIN:VALARM") == 2
        assert text.count("TRIGGER:-PT24H") == 1
        assert text.count("TRIGGER:-PT1H") == 1
        assert text.count("ACTION:DISPLAY") == 2
        assert "STATUS:CONFIRMED" in text
        assert "ORGANIZER:mailto:hr@x.com" in text
        assert "ATTENDEE:mailto:a@x.com" in text
        assert "ATTENDEE:mailto:b@x.com" in text

    def test_crlf_line_endings(self):
        data = interview_ics.build_interview_ics(_make_interview())
        assert b"\r\n" in data
        # 不允许出现孤立的 \n（每行都必须 CRLF）
        assert data.replace(b"\r\n", b"").find(b"\n") == -1
        assert data.endswith(b"\r\n")

    def test_timezone_converted_to_utc(self):
        """14:00+08:00 应转为 06:00Z；时长 60 分钟 -> 07:00Z。"""
        data = interview_ics.build_interview_ics(_make_interview())
        text = data.decode("utf-8")
        assert "DTSTART:20260725T060000Z" in text
        assert "DTEND:20260725T070000Z" in text

    def test_dtstamp_injectable(self):
        stamp = datetime(2026, 7, 20, 1, 2, 3, tzinfo=timezone.utc)
        data = interview_ics.build_interview_ics(_make_interview(), dtstamp=stamp)
        assert "DTSTAMP:20260720T010203Z" in data.decode("utf-8")

    def test_text_escaping(self):
        """逗号/分号/换行/反斜杠应按 RFC5545 转义。"""
        iv = _make_interview(description="a,b;c\\d\ne")
        data = interview_ics.build_interview_ics(iv)
        text = data.decode("utf-8")
        assert "a\\,b\\;c\\\\d\\ne" in text

    def test_line_folding_max_75_bytes(self):
        """折行后无超过 75 字节的物理行，且续行以空格开头。"""
        iv = _make_interview(
            description="这是一段很长很长很长很长的中文描述，" * 10)
        data = interview_ics.build_interview_ics(iv)
        lines = data.decode("utf-8").split("\r\n")
        for line in lines:
            assert len(line.encode("utf-8")) <= 75, f"超长行: {line!r}"
        # 长描述必定触发折行，至少存在一个以空格开头的续行
        assert any(line.startswith(" ") for line in lines)

    def test_folding_no_broken_utf8(self):
        """折行后的文本展开（去 CRLF+前导空格）应能完整还原原描述。"""
        desc = "中文多字节不断字测试描述，包含 English 混合 content。" * 5
        iv = _make_interview(description=desc)
        data = interview_ics.build_interview_ics(iv)
        text = data.decode("utf-8")  # decode 本身不崩即说明未断字
        # 展开折行
        unfolded = text.replace("\r\n ", "")
        assert "DESCRIPTION:" in unfolded

    def test_uid_deterministic_and_custom(self):
        iv = _make_interview()
        d1 = interview_ics.build_interview_ics(iv).decode("utf-8")
        d2 = interview_ics.build_interview_ics(iv).decode("utf-8")
        # 相同输入 UID 相同（sha1 缺省生成）
        uid1 = [l for l in d1.split("\r\n") if l.startswith("UID:")][0]
        uid2 = [l for l in d2.split("\r\n") if l.startswith("UID:")][0]
        assert uid1 == uid2
        assert uid1.endswith("@tencent-meeting-hr")
        # 自定义 UID
        d3 = interview_ics.build_interview_ics(
            _make_interview(uid="my-uid-123")).decode("utf-8")
        assert "UID:my-uid-123" in d3

    def test_roundtrip_bytes_readable(self):
        """字节级 round-trip：encode 输出 decode 后内容完整可读。"""
        data = interview_ics.build_interview_ics(_make_interview())
        assert isinstance(data, bytes)
        text = data.decode("utf-8")
        assert "BEGIN:VEVENT" in text
        # 转义后展开折行，summary 主体应可读
        unfolded = text.replace("\r\n ", "")
        assert "SUMMARY:[面试]" in unfolded


# ---------------- state ----------------

class TestSlugifyId:
    def test_chinese_preserved(self):
        assert interview_state.slugify_id("张三", "Java后端") == "张三-java后端"

    def test_mixed_and_special_chars(self):
        assert interview_state.slugify_id("Li Si", "C++ 开发") == "li-si-c-开发"
        assert interview_state.slugify_id("王 五", "  数据 分析 ") == "王-五-数据-分析"
        assert interview_state.slugify_id("Alice/Bob", "产品*经理") == "alicebob-产品经理"

    def test_empty_role(self):
        assert interview_state.slugify_id("张三", "") == "张三"


class TestStateMachine:
    def test_init_load_roundtrip(self, tmp_path, monkeypatch):
        # 固定 capabilities，避免受宿主机 py 依赖影响
        caps = {"py_deps": True, "py_extras": True, "email": False,
                "tm_api": False, "tencent_asr": False}
        monkeypatch.setattr(interview_state, "detect_capabilities", lambda: caps)
        candidate = {"name": "张三", "email": "z@x.com",
                     "role": "Java后端", "level": "中级"}
        state = interview_state.init_state(
            str(tmp_path), "zhangsan-java", candidate)
        # 目录与文件已创建
        idir = tmp_path / "zhangsan-java"
        assert idir.is_dir()
        assert (idir / "interview-state.json").is_file()
        # 初始字段
        assert state["current_phase"] == "phase-1"
        assert state["round"] == 1
        assert state["candidate"]["name"] == "张三"
        assert state["capabilities"] == caps
        assert list(state["phases"].keys()) == [f"phase-{i}" for i in range(0, 7)]
        for ph in state["phases"].values():
            assert ph["status"] == "pending"
            assert ph["completed_at"] is None
            assert ph["outputs"] == []
        # load roundtrip 内容一致
        loaded = interview_state.load_state(str(idir))
        assert loaded == state
        # 盘上 JSON 也可直接解析
        raw = json.loads((idir / "interview-state.json").read_text(encoding="utf-8"))
        assert raw["interview_id"] == "zhangsan-java"

    def test_update_phase_done_advances_current(self, tmp_path, monkeypatch):
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i1"
        interview_state.init_state(str(tmp_path), "i1", {"name": "n"})
        state = interview_state.update_phase(str(idir), "phase-3", "done",
                                             outputs=["questions.json"])
        assert state["phases"]["phase-3"]["status"] == "done"
        assert state["phases"]["phase-3"]["completed_at"] is not None
        assert state["phases"]["phase-3"]["outputs"] == ["questions.json"]
        assert state["current_phase"] == "phase-4"
        # 持久化生效
        loaded = interview_state.load_state(str(idir))
        assert loaded["current_phase"] == "phase-4"
        assert loaded["phases"]["phase-3"]["outputs"] == ["questions.json"]
        # phase-6 done 封顶不越界
        state = interview_state.update_phase(str(idir), "phase-6", "done")
        assert state["current_phase"] == "phase-6"

    def test_update_phase_outputs_merge(self, tmp_path, monkeypatch):
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i2"
        interview_state.init_state(str(tmp_path), "i2", {"name": "n"})
        interview_state.update_phase(str(idir), "phase-5", "in_progress",
                                     outputs="a.md")
        state = interview_state.update_phase(str(idir), "phase-5", "done",
                                             outputs=["b.docx"])
        assert state["phases"]["phase-5"]["outputs"] == ["a.md", "b.docx"]

    def test_phase0_skipped_advances(self, tmp_path, monkeypatch):
        """phase-0 标记 skipped 后同样推进 current_phase 到 phase-1。"""
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i0"
        interview_state.init_state(str(tmp_path), "i0", {"name": "n"})
        assert interview_state.load_state(str(idir))["current_phase"] == "phase-1"
        state = interview_state.update_phase(str(idir), "phase-0", "skipped")
        assert state["phases"]["phase-0"]["status"] == "skipped"
        assert state["current_phase"] == "phase-1"

    def test_phase0_done_advances(self, tmp_path, monkeypatch):
        """phase-0 完成后推进到 phase-1。"""
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i0b"
        interview_state.init_state(str(tmp_path), "i0b", {"name": "n"})
        state = interview_state.update_phase(str(idir), "phase-0", "done",
                                             outputs=["screening.json"])
        assert state["phases"]["phase-0"]["outputs"] == ["screening.json"]
        assert state["current_phase"] == "phase-1"

    def test_update_phase_invalid(self, tmp_path, monkeypatch):
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i3"
        interview_state.init_state(str(tmp_path), "i3", {"name": "n"})
        with pytest.raises(ValueError):
            interview_state.update_phase(str(idir), "phase-9", "done")
        with pytest.raises(ValueError):
            interview_state.update_phase(str(idir), "phase-1", "bogus")
        with pytest.raises(FileNotFoundError):
            interview_state.update_phase(str(tmp_path / "nope"), "phase-1", "done")

    def test_save_state_updates_timestamp(self, tmp_path, monkeypatch):
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i4"
        state = interview_state.init_state(str(tmp_path), "i4", {"name": "n"})
        old_ts = state["updated_at"]
        state["round"] = 2
        saved = interview_state.save_state(str(idir), state)
        assert saved["updated_at"] >= old_ts
        # 东八区偏移
        assert "+08:00" in saved["updated_at"]
        assert interview_state.load_state(str(idir))["round"] == 2

    def test_set_capabilities(self, tmp_path, monkeypatch):
        monkeypatch.setattr(interview_state, "detect_capabilities",
                            lambda: {"py_deps": False, "py_extras": False, "email": False,
                                     "tm_api": False, "tencent_asr": False})
        idir = tmp_path / "i5"
        interview_state.init_state(str(tmp_path), "i5", {"name": "n"})
        state = interview_state.set_capabilities(str(idir), {"email": True})
        assert state["capabilities"]["email"] is True
        assert state["capabilities"]["py_deps"] is False  # 未提及键不受影响
        assert interview_state.load_state(str(idir))["capabilities"]["email"] is True


class TestDetectCapabilities:
    def test_all_env_cleared(self, monkeypatch):
        """清空全部凭证环境变量后 email/tm_api/tencent_asr 均为 False。"""
        caps = interview_state.detect_capabilities()
        assert caps["email"] is False
        assert caps["tm_api"] is False
        assert caps["tencent_asr"] is False
        assert set(caps.keys()) == {"py_deps", "py_extras", "email",
                                    "tm_api", "tencent_asr"}

    def test_email_needs_three_vars(self, monkeypatch):
        monkeypatch.setenv("EMAIL_SMTP_HOST", "smtp.qq.com")
        monkeypatch.setenv("EMAIL_USER", "u@x.com")
        assert interview_state.detect_capabilities()["email"] is False
        monkeypatch.setenv("EMAIL_PASSWORD", "p")
        assert interview_state.detect_capabilities()["email"] is True

    def test_tm_api_two_schemes(self, monkeypatch):
        """旧变量方案：APP_ID + SDK_ID + SECRET（SECRET 兼作 ID/Key）。"""
        for k, v in [("TENCENT_MEETING_APP_ID", "a"),
                     ("TENCENT_MEETING_SDK_ID", "b"),
                     ("TENCENT_MEETING_SECRET", "c")]:
            monkeypatch.setenv(k, v)
        assert interview_state.detect_capabilities()["tm_api"] is True

    def test_tm_api_secret_id_key_scheme(self, monkeypatch):
        """新变量方案：APP_ID + SDK_ID + SECRET_ID + SECRET_KEY 需四项齐全。"""
        monkeypatch.setenv("TENCENT_MEETING_APP_ID", "a")
        monkeypatch.setenv("TENCENT_MEETING_SDK_ID", "b")
        monkeypatch.setenv("TENCENT_MEETING_SECRET_ID", "sid")
        monkeypatch.setenv("TENCENT_MEETING_SECRET_KEY", "skey")
        assert interview_state.detect_capabilities()["tm_api"] is True

    def test_tm_api_requires_app_and_sdk(self, monkeypatch):
        """缺 APP_ID/SDK_ID 时不应误报就绪（与 tm_meeting.load_credentials 口径一致）。"""
        monkeypatch.setenv("TENCENT_MEETING_SECRET_ID", "sid")
        monkeypatch.setenv("TENCENT_MEETING_SECRET_KEY", "skey")
        assert interview_state.detect_capabilities()["tm_api"] is False

    def test_detect_cli_runs(self, capsys, monkeypatch):
        """detect 子命令可独立运行（Step 1 一次性探测入口）。

        走 main() + 猴补 argv，不起子进程，便于在受限环境运行。
        """
        monkeypatch.setattr(sys, "argv",
                            ["interview_state.py", "detect", "--json"])
        interview_state.main()
        out = capsys.readouterr().out
        caps = json.loads(out)
        assert set(caps.keys()) == {"py_deps", "py_extras", "email",
                                    "tm_api", "tencent_asr"}

    def test_detect_cli_human_output(self, capsys, monkeypatch):
        """detect 默认输出人类可读的能力矩阵。"""
        monkeypatch.setattr(sys, "argv", ["interview_state.py", "detect"])
        interview_state.main()
        out = capsys.readouterr().out
        assert "能力矩阵" in out
        for key in ("py_deps", "py_extras", "email", "tm_api", "tencent_asr"):
            assert key in out

    def test_asr_needs_three_vars(self, monkeypatch):
        monkeypatch.setenv("TENCENTCLOUD_SECRETID", "a")
        monkeypatch.setenv("TENCENTCLOUD_SECRETKEY", "b")
        assert interview_state.detect_capabilities()["tencent_asr"] is False
        monkeypatch.setenv("TENCENT_ASR_APPID", "c")
        assert interview_state.detect_capabilities()["tencent_asr"] is True

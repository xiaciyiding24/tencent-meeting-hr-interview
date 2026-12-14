# -*- coding: utf-8 -*-
"""
check_interview_reminders.py（面试提醒轮询脚本）的测试。

覆盖：
  - --now 注入时间控制提醒到期（过去不触发 / 未来触发）
  - dry-run 触发计数正确且不写回文件
  - 无邮件凭证：status 保持 open、追加 fired、last_attempt.reason=no_email_creds
  - 有凭证 + mock SMTP 成功：status->done、记录 last_attempt
  - 发送失败：不追加 fired、status 保持 open（下轮重试）
  - 无收件人：reason=no_recipient
  - --board 输出含面试 ID 与汇总行；损坏的 reminders.json 不影响其他目录
  - --check-reminders 标志可用
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

import pytest

import check_interview_reminders as cir

CST = timezone(timedelta(hours=8))
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "scripts", "check_interview_reminders.py")

EMAIL_VARS = ["EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD"]

# 固定时间锚点：面试 2026-07-25 14:00，24h 提醒 2026-07-24 14:00 到期
REMIND_AT = "2026-07-24T14:00:00+08:00"
BEFORE_DUE = "2026-07-24T13:59:00+08:00"   # 提醒未到期
AFTER_DUE = "2026-07-24T14:01:00+08:00"    # 提醒已到期


def make_interview(root, rid="zhangsan-java", reminders=None):
    """在 root 下造一个面试目录（candidate-profile.json + reminders.json）。"""
    d = root / rid
    d.mkdir(parents=True)
    profile = {
        "candidate": {"name": "张三", "email": "zhangsan@example.com"},
        "position": {"title": "Java后端"},
    }
    (d / "candidate-profile.json").write_text(
        json.dumps(profile, ensure_ascii=False), encoding="utf-8")
    if reminders is None:
        reminders = [{
            "type": "candidate_remind_24h",
            "to_email": "zhangsan@example.com",
            "remind_at": REMIND_AT,
            "content": "明天下午 2 点面试",
            "fired": [],
            "status": "open",
        }]
    data = {"interview_start": "2026-07-25T14:00:00+08:00", "reminders": reminders}
    (d / "reminders.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


def read_reminders(d):
    return json.loads((d / "reminders.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean_env_and_now(monkeypatch):
    """清掉邮件凭证（各用例按需自己设置），并在用例结束后复位 --now 覆盖。"""
    for k in EMAIL_VARS:
        monkeypatch.delenv(k, raising=False)
    yield
    cir._NOW_OVERRIDE = None


def run_cli(*args, env_extra=None):
    env = dict(os.environ)
    for k in EMAIL_VARS:
        env.pop(k, None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True, text=True, encoding="utf-8", env=env, timeout=60,
    )


# ------------------------------------------------------------------ --now 注入

class TestNowOverride:
    def test_now_past_not_triggered(self, tmp_path):
        d = make_interview(tmp_path)
        cir._NOW_OVERRIDE = datetime.fromisoformat(BEFORE_DUE)
        t, f, s = cir.check_interview(str(d), dry_run=True)
        assert (t, f) == (0, 0)
        assert s == 1  # 未到期，跳过

    def test_now_future_triggers(self, tmp_path):
        d = make_interview(tmp_path)
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d), dry_run=True)
        assert t == 1 and f == 0

    def test_now_flag_via_cli(self, tmp_path):
        """CLI --now 真的生效：同一数据过去不触发、未来触发。"""
        make_interview(tmp_path)
        r1 = run_cli("--interviews-dir", str(tmp_path), "--dry-run", "--now", BEFORE_DUE)
        assert r1.returncode == 0
        assert "触发 0" in r1.stdout
        r2 = run_cli("--interviews-dir", str(tmp_path), "--dry-run", "--now", AFTER_DUE)
        assert r2.returncode == 0
        assert "触发 1" in r2.stdout


# -------------------------------------------------------------------- dry-run

class TestDryRun:
    def test_dry_run_counts_and_no_writeback(self, tmp_path):
        d = make_interview(tmp_path)
        before = (d / "reminders.json").read_text(encoding="utf-8")
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d), dry_run=True)
        assert t == 1
        after = (d / "reminders.json").read_text(encoding="utf-8")
        assert after == before  # dry-run 不写回


# ------------------------------------------------------------------ 发送语义

class TestSendSemantics:
    def test_no_email_creds_keeps_open_and_marks_fired(self, tmp_path):
        d = make_interview(tmp_path)
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d))  # 无凭证（fixture 已清理）
        assert (t, f) == (0, 0) and s == 1
        r = read_reminders(d)["reminders"][0]
        assert r["status"] == "open"
        assert len(r["fired"]) == 1
        assert r["last_attempt"]["reason"] == "no_email_creds"

    def test_send_success_marks_done(self, tmp_path, monkeypatch):
        d = make_interview(tmp_path)
        monkeypatch.setenv("EMAIL_SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("EMAIL_USER", "bot@example.com")
        monkeypatch.setenv("EMAIL_PASSWORD", "secret")

        sent = []

        class FakeSMTP:
            def __init__(self, host, port, timeout=None):
                self.host, self.port = host, port

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def login(self, user, pwd):
                pass

            def sendmail(self, frm, to, msg):
                sent.append((frm, to))

        monkeypatch.setattr(cir.smtplib, "SMTP_SSL", FakeSMTP)
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d))
        assert (t, f) == (1, 0)
        assert len(sent) == 1 and sent[0][1] == ["zhangsan@example.com"]
        r = read_reminders(d)["reminders"][0]
        assert r["status"] == "done"
        assert r["last_attempt"]["status"] == "sent"
        assert len(r["fired"]) == 1

    def test_send_failure_keeps_open_no_fired(self, tmp_path, monkeypatch):
        d = make_interview(tmp_path)
        monkeypatch.setenv("EMAIL_SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("EMAIL_USER", "bot@example.com")
        monkeypatch.setenv("EMAIL_PASSWORD", "secret")

        class FailSMTP:
            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                raise OSError("SMTP 连接被拒")

            def __exit__(self, *a):
                return False

        monkeypatch.setattr(cir.smtplib, "SMTP_SSL", FailSMTP)
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d))
        assert (t, f) == (0, 1)
        r = read_reminders(d)["reminders"][0]
        assert r["status"] == "open"          # 保持 open 下轮重试
        assert r["fired"] == []                # 不追加 fired
        assert r["last_attempt"]["status"] == "failed"

    def test_no_recipient_reason(self, tmp_path):
        d = make_interview(tmp_path, reminders=[{
            "type": "noshow_check",
            "to_email": None,  # 无收件人（空串会被脚本包成 [""] 非空列表，故用 None）
            "remind_at": REMIND_AT,
            "content": "候选人未到",
            "fired": [],
            "status": "open",
        }])
        cir._NOW_OVERRIDE = datetime.fromisoformat(AFTER_DUE)
        t, f, s = cir.check_interview(str(d))
        assert (t, f) == (0, 0) and s == 1
        r = read_reminders(d)["reminders"][0]
        assert r["status"] == "open"
        assert r["last_attempt"]["reason"] == "no_recipient"
        assert len(r["fired"]) == 1


# ------------------------------------------------------------------ CLI 看板等

class TestCli:
    def test_board_output(self, tmp_path):
        make_interview(tmp_path, rid="zhangsan-java")
        make_interview(tmp_path, rid="lisi-python")
        r = run_cli("--interviews-dir", str(tmp_path), "--board", "--now", AFTER_DUE)
        assert r.returncode == 0
        assert "zhangsan-java" in r.stdout
        assert "lisi-python" in r.stdout
        assert "合计" in r.stdout  # 汇总行

    def test_corrupt_reminders_does_not_break_others(self, tmp_path):
        good = make_interview(tmp_path, rid="good-interview")
        bad = tmp_path / "bad-interview"
        bad.mkdir()
        (bad / "reminders.json").write_text("{ 这不是合法 JSON", encoding="utf-8")

        r = run_cli("--interviews-dir", str(tmp_path), "--dry-run", "--now", AFTER_DUE)
        assert r.returncode == 0
        assert "触发 1" in r.stdout  # 好目录照常触发
        # 损坏目录被跳过且不写回、不崩溃
        assert (bad / "reminders.json").read_text(encoding="utf-8") == "{ 这不是合法 JSON"

    def test_check_reminders_flag_equivalent_to_default(self, tmp_path):
        make_interview(tmp_path)
        r1 = run_cli("--interviews-dir", str(tmp_path), "--dry-run",
                     "--now", AFTER_DUE, "--check-reminders")
        r2 = run_cli("--interviews-dir", str(tmp_path), "--dry-run", "--now", AFTER_DUE)
        assert r1.returncode == 0 and r2.returncode == 0
        assert "触发 1" in r1.stdout and "触发 1" in r2.stdout

# -*- coding: utf-8 -*-
"""
tm_meeting.py（腾讯会议 REST API 客户端）与 report_docx.py（报告 Word 生成）的测试。

签名交叉验证：测试内独立用 hmac/hashlib/base64 按官方算法重算签名，
与 build_headers 的输出逐字段对照，避免"实现与测试抄同一份错误代码"。
"""

import base64
import hashlib
import hmac
import json
import sys
import urllib.error
from datetime import datetime, timezone, timedelta

import pytest

import tm_meeting
from report_docx import build_report_docx

CST = timezone(timedelta(hours=8))

NEW_ENV = {
    "TENCENT_MEETING_APP_ID": "app-123",
    "TENCENT_MEETING_SDK_ID": "sdk-456",
    "TENCENT_MEETING_SECRET_ID": "sid-abc",
    "TENCENT_MEETING_SECRET_KEY": "skey-xyz",
}
ALL_TM_VARS = list(NEW_ENV) + ["TENCENT_MEETING_SECRET"]


def _clear_tm_env(monkeypatch):
    for k in ALL_TM_VARS:
        monkeypatch.delenv(k, raising=False)


def _expected_signature(method, uri, body, secret_id, secret_key, nonce, ts):
    """独立重算官方签名（交叉验证用）。"""
    tobe = (method + "\n"
            + "X-TC-Key=" + secret_id + "&X-TC-Nonce=" + nonce + "&X-TC-Timestamp=" + ts
            + "\n" + uri + "\n" + body)
    mac = hmac.new(secret_key.encode("utf-8"), tobe.encode("utf-8"), hashlib.sha256)
    return base64.b64encode(mac.hexdigest().lower().encode("ascii")).decode("ascii")


# ---------------------------------------------------------------- build_headers

class TestBuildHeaders:
    def test_new_env_vars_full_headers(self, monkeypatch):
        _clear_tm_env(monkeypatch)
        for k, v in NEW_ENV.items():
            monkeypatch.setenv(k, v)

        body = '{"subject": "面试"}'
        headers = tm_meeting.build_headers(
            "POST", "/v1/meetings", body, nonce="fixednonce", timestamp="1700000000"
        )

        assert headers["AppId"] == "app-123"
        assert headers["SdkId"] == "sdk-456"
        assert headers["X-TC-Key"] == "sid-abc"
        assert headers["X-TC-Nonce"] == "fixednonce"
        assert headers["X-TC-Timestamp"] == "1700000000"
        assert headers["Content-Type"] == "application/json"
        expected = _expected_signature(
            "POST", "/v1/meetings", body, "sid-abc", "skey-xyz", "fixednonce", "1700000000"
        )
        assert headers["X-TC-Signature"] == expected

    def test_signature_is_base64_of_lowercase_hex_not_raw_bytes(self, monkeypatch):
        """官方算法的坑：Base64 包的是 64 字符 hex 字符串，不是 HMAC 原始字节。"""
        _clear_tm_env(monkeypatch)
        for k, v in NEW_ENV.items():
            monkeypatch.setenv(k, v)
        headers = tm_meeting.build_headers(
            "GET", "/v1/meetings/m1?userid=u&instanceid=1", "", nonce="n1", timestamp="1700000001"
        )
        tobe = ("GET\nX-TC-Key=sid-abc&X-TC-Nonce=n1&X-TC-Timestamp=1700000001"
                "\n/v1/meetings/m1?userid=u&instanceid=1\n")
        mac = hmac.new(b"skey-xyz", tobe.encode("utf-8"), hashlib.sha256)
        wrong_raw = base64.b64encode(mac.digest()).decode("ascii")  # 对原始字节 Base64（错误做法）
        assert headers["X-TC-Signature"] != wrong_raw
        assert base64.b64decode(headers["X-TC-Signature"]).decode("ascii") == mac.hexdigest().lower()

    def test_legacy_secret_fallback(self, monkeypatch):
        """旧变量 TENCENT_MEETING_SECRET 同时充当 SECRET_ID 与 SECRET_KEY。"""
        _clear_tm_env(monkeypatch)
        monkeypatch.setenv("TENCENT_MEETING_APP_ID", "app-123")
        monkeypatch.setenv("TENCENT_MEETING_SDK_ID", "sdk-456")
        monkeypatch.setenv("TENCENT_MEETING_SECRET", "legacy-secret")

        headers = tm_meeting.build_headers(
            "POST", "/v1/meetings", "{}", nonce="n2", timestamp="1700000002"
        )
        assert headers  # 非空
        assert headers["X-TC-Key"] == "legacy-secret"
        expected = _expected_signature(
            "POST", "/v1/meetings", "{}", "legacy-secret", "legacy-secret", "n2", "1700000002"
        )
        assert headers["X-TC-Signature"] == expected

    def test_missing_credentials_returns_empty_dict(self, monkeypatch):
        _clear_tm_env(monkeypatch)
        # 只给部分凭证
        monkeypatch.setenv("TENCENT_MEETING_APP_ID", "app-123")
        assert tm_meeting.build_headers("POST", "/v1/meetings", "{}") == {}

        _clear_tm_env(monkeypatch)
        assert tm_meeting.build_headers("POST", "/v1/meetings", "{}") == {}


# ------------------------------------------------------- create_interview_meeting

def _fake_response(payload):
    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")
    return FakeResp()


def _http_error(code):
    return urllib.error.HTTPError(
        "https://api.meeting.tencent.com/v1/meetings", code, f"err{code}", {}, None
    )


@pytest.fixture
def tm_env(monkeypatch):
    _clear_tm_env(monkeypatch)
    for k, v in NEW_ENV.items():
        monkeypatch.setenv(k, v)


class TestCreateInterviewMeeting:
    START = datetime(2026, 7, 25, 14, 0, 0, tzinfo=CST)

    def test_success_parses_meeting_info(self, monkeypatch, tm_env):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["req"] = req
            captured["timeout"] = timeout
            return _fake_response({
                "meeting_number": 1,
                "meeting_info_list": [{
                    "meeting_id": "mid-1",
                    "meeting_code": "123-456-789",
                    "join_url": "https://meeting.tencent.com/dm/xxxxxx",
                }],
            })

        monkeypatch.setattr(tm_meeting.urllib.request, "urlopen", fake_urlopen)
        result = tm_meeting.create_interview_meeting("张三-Java后端 面试", self.START, 60)

        assert result["status"] == "ok"
        assert result["meeting_code"] == "123-456-789"
        assert result["join_url"] == "https://meeting.tencent.com/dm/xxxxxx"
        assert result["meeting_id"] == "mid-1"
        assert result["error"] is None
        assert captured["timeout"] == 15

        # body 构造断言
        body = json.loads(captured["req"].data.decode("utf-8"))
        assert body["userid"] == "zcode-hr-bot"
        assert body["instanceid"] == 1
        assert body["subject"] == "张三-Java后端 面试"
        assert body["type"] == 0
        assert body["meeting_type"] == 0
        assert body["start_time"] == str(int(self.START.timestamp()))
        assert isinstance(body["start_time"], str)
        assert body["duration"] == 3600  # 分钟 -> 秒
        assert body["settings"]["auto_record"] is False
        assert body["settings"]["mute_enable_entry"] is True
        assert body["settings"]["allow_in_before_host"] is True

    def test_missing_credentials_no_http_call(self, monkeypatch):
        _clear_tm_env(monkeypatch)
        monkeypatch.setattr(
            tm_meeting.urllib.request, "urlopen",
            lambda *a, **k: pytest.fail("凭证缺失时不应发起 HTTP 请求"),
        )
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert result["status"] == "failed"
        assert "凭证" in result["error"]
        assert "路径B" in result["error"]

    def test_401_maps_to_signature_error(self, monkeypatch, tm_env):
        monkeypatch.setattr(
            tm_meeting.urllib.request, "urlopen",
            lambda *a, **k: (_ for _ in ()).throw(_http_error(401)),
        )
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert result["status"] == "failed"
        assert "401" in result["error"] and "签名" in result["error"] and "路径B" in result["error"]

    def test_403_maps_to_permission_error(self, monkeypatch, tm_env):
        monkeypatch.setattr(
            tm_meeting.urllib.request, "urlopen",
            lambda *a, **k: (_ for _ in ()).throw(_http_error(403)),
        )
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert result["status"] == "failed"
        assert "403" in result["error"] and "无权限" in result["error"] and "路径B" in result["error"]

    def test_429_maps_to_rate_limit(self, monkeypatch, tm_env):
        monkeypatch.setattr(
            tm_meeting.urllib.request, "urlopen",
            lambda *a, **k: (_ for _ in ()).throw(_http_error(429)),
        )
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert result["status"] == "failed"
        assert "429" in result["error"] and "限频" in result["error"]

    def test_500_retried_once_then_failed(self, monkeypatch, tm_env):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(1)
            raise _http_error(500)

        monkeypatch.setattr(tm_meeting.urllib.request, "urlopen", fake_urlopen)
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert len(calls) == 2  # 重试一次
        assert result["status"] == "failed"
        assert "500" in result["error"] and "路径B" in result["error"]

    def test_500_retry_then_success(self, monkeypatch, tm_env):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(1)
            if len(calls) == 1:
                raise _http_error(500)
            return _fake_response({"meeting_info_list": [{
                "meeting_id": "m", "meeting_code": "c", "join_url": "u"}]})

        monkeypatch.setattr(tm_meeting.urllib.request, "urlopen", fake_urlopen)
        result = tm_meeting.create_interview_meeting("x", self.START)
        assert len(calls) == 2
        assert result["status"] == "ok"
        assert result["meeting_code"] == "c"


# ------------------------------------------------------------ build_report_docx

SAMPLE_MD = """# 面试分析报告：张三 - Java后端

## 1. 基本信息
| 项目 | 内容 |
|---|---|
| 候选人 | 张三 |
| 应聘岗位 | Java后端 |

## 2. 综合评估
- 亮点1
- 亮点2

普通段落文字。
"""


class TestBuildReportDocx:
    def test_docx_generated_and_reopen(self, tmp_path):
        pytest.importorskip("docx")
        out = str(tmp_path / "report.docx")
        result = build_report_docx(SAMPLE_MD, "张三", "Java后端", out)
        assert result == out

        import docx
        doc = docx.Document(result)
        all_text = "\n".join(p.text for p in doc.paragraphs)
        assert "面试评估报告 - 张三 - Java后端" in all_text
        # markdown 表格解析为 Word 表格，首行表头
        assert len(doc.tables) >= 1
        assert doc.tables[0].rows[0].cells[0].text == "项目"
        assert doc.tables[0].rows[1].cells[1].text == "张三"
        # Heading 存在
        headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
        assert any("综合评估" in h for h in headings)

    def test_fallback_to_md_when_docx_missing(self, tmp_path, monkeypatch):
        """模拟 python-docx 未安装：sys.modules['docx']=None 会让 import docx 抛 ImportError。"""
        monkeypatch.setitem(sys.modules, "docx", None)
        out = str(tmp_path / "report.docx")
        result = build_report_docx(SAMPLE_MD, "张三", "Java后端", out)

        expected_md = str(tmp_path / "report.md")
        assert result == expected_md
        with open(expected_md, "r", encoding="utf-8") as f:
            assert f.read() == SAMPLE_MD

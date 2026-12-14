#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
腾讯会议 REST API 客户端（tencent-meeting-hr-interview skill）

用于 Phase 2 路径 A（自动建会）。仅使用标准库 urllib，不依赖 requests。

签名算法（官方，见 https://cloud.tencent.com/document/product/1095/42413）：

    tobeSig   = httpMethod + "\\n"
              + "X-TC-Key=" + secretId + "&X-TC-Nonce=" + nonce + "&X-TC-Timestamp=" + timestamp
              + "\\n" + requestUri + "\\n" + requestBody
    mac       = HMAC-SHA256(key=secretKey, msg=tobeSig)
    signature = Base64Encode(小写hex(mac))   # 注意：对 64 字符的 hex 字符串再做 Base64，不是对原始字节

注意 references/tencent-meeting-api.md 中的签名描述自相矛盾（拼接串与示例代码不一致），
本实现一律以上述官方算法为准。

鉴权头：AppId / SdkId / X-TC-Key(=secretId) / X-TC-Nonce(uuid4.hex) /
X-TC-Timestamp(秒) / X-TC-Signature / Content-Type: application/json。

环境变量（新规范）：
  TENCENT_MEETING_APP_ID / TENCENT_MEETING_SDK_ID /
  TENCENT_MEETING_SECRET_ID / TENCENT_MEETING_SECRET_KEY

旧行为兼容：只设置 TENCENT_MEETING_SECRET 时，它同时充当 SECRET_ID 与 SECRET_KEY。
这是历史遗留行为，建议改用上述新变量。

凭证不全时函数返回明确错误（或空 dict），不抛异常，调用方应降级路径 B（HR 手动提供会议号）。

CLI：
  python scripts/tm_meeting.py create --subject "张三-Java后端 面试" \
      --start 2026-07-25T14:00:00+08:00 --duration 60
  无凭证时打印降级提示并以退出码 3 退出。
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

# Windows 控制台 UTF-8 修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

API_BASE = "https://api.meeting.tencent.com"
DEFAULT_USERID = "zcode-hr-bot"
HTTP_TIMEOUT = 15


def load_credentials():
    """读取腾讯会议凭证。返回 dict 或 None（凭证不全）。

    兼容旧变量：仅设置 TENCENT_MEETING_SECRET 时，同时充当 SECRET_ID 与 SECRET_KEY
    （旧行为，建议改用 TENCENT_MEETING_SECRET_ID / TENCENT_MEETING_SECRET_KEY）。
    """
    app_id = os.environ.get("TENCENT_MEETING_APP_ID")
    sdk_id = os.environ.get("TENCENT_MEETING_SDK_ID")
    secret_id = os.environ.get("TENCENT_MEETING_SECRET_ID")
    secret_key = os.environ.get("TENCENT_MEETING_SECRET_KEY")
    legacy = os.environ.get("TENCENT_MEETING_SECRET")
    if legacy:
        secret_id = secret_id or legacy
        secret_key = secret_key or legacy
    if not all([app_id, sdk_id, secret_id, secret_key]):
        return None
    return {
        "app_id": app_id,
        "sdk_id": sdk_id,
        "secret_id": secret_id,
        "secret_key": secret_key,
    }


def compute_signature(method, uri, body, secret_id, secret_key, nonce, timestamp):
    """按官方算法计算 X-TC-Signature。独立暴露便于测试交叉验证。"""
    tobe_sig = (
        method.upper() + "\n"
        + "X-TC-Key=" + secret_id
        + "&X-TC-Nonce=" + nonce
        + "&X-TC-Timestamp=" + timestamp
        + "\n" + uri + "\n" + (body or "")
    )
    mac = hmac.new(secret_key.encode("utf-8"), tobe_sig.encode("utf-8"), hashlib.sha256)
    # 官方算法：对 64 字符的小写 hex 字符串再做 Base64（不是对原始字节）
    return base64.b64encode(mac.hexdigest().lower().encode("ascii")).decode("ascii")


def build_headers(method, uri, body, nonce=None, timestamp=None):
    """构造腾讯会议鉴权头。

    nonce / timestamp 可注入（测试用），默认 uuid4().hex / 当前秒级时间戳。
    凭证不全时返回空 dict（调用方据此降级，不抛异常）。
    """
    creds = load_credentials()
    if creds is None:
        return {}
    nonce = nonce or uuid.uuid4().hex
    timestamp = str(timestamp if timestamp is not None else int(time.time()))
    body_str = body if isinstance(body, str) else (json.dumps(body, ensure_ascii=False) if body else "")
    signature = compute_signature(
        method, uri, body_str, creds["secret_id"], creds["secret_key"], nonce, timestamp
    )
    return {
        "AppId": creds["app_id"],
        "SdkId": creds["sdk_id"],
        "X-TC-Key": creds["secret_id"],
        "X-TC-Nonce": nonce,
        "X-TC-Timestamp": timestamp,
        "X-TC-Signature": signature,
        "Content-Type": "application/json",
    }


def _http_error_result(code, retried=False):
    """HTTP 错误码 -> 统一错误信息。"""
    if code == 401:
        msg = "HTTP 401 签名/凭证错误，建议降级路径B（手动会议号）"
    elif code == 403:
        msg = "HTTP 403 无权限（企业版未开通或无接口权限），降级路径B"
    elif code == 429:
        msg = "HTTP 429 请求限频，稍后重试或降级路径B"
    elif code == 500:
        msg = "HTTP 500 服务端错误{}，降级路径B".format("，已重试一次仍失败" if retried else "")
    else:
        msg = f"HTTP {code} 请求失败，降级路径B"
    return {"meeting_code": None, "join_url": None, "meeting_id": None,
            "status": "failed", "error": msg}


def _request(method, uri, body_str, retry_on_500=True):
    """发起一次（500 时两次）腾讯会议 API 请求。

    返回 (parsed_json_or_None, error_result_or_None)。
    """
    url = API_BASE + uri
    attempts = 2 if retry_on_500 else 1
    for attempt in range(attempts):
        headers = build_headers(method, uri, body_str)
        data = body_str.encode("utf-8") if body_str else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}, None
        except urllib.error.HTTPError as e:
            if e.code == 500 and attempt < attempts - 1:
                continue  # 500 重试一次
            return None, _http_error_result(e.code, retried=(attempt > 0))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return None, {"meeting_code": None, "join_url": None, "meeting_id": None,
                          "status": "failed", "error": f"网络错误: {e}，降级路径B"}
        except json.JSONDecodeError as e:
            return None, {"meeting_code": None, "join_url": None, "meeting_id": None,
                          "status": "failed", "error": f"响应 JSON 解析失败: {e}"}
    return None, _http_error_result(500, retried=True)


def create_interview_meeting(subject, start_dt, duration_minutes=60,
                             userid=DEFAULT_USERID, auto_record=False):
    """创建腾讯会议预约会议（POST /v1/meetings）。

    subject: 会议主题，如 "张三-Java后端 面试"
    start_dt: 面试开始时间（datetime，naive 时按本地时区取 timestamp）
    duration_minutes: 时长（分钟），body 中转换为秒
    返回 {"meeting_code","join_url","meeting_id","status":"ok"|"failed","error"}
    凭证缺失 / 网络或 HTTP 错误均返回 status=failed 与明确 error，不抛异常。
    """
    if load_credentials() is None:
        return {"meeting_code": None, "join_url": None, "meeting_id": None,
                "status": "failed",
                "error": "腾讯会议凭证缺失（需 TENCENT_MEETING_APP_ID / SDK_ID / "
                         "SECRET_ID / SECRET_KEY），降级路径B（手动会议号）"}

    uri = "/v1/meetings"
    body = {
        "userid": userid,
        "instanceid": 1,
        "subject": subject,
        "type": 0,
        "start_time": str(int(start_dt.timestamp())),
        "duration": int(duration_minutes) * 60,
        "meeting_type": 0,
        "settings": {
            "auto_record": bool(auto_record),
            "mute_enable_entry": True,
            "allow_in_before_host": True,
        },
    }
    body_str = json.dumps(body, ensure_ascii=False)
    data, err = _request("POST", uri, body_str)
    if err:
        return err
    info_list = (data or {}).get("meeting_info_list") or []
    if not info_list:
        return {"meeting_code": None, "join_url": None, "meeting_id": None,
                "status": "failed",
                "error": f"响应缺少 meeting_info_list: {data}"}
    info = info_list[0]
    return {
        "meeting_code": info.get("meeting_code"),
        "join_url": info.get("join_url"),
        "meeting_id": info.get("meeting_id"),
        "status": "ok",
        "error": None,
    }


def get_meeting(meeting_id, userid=DEFAULT_USERID):
    """查询会议详情（GET /v1/meetings/{meeting_id}?userid=...&instanceid=1）。

    返回 {"status": "ok", "meeting": {...}} 或 {"status": "failed", "error": "..."}。
    """
    if load_credentials() is None:
        return {"status": "failed",
                "error": "腾讯会议凭证缺失，降级路径B（手动会议号）"}
    uri = f"/v1/meetings/{meeting_id}?userid={userid}&instanceid=1"
    data, err = _request("GET", uri, "", retry_on_500=False)
    if err:
        return {"status": "failed", "error": err["error"]}
    return {"status": "ok", "meeting": data}


def main():
    parser = argparse.ArgumentParser(description="腾讯会议 REST API 客户端")
    sub = parser.add_subparsers(dest="command")
    p_create = sub.add_parser("create", help="创建预约会议")
    p_create.add_argument("--subject", required=True, help="会议主题")
    p_create.add_argument("--start", required=True, help="开始时间 ISO 8601，如 2026-07-25T14:00:00+08:00")
    p_create.add_argument("--duration", type=int, default=60, help="时长（分钟），默认 60")
    p_create.add_argument("--auto-record", action="store_true", help="开启云录制")
    args = parser.parse_args()

    if args.command != "create":
        parser.print_help()
        sys.exit(2)

    if load_credentials() is None:
        print("[降级] 腾讯会议凭证不全（需 TENCENT_MEETING_APP_ID / TENCENT_MEETING_SDK_ID /")
        print("       TENCENT_MEETING_SECRET_ID / TENCENT_MEETING_SECRET_KEY）。")
        print("       请走路径B：HR 手动创建会议并提供会议号/入会链接。")
        sys.exit(3)

    from datetime import datetime
    try:
        start_dt = datetime.fromisoformat(args.start)
    except ValueError:
        print(f"[ERROR] --start 时间格式无法解析: {args.start}", file=sys.stderr)
        sys.exit(2)

    result = create_interview_meeting(
        args.subject, start_dt, duration_minutes=args.duration, auto_record=args.auto_record
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()

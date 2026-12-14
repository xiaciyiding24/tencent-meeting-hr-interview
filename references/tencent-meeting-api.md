# 腾讯会议 REST API

## 目标

提供腾讯会议企业版 REST API 的鉴权与创建会议接口，用于 Phase 2 路径 A（自动建会）。仅当 `TENCENT_MEETING_APP_ID` + `TENCENT_MEETING_SDK_ID` + `TENCENT_MEETING_SECRET_ID` + `TENCENT_MEETING_SECRET_KEY` 四凭证齐全时使用，否则降级为路径 B（HR 手动提供会议号/链接）。旧变量 `TENCENT_MEETING_SECRET` 向后兼容（同时充当 SECRET_ID 和 SECRET_KEY，建议迁移到拆分的两个新变量）。

## 1. 鉴权机制（重要）

腾讯会议 REST API **不使用腾讯云 TC3 签名**，使用自有鉴权头。每次请求需携带以下 HTTP 头：

| Header | 说明 |
|---|---|
| `AppId` | 企业 ID（环境变量 `TENCENT_MEETING_APP_ID`） |
| `SdkId` | 应用 SdkId（环境变量 `TENCENT_MEETING_SDK_ID`） |
| `X-TC-Key` | 应用 SecretId（环境变量 `TENCENT_MEETING_SECRET_ID`） |
| `X-TC-Nonce` | 随机字符串（每次请求重新生成，建议 32 位） |
| `X-TC-Timestamp` | 当前 Unix 时间戳（秒） |
| `X-TC-Signature` | 签名（见下方算法） |
| `Content-Type` | `application/json` |

### 签名算法（官方，见[腾讯会议签名文档](https://cloud.tencent.com/document/product/1095/42413)）

```
tobeSig = httpMethod + "\nX-TC-Key=" + secretId + "&X-TC-Nonce=" + nonce + "&X-TC-Timestamp=" + timestamp + "\n" + requestUri + "\n" + requestBody
mac = HMAC-SHA256(key=secretKey, msg=tobeSig)
X-TC-Signature = Base64Encode(小写hex(mac))   # 对 64 字符 hex 字符串再做 Base64，不是对原始字节
```

- `httpMethod`：大写方法名（如 `POST`）
- `requestUri`：请求路径（含 query string，如 `/v1/meetings`）
- `requestBody`：请求体原文（GET 无 body 时为空字符串）
- `secretId` / `secretKey`：即 `TENCENT_MEETING_SECRET_ID` / `TENCENT_MEETING_SECRET_KEY`

### Python 实现

实现见 `scripts/tm_meeting.py` 的 `build_headers`，核心逻辑：

```python
import os, time, uuid, hmac, hashlib, base64

def build_headers(http_method, request_uri, request_body=""):
    app_id = os.environ["TENCENT_MEETING_APP_ID"]
    sdk_id = os.environ["TENCENT_MEETING_SDK_ID"]
    # 旧变量 TENCENT_MEETING_SECRET 向后兼容：同时充当 SECRET_ID 和 SECRET_KEY（建议迁移）
    secret_id = os.environ.get("TENCENT_MEETING_SECRET_ID") or os.environ["TENCENT_MEETING_SECRET"]
    secret_key = os.environ.get("TENCENT_MEETING_SECRET_KEY") or os.environ["TENCENT_MEETING_SECRET"]
    nonce = uuid.uuid4().hex
    ts = str(int(time.time()))
    tobe_sig = (http_method + "\n"
                + "X-TC-Key=" + secret_id + "&X-TC-Nonce=" + nonce + "&X-TC-Timestamp=" + ts + "\n"
                + request_uri + "\n" + request_body)
    mac = hmac.new(secret_key.encode("utf-8"), tobe_sig.encode("utf-8"), hashlib.sha256)
    # 注意：对 64 字符的小写 hex 字符串再做 Base64，不是对原始字节
    signature = base64.b64encode(mac.hexdigest().encode("utf-8")).decode("utf-8")
    return {
        "AppId": app_id,
        "SdkId": sdk_id,
        "X-TC-Key": secret_id,
        "X-TC-Nonce": nonce,
        "X-TC-Timestamp": ts,
        "X-TC-Signature": signature,
        "Content-Type": "application/json",
    }
```

> **注意**：签名规则以[官方文档](https://cloud.tencent.com/document/product/1095/42413)为准。实现后先用查询接口（第 3 节）验证签名正确性，若 401/签名失败，对照官方"鉴权"章节核对。失败时降级为路径 B。

## 2. 创建会议（预约面试）

```
POST https://api.meeting.tencent.com/v1/meetings
Headers: 见第 1 节
Body:
{
  "userid": "zcode-hr-bot",          // 调用方用于标识的用户ID（企业内唯一）
  "instanceid": 1,                    // 终端类型: 1=PC, 2=Mac, 3=Android, 4=iOS
  "subject": "{候选人姓名}-{岗位}面试",
  "type": 0,                          // 会议类型: 0=预约会议, 1=快速会议
  "start_time": "{unix_timestamp}",   // 秒级时间戳
  "duration": 3600,                   // 会议时长（秒）, 60分钟=3600
  "meeting_type": 0,                  // 常规会议类型: 0=常规会议
  "settings": {
    "auto_record": true,              // 建议开启云录制，便于 Phase 4 转录
    "mute_enable_entry": false,       // 入会不自动静音
    "allow_in_before_host": true      // 允许主持人入会前加入
  }
}
```

### 响应

```json
{
  "meeting_number": "...",
  "meeting_info_list": [
    {
      "meeting_id": "...",
      "meeting_code": "123-456-789",   // 9位会议号
      "subject": "张三-Java后端面试",
      "join_url": "https://meeting.tencent.com/dm/xxxxxx",
      "start_time": "...",
      "end_time": "...",
      "settings": {"auto_record": true}
    }
  ]
}
```

提取 `meeting_code` 与 `join_url` 写入 `meeting.json`。

### Python 实现

实现见 `scripts/tm_meeting.py` 的 `create_interview_meeting`（CLI：`python scripts/tm_meeting.py create --subject "张三-Java后端面试" --start 2026-07-22T14:00 --duration 60`），核心逻辑：

```python
def create_interview_meeting(subject, start_dt, duration_minutes=60):
    """创建腾讯会议预约会议。
    start_dt: datetime 面试开始时间
    返回: dict {"meeting_code": str, "join_url": str, "meeting_id": str, "status": "ok"|"failed", "error": str|None}
    """
    import json as _json
    url = "https://api.meeting.tencent.com/v1/meetings"
    body = {
        "userid": "zcode-hr-bot",
        "instanceid": 1,
        "subject": subject,
        "type": 0,
        "start_time": str(int(start_dt.timestamp())),
        "duration": duration_minutes * 60,
        "meeting_type": 0,
        "settings": {"auto_record": True, "allow_in_before_host": True},
    }
    body_str = _json.dumps(body, separators=(",", ":"), ensure_ascii=False)
    try:
        r = requests.post(url, data=body_str.encode("utf-8"),
                          headers=build_headers("POST", "/v1/meetings", body_str), timeout=15)
        data = r.json()
        if r.status_code == 200 and data.get("meeting_info_list"):
            info = data["meeting_info_list"][0]
            return {
                "meeting_code": info["meeting_code"],
                "join_url": info["join_url"],
                "meeting_id": info["meeting_id"],
                "status": "ok", "error": None,
            }
        return {"status": "failed", "error": f"HTTP {r.status_code}: {data}",
                "meeting_code": None, "join_url": None, "meeting_id": None}
    except Exception as e:
        return {"status": "failed", "error": str(e),
                "meeting_code": None, "join_url": None, "meeting_id": None}
```

## 3. 查询会议（验证用，可选）

```
GET https://api.meeting.tencent.com/v1/meetings/{meeting_id}?userid=zcode-hr-bot&instanceid=1
Headers: 见第 1 节
```

用于创建后验证会议状态，或签名调试时验证鉴权是否正确。实现见 `scripts/tm_meeting.py` 的 `get_meeting`。

## 4. 降级路径

- **API 调用失败**（401 签名错误 / 网络超时 / 企业版未开通）：降级为路径 B，提示 HR 提供会议号或入会链接。提示语见 `phase-2-notification.md` 第 2.1 节路径 C。
- **凭证未配置**：直接走路径 B，不尝试 API。
- **返回 join_url 为空**：记录到 `notification.json.failures`，提示 HR 手动创建会议。

## 5. 录制文件获取（Phase 4 转录用，可选）

若 Phase 4 走 ASR 主路径且开启了 `auto_record`，面试结束后需获取云录制文件：

```
GET https://api.meeting.tencent.com/v1/meetings/{meeting_id}/recordings?userid=zcode-hr-bot
```

返回录制文件下载地址，下载后送腾讯云 ASR（FlashRecognition 事后转录模式）。实时转录模式（RealTimeASR WebSocket）则在面试进行中实时推送音频，无需等待录制结束。详见 `phase-4-assessment.md` 第 4.2 节。

## 6. 常见错误码

| 错误码 | 含义 | 处理 |
|---|---|---|
| 401 | 鉴权失败/签名错误 | 核对字段顺序与密钥；降级路径 B |
| 400 | 参数错误 | 检查 start_time 时间戳格式、duration 单位 |
| 403 | 无权限/企业版未开通 | 降级路径 B |
| 429 | 限频 | 等待重试或降级路径 B |
| 500 | 服务端错误 | 重试一次，仍失败降级路径 B |

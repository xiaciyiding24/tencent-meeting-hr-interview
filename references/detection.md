# 依赖探测、能力矩阵与降级决策树

## 目标

执行任何阶段前，探测一次运行能力，构建**能力矩阵**并写入 `interview-state.json` 的 `capabilities` 字段，后续阶段直接读取，避免重复探测。每个阶段都有降级路径，凭证不全不阻塞主流程。

**唯一探测入口**（推荐）：

```bash
python scripts/interview_state.py detect          # 人类可读
python scripts/interview_state.py detect --json   # 结构化
```

> 下文第 1 节列出的 `!` 探测块是等价的**手工/兜底**方式，供 agent 无法执行脚本时使用。两者口径必须一致，以脚本为准。

能力矩阵字段（5 项）：

| 键 | 含义 | 影响的阶段 |
|---|---|---|
| `py_deps` | 核心 Python 依赖就绪（`docx` + `openpyxl`） | Phase 5（Word 报告）、跨阶段（Excel 对比表） |
| `py_extras` | 可选导出依赖就绪（`reportlab` + `pptx`） | Phase 5 多格式导出（PDF/PPT） |
| `email` | 邮件发送凭证齐全 | Phase 2 / 5 / 6 对外发送 |
| `tm_api` | 腾讯会议企业版 API 凭证齐全 | Phase 2 路径 A（自动建会） |
| `tencent_asr` | 腾讯云 ASR 凭证齐全 | Phase 4 主路径（实时转录） |

## 1. 探测规则

### 1.1 Python 依赖（py_deps / py_extras）

**核心必装**（缺则影响 Word 报告与 Excel 对比表）：

| 模块 | 包名 | 用途 | 缺失后果 |
|---|---|---|---|
| `docx` | python-docx | Phase 5 生成 `report.docx` | 报告降级为仅 markdown |
| `openpyxl` | openpyxl | 对比表/评估表导出 Excel | 跳过 Excel 导出，JSON/MD 正常 |

**可选**（缺则仅该格式导出降级）：

| 模块 | 包名 | 用途 | 缺失后果 |
|---|---|---|---|
| `reportlab` | reportlab | 导出 PDF 报告 | PDF 导出跳过 |
| `pptx` | python-pptx | 导出 PPT 复盘 | PPT 导出跳过 |

> **注意**：本 skill 的 `.ics` 日历邀请由 `interview_ics.py` 用**纯标准库**生成，腾讯会议 API 由 `tm_meeting.py` 用**标准库 `urllib`** 调用，因此 `icalendar` 与 `requests` **不是依赖**，无需安装。

等价探测块（兜底）：

```
!`python3 -c "import docx, openpyxl; print('PY_DEPS_READY')" 2>/dev/null || echo "PY_DEPS_MISSING"`
!`python3 -c "import reportlab, pptx; print('PY_EXTRAS_READY')" 2>/dev/null || echo "PY_EXTRAS_MISSING"`
```

### 1.2 邮件凭证（email）

**发送**需三个变量：`EMAIL_SMTP_HOST` / `EMAIL_USER` / `EMAIL_PASSWORD`。

`EMAIL_IMAP_HOST` **仅收信需要**，本 skill 默认不读邮件，因此不计入能力判定。

等价探测块（兜底）：

```
!`python3 -c "import os; ok=all(os.environ.get(k) for k in ['EMAIL_SMTP_HOST','EMAIL_USER','EMAIL_PASSWORD']); print('EMAIL_AUTH_OK' if ok else 'EMAIL_AUTH_NEEDED')" 2>/dev/null || echo "EMAIL_AUTH_NEEDED"`
```

`EMAIL_PASSWORD` 是邮箱**授权码**（非登录密码），QQ/163/Gmail 均需单独开启 SMTP 服务并生成授权码。

### 1.3 腾讯会议 REST API（tm_api）

需 `TENCENT_MEETING_APP_ID` + `TENCENT_MEETING_SDK_ID` + 下列任一密钥方案：

- 新变量：`TENCENT_MEETING_SECRET_ID` + `TENCENT_MEETING_SECRET_KEY`（推荐）
- 旧变量：`TENCENT_MEETING_SECRET`（向后兼容，同时充当 SECRET_ID 与 SECRET_KEY，建议迁移）

**判定口径**：`APP_ID` 与 `SDK_ID` 必须齐全，密钥按上述任一方案齐全即通过——与 `tm_meeting.load_credentials()` 严格一致，避免能力矩阵误报"就绪"却建会失败。

仅 Phase 2 路径 A（自动建会）需要。缺失时降级为路径 B（HR 手动提供会议号/链接）。

等价探测块（兜底）：

```
!`python3 -c "import os; g=os.environ.get; base=g('TENCENT_MEETING_APP_ID') and g('TENCENT_MEETING_SDK_ID'); sec=(g('TENCENT_MEETING_SECRET_ID') and g('TENCENT_MEETING_SECRET_KEY')) or g('TENCENT_MEETING_SECRET'); print('TM_API_OK' if (base and sec) else 'TM_API_NEEDED')" 2>/dev/null || echo "TM_API_NEEDED"`
```

腾讯会议 API 不使用腾讯云 TC3 签名，用自有鉴权头，详见 `tencent-meeting-api.md`。

### 1.4 腾讯云 ASR（tencent_asr）

需 `TENCENTCLOUD_SECRETID` + `TENCENTCLOUD_SECRETKEY` + `TENCENT_ASR_APPID` 三项齐全。

仅 Phase 4 主路径（实时转录）需要。缺失时降级为面试官手动录入。

等价探测块（兜底）：

```
!`python3 -c "import os; ok=all(os.environ.get(k) for k in ['TENCENTCLOUD_SECRETID','TENCENTCLOUD_SECRETKEY','TENCENT_ASR_APPID']); print('TENCENT_ASR_OK' if ok else 'TENCENT_ASR_NEEDED')" 2>/dev/null || echo "TENCENT_ASR_NEEDED"`
```

## 2. 能力矩阵与阶段路径

| Phase | 主路径依赖 | 降级路径（依赖缺失时） |
|---|---|---|
| P0 简历筛选 | 无外部依赖 | JD 为空时技能/领域维度给中性分 60；PDF 简历需先转文本 |
| P1 日历安排 | 无外部依赖 | HR 手动输入全部信息；缺项逐项追问 |
| P2 通知预定 | `email` + 腾讯会议入口 | 无邮件 → 生成通知正文存文件提示手动发；无 API → 路径 B 手动会议号/链接 |
| P3 题目生成 | 无外部依赖（题库为可选加速） | 题库文件不存在 → 纯生成，不阻塞 |
| P4 实时评估 | `tencent_asr` + `py_deps` + 合规确认 | 无 ASR 或未合规 → 面试官手动录入回答要点 |
| P5 分析报告 | `py_deps`(docx) + `scoring.json` | 无 docx → 仅 markdown；无 `py_extras` → 仅 Word/MD；无 scoring → 提示先完成 Phase 4 |
| P6 结果通知 | `email` | 无邮件 → 生成通知正文存文件提示手动发 |
| 跨阶段 对比 | `py_deps`(openpyxl) | 无 openpyxl → 跳过 Excel，JSON/MD 正常 |

**核心原则**：能力矩阵只在 Step 1 探测一次，写入 `interview-state.json.capabilities`，后续阶段读取，不重复探测。

## 3. 按平台安装命令

### Python 依赖

```bash
# Linux/macOS
pip3 install python-docx openpyxl

# 可选（多格式导出 PDF/PPT）
pip3 install reportlab python-pptx

# Windows (Git Bash)
py -m pip install python-docx openpyxl reportlab python-pptx
```

### 邮件凭证配置

各邮箱服务商配置表（IMAP 端口 993 SSL，SMTP 端口 465 SSL）：

| 邮箱 | IMAP_HOST | SMTP_HOST | 授权码获取 |
|---|---|---|---|
| QQ 邮箱 | imap.qq.com | smtp.qq.com | 设置->账户->开启IMAP/SMTP->生成授权码 |
| 163 邮箱 | imap.163.com | smtp.163.com | 设置->POP3/SMTP/IMAP->开启->设置客户端授权密码 |
| Gmail | imap.gmail.com | smtp.gmail.com | 账户->应用专用密码（需两步验证） |
| Outlook | outlook.office365.com | smtp-mail.outlook.com | 账户安全->应用密码（SMTP 用 587 STARTTLS） |
| 腾讯企业邮 | imap.exmail.qq.com | smtp.exmail.qq.com | 管理后台->客户端专用密码 |
| 阿里企业邮 | imap.qiye.aliyun.com | smtp.qiye.aliyun.com | 管理后台->客户端专用密码 |

配置方式（按平台）：

```bash
# Linux/macOS (写入 ~/.bashrc 或 ~/.zshrc)
export EMAIL_IMAP_HOST="imap.qq.com"
export EMAIL_SMTP_HOST="smtp.qq.com"
export EMAIL_USER="hr@company.com"
export EMAIL_PASSWORD="授权码"

# Windows (PowerShell, 永久设置)
[Environment]::SetEnvironmentVariable("EMAIL_IMAP_HOST","imap.qq.com","User")
[Environment]::SetEnvironmentVariable("EMAIL_SMTP_HOST","smtp.qq.com","User")
[Environment]::SetEnvironmentVariable("EMAIL_USER","hr@company.com","User")
[Environment]::SetEnvironmentVariable("EMAIL_PASSWORD","授权码","User")
# 设置后重启终端生效
```

### 腾讯会议 REST API 凭证（可选）

需腾讯会议企业版，在[腾讯会议管理后台](https://meeting.tencent.com/)申请企业版 API 接入：

- `TENCENT_MEETING_APP_ID`：企业 ID
- `TENCENT_MEETING_SDK_ID`：应用 SdkId
- `TENCENT_MEETING_SECRET_ID` / `TENCENT_MEETING_SECRET_KEY`：签名密钥对（旧变量 `TENCENT_MEETING_SECRET` 向后兼容，同时充当两者，建议迁移）

申请门槛较高，缺失时默认走路径 B（手动会议号），不影响主流程。

### 腾讯云 ASR 凭证（可选）

在[腾讯云控制台](https://console.cloud.tencent.com/)开通语音识别 ASR：

- `TENCENTCLOUD_SECRETID` / `TENCENTCLOUD_SECRETKEY`：API 密钥（访问管理->API密钥管理）
- `TENCENT_ASR_APPID`：ASR 应用 ID（语音识别控制台）

缺失时降级为面试官手动录入，不影响主流程。

## 4. 降级决策树（完整）

```
START
 ├─ py_deps 缺失?
 │   ├─ 是 -> 提示安装命令; Phase 5 Word 报告降级为仅 markdown;
 │   │        跨阶段对比表跳过 Excel; 其余阶段不阻塞
 │   └─ 否 -> 继续
 ├─ py_extras 缺失?
 │   ├─ 是 -> Phase 5 多格式导出仅 Word/MD; PDF/PPT 跳过
 │   └─ 否 -> 继续
 ├─ email 缺失?
 │   ├─ 是 -> 提示配置三变量; Phase 2/5/6 降级为"生成正文存文件,提示手动发送"
 │   └─ 否 -> 邮件渠道可用
 ├─ tm_api 缺失?
 │   ├─ 是 -> Phase 2 走路径 B(手动会议号/链接); 提示若需自动建会可配置 API 凭证
 │   └─ 否 -> Phase 2 走路径 A(API自动建会)
 └─ tencent_asr 缺失?
     ├─ 是 -> Phase 4 走降级路径(面试官手动录入); 提示若需实时转录可配置 ASR 凭证
     └─ 否 -> Phase 4 走主路径(实时转录), 但仍需合规确认
```

## 5. 凭证缺失时的引导话术

### 邮件缺失（影响最大，Phase 2/5/6 都需要）

> 检测到邮件凭证未配置。面试通知、报告发送、结果通知都需要邮件能力。
> 请配置三个环境变量：EMAIL_SMTP_HOST / EMAIL_USER / EMAIL_PASSWORD（如需收信再配 EMAIL_IMAP_HOST）。
> 各邮箱授权码获取方式见 references/detection.md 第 3 节。
> 配置前可继续 Phase 0/1/3/4，但对外发送阶段会降级为"生成正文存文件，提示手动发送"。

### 腾讯会议 API 缺失（影响小，有路径 B 兜底）

> 检测到腾讯会议企业版 API 凭证未配置。面试会议预定将走手动路径：请提供腾讯会议号（如 123-456-789）或入会链接。
> 若需自动建会，可申请腾讯会议企业版并配置 TENCENT_MEETING_APP_ID / SDK_ID / SECRET_ID / SECRET_KEY。

### 腾讯云 ASR 缺失（影响小，有手动录入兜底）

> 检测到腾讯云 ASR 凭证未配置。面试评估将走手动路径：面试官在每题后录入候选人回答要点，agent 据此打分。
> 若需实时转录自动评分，可开通腾讯云 ASR 并配置 TENCENTCLOUD_SECRETID / SECRETKEY / TENCENT_ASR_APPID，并确保已征得候选人录音同意。

### 可选导出依赖缺失（仅影响格式，不阻塞流程）

> 检测到可选导出依赖未安装。Phase 5 报告仍会生成 Word/Markdown，仅 PDF/PPT 格式不可用。
> 需要多格式导出请安装：pip install reportlab python-pptx

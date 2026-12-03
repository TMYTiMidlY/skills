# <a id="antigravity-cli"></a>Antigravity CLI 访问限制、调用边界与申诉排查

> 2026-11 实测；Linux 环境，Antigravity CLI（`agy`）`1.5.18`–`1.5.20`。本文使用匿名占位符：默认实例记为 `<default-instance>`（`~/.gemini`），受影响实例记为 `<affected-instance>`，另一备用实例记为 `<ineligible-instance>`（二者通过 `--gemini_dir` 指向 `~/.agy-homes/<instance>/.gemini`），对应 Google 账号分别记为 `<default-account>`、`<affected-account>` 与 `<ineligible-account>`，会话标识与错误标识分别记为 `<conversation-id>`、`<error-id>` 与 `<trace-id>`。`--gemini_dir` 目录布局、历史软链与 D-Bus keyring 隔离机制见 `harness` skill。

## <a id="post-auth-403-and-error-id"></a>认证后 HTTP 403 的分型与 Error ID 取证

### <a id="symptom-and-shared-dir-attribution"></a>权限拒绝现象与共享目录归属排查

同一 Linux 用户下配置了多个 `--gemini_dir` 实例：各实例独立保存 `antigravity-cli/antigravity-oauth-token` 与 `antigravity-cli/log/`，并将 `conversations/`、`brain/`、`conversation_summaries.db` 与 `history.jsonl` 软链到默认目录 `~/.gemini/antigravity-cli/` 以共享历史会话。排查期间先后出现一组容易混淆的现象：

- 在主力实例 `<affected-instance>` 中输入普通提示词（如 `hello`），请求返回 HTTP `403`（非交互 `-p` 退出码 `3`），终端提示 `This service has been disabled in this account for violation of Terms of Service` 并附带一串完整 `Error ID`，而交互界面横幅仍显示 `Google AI Ultra` 套餐标识。
- 切换到备用实例 `<ineligible-instance>` 测试同样返回 HTTP `403`（非交互 `-p` 退出码 `1`）。排查初期凭印象以为该备用实例只是尚未完成首次 OAuth 登录。
- 回头在实例私有的 `antigravity-cli/log/cli-*.log` 中检索终端上那串 `Error ID` 时全部落空——文本日志只记录了 `HTTP 403` / `PERMISSION_DENIED` 与摘要文案，未落盘完整 `<error-id>`；而共享 `conversations/`、`conversation_summaries.db`（其 `source` 列为空）与 `history.jsonl` 混放所有实例的记录且无账号字段，单凭共享目录的文件修改时间或提示词文本无法还原某次报错属于哪个 Google 账号。

### <a id="private-log-to-sqlite-chain"></a>实例私有日志与共享会话数据库的关联取证

定位多实例共享布局下的具体报错，按“私有日志确认身份与阶段 → 会话 ID 关联共享库”的只读顺序推进：

1. **在实例私有日志确认 OAuth 认证状态与实际邮箱**：读取对应实例目录 `~/.agy-homes/<instance>/.gemini/antigravity-cli/log/cli-*.log`，检查 `server_oauth.go` 输出的 `applyAuthResult: <email> authMethod=consumer` 与 `OAuth: authenticated successfully as <email>`。日志文件名的时间戳仅代表进程启动时刻；跨日存活的进程会继续向同一文件追加记录，排查具体事件时按日志行首的 `MMdd HH:MM:SS` 时间归属。
2. **区分失败发生阶段并提取 `<conversation-id>`**：若认证通过后已创建会话并进入生成请求，同份私有日志的 `session.go`（如 `Print mode: conversation=<conversation-id>, sending message`）或 `latency_breakdown.go` 会记录本次绑定的 36 位 UUID `<conversation-id>`；若请求在会话创建前即被准入层拒绝，私有日志会直接输出对应的 `PERMISSION_DENIED` 原因，此时共享 `conversations/` 下无对应 `.db` 文件。
3. **以只读不可变 URI 打开目标会话库**：拿到明确的 `<conversation-id>` 后，使用 SQLite 的 `?mode=ro&immutable=1` 参数只读读取 `~/.gemini/antigravity-cli/conversations/<conversation-id>.db`，避免在排查期间创建或改写 `-wal` / `-shm` 共享内存文件、干扰仍在运行的客户端进程。

### <a id="protobuf-step-payload-extraction"></a>SQLite 错误步骤的 Protobuf 解析与正则边界

在已落盘会话的 `<conversation-id>.db` 中，完整 `<error-id>` 保存在 `steps` 表错误步骤（如单轮探测的 `idx = 1`）的 `step_payload` 二进制列内。`step_payload` 采用 Protobuf wire format 编码，读取该字段时须按 length-delimited（`wire_type = 2`）的长度前缀逐层切片，再提取目标字符串：

```python
from pathlib import Path
import sqlite3


def read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    for shift in range(0, 70, 7):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if b < 0x80:
            return val, pos
    raise ValueError("varint too long")


def get_bytes_at_path(buf: bytes, target_path: tuple[int, ...]) -> list[bytes]:
    found: list[bytes] = []
    pos = 0
    try:
        while pos < len(buf):
            key, pos = read_varint(buf, pos)
            tag, wire = key >> 3, key & 7
            if tag == 0:
                break
            if wire == 2:
                length, pos = read_varint(buf, pos)
                chunk = buf[pos : pos + length]
                pos += length
                if len(chunk) != length:
                    break
                if (tag,) == target_path:
                    found.append(chunk)
                elif target_path and tag == target_path[0]:
                    found.extend(get_bytes_at_path(chunk, target_path[1:]))
            elif wire == 0:
                _, pos = read_varint(buf, pos)
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                break
    except (ValueError, IndexError):
        pass
    return found


db_path = Path.home() / ".gemini/antigravity-cli/conversations/<conversation-id>.db"
conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)
for idx, payload in conn.execute("SELECT idx, step_payload FROM steps WHERE step_payload IS NOT NULL"):
    data = bytes(payload)
    if b"violation of Terms of Service" in data:
        for raw_id in get_bytes_at_path(data, (24, 3, 6)):
            print(f"step={idx} len={len(raw_id)} error_id={raw_id.decode('utf-8')}")
```

直接对整块二进制 `step_payload` 裸跑字节正则 `rb"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}-\d+"` 会提取出尾部多带一位 `8` 的假 ID（把真实的 `-1` 误拼成 `-18`）：在 `1.5.18` 与 `1.5.20` 的实测样本中，`<error-id>` 位于嵌套路径 `24 → 3 → 6`（38 字节，形如 `<uuid>-1`），而父消息 `3` 中紧随字段 `6` 之后的是字段 `7`（varint，`wire_type = 0`），其 Protobuf tag 字节恰好为 `(7 << 3) | 0 = 56 = 0x38`，对应 ASCII 字符 `'8'`。忽略字段长度前缀的贪婪 `\d+` 会跨过字段边界把下一个字段的 tag 字节吞入后缀。

> 版本与字段边界：`24 → 3 → 6` 路径经 Linux 版 `agy 1.5.18` 与 `1.5.20` 实测复核；后续客户端升级若调整内部消息字段号，可遍历各 `wire_type = 2` 切片并在**单个定长切片内部**做全串匹配（`fullmatch`），同样可避免跨字段误吞相邻 tag 字节。同一 `step_payload` 中另含网关/后端链路追踪标识 `TraceID`（`0x...` 或 `Trace-Id` 头），排查记录时将 `<conversation-id>`、`<error-id>` 与 `<trace-id>` 分列保存。

### <a id="post-auth-403-classification"></a>生成阶段服务停用与准入资格拒绝的区分

按上述链路逐一核对各实例后，表面同为认证后 HTTP `403` 的故障可明确分型，且与账号订阅状态各自独立：

| 对比维度 | 生成阶段服务停用（`<affected-instance>`） | 准入层资格拒绝（`<ineligible-instance>`） |
| --- | --- | --- |
| 私有日志 OAuth 阶段 | `server_oauth.go` 记录 `<affected-account>` 认证成功 | `server_oauth.go` 记录 `<ineligible-account>` 认证成功（排除“未登录”假设） |
| 失败位置与退出码 | 已建立 `<conversation-id>`，调用 `streamGenerateContent` 时返回 `403 PERMISSION_DENIED`；`-p` 退出码 `3` | 会话创建前即返回 `403 PERMISSION_DENIED`；`-p` 退出码 `1`，无会话 `.db` |
| 核心报错原文 | `This service has been disabled in this account for violation of Terms of Service` | `Your account is not eligible for Antigravity` |
| 本地完整 `<error-id>` | 存于共享 `conversations/<conversation-id>.db` 的 `steps.step_payload` | 无会话库记录，保留私有 `cli-*.log` 对应行号与阶段信息即可 |
| 实际含义与后续动作 | 单项开发者工具访问受限，按[申诉流程](#appeal-submission-and-verification-cadence)用受影响账号提交复核 | 账号地区、年龄验证或账户类型未通过准入，按官方个人账号资格说明逐项核验 |

核对订阅与模型可用性时，还需结合客户端实现避开两类假象：

- **客户端套餐横幅与账单状态相互独立**：生成阶段触发 ToS `403` 属于产品层面的访问限制，已登录状态、`agy models` 列表或终端缓存的 `Google AI Ultra` 横幅均可能同时存在；确认付费订阅是否仍在有效期内，须使用同一账号登录 [Google One 设置页](https://one.google.com/settings)独立核查（仅当 Google 登录页本身提示整个 Google 账号被停用时，才走 Google Account 级别的申诉流程）。
- **日志中的套餐字样与免费档探针边界**：`cli-*.log` 中带 `input_loop.go` 前缀的 `Google AI Pro` 等字样记录的是终端用户输入文本，服务端认证信息以 `server_oauth.go` 为准；而使用 `<default-instance>` 测通 `gemini-3.8-flash-high` 等基础模型短请求（返回 `PONG`），仅证明当前具备免费档也包含的基础模型访问权，确认 `Plus`、`Pro` 或 `Ultra` 付费额度仍须对照 Google One 页面或客户端配额面板。

> 来源与实测条件：生成阶段执行访问限制的机制说明见官方仓库维护者在 [`antigravity-cli#1532`](https://github.com/google-antigravity/antigravity-cli/issues/1532#issuecomment-6840066967) 的回复；个人账号准入条件见 [Antigravity 官方 FAQ](https://antigravity.google/docs/faq#why-cant-i-sign-in-with-my-personal-google-account)；免费档与付费档的模型及周额度范围见 [Antigravity Plans](https://antigravity.google/docs/plans)、[Google AI Ultra 权益说明](https://support.google.com/googleone/answer/16476748)与 [Google 账号停用帮助](https://support.google.com/accounts/answer/40695)（以上在线文档均于 2026-11 核对）。

## <a id="background-refresh-and-consumer-wrapper-boundary"></a>驻留进程与历史调用取证

### <a id="print-mode-and-rate-limit-audit"></a>非交互调用频次与限流日志的核对口径

本案没有搭建 OAuth 逆向反代。调查时按启动入口和服务端响应核对各实例的实际调用频次。日志里的 `429` 也可能来自会话 UUID、毫秒级耗时、监控数值或用户提示词正文。配置中曾写入的路径须与真实执行记录交叉核实。

可靠核查应联合以下四类证据交叉对账：

1. **按启动入口分类计数**：在各实例 `log/cli-*.log` 中，以 `printmode.go` 的 `Print mode: starting` 计一次非交互启动（同一次启动内的静默授权、HTTP 重试与退出清理归属同一次运行），以 `Starting CLI program` 或 `input_loop.go` 计交互式 TUI 启动；单独排查 `agy models` 等不走上述两条路径的子命令调用。
2. **精确匹配服务端限流错误**：筛查配额耗尽时匹配实际的生成流 `RESOURCE_EXHAUSTED` 与订阅额度上限响应，区分内部辅助请求的 `context deadline exceeded` 与外层 `--print-timeout` 超时。
3. **关联共享会话步骤与外部宿主执行回执**：将每次 `Print mode: starting` 记录的 `<conversation-id>` 与共享 `conversations/<id>.db` 的完成步骤、外部编程智能体的命令执行记录及退出码逐条对齐；同时剔除未发往服务端的本地参数校验失败（例如模型名已带档位后缀 `*-high` 时又叠加传入 `--effort=low`，CLI 在本地参数检查阶段即报错退出，未产生生成请求）。
4. **单列日志轮转与临时目录缺口**：`conversations/` 每次启动仅保留最近 500 个 `.db` 文件，较早轮转清理的 `cli-*.log` 以及在只读临时命名空间（如 `bwrap` 内存挂载）内运行的诊断探针不会留在常规实例日志目录中，统计历史总量时应将留存样本与已轮转缺口分开陈述。

> 本案实测对账结果：在留存的 81 份 `cli-*.log` 启动样本中，交互式 TUI 占 `56/81`（`69.1%`），非交互 `-p` 占 `21/81`，其中多半（14 次）集中在同一午间约 10 分钟的文稿审阅重试与多入口同秒并行诊断窗口；留存记录中确有交互会话触发额度 `429` 及单次 `-p` 超时后切往备用实例的实跑记录，未见由 `-p` 模型 `429` 自动驱动全部备用实例依次轮换的完整证据链。本地取证可坐实跨宿主封装与跨账号尝试曾经发生，Google 服务端触发限制的具体风控判定信号则无法仅凭客户端日志反推。

### <a id="consumer-plan-wrapper-and-rotation-policy"></a>调查时的套餐说明

2026-11 调查时，FAQ 允许单账号直接调用官方 CLI 执行个人脚本或 CI，并使用原交互套餐的额度。彼时的 FAQ 对第三方封装和消费级权益自动轮换设有限制，范围包括直接调用官方二进制、未导出 OAuth 凭据的情形。现行接入说明及 Developer API、Vertex AI 等鉴权入口见 `harness` skill 的 Antigravity 参考。

> 政策出处：消费级计划对非交互模式、第三方智能体封装与自动账号轮换的边界见 [Antigravity 官方 FAQ](https://antigravity.google/docs/faq#can-i-use-antigravity-cli-headless-mode-in-third-party-coding-agents-or-automate-account-switching)（2026-11 核对）与 [Antigravity 附加服务条款](https://antigravity.google/terms)（2026-11 核对）；直接脚本调用的配额说明见官方仓库维护者在 [`antigravity-cli#1411`](https://github.com/google-antigravity/antigravity-cli/issues/1411#issuecomment-6681347816) 的答复，第三方智能体提示词/工具循环封装 `agy` 的定性见 [`antigravity-cli#1542`](https://github.com/google-antigravity/antigravity-cli/issues/1542#issuecomment-6941368658)。

### <a id="stale-pty-oauth-refresh"></a>驻留交互终端进程的后台 OAuth 刷新与清理

要确认受限账号在申诉等待期真正停止本机活动，除停止手动输入提示词外还须排查存量终端进程。通过进程表与 `/proc/<pid>/fd` 反查打开的日志文件描述符，可将每个跨日驻留的终端窗格进程精确绑定回所属的 `--gemini_dir` 实例：

```bash
for pid in $(pgrep -x agy); do
  ps -p "$pid" -o pid=,lstart=,tty=,stat=,args=
  ls -l "/proc/$pid/fd" 2>/dev/null | grep 'antigravity-cli/log/cli-'
done
```

对本机存量进程执行只读核查发现两类典型的后台持续活动：

- **按小时静默刷新凭据**：一个十余天前在旧终端窗格启动后未关闭的 `<affected-instance>` 交互进程，在连续多日零用户输入的情况下，仍按整点间隔每小时向 Google 认证端点成功刷新一次 OAuth token（对应 `cli-*.log` 每日稳定新增 24 条成功刷新记录），并持续更新凭据文件的 `mtime`。
- **凭据缓存失效后的高频重试**：另一个跨日未关的同实例旧进程未完成有效刷新，其持有的日志文件每日持续追加约 1,970–2,000 行 `cache.go:157` 失败重试记录。

在准备提交申诉或进入静默观察期前，应先用上述命令定位受限账号名下的全部驻留 `agy` 进程，由操作者在对应终端保存所需上下文后正常退出进程，并同步在 [Google 账号第三方应用与服务页](https://myaccount.google.com/permissions)核查、撤销不再使用或来源不明的外部授权连接。

> 风险边界：现有本地证据虽不能单独证明官方客户端正常的每小时 OAuth 刷新会延长申诉复核或直接触发封禁，但残留连接会打破“申诉期间完全静默”的预期；公开社区已有账号在申诉解封数日内因后台仍挂着残留 OAuth 进程而再次被停用的自报案例（见[开发者论坛 #198514](https://discuss.ai.google.dev/t/198514/1) 与 [Hacker News 讨论](https://news.ycombinator.com/item?id=50474230)），而官方申诉表单已明确告知解封后再次违规将导致永久封禁（permanent suspension）。

### <a id="acp-oauth-refresh-and-resume"></a>ACP 会话的 OAuth 刷新与恢复

Linux 上实测 `agy 1.5.22` 的长驻 ACP 会话反复回复 `⚠ Authentication expired. Please log back in.`。同机新开的同账号进程读到共享 keyring 的可用凭据并正常生成，旧 ACP 仍沿用启动时加载的登录态，没有热重载外部写回。在 Orca `v1.4.283`，生成期告警可作为普通回复落盘且 `lastTurn.outcome` 仍为 `success`。周期投递或手动重试会推迟空闲回收。 [Orca 通知处理](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/acp-dialects/antigravity-dialect.ts#L258-L273) · [空闲回收](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/termination/structured-agent-session-idle-sweep.ts#L165-L197)

1. **对齐进程与日志。** 用 `/proc/<pid>/fd` 定位驻留 TUI 的 `cli-*.log` 和 ACP 的 `acp-server-*.log`。同秒启动的进程可能共写同一 inode，此时核对 `/proc/<pid>/fdinfo/<fd>` 的独立偏移、打开标志与连续刷新行所在的字节区间。
2. **核对共享登录。** 用 Secret Service `SearchItems` 匹配 `service=gemini`、`username=antigravity`，只读条目的 `Modified` 属性。将其与 `browser.go` 刷新成功的时间及纳秒级到期值、新进程 `keyring.go` 读取的到期值交叉核对，可追溯哪次刷新写入了共享条目。日志中的 `browser.go` `invalid_grant` 是 OAuth 交换拒绝，`cache.go` 则记录后台缓存刷新或重试。

   > 归因边界：Google 拒绝刷新授权的远端原因需要服务端证据。单凭这些日志无法确认是否发生了 refresh token 轮换或撤销。

3. **核对地区拒绝。** 带地区文案的应用 HTTP `403` 需核对失败请求的目的域、实际代理策略链和出口。固定节点的同一公网 IP 实测可被 Google 判为受限地区，Cloudflare 同时给出另一地区。用同一出口的 Google 匿名页面做地理对照，再结合策略链判断是否发生切组。

新进程已能生成时，恢复范围可限于单个旧 ACP 子进程。优先由宿主回收空闲子进程。需要定点处理时，获授权后再次核对会话租约、PID 与启动时间，确认没有在途回合、待投递消息或未结派发，再向该子进程发送 `SIGTERM`。待宿主记录退出并清理租约后，在原会话触发 `session/resume`，核对原 provider conversation ID 和真实模型正文，并在下一次预期续期窗口核对刷新成功、更新后的到期值及跨点后的生成。保存工作后正常退出闲置的跨日 TUI，可减少共享 keyring 的并发刷新与写入。 [Orca 的空闲子进程回收](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/accounts/antigravity-chat-backend.ts#L124-L146) · [原会话恢复握手](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/start/acp-structured-handshake.ts#L115-L156)

## <a id="family-quota-and-appeal-workflow"></a>家庭组共享配额与确认式申诉流程

### <a id="family-group-shared-quota-and-membership"></a>家庭组配额池共享机制与退组取舍

在通过 Google 家庭组共享 `Google AI Ultra` 权益的场景下，若曾观察到单日可用配额骤降过半，随后又遭遇 ToS `403` 停用，容易把两件事串联为“同组其他成员异常消耗连带触发封禁”，进而考虑立刻退出或解散家庭组自救。核对官方规则与公开实证案例可厘清配额池与账号风控的关系：

- **家庭组共享同一产品配额池**：[Google One 家庭共享官方文档](https://support.google.com/googleone/answer/9004015)（2026-11 核对）明确点名 Antigravity 与 Flow 的使用限额由整个家庭组共享（`usage limits are shared by the entire family group`）。组内任一成员运行高消耗任务都会直接拉低其他成员界面可见的剩余比例；因此单日余额大幅下降本身与共享配额池的正常机制一致，不能单凭余额变化推定账号被盗用或确认封禁归因。
- **同组账号的受限与恢复结果可分化**：公开社区既存在同组四名成员（含自述从未使用过 CLI 的家庭组管理员）同时受限的报告（[开发者论坛 #203170](https://discuss.ai.google.dev/t/203170/1)），也存在同一 Ultra 家庭组内普通成员申诉后已恢复访问、而移除成员后的管理员本人仍处于停用状态的分化样本（[开发者论坛 #205895](https://discuss.ai.google.dev/t/205895/1)）。
- **退组不清个人 ToS 标记且伴随换组冷却代价**：没有任何官方文档表明退出或解散家庭组能够清除个人 Google 账号上的产品 ToS 限制；相反，普通成员退组会立即失去共享的 Ultra 配额、云端存储与 Google One 专家支持入口，且改加其他家庭组通常受 [Google 家庭组 12 个月换组规则](https://support.google.com/families/answer/6317858)限制（管理员侧规则见[管理家庭组说明](https://support.google.com/families/answer/6286986)，均于 2026-11 核对）。

| 处置选项 | 可预期影响 | 适用条件与取舍 |
| --- | --- | --- |
| 维持当前家庭组状态并提交个人申诉 | 保留来自家庭组的会员权益与账单/权益核查入口，产品访问待申诉复核恢复 | **常规默认选择**；等待申诉期间无需为“测试解封”改动家庭组关系 |
| 退出共享或由管理员调整成员 | 普通成员立即失去组内共享 Ultra 配额与专家支持，后续换组受 12 个月冷却约束 | 仅在已明确决定终止权益共享，或核实存在合规风险时采用 |
| 独立执行个人账号安全检查 | 家庭共享本身不会向同组成员暴露个人密码或 OAuth 令牌；清理未知会话不影响家庭组席位 | 怀疑存在未授权登录时，直接在受影响账号执行 [Google 账号安全检查](https://myaccount.google.com/security-checkup) |

> 归因边界：社区另有用户“先解散家庭组、再提交申诉，66 小时后恢复”的回报（[开发者论坛 #202508](https://discuss.ai.google.dev/t/202508/2)），因退组与申诉同时发生，无法将该次恢复归因于退组动作；核查时应将[家庭组页面](https://g.co/YourFamily)中的组管理员、Google One 付款持有人与实际受限的个人邮箱分开核对。

### <a id="appeal-form-structure-and-channels"></a>官方申诉表单结构与外部支持渠道边界

通过无登录态 HTTPS GET 检查官方申诉短链 [`forms.gle/hGzM9MEUv2azZsrb9`](https://forms.gle/hGzM9MEUv2azZsrb9) 跳转后的[公开 Google Forms 页面](https://docs.google.com/forms/d/e/1FAIpQLScOJWibQ_-hYuVv63kJTgEqlgAaOwRLGFTbXm-QY1gz8U0CGA/viewform)（页尾标注 `This form was created inside of Google.com.`，表单题名 *Appeal Form — Terms of Service suspension for Antigravity, Gemini CLI, and Gemini Code Assist*）：页面内嵌的 `FB_PUBLIC_LOAD_DATA_` 数据结构显示，该表单**没有任何自由文本说明框、`Error ID` 输入栏或截图附件位**，仅由两项组成：

1. **已验证邮箱收集勾选框**：`Record my email address with my response`（由当前浏览器登录的 Google 账号会话带入验证邮箱，无手填邮箱输入框，机制见 [Google Forms 收集验证邮箱说明](https://support.google.com/docs/answer/139706)）。
2. **唯一必填政策确认单选题**：要求确认已知悉“使用第三方软件、工具或服务（如 Claude Code、OpenCode、OpenClaw）接入 Antigravity / Gemini CLI 登录态”及“转售 AI 开发者工具服务”违反政策、且解封后再次违规将导致永久停用，唯一可选项为 `Yes, I understand`。

表单静态预置的提交后网页提示为 `Thanks. We will review your submission within 24 - 72 hours.`。对照官方仓库协作者说明与公开渠道实测，各外部渠道的实际作用边界如下：

| 渠道 | 实测与公开核查表现 | 可靠用途 |
| --- | --- | --- |
| [官方确认式申诉表单](https://forms.gle/hGzM9MEUv2azZsrb9) | 官方 CLI 仓库协作者在 [`antigravity-cli#1597`](https://github.com/google-antigravity/antigravity-cli/issues/1597#issuecomment-6938924607) 说明个人账号只需提交一次，后台自动/批量处理（常见约 48–72 小时），**通常不发提交回执邮件，也不发解封结果邮件，获批后静默恢复访问** | 个人账号恢复 Antigravity / Gemini CLI 访问的唯一标准队列入口 |
| [Google AI 开发者论坛 Antigravity 分类](https://discuss.ai.google.dev/c/antigravity/64) | 抽样核查约一周内新建的 780 个主题（[分类 JSON 接口](https://discuss.ai.google.dev/c/antigravity/64/l/latest.json)），90 个标题命中停用/ToS 关键词（占比 `11.5%`）；回读全部可见回复，10 条带 `staff/admin/moderator` 标记的记录均为系统或版务操作，**零例通过公开张贴 `Error ID` 获得人工结案**（指引见[论坛说明 #201863](https://discuss.ai.google.dev/t/201863/3)） | 仅用于排查表单无法打开或账号登录态异常等通用问题；公开贴 `Error ID` 不进入复核队列 |
| [Google One 人工支持](https://one.google.com/support) | [官方支持范围](https://support.google.com/googleone/answer/17311711)覆盖会员方案、账单、家庭共享与存储；多起实测反馈表明客服无权手动复核或解除开发者工具的 ToS 限制（见 [`gemini-cli#29576`](https://github.com/google-gemini/gemini-cli/issues/29576)） | 并行核实当前邮箱的 Ultra/Pro 权益来源、有效期与账单状态，保存 Case ID 备查 |
| 官方 GitHub Issues（[`#1532`](https://github.com/google-antigravity/antigravity-cli/issues/1532#issuecomment-6840066967)、[`#1597`](https://github.com/google-antigravity/antigravity-cli/issues/1597#issuecomment-6938924607)） | 个人账号停用求助单统一由协作者指引回上述表单后关闭，在 Issue 中粘贴 `<error-id>` 不会进入后台复核流 | 仅用于报告客户端自身的产品功能缺陷；本地提取的 `<error-id>` 留待官方私密补件渠道明确索取时再提供 |

> 恢复耗时与样本边界：上述表单最早由社区与官方人员在[论坛主题 #200732](https://discuss.ai.google.dev/t/200732/2) 等讨论中集中引流。公开自报的恢复耗时离散分布在约 20 小时（[Reddit 自报](https://www.reddit.com/r/google_antigravity/comments/1y0rl5y/google_one_support_told_me_to_hope_for_the_best/19swtt74tjkf9/)）、48 小时无邮件静默恢复（[开发者论坛 #201288](https://discuss.ai.google.dev/t/201288/4)）、三天（[`opencode-agy-auth#223`](https://github.com/anthonyhaussman/opencode-agy-auth/issues/223#issuecomment-7033683030)，另见 [`antigravity-auth#74`](https://github.com/cortexkit/antigravity-auth/issues/74#issuecomment-6898808866)）及 Gemini CLI 约四天（[开发者论坛 #205632](https://discuss.ai.google.dev/t/205632/1)），同时存在提交同一表单超过 72 小时仍未恢复的公开案例（[开发者论坛 #200079](https://discuss.ai.google.dev/t/200079/1)；本案在首次记录 ToS `403` 约 82 小时后的单次复测中亦仍为 `403`）。早期曾有官方集中批次解封公告（见 [2026-02 Gemini CLI 公告](https://github.com/google-gemini/gemini-cli/discussions/20632)与 [2026-03 论坛批次说明](https://discuss.ai.google.dev/t/131424/1)），也有个别用户自报收到早期回执（[`antigravity-cli#927`](https://github.com/google-antigravity/antigravity-cli/issues/927)）或叠加私信 DevRel 后恢复（[`oh-my-pi#19222`](https://github.com/can1357/oh-my-pi/issues/19222#issuecomment-7032048967)），但公开数据缺乏总提交分母，无法据此推算整体解封率，也不构成保证时限。

### <a id="appeal-submission-and-verification-cadence"></a>受影响账号申诉提交与低频复测流程

确认故障属于生成阶段 ToS `403` 后，由账号持有人按以下顺序完成本地清理、单次申诉与低频验收：

1. **清理本机残留进程并核查账号授权**
   - 运行[驻留进程核查命令](#stale-pty-oauth-refresh)，确认 `<affected-instance>` 名下所有跨日未关的 `agy` 终端进程已在保存工作后干净退出，消除每小时后台 OAuth 刷新与失败重试。
   - 在 [Google 账号权限管理页](https://myaccount.google.com/permissions)移除未授权的第三方连接。
2. **使用受影响 Google 账号手动提交一次申诉表单（浏览器人工操作，需账号持有人授权）**
   - 在已登录 `<affected-account>` 的常规浏览器配置中打开 [`forms.gle/hGzM9MEUv2azZsrb9`](https://forms.gle/hGzM9MEUv2azZsrb9)。
   - **账号核对停点**：若同一浏览器登录了多个 Google 账号，检查表单顶部账号栏显示的当前邮箱必须与 `<affected-account>` 完全一致；若显示为 `<default-account>` 或其他家庭成员邮箱，先点击切换账号再继续，避免将申诉记录到未受限账号名下。
   - 勾选 `Record my email address with my response`，在政策确认题选中 `Yes, I understand`，点击一次 `Submit`。
   - **预期结果**：页面跳转至 `Thanks. We will review your submission within 24 - 72 hours.`，由持有人截图保存确认页面与精确提交时间（含时区）；此后不再重复提交同一表单。
3. **间隔 72–96 小时后以官方客户端低频单次复测**
   - 等待窗口内避免编写轮询脚本高频试探。满 72–96 小时后，在符合地区可用性要求的常规网络环境下，保持真实 `$HOME` 直接运行一次最小官方 CLI 探针（关闭 `stdin`，显式限定 `--print-timeout`）：

     ```bash
     DBUS_SESSION_BUS_ADDRESS="unix:path=$HOME/.agy-homes/<affected-instance>/.gemini/agy-no-keyring-bus" \
       agy --gemini_dir="$HOME/.agy-homes/<affected-instance>/.gemini" \
       --disable-slash-commands --print-timeout 45s -p "hello" </dev/null
     ```

   - **结果判定与停点**：若命令以退出码 `0` 返回正常问候回复，表明后台已完成静默恢复，即可恢复原生交互或单账号合规使用；若仍以退出码 `3` 返回 `violation of Terms of Service`，可按[前文只读解析方法](#protobuf-step-payload-extraction)核对当次新生成的 `<error-id>` 留档，并立即停止连续重试，后续人工复查间隔保持在 24 小时以上。

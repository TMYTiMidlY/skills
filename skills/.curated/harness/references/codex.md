# Codex 运行时笔记

本篇介绍 Codex app-server 的运行形态、CLI 启动行为、进程管理、SDK 程序化调用与多账号登录态复用、终端显示与复制、桌面端 projectless 会话的目录与提示词、用量与额度统计、上下文配置、协作模式、内置生图工具、多账号目录与共享会话（原生目录直接初始化、cc-switch 及 Herdr／Ovis 窗格会话绑定），以及订阅登录凭据。图片生成和编辑的区别、遮罩、外部应用接入及 CLIProxyAPI 调用和并发处理见 [Codex 订阅生图接入](image-gen.md)。

按会话来源选择入口。已经持有 SDK 客户端或可连接对应后台时，使用 [SDK 与程序化调用](#programmatic-control)中的事件订阅、状态查询和[原生控制](#native-session-control)。观察由其他终端发起的会话时，使用 [CLI 会话旁路监控与恢复](#cli-session-monitoring)核对 rollout 和后台，再按会话状态选择队列投递或恢复。CLI 的控制命令也由 app-server 承接。

## <a id="app-server-lifecycle"></a>Codex app-server

app-server 是 Codex 的应用服务端组件，提供会话管理、认证、审批，以及模型和工具调用的组织能力。终端界面、IDE 等客户端通过它使用 Codex。它可以嵌入客户端进程，也可以作为独立进程运行；常驻后台只是其中一种运行形态。主机、容器、沙箱描述的是代码执行环境，和 app-server 的职责属于不同层面。

> 源码：[进程内客户端的接口设计](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/app-server-client/src/lib.rs#L293-L330)。进程内调用保留服务端的请求和事件模型，但不需要跨进程通信。

### <a id="app-server-routing"></a>普通启动的连接方式

交互式 `codex` 和 `codex resume` 都通过 app-server 使用会话。在 `0.165.0` 中，`daemon_auto_start` 默认启用：满足共享后台条件的普通本地启动，会创建或复用当前 `CODEX_HOME` 的原生 daemon。旧版“没有后台就嵌入运行”的行为不能直接外推到这个默认入口。

| 启动方式或条件 | 服务端在哪里 | 后续启动 |
|---|---|---|
| 普通本地 TUI，自动 daemon 开启且配置允许共享 | 原生管理器创建或复用独立 daemon | 同一账号目录的客户端复用它 |
| `--no-daemon` | 当前 CLI 进程内的 app-server | CLI 退出后该实例结束，下次重建 |
| 非白名单 `-c`，例如 `model_provider`，或 `--profile` 等排除条件，且没有显式远端 | 不走普通隐式共享路线，使用进程内服务 | 先核实际进程，不能仅凭机器已有 daemon 判断 |
| 显式 `--remote unix://` | 当前 `CODEX_HOME` 的默认控制端点 | 需先有后台；连接失败报错，不悄悄回落到嵌入模式 |
| `codex agents` | 连接共享后台的总览界面 | 本地无显式远端时会确保后台启动；不支持 `--no-daemon` |

> `0.165.0` 源码：[自动启动默认值](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/features/src/lib.rs#L1068-L1073)、[自动启动条件](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/startup_orchestration.rs#L548-L624)、[配置排除项](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/daemon_startup.rs#L61-L125)、[显式端点优先](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/lib.rs#L1056-L1092)、[agents 启动后台](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/cli/src/main.rs#L2536-L2553)。平台限制、显式 feature 设置和自定义 executor 也会影响路线，按实际版本核对。

`codex agents` 是客户端，不是模型请求的转发服务；共享模式由 daemon 承载会话并组织上游请求。一个后台可以管理多条会话，不为每条会话渲染一套 TUI。磁盘上的大量历史、已加载的空闲会话与同时执行的会话有不同资源成本，复用后台不构成并发量或内存容量保证。退出界面也不等于后台释放了所有会话，原生写锁边界见[会话监控与恢复](#cli-session-monitoring)。

进程内模式使用当前启动的 CLI 程序；连接独立服务时，会话由那个服务进程处理，服务继续使用自身的程序和启动环境。模型菜单也从实际连接的服务取得，所以更新 CLI 文件或重开终端，不一定刷新所用服务。`-m` 只选择模型，本身不表示创建新服务实例。

> 源码：[客户端取得模型目录](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/tui/src/app_server_session.rs#L574-L629)。`codex exec` 是另一条入口，所引实现使用进程内服务，不能由它的行为直接推断交互式启动的连接方式，见 [exec 启动入口](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/exec/src/lib.rs#L973-L979)。

### <a id="daemon-auth-cache"></a>共享 daemon 的登录态缓存与新会话登录向导排查

daemon 复用意味着**新会话的登录态来自后台的内存缓存，不是磁盘 `auth.json`**。后台在未登录状态下启动、随后另一个进程完成 `/login` 只写磁盘时，后台不会自动重载：此后每个连它的客户端都被报告「未登录」，新开 TUI 命中首跑登录向导；而 `codex login status` 只读本地文件、已在跑的会话自带进程内登录态——三者可以合法地互相矛盾。凭据本身可能完全健康。

> 🔬 2026-10-29 实测（多 home 布局：launcher 导出 `CODEX_HOME` + per-home daemon，`0.165.0`）：daemon 19:09 在尚无 `auth.json` 的 home 上启动；22:08 在另一个进程内完成 ChatGPT 登录并写盘（token 直连后端验证 200、`login status` 显示 Logged in、旧会话正常）；随后新开 TUI 全部跳登录向导。`codex-<name> app-server daemon restart` 让后台从磁盘重读凭据后，PTY 实测新 TUI 直接进主界面（模型与 weekly 额度正常渲染），向导消失。

- 判别「新会话问谁要登录态」：默认控制 socket 可连接即问 daemon（见上表共享行）；`login status` 只读文件。两者不一致时先怀疑后台缓存陈旧，不要急着怀疑凭据损坏或被轮换。
- 经验规则：凡在 daemon 存活期间做了 `/login`、`logout` 或手工替换 `auth.json`，随后 restart 对应 home 的后台；多 home 布局下每个 home 各有 daemon 与 socket，重启的必须是实际承载会话的那个。
- 认证内存缓存与「改磁盘登录材料不等于既有后台立即换号」的源码依据见[用量与额度](#usage-accounting)所引 AuthManager 缓存读取及外部身份重载链接。

> **排查视角陷阱**：从受限沙箱（容器、agent 工具沙箱）观测 daemon 会双重失真——进程表看不到宿主进程；home 内控制 socket 是指向 `/tmp` 的软链而沙箱 `/tmp` 独立，`daemon version` 报 ENOENT，制造「后台已死」的假象。结论必须回到实际宿主上下文（用户终端、完整 shell）复核。判断在跑 TUI 属于哪个 home 可查 `/proc/<pid>/environ` 的 `CODEX_HOME`（同用户也可能被 ptrace 策略拒绝，此时按启动命令行与启动时间对照 launcher 推断）。

### <a id="app-server-launch"></a>独立服务的启动方式

`codex app-server` 启动的是供程序调用的服务端，不会打开普通 Codex 的聊天界面。监听方式决定客户端如何连接，是否常驻则取决于进程由谁启动和管理。

| 命令 | 作用 |
|---|---|
| `codex app-server` | 在当前终端前台运行服务，默认通过标准输入输出交换协议消息，适合由其他程序启动并连接 |
| `codex app-server --listen unix://` | 前台运行独立服务，监听当前 `CODEX_HOME` 的默认 Unix socket，供满足复用条件的本地客户端连接 |
| `codex app-server daemon start` | 通过 daemon 管理器启动或复用服务；新建实例作为受管后台进程运行 |

`--listen` 也支持指定其他 socket 路径或 WebSocket 地址；这些非默认端点需由客户端显式连接。daemon 管理器负责进程生命周期，并不是另一套模型或执行环境。

> 源码：[服务命令](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/cli/src/main.rs#L550-L574)、[监听地址的解析](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/app-server-transport/src/transport/mod.rs#L114-L155)、[服务启动和管理子命令的分流](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/cli/src/main.rs#L1332-L1402)、[受管服务的启动](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/src/lib.rs#L335-L369)。

### <a id="app-server-environment"></a>启动环境与后台托管

进程内 app-server 使用本次 CLI 的环境；共享 daemon 使用创建它时启动链提供的环境。复用已有后台时，新终端的变量不会更新旧进程；由 systemd 创建的后台则从 unit 或其启动脚本取得环境，而不是从随后连接的 TUI 取得。应沿真实启动链核对环境来源。

> 原生 daemon 的启动没有清空父环境，但会删除内部 telemetry handoff 并规范化部分路径；这不是环境继承白名单，见[创建后台进程](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-daemon/src/backend/pid_start.rs#L98-L158)和[后台命令环境处理](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-daemon/src/background_command.rs#L16-L99)。子工具是否采用代理仍取决于其环境策略、程序支持及旁路配置。

原生 PID 管理和 systemd 是两种托管选择。前者可由首次 CLI 按需启动，`backend: "pid"` 不表示创建了 user service，也不证明开机自启。若要 systemd 监管，unit 应直接运行前台 `codex app-server --listen unix://`，让 manager 跟踪真实服务进程；一般 unit、linger 与启动顺序归 `software` skill 的 Service / systemd 主题。两种方式都需明确谁负责停启、升级和后台环境，避免让两个管理器竞争同一账号端点。

`codex app-server daemon start` 不会把任意顶层 `-c` 透传给后台。后台的长期配置应先落在它自己的用户级配置中，再启动或在协调任务后刷新实例；客户端某次请求的显式覆盖是另一层。

> 来源：[Start 命令的分流](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/cli/src/main.rs#L1320-L1355)、[原生后台的固定启动参数](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-daemon/src/backend/pid.rs#L389-L424)。

Linux 上可用 `/proc/<pid>/environ` 白名单核对后台的启动环境；配置文件、当前 shell 与进程观测分别记录，代理 URI 的用户信息应脱敏。先验证账号和界面 bootstrap，再在获准后验证模型请求。一次成功启动没有证明间歇网络超时已消失，也没有验收重启后的代理就绪顺序。

### <a id="vscode-codex-proxy"></a>VS Code 扩展的 app-server 代理

先确认 VS Code Codex 扩展（`openai.chatgpt`）在哪个宿主拉起 `codex app-server`：在 Remote-SSH 或 `serve-web` 环境中，若扩展运行于远端宿主，代理 URI 中的回环地址、包装脚本与可执行文件路径均按该远端环境解析。

**静态 VS Code `http.proxy`**：在扩展可读取的 VS Code 设置中填入代理 URI（如 `http://127.0.0.1:<http-port>`）。已核对的 `openai.chatgpt` `26.1021.22027` 在新建 `app-server` 时读取非空的 `http.proxy`，将同一值写入子进程的 `HTTP_PROXY` 与 `HTTPS_PROXY` 并覆盖继承环境中的这两个大写键；继承环境原有的小写代理变量与 `NO_PROXY` 仍按子进程实际环境核对。该设置同时作用于 VS Code 的其他网络流量。

> 版本依据为 `openai.chatgpt` `26.1021.22027` Linux 安装包的 `out/extension.js`（由 `getConfiguration("http")`、子进程环境合并与 `spawn` 构成传递路径）。扩展升级或切换远端宿主后，按实际安装版本复核。

**`chatgpt.cliExecutable` 启动脚本**：需要为扩展拉起的 Codex 提供单独的启动环境时，将该设置指向扩展宿主上可信、可执行的脚本。脚本在扩展组合环境之后运行，可从用户或管理员维护的配置中加载所需变量，再用 `exec` 和 `"$@"` 原样调用与扩展版本匹配的 Codex。保持协议使用的标准输入输出纯净，错误写入标准错误。环境来源不可用时应明确返回错误。扩展升级或更换执行宿主后，重新验证脚本与实际子进程。

> `openai.chatgpt` `26.1021.22027` 的 `package.json` 声明了 `chatgpt.cliExecutable` 设置项，`out/extension.js` 在该项非空时直接调用指定路径拉起子进程。

扩展每次新建 `app-server` 子进程时才会重新构造环境。修改启动环境后，促使扩展重建实际的 `app-server` 进程，再核对新进程的启动环境与连通性即可；这与常驻 DSH Host 在进程启动期建立全局 HTTP 代理策略、改端口后必须重启 Host 服务才能重新安装 dispatcher 的生命周期不同，对比见 [DSH 出站 HTTP 代理](dsh-deploy.md#dsh-outbound-http-proxy)。

### <a id="app-server-ownership"></a>进程的管理归属

独立运行不等于已经纳入 daemon 管理。识别服务时，需要区分正在调用的 CLI、磁盘上的受管程序和实际响应请求的进程。在目标宿主上使用同一个 `CODEX_HOME` 检查：

```bash
command -v codex
codex --version
codex app-server daemon version
```

| 字段 | 含义 |
|---|---|
| `cliVersion` | 当前管理命令的程序版本 |
| `managedCodexPath` / `managedCodexVersion` | 管理器使用的安装路径及磁盘程序版本 |
| `appServerVersion` | 控制 socket 握手返回的后台版本 |
| `backend: "pid"` | 管理器识别到 PID 管理状态，不表示 systemd 托管或开机自启 |

连接状态和进程管理归属是独立的。`status: "running"` 但没有 `backend`，表示服务可响应，管理器却未识别到受管进程。此时 start 可以返回 `alreadyRunning`，restart 和 stop 会拒绝直接接管该服务，需要先找到原启动入口或管理者。

> 源码：[状态字段](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/src/lib.rs#L63-L78)、[启动和重启的管理边界](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/src/lib.rs#L335-L390)、[停止和状态查询](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/src/lib.rs#L489-L531)。`pid` 字段也可能省略，不能仅凭它判断归属；PID 记录还需同实际监听进程对应。

### <a id="app-server-upgrades"></a>程序升级

更新磁盘程序后，进程内模式会在下次启动 CLI 时使用新程序；独立服务则需要另行刷新运行进程。自动更新是否完成这一步，取决于安装渠道、更新设置和更新进程的运行状态。

> 来源：[独立服务的更新机制](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/README.md#L113-L144)。

`0.155.0` 起 daemon 管理器提供 `update` 子命令，把选取最新稳定版、替换受管安装和重启运行中的服务合成一步。CLI 在会话启动时对比后台服务与自身版本，落后时提示执行该命令：

```bash
codex app-server daemon update
```

> 🔬 2026-09-23 实测（standalone 安装、daemon 受管的 Linux 宿主）：CLI 0.155.1 启动时提示后台服务 0.153.4 落后，按提示执行上述命令一次成功，提示消失；随后 `codex app-server daemon version` 显示 `cliVersion`、`managedCodexVersion`、`appServerVersion` 对齐且 `backend: "pid"`。提示原文：
>
> ```text
> ⚠ A background Codex service is running v0.153.4, older than your Codex CLI v0.155.1.
>   To update the service, run:
>     codex app-server daemon update
>   Updating may interrupt active or queued work.
> ```
>
> 来源：[update 子命令定义](https://github.com/openai/codex/blob/rust-v0.155.1/codex-rs/cli/src/main.rs#L794)（`rust-v0.154.0` 同文件无此子命令）、[update 的选取规则与重启行为](https://github.com/openai/codex/blob/rust-v0.155.1/codex-rs/app-server-daemon/README.md#L61-L68)、同款提示在其他安装渠道的独立报告 [issue #46468](https://github.com/openai/codex/issues/46468)。

`update` 要求 Codex 安装器管理的 latest 渠道 standalone 安装：npm 等其他渠道安装返回 `unsupported`，且 `restart` 会拒绝接管非受管进程（对应下方排查实例中无 `backend` 的情形）。`restart` 不拉取新版本，只把运行进程刷新到受管安装的当前版本；确认目标受管、且允许中断其活动任务后执行，再查询实际状态：

```bash
codex app-server daemon restart
codex app-server daemon version
```

管理器通常先请求正常退出，给任务收尾留出宽限时间，必要时再强制终止。正常退出可以执行会话和工具清理；强制结束主进程并不保证所有子进程都完成清理。按 PID 操作前，需要核对用户、启动时间和可执行文件，确保目标仍是预期实例。

> 源码：[停止流程](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server-daemon/src/backend/pid.rs#L145-L225)、[正常退出和强制退出的清理分支](https://github.com/openai/codex/blob/87cf20ee491a035036f2d905926df4a0d35951cc/codex-rs/app-server/src/lib.rs#L1261-L1272)。

独立应用使用的专用服务需要按自己的启动方式更新，不能由默认共享服务的状态推断其状态。配置和历史会话可以保留，无需作为升级步骤删除。

> **排查实例**：一次 Astra 无法使用的问题中，CLI 升级后，新终端仍提示模型需要更新的 Codex。对比 `codex --version` 和 `codex app-server daemon version`，发现磁盘程序已经更新，实际响应的服务仍是旧程序。用户回贴的关键字段如下：
>
> ```json
> {"status":"running","managedCodexVersion":"0.153.4","cliVersion":"0.153.4","appServerVersion":"0.149.0"}
> ```
>
> 随后在宿主上检查进程列表和可执行文件路径，确认新终端连接的是持续运行的旧 app-server。输出中没有 `backend`，也表明 daemon 管理器未识别到受管进程；仅重新安装 CLI 或打开新终端不能替换它。
>
> 最终经明确授权，用户在独立 SSH shell 中终止当前用户的全部 Codex 相关进程，包括终端客户端、共享及专用 app-server、code-mode-host，再启动受管服务。重新执行 `codex app-server daemon version` 后，用户确认恢复正常，并回贴：
>
> ```json
> {"status":"running","backend":"pid","managedCodexVersion":"0.153.4","cliVersion":"0.153.4","appServerVersion":"0.153.4"}
> ```
>
> 这时客户端、磁盘程序和运行服务的版本一致，服务也已纳入 PID 管理。随后单独恢复了受影响的聊天桥专用服务；配置和会话历史没有删除。全量终止是该次获准的处理范围，不是常规升级的默认步骤。

### <a id="app-server-maintenance-executor"></a>管理命令的执行环境

`codex app-server daemon …` 等管理命令需要在能够访问目标 app-server 进程的环境中执行，工具沙箱里的进程视图可能不同于宿主。若在 Codex 会话中重启承载该会话的 app-server，执行命令的进程也可能随之结束；通过获准的独立 SSH 连接或服务管理任务执行，可以让重启过程不依赖该会话。

> 来源：[Linux 工具沙箱的进程隔离](https://github.com/openai/codex/blob/3d2ee51ca2d5db578f328aa75e20aa22c0197c9a/codex-rs/linux-sandbox/src/bwrap.rs#L327-L343)。`nohup` 只处理部分终端退出行为，不能单独保证任务脱离沙箱和进程清理范围。

使用 systemd 通过 `bash -c` 执行 app-server 管理脚本时，脚本文本会先经过 systemd 的参数处理，再交给 Bash。启用环境替换时，`${…}` 可能被提前展开；调用方加单引号不能阻止这一层处理。把复杂脚本放进独立文件、只向服务管理器传递文件路径，可以减少多层展开的干扰。

> 来源：[systemd 命令参数的环境替换](https://github.com/systemd/systemd/blob/v239/man/systemd.service.xml#L1008-L1067)。内联脚本需要核对每层转义，关闭展开的选项也应先确认可用性。通用服务管理知识归 `software` skill。

## <a id="programmatic-control"></a>SDK 与程序化调用

让其他 agent 委派编码任务时，可以把完整 Codex runtime 封装成上层的一个工具：上层传入任务，Codex 自己组织模型请求、工具执行、沙箱与会话循环，再返回结果。SDK 提供语言内的客户端 API；app-server 提供进程外的控制协议。连接既有共享 daemon 时见[原生会话控制](#native-session-control)，跨厂商选型见[程序化接入层级](sdk.md#integration-layers)。

| 入口 | 调用方式与进程关系 | 适用任务 |
|---|---|---|
| Python `openai-codex` | SDK 默认启动专用 `codex app-server --listen stdio://` 子进程，通过双向 JSON-RPC 控制它 | 在 Python 中运行任务、收集结果、消费事件、继续或恢复线程 |
| TypeScript `@openai/codex-sdk` | 所核实现启动 `codex exec --experimental-json`，读取 JSONL 事件 | 在 Node.js 中运行任务、流式接收事件、按 thread ID 继续工作 |
| 直接连接 app-server | 调用方处理连接、初始化、请求、通知和服务端审批请求 | 自建客户端，需要直接管理认证、历史、事件与审批交互 |

> `0.167.1` 源码：[Python 子进程与环境](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L242-L281)、[TypeScript exec 参数](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/typescript/src/exec.ts#L94-L106)。两种 SDK 的底层入口按语言分别核对；滚动阅读入口：[Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)、[App Server](https://learn.chatgpt.com/docs/app-server)（2026-11-11 核）。

### <a id="python-sdk-protocol"></a>Python SDK 的调用过程

`Codex(config)` 创建客户端时启动子进程，发送 `initialize`，收到响应后再发送 `initialized`。`thread_start()` 经 `thread/start` 创建线程；`thread.run(...)` 启动 turn 并消费其事件，收到对应 `turn/completed` 后收集最终文本、items 和 usage。需要边运行边消费事件时使用 `thread.turn(...).stream()`；对应的 handle 还提供 `steer()` 和 `interrupt()`。退出 `with Codex(...)` 时 SDK 关闭它持有的子进程。

```mermaid
flowchart LR
    A[上层 agent 或脚本] <-->|函数调用与结果| B[Python SDK]
    B <-->|stdio JSON-RPC| C[专用 Codex app-server]
    C <-->|模型请求与输出| D[模型服务]
    C --> E[本地工具与工作区]
```

该默认 SDK 路线创建自己的进程和线程；当前终端 TUI 的对话不会自动进入新线程。登录身份、工作目录和 thread ID 分别控制认证、工作区与会话上下文。普通 TUI 的共享 daemon 路线见 [普通启动的连接方式](#app-server-routing)。

> 源码：[客户端构造与初始化](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L83-L105)、[握手与子进程回收](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L283-L325)、[turn 事件与结果收集](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L810-L843)。

### <a id="python-sdk-smoke"></a>最小调用与权限设置

前提是已有可用的 Codex 登录。以下示例保存为 `smoke.py`，用 `uv run smoke.py` 执行；依赖隔离在 uv 环境中。示例省略模型参数，沿用当前 Codex 配置。`Codex()` 默认使用 SDK 包配套的固定版本 runtime；需要复现已安装 CLI 的行为时，再显式设置 `CodexConfig(codex_bin="<Codex 可执行文件绝对路径>")`。

```python
# /// script
# requires-python = ">=3.10"
# dependencies = ["openai-codex==0.167.1"]
# ///
from openai_codex import ApprovalMode, Codex, Sandbox

with Codex() as codex:
    thread = codex.thread_start(
        sandbox=Sandbox.read_only,
        approval_mode=ApprovalMode.deny_all,
        ephemeral=True,
        developer_instructions="这是连通性测试。直接回答，不调用工具。",
    )
    result = thread.run("请只回复：SDK 调用成功")
    print(result.final_response)
```

`Sandbox.read_only` 限制工具写入，`ApprovalMode.deny_all` 拒绝提权请求；“不调用工具”的指令用于约束本次测试流程。这个 SDK 版本的审批枚举是 `deny_all` 与 `auto_review`，对应值应按 Python API 选择。`ephemeral=True` 创建内存线程；需要后续恢复时省略它、保存 `thread.id`，并在同一会话存储中使用 `thread_resume(id)`。

> 来源：[配套 runtime 与运行结果](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/docs/getting-started.md#L14-L20)、[运行、流式控制与外部消息](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/docs/getting-started.md#L53-L99)、[审批枚举与底层策略映射](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/_approval_mode.py#L13-L35)。

上层 agent 或外部工具提供的材料，使用 `ExternalMessage(tool_name="parent_agent", content=task_text)` 作为整个 `thread.run(...)` 输入，使其保持工具输出的指令优先级。可信任务约束通过宿主的 developer instructions 等入口提供；外部材料本身不建立用户授权或审批。

### <a id="sdk-threads-and-cwd"></a>工作目录、持久化与并发线程

SDK 把进程连接（`Codex` / `AsyncCodex`）、会话线程（`Thread` / `AsyncThread`）与单轮执行（`TurnHandle` / `TurnResult`）分成三层，工作目录与会话状态可按粒度分别控制：

| 控制点 | 入口与参数 | 作用范围与注意事项 |
|---|---|---|
| 进程启动目录 | `CodexConfig(cwd="...")` | 指定 `codex app-server` 子进程的 OS 工作目录 |
| 线程默认目录 | `thread_start(cwd="...")` | 为新建线程绑定独立工作目录；同一 `app-server` 下的并发线程可指向不同目录或 worktree |
| 恢复 / 分叉目录 | `thread_resume(thread_id, cwd="...")`、`thread_fork(thread_id, cwd="...")` | 恢复或从已有历史分叉线程时覆盖后续轮次的工作目录 |
| 单轮临时目录 | `thread.run(input, cwd="...")`、`thread.turn(input, cwd="...")` | 仅覆盖本次 `turn/start` 的执行目录 |

**持久化与 `resume` 条件**：
- `thread_start(ephemeral=True)` 只在当前 `app-server` 进程内存中维护线程，不写入磁盘 rollout 文件；客户端退出后再调用 `thread_resume(thread_id)` 会报错 `JSON-RPC error -32600: no rollout found for thread id <id>`。
- 省略 `ephemeral`（或设为 `False`）时，会话持久化到实际 `CODEX_HOME` 的 `sessions/YYYY/MM/DD/rollout-<timestamp>-<thread_id>.jsonl`。记录 `thread.id` 后：
  1. 可在新的 Python 进程中调用 `codex.thread_resume(thread_id, cwd=..., sandbox=..., approval_mode=...)` 恢复该线程并继续 `thread.run(...)`，或调用 `thread.read(include_turns=True)` 读取历史轮次（`include_turns=False` 仅返回 `info.thread.cwd`、`info.thread.path` 等元数据）；
  2. 也可在同一 `CODEX_HOME`（或软链共享同一 `sessions/` 目录的账号）下直接执行终端命令 `codex resume <thread_id>` 接续交互，反之终端产生的持久化会话也可由 SDK `thread_resume` 接管。

**单进程多 Thread 并发调用**：单个 `Codex`（配合 `ThreadPoolExecutor`）或 `AsyncCodex`（配合 `asyncio.gather`）可在同一条 `app-server` stdio 管道上并发调用 `thread_start(...)` 与 `thread.run(...)`，共享同一套 `AuthManager` 登录态。线程 ID 位于 `thread.id`（或 `TurnHandle.thread_id`），而 `thread.run(...)` 返回的 `TurnResult` 仅含本轮 `id`（turn ID）、`status`、`final_response`、`items`、`usage`、`duration_ms` 与 `error`，不含 `thread_id` 属性。

```python
import asyncio
from openai_codex import ApprovalMode, AsyncCodex, CodexConfig, Sandbox

async def run_task(codex: AsyncCodex, name: str, workdir: str, prompt: str) -> tuple[str, str, str]:
    thread = await codex.thread_start(
        model="gpt-6.1-sol",
        cwd=workdir,
        sandbox=Sandbox.read_only,
        approval_mode=ApprovalMode.deny_all,
        # 省略 ephemeral 以持久化 rollout，后续可用 codex.thread_resume(thread.id) 恢复
    )
    result = await thread.run(prompt)
    return name, thread.id, result.final_response or ""

async def main() -> None:
    config = CodexConfig(codex_bin="<Codex 可执行文件绝对路径>")
    async with AsyncCodex(config) as codex:
        tasks = [("task-a", "<工作目录 A 的绝对路径>", "任务 A"), ("task-b", "<工作目录 B 的绝对路径>", "任务 B")]
        results = await asyncio.gather(*(run_task(codex, *task) for task in tasks))
```

> 源码：[同步与异步 `thread_start` / `thread_resume` / `thread_fork` / `Thread.run`](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L135-L286)、[异步线程与 `TurnHandle`](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L389-L774)、[`TurnResult` 数据结构](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/_run.py#L21-L35)。
> 🔬 2026-11-11 实测：单 `codex app-server` 子进程内并发运行 4 个 `gpt-6.1-sol` 只读线程完成分片盘点；对 `ephemeral=True` 线程跨进程执行 `thread_resume` 复现 `-32600: no rollout found`；对持久化 rollout 执行跨进程 `thread_resume(..., cwd=...)` 并调用 `thread.read(include_turns=False)`，确认 `info.thread.cwd` 已更新且 `info.thread.path` 指向对应 `rollout-*.jsonl`。

### <a id="sdk-task-delegation"></a>原生子代理的配置与事件

通过 SDK 或 `app-server` 调用的 Codex 包含上下文检索、方案规划、工具循环与原生子代理池（`multi_agent_v2`）。原生子代理共享父线程的 `cwd`、审批与沙箱设置，文件系统行为见 [Worktree 支持横向对照](worktree.md)。目标委派、独立工作树分配和外部验收归 `superagent` skill。

通过 Python SDK 向目标线程开放原生子代理并发时，可通过 `CodexConfig(config_overrides=...)` 或 `thread_start(config=...)` 显式启用 `multi_agent_v2` 并指定会话总并发槽位：

```python
from openai_codex import ApprovalMode, Codex, CodexConfig, Sandbox

config = CodexConfig(
    codex_bin="<Codex 可执行文件绝对路径>",
    env={"CODEX_HOME": "<已初始化账号目录的绝对路径>"},
)
with Codex(config) as codex:
    thread = codex.thread_start(
        cwd="<持久 worktree 绝对路径>",
        sandbox=Sandbox.workspace_write,
        approval_mode=ApprovalMode.auto_review,
        config={
            "features": {
                "multi_agent_v2": {
                    "enabled": True,
                    # M 含主线程本身（M=1 表示 0 个子代理，M=5 允许主线程 + 4 个并行子代理）
                    "max_concurrent_threads_per_session": 5,
                }
            }
        },
    )
    result = thread.run("修复当前分支全部编译与测试报错并保持公理与静态检查通过。")
```

| 配置键 | 口径与运行时行为 |
|---|---|
| `features.multi_agent_v2.enabled = true` | 显式选择 v2 子代理工具集，避免跟随历史线程或旧开关漂移 |
| `features.multi_agent_v2.max_concurrent_threads_per_session = M` | 含主线程在内的会话总并发上限（最小为 `1`）；未单设时由旧键 `agents.max_concurrent_threads_per_session = N` 折算为 `N + 1` |
| `features.multi_agent_v2.root_agent_usage_hint_text` / `subagent_usage_hint_text` | 覆盖默认角色使用提示；省略时 `resolve_usage_hints()` 会拼接当前 `max_concurrency` 槽位数进入 developer 消息 |

> 源码（`73a1148c9c775c2a4616ce5096291740a00ed68a` 与 `rust-v0.167.1`）：[`CodexConfig.config_overrides` 与 `thread_start(config=...)`](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L194-L265)、[`thread_start` 参数传递](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L137-L165)、[`resolve_multi_agent_v2_config` 优先级与 `N + 1` 折算](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/config/mod.rs#L2708-L2728)、[`resolve_usage_hints` 默认槽位提示拼接](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/session/multi_agents.rs#L101-L137)、[子线程创建后向同一 `app-server` 连接附加事件监听](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/app-server/src/lib.rs#L1185-L1205)。
会话执行容量由 Rust 端 `AgentExecutionLimiter` 的 `OnceLock` 首次初始化，绑定于当前服务实例；后续配置变化未必更新已初始化的容量。Python SDK 的 `TurnHandle.stream()` 仅订阅主轮自身的 `turn_id`；子线程创建后可向同一 `app-server` 连接附加事件监听，底层连接通知与主轮迭代器的范围不同。

> 源码：[`OnceLock` 容量初始化](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/agent/control/execution.rs#L46-L82)、[`api.py` 订阅实现](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L840-L855)、[`_message_router.py` 路由分支](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/_message_router.py#L270-L295)。轮间扩缩容、旁路监听与缓存前缀管理见 `superagent` skill。

### <a id="sdk-subagent-lifecycle"></a>子线程关联与生命周期观测

`CollabAgentToolCallThreadItem.receiverThreadIds`（Python 属性 `receiver_thread_ids`）记录协作调用的接收线程 ID，派生子代理时可据此关联新子线程。SDK 消息路由将带 `turnId` 的通知分发至对应轮次队列，仅无 `turnId` 的通知进入全局队列，`next_notification()` 覆盖的范围因此小于底层完整广播。服务端在 `thread-created` 广播之后为新线程挂载 listener；当广播滞后时仅记录 warning 并跳过补同步，已知子线程可能缺失部分实时事件。通过只读 `thread/read` 读取 `thread.status.type` 可补查当前终态，但应将“实时事件缺失”与“事后状态读回”区分记录。

> 源码：[协作调用接收者字段](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L10560-L10600)、[SDK 通知路由](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/_message_router.py#L283-L333)、[线程 listener 与广播滞后分支](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/app-server/src/lib.rs#L1191-L1216)。状态补查不重建服务端未发送的流式 token；编排侧的子线程收束策略见 `superagent` skill。

`hooks.json` 中的子代理生命周期配置键采用 PascalCase：`SubagentStart` 与 `SubagentStop`（由 Rust 内部字段 `subagent_start` / `subagent_stop` 序列化重命名）。`ThreadSpawn` 创建子线程触发 `SubagentStart`，子代理单轮结束触发 `SubagentStop`，线程本身的销毁另有独立生命周期；内部或合成子代理可跳过这两类 hook，且 hook 返回结果可注入附加上下文或影响停止决策。

> 源码：[Hook 键名序列化](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/config/src/hook_config.rs#L31-L60)、[ThreadSpawn 启动映射](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/hook_runtime.rs#L124-L151)、[单轮停止与内部子代理分支](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/hook_runtime.rs#L375-L425)。这些 hooks 受配置来源与信任检查约束，单凭 `SubagentStop` 事件不足以证明子线程或派生的工具进程已经销毁。

Python SDK `0.167.1` 的 `CodexClient.close()` 会关闭 `stdin`、终止 `app-server` 进程并短暂等待读取线程，但未主动关闭 `proc.stdout` 与 `proc.stderr` 文件对象。长周期反复创建客户端的调用方应在进程退出、读取线程结束后显式关闭这两个句柄以防文件描述符累积，并将“关闭会话”“收割工具进程树”与“释放客户端管道”分别核验。

> 源码：[SDK 进程关闭实现](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L283-L303)。该行为基于 `rust-v0.167.1` 源码核实，升级 SDK 后应重新检查。

### <a id="sdk-sandbox-overrides"></a>SDK 沙箱参数与配置继承

通过 SDK 或 app-server 调用时，实际生效的沙箱策略按“配置层栈 → 线程生命周期 → 单轮执行”逐级覆盖；调用方显式传入非空参数，就会压过下层配置：

| 优先级（低 → 高） | 配置项 / 调用入口 | 取值写法与继承行为 |
|---|---|---|
| 配置层栈 | `config.toml` 的 `sandbox_mode`（见[配置层栈](#config-layering)） | `"read-only"` / `"workspace-write"` / `"danger-full-access"`；新线程未收到显式覆盖时沿用该值 |
| 线程生命周期 | JSON-RPC `thread/start` · `thread/resume` · `thread/fork` 的 `sandbox`<br>Python SDK `thread_start` · `thread_resume` · `thread_fork` 的 `sandbox` | Wire 字符串同上；SDK 传 `Sandbox.read_only` / `workspace_write` / `full_access`（映射为 `"danger-full-access"`）。传 `None`（省略字段）继承配置层栈，非空覆盖线程默认策略 |
| 单轮执行 | JSON-RPC `turn/start` 的 `sandboxPolicy`<br>Python SDK `thread.run` · `thread.turn` 的 `sandbox` | Wire 为标记联合 `{"type": "readOnly" \| "workspaceWrite" \| "dangerFullAccess"}`；SDK 仍传 `Sandbox` 枚举。传 `None` 沿用当前线程策略，非空仅覆盖本轮执行 |

`Sandbox.full_access` 的枚举值为 `"full-access"`，SDK 在线程级转换为 `"danger-full-access"`，在单轮级转换为 `{"type":"dangerFullAccess"}`。省略参数与显式传入默认值有不同继承语义；沙箱（`sandbox`）与审批（`approvalPolicy` / `approval_mode`）独立生效，调用参数本身不建立用户授权。调度器缺省值与权限收口策略见 `superagent` skill。

> 源码：[`Sandbox` 枚举与线程 / 单轮 wire 映射](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/_sandbox.py#L14-L72)、[线程创建 / 恢复 / 分叉的 `sandbox` 透传](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L155-L286)、[`Thread.run` / `Thread.turn` 的 `sandbox_policy` 透传](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L581-L665)。

### <a id="sdk-auth"></a>现有登录态与多账号目录

Python SDK 自动复用 Codex 已有认证。默认启动实现复制父进程环境，再合并 `CodexConfig.env`；Codex 子进程按实际 `CODEX_HOME` 读取配置和认证来源，并维护原生登录与刷新。文件式认证位于该目录的 `auth.json`，其他存储方式见 [订阅登录凭据](#subscription-auth)。同一系统用户、同一配置根且凭据存储可访问时，可沿用现有 ChatGPT 登录；脚本无需自行提取 token 或另填 API key。

> 来源：[SDK 的认证复用](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/README.md#L14-L34)、[环境继承与覆盖](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L258-L278)。认证来源、缓存与刷新条件按 [凭据存储](#auth-storage)和[令牌刷新](#auth-refresh)核对。

`codex-<account>` 若是切换 `CODEX_HOME` 的 Bash 函数，先读取其定义，核实真正的账号目录、可执行文件和启动环境。SDK 的 `codex_bin` 接受可执行文件路径；Shell 函数需转换成等价的环境设置。已有账号目录可这样交给 SDK：

```python
from openai_codex import Codex, CodexConfig

config = CodexConfig(
    codex_bin="<Codex 可执行文件绝对路径>",
    env={"CODEX_HOME": "<已初始化账号目录的绝对路径>"},
)
with Codex(config) as codex:
    account = codex.account()
    # 使用上面的 thread_start / run 流程执行任务。
```

切换 `CODEX_HOME` 同时选择该目录的配置、凭据、日志和会话存储；需要共享设置或历史时，按 [多账号目录与共享会话](#cc-switch-multi-account)核对实际链接。换账号目录后应新建对应的 SDK 客户端。沿用登录身份不会自动复制父 agent 的上下文；恢复旧 thread 还要求目标账号目录能访问相应历史，并采用兼容的 provider。

验证缓存登录时，先在目标环境检查 `codex login status`，再用 `codex.account()` 读取服务端认证状态，最后执行一次最小模型请求。检查时移除测试进程中可能覆盖身份的 `OPENAI_API_KEY`、`CODEX_API_KEY`、`CODEX_ACCESS_TOKEN`；仅输出必要的认证状态与测试结果，保留原认证文件。凭据存在和状态读取成功，分别与模型请求成功记录。

> 🔬 2026-11-11 实测：Linux、Python SDK `0.167.1`，显式使用已安装 CLI `0.167.0`；默认目录与一个独立 `CODEX_HOME` 的 ChatGPT 登录均完成只读、临时线程的真实模型请求，未传入 API key。独立目录由 Shell 账号函数确认，其认证文件与默认目录不同；另用 SDK 配套 runtime `0.167.1` 执行本文最小示例，也返回“SDK 调用成功”。本次覆盖账号选择和请求成功，未测试令牌临期刷新及多进程长期并发。

### <a id="sdk-fleet-backpressure"></a>账号额度、重连事件与跨账号恢复

`account/rateLimits/read` 返回当前后台身份对应的额度快照，协议字段采用 camelCase；Python SDK 模型提供相应的 snake_case 属性。核心返回结构如下：

| 字段 | 内容 |
|---|---|
| `rateLimits` | 兼容的单额度桶 `RateLimitSnapshot` |
| `rateLimitsByLimitId` | 可选的多额度桶映射，键为计量用的 limit ID |
| 快照的 `primary` / `secondary` | 可选窗口，包含 `usedPercent`、`windowDurationMins`、`resetsAt` |
| 快照的 `credits` | 可选余额快照，包含 `hasCredits`、`unlimited`、可选字符串 `balance` |
| 快照的其他元数据 | 可含 `limitId`、`limitName`、`planType` 等字段 |

> `0.167.1` 源码：[`account/rateLimits/read` 请求](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L7928-L7933)、[响应结构](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L11551-L11593)、[快照](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L9471-L9502)、[窗口](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L3709-L3716)、[余额](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L1140-L1147)。rollout 的 snake_case 限流遥测见[限流的判读与退避](#rate-limit)。

底层 `error` 通知含 `threadId`、`turnId`、`error` 与 `willRetry`；`willRetry=true` 表示 runtime 仍会重试，用户界面可能显示 `Reconnecting... k/n`。`TurnHandle.steer()` / `AsyncTurnHandle.steer()` 向当前回合发送引导；重连期间回合状态切换可能与调用形成竞态，调用成功也需结合随后事件判断。

> 源码：[`ErrorNotification`](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/generated/v2_all.py#L11450-L11458)、[`TurnHandle.steer` / `AsyncTurnHandle.steer`](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/api.py#L810-L875)。按回合去重、容量阶梯和轮间投递的策略归 `superagent` skill。

`thread_resume` 根据目标客户端实际可访问的历史恢复线程。独立 `sessions/` 中没有原 rollout 时无法仅靠 thread ID 恢复；多个账号共享 `sessions/` 与 `thread-writer-locks/` 时，待原服务释放 live writer 后，可以由另一个账号的新客户端恢复原上下文。旧写锁未释放会报 `-32600: thread <id> already has an active writer`。共享目录布局见[多账号目录与共享会话](#cc-switch-multi-account)，写锁、goal 和执行身份见[多账号恢复与 goal 生命周期](#account-resume)。

> 🔬 2026-11-12/13 历史实测（Linux，Python SDK `0.167.1`，CLI `0.167.0` / `0.167.1`）：主账号遇到 `Your workspace is out of credits`、退出并关闭原 `app-server` 后，备用账号新建 `AsyncCodex`，对共享历史中的同一批 thread 执行 `thread_resume` 均一次成功，保留长对话与工作树上下文，耗时约 40–65 秒。客户端 RPC 超时需要容纳实际恢复耗时；超时本身不能证明服务端没有完成恢复。账号切换时机、租约池与恢复超时预算归 `superagent` skill。

### <a id="codex-mcp-migration"></a>Codex MCP server 的迁移

旧 `codex mcp-server` 命令与独立 `codex-mcp-server` binary 已移除，原先以 `codex()` / `codex-reply()` 调用 Codex 的接入需要迁移。新任务可封装 SDK 函数；需要直接控制认证、历史、审批和流式事件时连接 app-server。上层只接受 MCP 时，由适配层把 MCP 工具调用转换成 SDK 或 app-server 操作，并管理 thread ID、取消、超时与进程回收。

app-server 使用专用 JSON-RPC 方法；原 MCP 客户端配置需要连同协议调用一起修改。Codex 连接外部 MCP 工具的能力仍由 `codex mcp` 管理，见 [MCP 客户端配置](mcp.md#config-discovery)。

> 版本依据：[0.167.1 CLI 的 MCP 与 app-server 子命令](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/cli/src/main.rs#L144-L175)。滚动迁移入口：[官方 MCP server 移除说明](https://learn.chatgpt.com/docs/mcp-server)（2026-11-11 核）明确移除旧入口，并将直接使用 app-server 的命令标为实验性质、尚不支持生产工作负载；新集成应分别核对 SDK 与直接协议接口的支持范围。

### <a id="native-session-control"></a>原生会话控制

用 app-server 持续控制已经存在的线程。单轮子进程的输入、恢复和事件终态见 [Codex CLI 会话恢复](#exec-resume)。启动、代理与进程归属见 [app-server](#app-server-lifecycle)。

#### <a id="server-binding"></a>服务端与线程绑定

Linux 共享 daemon 的控制端点在 Unix socket 上完成 WebSocket HTTP Upgrade 后交换 JSON-RPC。独立 stdio app-server 按行交换 JSON。连接共享端点时核对 socket 及其父目录的属主与写权限，再核对 peer UID。读取 `initialize` 返回的 `userAgent` 和 `codexHome`，核对运行版本与账号目录，按版本选择是否启用实验方法。账号由实际服务进程绑定，切换账号需选择相应的服务端点。

读取循环按消息结构分流。响应按请求 ID 交还等待者，事件按 thread ID 收录，有方法和 ID 的服务端请求交给审批或输入处理器。缺处理器时返回明确错误，向操作者保留待处理状态。限制帧大小、队列、分页与超时，断开时唤醒等待者。

- 创建前独占保留私有记录，写入规范化 cwd、Git common-dir、后端地址、home、模型、effort、沙箱、审批策略与操作授权。用 `model/list` 分页核对支持项，调用 `thread/start` 后验证返回的持久 UUID 与实际设置，持久化 UUID 后再发送首条 prompt。
- 恢复前先用 `thread/read` 核对同一线程和工作区，再用 `thread/resume` 加载并回读实际设置。加载可能继续 Active goal 或处理持久队列。操作原有 TUI 或跨账号时，按[接管检查](#account-handoff-checks)核对原写者和副作用。
- 空线程可能在首条用户消息前尚未物化。只有原生明确报告该原因时才记为未物化。分别记录配置的模型、运行时确认的生效模型、推理实际观测到的模型。缺可信推理遥测时，最后一项标记未知。

> 协议依据见 [Unix WebSocket 传输](https://github.com/openai/codex/blob/rust-v0.164.0/codex-rs/app-server-transport/src/transport/unix_socket.rs#L175-L209)与[初始化和子进程握手](https://github.com/openai/codex/blob/rust-v0.167.1/sdk/python/src/openai_codex/client.py#L283-L325)。

#### <a id="turn-control"></a>输入、排队与回合终态

| 意图 | 原语 | 核对证据 |
| --- | --- | --- |
| 开始一轮 | `turn/start` | 确认线程已加载且 idle，并核对活动目标与队列是否允许新输入。保存返回的 turn ID。 |
| 同轮追加指令 | `turn/steer` | 提供 `expectedTurnId`，响应必须匹配。ID 已过期时报告冲突，由调用者决定是否改用排队或新回合。 |
| 排队等待投递 | `thread/queue/add`、`thread/queue/list` | 用 `clientUserMessageId` 和原生 submission ID 关联受理回执，从实际回合中的用户消息及响应确认消费。 |
| 中断指定回合 | `turn/interrupt` | 带明确的 turn ID，收到请求回执后读回该轮的 `interrupted` 终态。 |
| 观察和补读 | `turn/completed`、`thread/turns/list`、`thread/items/list` | 按 thread/turn ID 关联通知，重连后补读持久历史，区分 `completed`、`failed`、`interrupted`。 |

等待回合以保存的 turn ID 为准。交回整条线程时额外确认没有在途回合、队列已查实为空、goal 非 Active，并核对未决审批或输入。观察超时只结束本次等待。队列读不到时保留未知，CLI 持久队列和消费证据见[投递机制](#queue-mechanism)。

读历史要校验 ID、必要字段和游标，设置分页上限。重复游标、缺字段、超时和断线都记为读取不完整。连接内日志保存通知与回执，跨连接状态从服务端历史、队列和 goal 重建。

> `0.170.0` 的本地 `codex app-server generate-json-schema --experimental` 确认上表方法、`expectedTurnId`、`clientUserMessageId` 和回合通知名称。操作语义另见 `0.164.0` 的[目标与队列](https://github.com/openai/codex/blob/rust-v0.164.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L825-L923)、[追加与中断](https://github.com/openai/codex/blob/rust-v0.164.0/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L295-L346)及[回合终态](https://github.com/openai/codex/blob/rust-v0.164.0/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L547-L553)。

#### <a id="goal-control"></a>目标状态与暂停

`thread/goal/get`、`thread/goal/set`、`thread/goal/clear` 分别用于读、写和移除目标。需要预置目标时，可先写入 `paused` 并核对 objective 与 token budget，获得授权后再激活。已加载线程激活后可能立刻推进。原联调版本中新目标省略 status 时默认为 `active`，已有目标沿用当前状态。预算省略时沿用原值，显式 `null` 清除。仅在真实用户授权下设置 `origin: "user"`，控制方另行保留授权证据。

暂停控制后续自动推进，清除移除目标记录。已有在途回合还需按 [turn ID 中断并读回](#turn-control)。保留 `blocked`、`usageLimited`、`budgetLimited`、`complete` 的现有约束。按 `0.165.0` 源码，已有 `budgetLimited` 目标在请求改为 `paused` 或 `blocked` 时仍保持原状态，即便同时传入新预算。公开 goal 响应没有内部 GoalID，如需核对内部 ID，须另有获准的只读证据。TUI 提示与恢复操作见[打开会话与启动 goal](#resume-goal)。

按用户指令暂停既有目标时，提交仅含目标线程、状态和来源的请求，保留目标文本、预算及累计用量。完成协议初始化后，给请求附上唯一 RPC ID。

```json
{"id":1,"method":"thread/goal/set","params":{"threadId":"<thread-id>","status":"paused","origin":"user"}}
```

RPC 状态使用 v2 的 camelCase 拼写。只改预算并省略状态时，已有目标沿用原状态。 [v2 状态与请求结构](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L820-L894) · [状态序列化](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/v2/shared.rs#L24-L39) · [已有目标状态更新](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/ext/goal/src/api.rs#L257-L279) · [预算限制保持](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/state/src/runtime/goals.rs#L293-L364)

#### <a id="mutation-recovery"></a>未决请求与工作区交回

运行记录、工作区与 Git common-dir 锁、持久占用及未决操作对账见[外部执行器](sdk.md#run-recovery)。原生控制、print runner 与接管工具共用该锁域，同时保证每个 Codex 线程只有一个活跃写者。写 RPC 前保存请求 ID，收到回执后验证方法要求的 ID、状态和实际设置。回执失效或丢失时，按原记录重新观察线程、回合、goal、队列和本地日志，待有权操作者处理未决请求后再投递。尤其注意 create、start、steer、queue 可能已经生效。

暂停、清除、中断各有独立回执，旧请求仍须对账。交回前读回 `idle` 或 `notLoaded`，验证队列为空、goal 非 Active、无未决请求和输入／审批，并核对后台工具与外部写者。确认后释放的是外部持久占用。Codex 自身写锁及跨账号接管按[接管检查](#account-handoff-checks)处理。

#### <a id="control-validation"></a>控制接口验收

伪服务端回归覆盖乱序响应、输入请求、断线、未知 schema、过期 turn ID、缺终态、旧记录、模型漂移、空历史、分页中断、写入已生效但回执丢失，以及原生与 print 写入互斥。实机联调在独立低权限目录验收跨客户端精确恢复、同轮追加、下一轮消费、指定回合中断、目标暂停与完成、交回读回。TUI 通过原 UUID 打开及呈现历史需单独验收。

> 2026-10-25 的 `0.164.0` Linux 单 home 案例完成有界原生联调，TUI 呈现未验收，后续移植只重跑自动回归。2026-11-19 的 `0.170.0` 核验了实验协议 schema，以及同版本 Python SDK 的独立 stdio 初始化和 `model/list`。多账号接管和长目标继续使用各自的验收记录。

## <a id="cli-session-monitoring"></a>CLI 会话旁路监控与恢复

本篇介绍 Codex CLI / TUI / `exec` 会话的 rollout 事件、queue 投递语义、resume 边界、[多账号恢复与 goal 生命周期](#account-resume)，以及限流遥测。原有 queue／exec 部分按 `rust-v0.162.1`，🔬 为 2026-10-12 同版本隔离环境实测，🧭 为未复现的现场观察；多账号恢复专题另按 `rust-v0.165.0` 核对源码，具体行为需区分版本与入口。app-server 与 daemon 的进程模型见 [Codex 运行时笔记](#app-server-lifecycle)。存量会话的旁路监控、静默判据与推进策略归 `superagent` skill。

### <a id="rollout-signals"></a>rollout 存档的判读

会话存档是 `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<时间戳>-<会话UUID>.jsonl`，每行一个 JSON 事件。初步判断回合进展看文件 **mtime**（最后写入时间）和**尾部事件类型**；判断能否停止或跨账号接管，还要核对后台、工具、队列与 goal。客户端 UI 的显示、进程是否存在都不能替代磁盘记录，存档静默也不能独自证明会话已经空闲或释放写锁。

#### <a id="rollout-tail-events"></a>尾部事件的类型与含义

| 尾部事件 | 结构 | 判读 |
|---|---|---|
| `event_msg` · `task_complete` | v1 序列化名，即协议的 `TurnComplete` | 一个回合正常结束；`last_agent_message` 带最终回复全文 |
| `event_msg` · `turn_aborted` | `reason`: `interrupted` / `replaced` / `review_ended` / `budget_limited` 之一 | 回合被中断；比正常结束多一层原因 |
| `event_msg` · `token_count` | `info` 用量 + `rate_limits` | 用量与额度遥测，见 [限流的判读](#rate-limit) |
| `response_item` · `reasoning` / `custom_tool_call` / `message` | 模型推理、工具调用、消息记录 | 停在这类半截事件上 = 回合没有收尾（进程被杀、假死） |
| `token_usage_record` | 每 response 的 token 明细 | 计费级明细，无状态语义 |

> 事件名与含义按 [协议定义](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/protocol/src/protocol.rs#L1420-L1440)（`task_started`/`task_complete` 是 v1 序列化名、`turn_started`/`turn_complete` 为 v2 别名）与 [TurnAbortReason 枚举](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/protocol/src/protocol.rs#L4274-L4282)。🔬 实测杀掉进行中的 `exec` 进程：rollout 尾部停在 `reasoning` → `custom_tool_call` → `token_usage_record`，**没有** `task_complete` 也没有 `turn_aborted`——进程非正常死亡来不及写收尾事件，半截事件流本身就是"卡住"的信号。

判读之外的操作坑：

- **别用消息回执 ID 验证 queue 投递**。`codex queue` 返回的是排队记录 ID（存 SQLite），投递进会话后 rollout 里记的是派生的 `msg_…` 用户消息 ID。🔬 实测：回执 ID 在 rollout 中出现 0 次，消息**文本**出现 2 次。核对投递要 grep 消息文本。
- **管道方向别接反**。`tail -n 40 | head -12` 取的是最后 40 行的**前** 12 行，最新事件（在尾部）恰好被截掉，会误判"文件没写入"。取最新事件只用 `tail`。
- **mtime 静默 ≠ 死了**。长工具调用（构建、证明器、长 sleep）执行期间 rollout 不写新事件。🔬 实测 `sleep 90` 期间 rollout 完全静默。判"停下"前先查该会话拉起的长时进程还在不在跑。

#### <a id="rollout-encrypted"></a>多代理消息的密文形态

多代理（multi-agent）会话里子代理间 `agent_message` 正文是端到端加密的：rollout 里 `content` 数组只有消息头明文（`Message Type: NEW_TASK` / 任务名 / 发送者），正文是 `encrypted_content` 密文块。🔬 本机订阅会话的 rollout 实测如此；协议结构同时留有明文 `content` 与 `encrypted_content` 两个字段，是否加密取决于运行配置。

> 源码：[InterAgentCommunication 定义](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/protocol/src/protocol.rs#L820-L877)。想知道子代理在想什么，最有效的办法是让它把状态写进普通文件（如会话目录下的 `*-status.md`），明文一读全明白。

### <a id="queue-semantics"></a>codex queue 的排队语义

```bash
codex queue --thread <会话UUID或精确会话名> --message '继续'
# 输出：Queued message <回执UUID> for thread <会话UUID>.
```

这是官方的"按会话 ID 发消息"入口：消息进服务端队列，**入队本身不启动回合、永不打断进行中的回合**。三类场景的行为（🔬 实测 + 源码一致）：

| 场景 | 行为 |
|---|---|
| 线程空闲且无客户端持有 | 接受并持久挂起（落 SQLite），rollout 纹丝不动；直到有线程被 resume 才投递 |
| 回合进行中 | 排队等待，不打断当前回合；回合一结束自动投递、开启新回合 |
| 回合卡死 / 客户端死掉 | 消息滞留队列（不会凭空投递）；下次 resume 时冲入 |

🔬 实测细节：给空闲无客户端的线程 queue 后 8 秒 rollout mtime 不变；给进行中回合 queue 后 rollout 不因入队前进；杀掉持有回合的进程后 20 秒消息仍未投递；随后 `exec resume` 一并冲入，队列消息与 resume 提示词同轮处理。

> 踩坑：消息没有立即投递 ≠ queue 不能用。queue 的设计就是"挂着等"，把它当"发出去没回音就换野路子"会错过正确的用法。

#### <a id="queue-mechanism"></a>投递机制

入队持久化在 `$CODEX_HOME` 的 SQLite 队列库（🔬 实测生成 `queue_1.sqlite`），每线程上限 100 条。投递只发生在**持有该线程 live writer 的服务进程**里，全部走 `start_turn_if_idle`（只在空闲时起回合，触发标记 `queue`）：

- 入队后若线程已在该进程加载且空闲 → 立即投递；正忙则等回合结束的 idle 生命周期回调投递。
- resume、新线程加载、其他服务实例写库，都由一个 **10 秒轮询** SQLite 变更版本的 watcher 兜底发现并派发。

> 源码：[CLI 入口](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/cli/src/queue_cmd.rs#L29-L62)、[add 只入队不起回合](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/app-server/src/request_processors/thread_queue_processor.rs#L77-L95)、[start 要求线程已加载且空闲](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/app-server/src/request_processors/thread_queue_processor.rs#L186-L228)、[enqueue 与 wake_if_loaded](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/ext/queue/src/service.rs#L265-L280)、[idle 回合结束派发](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/ext/queue/src/service.rs#L549-L566)、[10 秒 watcher](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/ext/queue/src/service.rs#L89-L99)、[上限 100](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/state/src/lib.rs#L109)。

queue 必须经过共享 app-server：本地 daemon 在运行时不允许走内嵌服务（报 `cannot queue through an embedded app server while a local app-server daemon is running`），`--no-daemon` 也被拒绝——这是为了避免消息写进另一个服务实例的内存态。另注意 queue 不支持图片附件；ephemeral 线程不接受排队。

以上为 `0.162.1` 的 CLI 实测和实现。消费由目标回合实际收到的用户消息及响应证明。app-server 的入队、查询和回执关联见[原生回合控制](#turn-control)。

### <a id="exec-resume"></a>codex exec resume 的无头恢复

```bash
codex exec resume <会话UUID> '继续'
```

无头恢复线程并把挂起的 queue 消息一起冲入（🔬 实测：resume 提示词与滞留队列消息在同一轮处理，模型可一并响应）。它走 `thread/resume` 应用服务 API，与 TUI 的 resume 同一条生命周期。

`0.170.0` 的 `codex exec --json` 可用 `-` 从 stdin 读取 prompt。若同时提供位置参数 prompt，管道 stdin 会作为 `<stdin>` 块附加。自动恢复传完整 UUID，命令形式为 `codex exec resume --json <UUID> -`。该版本在独立空 home 用不存在的 UUID 实测返回 `no rollout`，未进入模型回合。需要后续恢复的运行应保留会话文件。

#### <a id="resume-conflict"></a>thread-store conflict

每个线程有跨进程文件写锁 `$CODEX_HOME/thread-writer-locks/<会话UUID>.lock`。另一个进程持有该线程的 live writer（例如 daemon 正在跑这个线程的回合）时，`exec resume` 抢不到锁直接失败（🔬 实测原文，退出码 1）：

```text
Error: thread/resume: thread/resume failed: thread <UUID> already has an active writer (code -32600)
```

此时先定位持有线程的服务。已获准让原后台继续执行时，可以向它 queue 消息或通过 TUI 附加；**要换账号或只查看、保持暂停时，这两种做法不能代替交接**，排队消息还可能开启新回合。持有进程死亡后文件锁随进程释放（🔬 实测：杀掉进行中回合的进程后 resume 成功），但这不是常规恢复步骤：同一后台可能承载其他任务，强制终止也不保证工具清理完成。空闲后台仍持有写者的情况，见[多账号恢复与 goal 生命周期](#account-resume)。

> 源码：[写锁的 WouldBlock 判定与报错文案](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/rollout/src/writer_lock.rs#L42-L79)、[锁冲突映射为 thread-store conflict](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/thread-store/src/local/mod.rs#L341-L360)。

#### <a id="resume-exit-codes"></a>git 检查与退出码

`exec` 默认要求在 git 仓库内运行（沿目录向上找仓库根）；非 git 目录要加 `--skip-git-repo-check`。缺 flag 时（🔬 实测原文，退出码 1）：

```text
Not inside a trusted directory and --skip-git-repo-check was not specified.
```

退出码语义：`1` 是常规错误（上述两种都是），`2` 是用法错误（🔬 实测：给 `exec resume` 传 `-s read-only` 即报 Usage 错误退出 2），`101` 是 Rust 惯例的 **panic** 退出码。panic 不回滚已完成的磁盘写入——文件改动、git 提交是否落盘以仓库实际状态为准，别被 101 吓到；rollout 里表现为回合没有收尾事件，进度按尾部事件判断。

#### <a id="exec-json-terminal"></a>无头调用的原生 JSON 终态

调用 `exec resume --json` 时分开保存请求 UUID 和从 `thread.started.thread_id` 读到的 UUID。只解析完整换行帧，校验原生 UUID 及在同一调用中的一致性。正在运行的调用报告错绑时，停止自己启动的进程并保存两边证据；prompt 可能已经提交，要查实际状态后再决定是否续接。缺少身份时保留未知，新的观察值不得覆盖原恢复目标。

退出后用完整 stdout JSONL 检查最后一轮，`turn.started` 重置之前的终态。`turn.completed` 是成功候选，`turn.failed` 和无法恢复的顶层错误记为失败，工具项错误单独保留。缺终态、解析失败或日志截断时，即使退出 0 也保留未知。合并检查退出状态、用户取消、会话绑定及工作区验收。点号事件属于 CLI JSON，app-server 使用[原生消息与回合接口](#turn-control)。

### <a id="account-resume"></a>多账号恢复与 goal 生命周期

本节按 Codex `0.165.0` 源码核对，适用于账号分别使用独立 `CODEX_HOME` 和后台、但共享会话及写锁的部署。要分别核对**后台是否持有会话、是否有执行中的回合、goal 是否允许自主继续、模型请求使用什么身份**；任一项不能替代其他项。

#### <a id="account-writer"></a>会话写锁与后台占用

一条会话在同一时间只允许一个后台持有 live writer。按 Interrupt 结束当前回合，并不要求后台卸载该会话；退出 TUI 也只断开这个客户端，后台和其他订阅者可以继续存在。因此“已经不输出了”与“另一个账号能够接手”是不同状态。原生 TUI 在中断正在执行的 Active goal 回合时还有额外的暂停动作，单独调用 `turn/interrupt` 则只提交中断；两种入口都应读回最终 goal 和回合状态，不能用按键成功代替验证。锁文件存在本身也不能证明锁仍被持有，删除锁文件更不能作为释放活跃写者的办法。

`0.165.0` 的默认空闲卸载延迟是 1800 秒，且还需满足没有订阅、没有运行任务等条件，不是按 Interrupt 后固定等待一段时间就一定解锁。临时建立另一个连接调用 `thread/unsubscribe`，只能解除该连接的订阅，不能让其他窗口退出。恢复前应核对实际后台和客户端，而不是按窗口名、PID 记录文件或 rollout 静默时间猜测。

> 源码：[interrupt 请求](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/turn_processor.rs#L1622-L1665)、[TUI 额外暂停 goal](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/chatwidget/interaction.rs#L713-L731)、[默认延迟](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/core/src/config/mod.rs#L4100-L4101)、[空闲候选计时](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_lifecycle.rs#L58-L83)、[连接级 unsubscribe](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L1079-L1104)。原生后台的连接和进程管理归属见[进程的管理归属](#app-server-ownership)。

公开应用服务 API 没有可直接调用的 `thread/unload` 或 `thread/close`；`thread/closed` 是通知。`thread/archive` 会关闭线程并执行归档，`thread/unarchive` 再恢复归档状态。这是有磁盘与索引副作用的生命周期操作，不是无副作用的“解锁按钮”，也不是一次不可分割的账号交接。

> 源码：[请求方法](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/common.rs#L583-L597)、[关闭通知](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/common.rs#L1983)、[归档前关闭](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L1107-L1139)、[归档处理](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L1757-L1848)、[取消归档](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L2161-L2189)。

#### <a id="resume-goal"></a>打开会话与启动 goal

**恢复聊天上下文不等于授权 goal 继续研究。** 服务端恢复 goal runtime 时只接续 Active 状态，但完整 TUI 流程还会询问是否恢复暂停的 goal。命令行直接 resume、TUI 历史选择和 agents 总览都有相关调用路径；只检查启动参数里有没有 UUID，覆盖不了界面里后选中的会话。

> 源码：[服务端恢复](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/ext/goal/src/runtime.rs#L412-L433)、[启动恢复](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app/startup.rs#L1138-L1148)、[历史选择](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app/session_lifecycle.rs#L1477-L1486)、[agents 总览](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app/agents_overview.rs#L903-L907)。

该版本的 `Resume paused goal?` 弹窗对 `paused`（暂停）、`blocked`（阻塞）和 `usageLimited`（用量受限）状态开放，默认选项是 **Resume goal**。确认它会发送把 goal 改成 Active 的请求。因此只读回“当前没有 Active goal”，不足以保证随后打开 TUI 不启动研究；也不能凭额度受限状态认定以后不会执行。批量模拟按键时，空闲输入、默认选项和旧画面尤其需要逐步核实。

> 源码：[提示条件与启动动作](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app/thread_goal_actions.rs#L54-L85)、[菜单默认选项](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/chatwidget/goal_menu.rs#L39-L70)。这些代码证明存在启动路径，不能单凭它们断言某次历史事件究竟由哪个客户端或按键触发。

获准恢复会话并保持暂停时，先按[原生目标状态与暂停](#goal-control)读回 goal，仅处理获准的状态变更，再检查是否有在途回合。保持原目标、预算、累计记录和已完成状态。进入 TUI 后按上面的弹窗行为验收。

#### <a id="account-handoff-checks"></a>跨账号接管的检查顺序

对指定会话的接管，应在已授权范围内依次进行；其中任一步无法证实，就停在当前状态并报告，而不是试着 resume 看会不会开始运行。

1. **定位会话与后台**：确认共享存储、原会话 ID、实际 cwd／分支／未保存成果，以及旧后台和目标账号后台。保存可取得的会话树、goal 状态、目标、预算和累计记录，核对持久队列、活动回合与工具进程。
2. **核查完整子树**：根线程空闲不能替代子任务空闲。默认 `thread/list` 来源过滤会遗漏子代理，`loaded/list` 也不能证明列出了全部内部节点；持久子树与当前后台的 live 子树还可能不同。存在隐藏、临时、分散持有或无法解释的节点时，停止自动接管。
3. **落实暂停**：按用户指令处理可直接控制的 goal 和当前回合，读回确认没有新回合或后台工具仍在执行。已完成状态和预算限制保持原有约束。V2 ThreadSpawn 子任务可能不接受公开 `goal/set`，遇到这种情况不能绕过 API 写数据库。
4. **释放旧写者**：优先协调旧客户端退出并确认原生后台卸载。若考虑归档／取消归档，需要另行确认对目标 thread-spawn 子树的影响和授权；其范围合并持久 agent graph 与所调用后台的 live 子树，不等于任意 fork 历史或外部编排的完整任务树。遇到超时、断连或中途失败，先只读核对实际归档与写者状态，不能盲重试、伪称回滚成功。
5. **在目标后台恢复并验收**：通过已准备好的禁止意外启动机制恢复原会话，核对真正接手的后台身份、原 ID／树／goal／预算、模型／provider／强度／权限，以及没有意外开启回合。不能偷偷转连旧后台以消除占用报错，否则实际执行仍可能消耗旧账号额度。

> 源码：[线程来源与祖先过滤](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1437-L1440)、[祖先条件](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1487-L1491)、[内部线程的列表过滤](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L2977-L2982)、[持久与 live 子树](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/core/src/thread_manager.rs#L1085-L1117)、[子任务直接输入限制](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_input.rs#L11-L33)、[goal 请求的门禁](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L326-L380)。

#### <a id="resume-accounting"></a>执行身份与额度

额度归属看**实际发出上游模型请求的后台身份和 provider**，不是会话创建者、窗口标题或启动函数名。账号 B 的窗口连接着账号 A 的后台时，窗口名不会把 B 的凭据传给 A；真正转交给 B 的后台后，后续请求才采用 B 的执行身份。第三方 provider 还要分别核实其端点与认证，不能一律按订阅账号推断。

单纯读取历史不等于发出模型请求，但恢复会话可能触发已有 queue 或 Active goal；“打开界面”不能作为零模型用量保证。goal 的 token 累计量参与 token 预算，耗时用于 goal 进度记账；二者不直接等于订阅账单或账号剩余额度。报告时分别记录后台身份、是否实际开启回合、goal 累计量和账号额度遥测，避免混为一个数字。

> 源码：[后台建立 AuthManager](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/lib.rs#L596-L605)、[按 provider 与当前认证解析请求](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/core/src/client.rs#L1161-L1184)。后台与客户端的认证边界见[账号与存储边界](#cc-switch-storage)，订阅统计与第三方本地统计见[账号活动与额度](#usage-accounting)。模型容量不足、网络超时和账号额度耗尽应分别取证，不能只凭 `high demand` 或 `Reconnecting` 认定额度耗尽。

#### <a id="manual-session-maintenance"></a>按需运行的外部维护脚本

需要人工处理某一次占用、而不更改 Codex 本体或启动入口时，可使用[按需维护脚本](../scripts/codex-session-maintenance.py)。控制接口已核对 `0.165.0`／`0.166.0`；脚本只连接指定账号**已经运行**的后台，不登录、不启动／重启后台、不发 `thread/resume`、`turn/start`、goal Active 或 TUI 按键。

先从原会话的 `/status` 取得 UUID，核对实际持有它的后台及 `CODEX_HOME`；`--home` 是本次连接的源账号目录，不会自动换成另一个账号。以下命令从本 skill 根目录运行，替换占位符：

```bash
uv run scripts/codex-session-maintenance.py inspect \
  --home '<account-home>' --thread '<thread-id>'

uv run scripts/codex-session-maintenance.py pause \
  --home '<account-home>' --thread '<thread-id>' \
  --apply --audit-dir '<private-audit-dir>'
```

默认和缺少 `--apply` 的调用只检查。`pause` 只修改既有 goal 的状态，保留目标、预算、累计记录与终态；当前回合可能仍在运行，**明确要中断这一轮时**，在 `pause --apply` 后加 `--interrupt`。脚本不会新建 goal、清空队列或中断其他后台。审计目录必须本人所有且为 `0700`；记录只含元数据和目标摘要，不保存历史正文、账号邮箱或凭据。内部 GoalID 能从已有 goal 库只读取得时会直接比较；不能取得时明确标为未核验，`release` 会停止，不用文字相同代替 ID 证据。

若原后台仍持有一个空闲的标准根会话，先人工检查并停止旧窗口、子任务和脱离终端的工具，再显式执行：

```bash
uv run scripts/codex-session-maintenance.py release \
  --home '<source-account-home>' --thread '<thread-id>' \
  --apply --reviewed-idle --audit-dir '<private-audit-dir>'
```

`--reviewed-idle` 是操作者对人工检查的确认，**不是程序证明了完整子树**。脚本仍拒绝已发现的活动回合、排队、子会话、分散写者、不明后台终端、custom 来源、fork 和已归档成员；复杂任务按[跨账号接管的检查顺序](#account-handoff-checks)逐项人工处理。原写者已经释放时只暂停 goal，不归档；确需释放时才通过归档／取消归档处理所选单根会话，不删除锁文件、不写原生数据库，也不自动接管或继续工作。

原生归档有副作用且可能部分成功。脚本在每次写入前留审计，超时或出错后停止，不盲重试、不假称回滚。若审计确认所选 UUID 留在归档中，可在再次核对空闲状态后，用同样的 `--apply --reviewed-idle --audit-dir` 参数执行 `restore`；它只取消该 UUID 的归档，不递归恢复孩子、不加载运行时。无法确认的情况保留现场再处理。

完成后**退出旧 TUI，再用目标账号入口重新打开原 UUID**；出现 `Resume paused goal?` 时明确选 **Leave paused**。不要把旧只读页的 **R / retry** 当作“只恢复显示”：2026-10-30 的一次现场中，TUI `0.165.0`、后台 `0.166.0`，外部已读回 Paused 后，仅发送一次 `r`（未发 Enter），随后仍观察到 Active 和一个新回合，之后再次暂停并中断。只确认这一现场顺序，尚未证明是缓存动作重放、默认确认或其他客户端触发。

> `0.166.0` 的[goal 请求](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L867-L916)、[队列读取](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L935-L980)、[后台终端读取](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1246-L1277)与所查 `0.165.0` 对应定义一致；这不表示所有运行语义均相同。只读页重附着及恢复后的提示见[恢复路径](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app/session_lifecycle.rs#L1477-L1486)，默认选项见[goal 菜单](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/chatwidget/goal_menu.rs#L39-L70)。

#### <a id="resume-guard"></a>恢复入口的保护范围

若用本地中转程序保护原生 TUI，应在它实际发送 `thread/resume` 时检查具体会话，而不是只匹配 `resume <UUID>` 的命令参数。中转还需在转发恢复前落实暂停，并独立约束随后把 goal 改成 Active 的请求；原生弹窗确认与手动 `/goal resume` 会使用同一种启动请求，并都可标记为用户来源，单看方法或 `origin:"user"` 无法证明用户是否另行明确授权。需要单独的、有会话与当前接管身份约束的启动授权；不能把省略状态的新 goal 请求当作无害写入直接放行。

这种保护只覆盖经过它的客户端。旧窗口、直接连接原生 socket 的程序，以及后台内部 goal 工具和自动恢复路径，仍须分别协调；同一用户下的普通中转不是安全隔离，不能承诺所有进程永不启动 goal。客户端间还需防止旧连接在接管后重新写入；一把只在操作期间持有的外部锁，不能独自禁止原生后台继续运行。

自定义 Unix 中转端点在原生 TUI 中按 Remote 路径处理，不等同于验证过的 LocalDaemon：需明确传递 cwd，并测试权限、配置与 executor；该路径会拒绝 `--add-dir`。传输是 Unix socket 上的 WebSocket，需要保留请求／响应、审批、通知和连接关闭语义。安装前说明这些交互差异，不能把它包装成已与原生完全等价的永久修复。

> 源码：[显式远端分支](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/lib.rs#L1056-L1092)、[本地后台验证](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/startup_orchestration.rs#L109-L134)、[远端 add-dir 限制](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/startup_orchestration.rs#L21-L25)、[Unix WebSocket 客户端](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-client/src/remote.rs#L782-L838)。

### <a id="rate-limit"></a>限流的判读与退避

rollout 的 `token_count` 事件自带权威限流遥测：`rate_limits` 含 `used_percent`、`window_minutes`、`resets_at`、credits 余额与套餐类型（🔬 本机会话实测可见 `used_percent: 33.0`、`window_minutes: 10080`）。监控脚本直接从 rollout 尾部读这份数据，比盯 UI 弹窗可靠。

`high demand`、`Reconnecting`、`stream disconnected`、远端 compact 失败或很快结束的空回合，都需要结合实际服务错误和账号遥测判断：可能是模型容量、网络、认证或额度问题，单凭提示词不能归因为额度耗尽。已证实额度受限时按窗口退避；恢复期间仍按[多账号恢复检查](#account-handoff-checks)处理执行账号与 goal。只有明确授权继续时才 queue 消息；queue 不是按额度重置时间触发的定时器，也不保证卸载的线程自行恢复，投递前提见[投递机制](#queue-mechanism)。

## <a id="terminal-clipboard"></a>终端界面与 Zellij Web 复制

WSL2 中使用 Codex 0.162.1、Zellij 0.44.3 Web client 时，曾出现 Codex 显示 `Copied`，浏览器剪贴板却没有更新：Codex 捕获拖选后，调用 PowerShell 复制到 Windows 宿主；宿主复制成功、且未检测到 SSH / tmux 环境时，就结束复制。Zellij 自己的拖选复制仍可用。

> 源码：[复制路由与 SSH 检测](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/tui/src/clipboard_copy.rs#L167-L247)、[WSL PowerShell 复制](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/tui/src/clipboard_copy.rs#L277-L326)。以下方法在上述环境中以独立 Chromium 会话实测，含中文复制。

**普通终端界面**：在实际使用的 `$CODEX_HOME/config.toml`（默认 `~/.codex/config.toml`）已有的 `[tui]` 段中设置，重开 Codex：

```toml
[tui]
alternate_screen = "never"
```

备用屏幕用于全屏重绘、退出后恢复 shell 画面；该版本 Codex 将全屏界面与主界面鼠标捕获关联。设为 `never` 后，普通终端滚动输出的拖选交给 Zellij，浏览器复制恢复；`/copy` 仍使用 Codex 的复制后端。使用独立 `CODEX_HOME` 的启动入口需分别配置。

> 来源：[备用屏幕配置](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/core/config.schema.json#L4547-L4554)、[全屏状态与鼠标捕获](https://github.com/openai/codex/blob/rust-v0.162.1/codex-rs/tui/src/tui.rs#L761-L806)。

**翻页取舍**：按 Codex 0.163.0 源码，`alternate_screen = "never"` 会关闭主界面由 Codex 管理的历史视图，即使 `fullscreen_transcript = true` 也一样；主聊天的 PageUp/PageDown 历史滚动处理随之停用。Zellij 用 `Write` 将 `Alt u`/`Alt d` 映射成 PageUp/PageDown 时，只是在向 Codex 发送按键，不会改为滚动 Zellij 的终端历史。保留 `never` 时，可用 Zellij 自身的滚动操作，或先按 `Ctrl+T` 打开独立的历史查看界面再翻页。

> 来源：[备用屏幕策略](https://github.com/openai/codex/blob/rust-v0.163.0/codex-rs/tui/src/lib.rs#L2172-L2193)、[启动时选择历史视图](https://github.com/openai/codex/blob/rust-v0.163.0/codex-rs/tui/src/lib.rs#L1952-L1967)、[历史视图归属条件](https://github.com/openai/codex/blob/rust-v0.163.0/codex-rs/tui/src/transcript_mode.rs#L12-L23)。这是源码核验；Ctrl+T 的查看界面与主聊天使用不同的输入路径，禁用备用屏幕不等于所有界面都不能翻页。

**保留全屏界面**：若还要主聊天的 PageUp/PageDown 翻页，移除 `alternate_screen = "never"` 恢复默认，再让 Codex 启动时继承 `SSH_TTY=/dev/tty`。该版本只检查 `SSH_TTY` 是否存在，随后即使宿主复制成功，也会通过 OSC 52 向终端转发复制请求；Zellij Web 再写入浏览器所在设备的剪贴板。实测拖选与 `/copy` 菜单均可用。这里借用 SSH 环境检测，设置变量本身不会建立 SSH 连接；`/dev/tty` 是当前控制终端的设备路径。

变量可仅在启动 Codex 时设置，也可通过 Zellij 的 `env` 块统一注入；配置位置及作用范围见 `software` skill 的 Zellij 章节。

## <a id="desktop-projectless"></a>桌面端 projectless 会话的目录与提示词

ChatGPT 桌面端的 Codex projectless 会话（不依附已有项目的聊天）有一套生成工作目录、指定交付目录并注入提示词的机制。下面记录的是 **2026-09-07 桌面端提取样本**：提示词把会话目录描述为用户 `Documents/Codex` 下的生成目录；配置了独立交付目录时，要求把中间文件放在 `work/`，把交付物放在指定路径，并只链接该路径下的交付文件。

这套目录约定属于闭源桌面客户端的行为，不能当成开源 Codex CLI 在任意工作目录中都会注入的默认提示词。提示词表达文件组织要求，本身不等于文件系统沙箱或写权限强制限制。

> 来源：历史会话记录将下列函数定位到桌面应用的 `resources/app.asar`。留存提取文件的 SHA-256 为 `90a7ba29257f8c3253b0977fa2efe40cf5742dc2c8896ed8d94c07df96dbe55b`，本次读回校验一致。这里保存的是历史提取证据，没有据此确认所有桌面端版本均使用同一函数；开源侧的相关概念另见[开源 Codex 中的 projectless](#projectless-open-source)。

### <a id="desktop-projectless-source"></a>模板函数原文

下面保留提取文件中的原样函数，包括压缩后的变量名和 `.join()` 中的实际换行；函数返回一段按行拼接的提示词。

```js
function et({cwd:e,projectlessOutputDirectory:t,projectlessWorkspaceBrowserRoot:n}){let r=t??n??e;return[`### Projectless Chat`,`This projectless thread starts in a generated directory under the user's Documents/Codex folder.`,`The generated directory name is only a filesystem identifier. Do not infer the user's language, locale, or preferences from its name or path, even if it resembles a language code such as 'ru'.`,`Prefer answering inline in chat unless using local files would make the result more useful.`,...t!=null&&t!==e?[`Use work/ for intermediate files, scratch analysis, scripts, drafts, and temporary assets. Use ${r} only for user-facing deliverables that should appear as outputs.`,`When referring to saved deliverables in the final response, link only files from ${r}.`]:[`When using local files for this projectless thread, write scratch files, drafts, generated assets, and other outputs under ${r}.`],`Do not write directly in the home directory unless the user explicitly asks.`].join(`
`)}
```

`r` 是最终插入提示词的路径，取值逻辑用完整参数名表示为：

```js
r = projectlessOutputDirectory ?? projectlessWorkspaceBrowserRoot ?? cwd
```

`??` 只在左侧为 `null` 或 `undefined` 时回退，不会跳过空字符串：先用独立交付目录，再用 projectless 工作区的文件浏览根目录，最后用当前工作目录 `cwd`。原函数的 `t`、`n`、`e` 分别对应这三个参数；它不检查路径是否存在，也不自行拼接 `outputs`。

函数还按 `t != null && t !== e` 选择目录提示。这里比较的是传入值，不是解析后的文件系统路径是否指向同一位置。

| 参数条件 | 返回的目录约定 |
|---|---|
| `projectlessOutputDirectory` 既非 `null` 也非 `undefined`，且不等于 `cwd` | 中间文件用 `work/`；交付物和最终回复的交付链接只用 `${r}` |
| `projectlessOutputDirectory` 为 `null` / `undefined`，或等于 `cwd` | 中间文件、草稿、生成资产及其他输出统一写入 `${r}`；不注入 `work/` 与交付目录分离的那两句 |

> 历史桌面端取证还记录了由应用固定创建 `outputs` 目录，当时 `r` 指向生成会话目录下的 `outputs`。这一创建行为的依据是桌面端检查记录，**不是该模板函数，也不是开源仓库未匹配到 `outputs` 的搜索结果**；留存函数本身没有创建目录的调用。复核具体建目录实现需另查相应桌面端构建。

### <a id="desktop-projectless-prompt"></a>独立交付目录分支的提示词原文

满足 `t != null && t !== e` 时，函数返回以下完整文本。这里按模板保留 `${r}`，实际注入时替换成上面选出的路径。

```text
### Projectless Chat
This projectless thread starts in a generated directory under the user's Documents/Codex folder.
The generated directory name is only a filesystem identifier. Do not infer the user's language, locale, or preferences from its name or path, even if it resembles a language code such as 'ru'.
Prefer answering inline in chat unless using local files would make the result more useful.
Use work/ for intermediate files, scratch analysis, scripts, drafts, and temporary assets. Use ${r} only for user-facing deliverables that should appear as outputs.
When referring to saved deliverables in the final response, link only files from ${r}.
Do not write directly in the home directory unless the user explicitly asks.
```

### <a id="desktop-projectless-fallback"></a>统一写入目录分支的提示词原文

不满足上述条件时，函数用一条统一写入要求替换中间的两条目录约定，完整文本如下：

```text
### Projectless Chat
This projectless thread starts in a generated directory under the user's Documents/Codex folder.
The generated directory name is only a filesystem identifier. Do not infer the user's language, locale, or preferences from its name or path, even if it resembles a language code such as 'ru'.
Prefer answering inline in chat unless using local files would make the result more useful.
When using local files for this projectless thread, write scratch files, drafts, generated assets, and other outputs under ${r}.
Do not write directly in the home directory unless the user explicitly asks.
```

### <a id="projectless-open-source"></a>开源 Codex 中的 projectless

开源 Codex 也使用 `projectless` 一词，但项目识别、信任处理和遥测元数据与桌面端模板是不同机制。以下源码核对锁定到 2026-09-21 的提交 `f747d23d4bc8a167207fb1c411e221022391fdbb`，不把它称为持续有效的“最新 HEAD”。

**项目识别与信任**：配置加载器在未忽略项目配置且存在 `cwd` 时，检查其发现范围内没有项目根标记、没有 Git checkout 根、没有项目级 `.codex` 配置层，三者同时满足才标为 `is_projectless`。跳过这一发现过程时，标志仍为初始的 `false`。app-server 在 `thread/start` 中据此排除隐式项目信任的持久化；这不负责选择 `work/` 或 `outputs/`，也不表示撤销显式信任或绕过权限检查。

> 源码：[发现条件与初值](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/config/src/loader/mod.rs#L332-L333)、[projectless 判定](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/config/src/loader/mod.rs#L404-L406)、[隐式授信分支](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/app-server/src/request_processors/thread_processor.rs#L1361-L1376)。没有项目配置层与缺少 `config.toml` 不等价：发现项目级 `.codex` 目录但没有配置文件时，也会[加入空配置层](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/config/src/loader/mod.rs#L1740-L1750)。

> 引入这组改动的提交为 [Avoid persisting project trust for projectless directories (#46328)](https://github.com/openai/codex/commit/608e4cc9a132c2aa7754b10585d88ca34182d741)，提交日期为 2026-09-18。目的在于避免先在无项目目录启动任务、保存信任后，自动预先批准以后新加入的项目配置。它晚于 9 月 7 日的桌面端样本，只能作为后续开源旁证，不能倒推为当时桌面端的实现。

**客户端遥测标签**：`workspace_kind()` 从 `responsesapi_client_metadata` 读取 `workspace_kind`；这里消费客户端传入的值，不根据 `cwd` 自行判定是否为 projectless。**不要把它写成从 `responses_api_metadata` 读取**，后者在该实现中是另一路透传配置。

> 源码：[客户端元数据、另一组透传元数据及标签读取器](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/core/src/turn_metadata.rs#L363-L391)、[`workspace_kind` 键常量](https://github.com/openai/codex/blob/f747d23d4bc8a167207fb1c411e221022391fdbb/codex-rs/core/src/turn_metadata.rs#L51)。读取通道的存在不能单独证明 9 月 7 日桌面端确实发送了该标签或经过该通道。

> 此前的全仓及历史检索记录以 `f747d23d4b` 为快照，报告未匹配到 `### Projectless Chat`、`projectlessOutputDirectory`、`projectlessWorkspaceBrowserRoot` 及模板特征句；本轮未重跑这项全历史搜索。该记录说明未找到这段桌面端模板的开源出处，不意味着开源 Codex 完全没有 projectless 概念，也不能仅由搜索未命中推断目录由谁创建。

因此，目录约定与提示词的直接依据是留存的桌面端提取样本；开源侧的信任判定和客户端标签应独立引用，不能代替模板与建目录代码的出处。

## <a id="usage-accounting"></a>用量与额度

Codex 的账号 token 活动图、剩余额度窗口、请求服务档位和本地会话统计各有自己的口径。活动图和额度窗口以 `codex-cli 0.153.4` 为基线，服务档位的客户端行为按 `0.172.0` 核对。DSH 输入区的轮／步数、计时、缓存和输入输出口径见 [DSH 会话统计条](dsh.md#session-statistics)。

### <a id="usage-profile"></a>账号活动图

裸 `/usage` 先打开菜单；选择 **Show usage**，或直接输入 `/usage daily`、`/usage weekly`、`/usage cumulative`，才显示 Token activity。图表通过 `account/usage/read` 请求所连接的 app-server，服务使用自己的 `AuthManager` 身份向 ChatGPT 后端查询 profile；通常是 `GET https://chatgpt.com/backend-api/wham/profiles/me`，另一种后端路径为 `/api/codex/profiles/me`。

图中的 lifetime 和每日 token 桶来自服务端响应，**不是扫描当前系统用户的本地会话目录或 SQLite 得出的总数**。这里的“账号”是上游认证身份及所选账号／工作区上下文；切换 Linux 用户、`CODEX_HOME` 或客户端实例，不会自动获得另一份 ChatGPT 身份。同一上游身份可以在不同本地用户下看到相同统计。

> 源码：[Usage 菜单](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/tui/src/chatwidget/usage.rs#L48-L72)、[用量和额度的 RPC](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/tui/src/app/background_requests.rs#L799-L823)、[app-server 选择认证身份并取得 profile](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/app-server/src/request_processors/account_processor.rs#L1216-L1308)、[profile HTTP 路径](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/backend-client/src/client.rs#L351-L363)。

每次打开活动图会发起查询，但认证另有内存缓存；改磁盘上的登录材料不等于既有后台立即换号。图表按服务端日期字符串合并 token 桶，前端不按模型价格或缓存折扣加权；前端使用 UTC 判断“今天”，不能据此推定服务端每日桶的完整划分规则、更新延迟或计数公式。

> 源码：[认证缓存读取及外部身份重载](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/login/src/auth/manager.rs#L2341-L2361)、[日期桶求和](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/tui/src/chatwidget/tokens/chart.rs#L384-L420)、[前端日期基准](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/tui/src/chatwidget/tokens.rs#L74-L75)。本地日志与云端数字不一致时，还需对齐时间范围、缓存是否已含在输入中、继承／重试去重，以及其他客户端和设备的调用范围。

`/status` 中的**账号额度窗口**另走 `account/rateLimits/read` → `/wham/usage`，返回已用比例、窗口长度和重置时间；`/usage` 菜单中的额度重置功能也不是 token 活动图。不能用活动图的累计 token 直接换算某档订阅还剩百分之几，更不能把 API 价格权重当成已公开的订阅扣额公式。

> 源码：[额度查询分支](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/tui/src/app/background_requests.rs#L799-L810)、[额度 HTTP 路径](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/backend-client/src/client/rate_limit_resets.rs#L83-L88)。这里限定 `/status` 的额度字段，不把它同时展示的会话配置和会话 token 数都归为账号统计。

### <a id="usage-third-party"></a>第三方客户端调用

第三方客户端调用订阅后端时，额度归属取决于实际使用的上游账号；它维护的本地统计与 OpenAI 的账号活动图是两套记录。客户端名称、本地系统用户或代理访问 key，都不能单独证明最终使用哪个账号。

**第三方调用是否完整显示在 `/usage` 活动图中，公开客户端源码不足以确定。** 使用相同后端和账号不能证明每笔都被收录；活动图未显示或尚未更新，也不能当作请求不消耗订阅额度的证据。

> 源码：[Codex 读取云端 profile](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/backend-client/src/client.rs#L351-L363)。客户端只取得聚合结果，未给出服务端的入账、去重和第三方覆盖规则，因此不能将 `/usage` 概括为“只统计官方客户端”，也不能保证它完整覆盖所有第三方调用。

### <a id="service-tier"></a>`service_tier` 服务档位与扣额倍率

`service_tier` 选择请求的服务档位，影响生成速度和额度消耗或计费。Codex CLI 可在 `$CODEX_HOME/config.toml` 顶层设置，Responses API 可按请求传入。它独立于模型选择（`model`）和推理强度（`model_reasoning_effort` / `reasoning.effort`）。API 响应若有 `service_tier` 字段，以它为准核对实际档位。 [Codex 配置参考](https://learn.chatgpt.com/docs/config-file/config-reference) · [Responses API 参数](https://developers.openai.com/api/reference/resources/responses/methods/create)

| 档位 | Codex CLI `0.172.0` 与 Responses API 行为 | 速度与费用（以 `gpt-6.2-sol` 为例） |
|---|---|---|
| `default` | CLI 选择客户端的 Standard，跳过模型目录推荐的默认档位，并省略请求 JSON 中的 `service_tier`。直接调公开 API 时，显式传 `"default"` 选择 Standard，省略字段或传 `"auto"` 则按 API 项目设置选档 | Standard 为 1× 基准。短上下文每百万输入、缓存输入和输出 token 分别为 $2、$0.10 和 $10 |
| `fast` | CLI 将 `"fast"` 映射为 `"priority"`，发送时检查功能开关和模型目录。公开 API 对支持的模型接受这两个值 | Codex 订阅内额度、已购 Credits、适用的企业按量用量和 API 费率均为 **2×**。Fast 与 Standard 共用该模型的 API 速率限额，流量增长过快时，请求可能按 Standard 处理和计费 |
| `ultrafast` | CLI 和 API 均使用 `"ultrafast"`，可用性取决于模型和账号权限。API 有独立速率限额 | Codex 的 token 生成速度最高为 Standard 的 4.5×，订阅内额度始终按 **6×** 扣减。适用的已购 Credits、企业按量用量和 API 费率在太平洋时间 2027 年 2 月 28 日（含）前为 **3×**，3 月 1 日起为 **6×** |
| `flex` | 公开 API 的高延迟低价档。CLI 可解析并转发 `"flex"`，是否接受由模型和提供方决定 | 支持的模型按 Batch token 费率计价，容量不足时可能返回 `429`。GPT-6.2 Sol 和 Astra 需选择其他可用档位 |

> Codex CLI [`rust-v0.172.0`](https://github.com/openai/codex/releases/tag/rust-v0.172.0) 源码。[配置和开关](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/src/config/mod.rs#L4378-L4394) · [档位别名](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/protocol/src/config_types.rs#L533-L554) · [模型目录默认值](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/tui/src/service_tier_resolution.rs#L49-L73) · [请求档位过滤](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/protocol/src/openai_models.rs#L1139-L1155) · [HTTP 和 WebSocket 序列化](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/codex-api/src/common.rs#L407-L473)
>
> 加速幅度随模型变化。例如 Codex 文档给出的 GPT-6.2 Astra Fast token 生成速度约为同模型 Standard 的 1.5×。公开 API 的 Scale Tier 面向 GPT-5.6 发布前的适用模型。 [Codex 速度](https://learn.chatgpt.com/docs/agent-configuration/speed) · [Codex 扣额倍率](https://learn.chatgpt.com/docs/pricing#speed-multipliers) · [Sol API 价目](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [API Fast 限额](https://developers.openai.com/api/docs/guides/fast-mode#rate-limits-and-ramp-rate) · [API Ultrafast](https://developers.openai.com/api/docs/guides/ultrafast-mode) · [Flex](https://developers.openai.com/api/docs/guides/flex-processing) · [Scale Tier](https://openai.com/api-scale-tier/)

### <a id="api-credit-promo-byok"></a>ChatGPT 订阅 API 赠金与 Codex BYOK

符合条件的 ChatGPT Pro 和 Business 订阅可为关联的 OpenAI API 组织领取 API 赠金。用该组织的项目 API Key 直接调用 `POST /v1/responses`（例如通过 OpenAI Python SDK）可以使用赠金，同时受项目和模型权限、速率限额及余额约束。Codex 的 API Key 登录（BYOK）受赠金限制，已有使用关联组织 Key 的 Codex 请求返回 HTTP `400 codex_byok_restricted_by_api_credit_promo`。在 Python 中使用 API Key 调用 Codex SDK 或启动 Codex CLI 时，仍走 Codex 的 BYOK 路径。 [API 赠金适用范围](https://developers.openai.com/api/docs/guides/chatgpt-api-credits#what-the-credits-cover) · [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)

> 主动取消赠金关联会立即撤销未使用的赠金。若已发放赠金，重新关联须等本次赠金周期结束。解绑后 Codex 能否恢复 API Key 调用需另行核验。 [组织绑定与赠金说明](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions)

## <a id="context-compaction"></a>上下文窗口与自动压缩

Codex 需要分别知道模型可用的上下文窗口，以及历史增长到多少 tokens 时开始自动压缩。前者是客户端的预算上限，后者是提前收缩历史的触发线；只改其中一个，不能完整表达长上下文策略。

> [Codex Configuration Reference](https://developers.openai.com/codex/config-reference/) 将 `model_context_window` 定义为当前模型可用的上下文窗口，将 `model_auto_compact_token_limit` 定义为自动压缩历史的 token 阈值；后者不设置时使用模型默认值。

### `config.toml` 配置

用户级配置写在 `~/.codex/config.toml`。下面这组配置选择 GPT-5.6 Sol，把 Codex 的上下文预算设为 1,000,000 tokens，并在 800,000 tokens 时触发自动压缩：

```toml
model = "gpt-5.6-sol"
model_context_window = 1000000
model_auto_compact_token_limit = 800000
```

这三个键必须位于 TOML 顶层；最稳妥的放法是写在第一个 `[projects.…]`、`[profiles.…]` 或其他表头之前。否则它们会归入前一个 TOML table，而不再是全局模型配置。

GPT-5.6 Sol 的模型 ID 是 `gpt-5.6-sol`，`gpt-5.6` 是指向它的别名。该模型的官方上下文窗口是 1,050,000 tokens，因此上面的 1,000,000 是低于模型规格的保守预算；800,000 的压缩线在配置窗口内留下 200,000 tokens 缓冲。

> 模型 ID、别名、1,050,000-token 上下文窗口与 128,000-token 最大输出见 [GPT-5.6 Sol model page](https://developers.openai.com/api/docs/models/gpt-5.6-sol)。`model_context_window` 只告诉 Codex 如何预算已有能力，不能把后端不支持的模型扩成更大的上下文。

`model_auto_compact_token_limit_scope` 控制阈值的计数范围：默认值 `total` 统计全部活动上下文；`body_after_prefix` 只统计压缩后保留前缀之外继续增长的正文。没有反复压缩后的特殊计数需求时，不必显式设置。

### 加载验证

编辑完成后启动新的 Codex 进程，让它重新读取配置。先运行一个不发起模型任务的命令，可检查 TOML 是否能被当前 CLI 正常解析：

```bash
codex features list
```

该检查只能证明配置文件成功加载，不能证明账户已经获得模型权限，也不能证明一次端到端请求实际占用了 1M tokens。模型可用性仍由当前账户和服务端决定。

> 🔬 2026-08-20 在 `codex-cli 0.148.0` 上实测：上述三项写入用户级配置后，`codex features list` 返回成功；这是配置解析检查，不是 1M 请求压力测试。

### <a id="compaction-runtime"></a>压缩触发与运行路径

自动压缩由 Codex harness 管理活动历史、判断阈值并发起；压缩状态可以由 OpenAI 后端生成，随后由 harness 安装为下一轮上下文。判断某次压缩使用什么机制，要同时核对客户端版本、provider、请求内容和会话存档。

在下述 `0.162.0` 实测路径中，harness 把当前模型指令和历史消息送到 OpenAI，在输入末尾加入 `compaction_trigger`。后端返回保留的消息和带 `encrypted_content` 的 `compaction` item；存档中的 `compacted.message` 为空，`replacement_history` 保存新的活动历史。后续推理携带这份压缩状态继续执行，具体保留内容通过后续回忆测试核验。

> 🔬 2026-10-09，Codex app-server `0.162.0`、ChatGPT 订阅登录、OpenAI provider、`gpt-6.1-sol` / `xhigh`：独立进程的请求 trace 与 rollout 对照确认上述结构。加密 item 是不透明状态，JSONL 中的空 `message` 应结合 `replacement_history` 解读。

Codex 当前远端路径可通过 Responses 流执行压缩；定位 HTTP 接口时应检查实际传输日志。公开 API 另提供独立的 `/responses/compact`，以及在普通 `/responses` 中用 `context_management.compact_threshold` 启用的服务端自动压缩。后者由服务端判断阈值，和 Codex 本地阈值触发请求属于不同的控制方式。

> 本节所述 Codex 路径以实测为准。公开 API 的用法阅读入口为 [Compaction](https://developers.openai.com/api/docs/guides/compaction)，2026-10-09 查阅；API 文档只说明接口能力，Codex 是否采用某个接口仍需运行时证据。

压缩频率取决于活动上下文增长和阈值计数范围。文件读取、工具输出、模型输出和新增指令都会影响增长；统计频率时应按同一版本、同一角色、实际工作时段记录压缩事件，空闲时间单列。增大上下文预算并提高压缩线，可以延后达到阈值的时刻；一次求解能否在两次压缩之间完成，仍取决于任务规模和历史增长速度。

### <a id="compact-prompt"></a>自定义压缩提示词

`compact_prompt` 是用户级 `config.toml` 的顶层字符串配置，例如：

```toml
compact_prompt = "保留当前目标、关键决策、失败尝试、约束和下一步。"
```

配置文档还提供 `experimental_compact_prompt_file`，用于从文件读取覆盖提示词。核验时分别确认配置被解析、当前会话采用该配置、提示词进入压缩请求，以及压缩后的实际行为。

> 配置项阅读入口：[Configuration Reference](https://learn.chatgpt.com/docs/config-file/config-reference)，2026-10-09 查阅。文档将这些键描述为压缩提示词覆盖入口；具体运行路径是否使用覆盖值，按下述实测条件判断。文件覆盖入口未在本次实验中测试。

**在本次 `0.162.0` 的 OpenAI 远端压缩路径上，`compact_prompt` 成功读取，但未进入记录的压缩请求，修改它未显示出对压缩行为的影响。** 这个结论同时覆盖会话配置覆盖和隔离的用户级配置。其他版本、provider 或文字交接摘要路径需要另测；二进制包含默认摘要提示词，只能说明存在该文本，实际采用哪条路径仍看运行证据。

### <a id="compaction-experiment"></a>压缩提示词对照实测

2026-10-09，用独立 `CODEX_HOME` 和 stdio app-server `0.162.0`，以 `gpt-6.1-sol` / `xhigh`、OpenAI provider、ChatGPT 订阅登录执行实验。固定合成会话包含 12 个任务事实、一个已废弃的旧值、下一步和约束，并混入无关观察；事实放在 assistant 历史中，压缩后保留的明文消息不含这些事实。各组从同一份完成的历史 fork，使用同一回忆问题。实验提示词要求 JSON 摘要、保留任务事实，并加入一个仅存在于配置中的识别标记。

| 配置组 | 触发方式与次数 | 请求中出现自定义提示词标记 | 压缩后事实回忆 |
|---|---|---|---|
| 默认配置，未覆盖提示词 | 手动 2 次、自动 1 次 | 无 | 均为 12/12；旧值、下一步与约束也正确 |
| 会话覆盖 `compact_prompt` | 手动 2 次、自动 1 次 | 无 | 均为 12/12；旧值、下一步与约束也正确 |
| 用户级 `compact_prompt` | 新进程手动 1 次 | 无 | 12/12；旧值、下一步与约束也正确 |

用户级实验先通过 `config/read` 确认解析出的字符串与实验提示词完全一致。7 次压缩的 trace 中，`compaction_request` payload 逐字段相同；各组压缩后的回忆均未报告配置专用标记。默认组自身也出现输出排版和数值类型差异，因此输出文本、密文或 token 数不同，应与重复对照一起判断。

自动组仅在测试配置中把触发线降到 16,000 tokens；每组都在下一次推理前完成一次压缩，采用与手动组相同的请求结构。实验的 `model_context_window` 为 272,000，推理事件报告的有效窗口始终为 258,400。压缩后自动组的客户端计数约 7.9–8.0k，所有组随后完整推理请求的输入约 16.3–18.3k；这两个计数应分别记录。压缩缩减的是已占用历史，窗口容量保持不变，压缩后的占用也随输入内容与保留项变化。

> 🔬 本实验结论来自配置读取结果、请求 trace、压缩安装事件、rollout 和后续回忆答案。合成事实在历史中重复出现；这是配置是否进入当前压缩路径的对照，覆盖有限的事实回忆，尚未测量真实 solver / reviewer 的完成率、长程证明推理或 512k 满窗口表现。原始测试材料不收录于本 skill。

复测时在隔离进程中固定模型、effort、指令和源历史，先重复默认组，再只修改压缩提示词。手动调用 `thread/compact/start` 后等待 `contextCompaction` 完成及对应 `turn/completed`，再执行共同回忆问题；自动组降低测试阈值，并从事件确认实际发生压缩。使用 `CODEX_ROLLOUT_TRACE_ROOT` 可记录本版本的请求和安装过程，核对提示词标记是否进入请求、两组源历史是否一致。验证该环境变量与 trace 格式时仍以被测版本为准。

> `thread/fork`、`thread/inject_items` 和 `thread/compact/start` 的协议阅读入口：[Codex App Server](https://learn.chatgpt.com/docs/app-server)，2026-10-09 查阅。压缩 RPC 即时返回 `{}`，后续事件才表明压缩完成。使用 `thread/inject_items` 等实验接口需启用 `experimentalApi`。

对证明和审阅任务，建议把目标合同、实际受测版本、已验证结果、失败路线和下一步放在可重新读取的任务材料中。压缩后重新读取这些材料：solver 可恢复具体证明路线，reviewer 可继续依据实际代码和验证证据审查。调大窗口主要改变压缩间隔；对信息恢复质量的判断，需要真实任务的对照测试。

## <a id="config-layering"></a>配置层栈与项目级 `.codex` 发现

`~/.codex/config.toml` 只是层栈中的一层。生效配置由多层**深合并**而成：表递归合并、逐键覆盖，上层未写的键保留低层的值。优先级从低到高为：包默认值 → 管理偏好（仅 macOS MDM）→ 系统 `/etc/codex/config.toml` → 企业托管云端片段 → 用户 `${CODEX_HOME}/config.toml`（选定 profile 再叠一层）→ **项目层**（见下）→ 会话标志（`-c` / `--config`、UI 选择器）。组织 `requirements.toml` 以约束形式压在整个层栈之上；legacy `managed_config.toml` 仍以最高配置层兼容加载。

**项目层发现规则**（回答“这份 `.codex/config.toml` 到底管不管这个会话”）：

1. `project_root` = 离 `cwd` 最近的、带项目根标记的祖先目录。默认标记只有 `.git`，且必须是含 `HEAD` 的合法 git 目录（普通同名目录不命中）；向上找不到标记时回落为 `cwd` 本身。标记列表可由配置键 `project_root_markers` 改写，空数组表示禁用根检测。
2. 从 `cwd` 沿祖先向上**到 `project_root`（含）为止**，每级目录若有 `.codex/` 就收集一层（`config.toml` 缺失也记空层）；**离 `cwd` 越近优先级越高**。
3. 目录未受信任时该层“加载但禁用”（`disabled_reason`），只在 UI 展示、不参与生效配置。
4. 项目层有一份 denylist——仓库内容不能决定凭据去向或执行哪些本地命令：`openai_base_url`、`chatgpt_base_url`、`apps_mcp_product_sku`、`responses_api_metadata`、`model_provider`、`model_providers`、`notify`、`profile`、`profiles`、`experimental_realtime_webrtc_call_base_url`、`experimental_realtime_ws_base_url`、`otel` 只能来自用户／系统／托管／运行时层。

**git 根截断推论**：祖先遍历止于最近的 `.git`，所以子目录一旦是独立 git 仓库，仓库外层父目录的 `.codex/config.toml` 对它**不生效**。想给一组平行的 agent 工作克隆共享项目配置，提升到公共父目录做不到，必须每个 git 仓库各放一份；改 `project_root_markers` 也绕不过——命中的永远是最内层标记祖先。反向用法：`sandbox_mode`、`approval_policy` 不在 denylist 里，项目层可写，给单个仓库放宽／收紧沙箱比改用户全局影响面小。

**守护进程的读取时机**：app-server 的 `ConfigManager` 不长期缓存层栈——每个新 thread 启动都现读磁盘；已在运行的 thread 保留其启动时配置（"Existing threads retain their session route"），只有托管 requirements 变化能作废它。显式重载入口 `reload_user_config` / `reload_mcp_config` 由客户端在写完配置后调用，外部工具改文件不会自动触发。因此**外部编辑 `config.toml` 对新会话即刻生效，无需重启 daemon**；旧会话只能 `/permissions` 临时切换或开新对话。

> 源码（锁定 2026-10-06 master `80e0b51c9e44853471fae105032fa000c77d3e4a`，不视为持续有效的最新 HEAD）：[层栈顺序文档注释](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/loader/mod.rs#L120-L144)、[项目层 denylist](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/loader/mod.rs#L89-L102)、[根标记向上查找与 `.git`/HEAD 校验](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/loader/mod.rs#L1514-L1529)、[遍历范围与优先级注释](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/loader/mod.rs#L1601-L1611)、[discover_project_layers 实现](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/loader/mod.rs#L1653)、[默认标记列表](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/config/src/project_root_markers.rs#L5)、[每次现读的 load_latest_config](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/app-server/src/config_manager.rs#L191)、[旧会话保留注释](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/app-server/src/config_manager.rs#L267)、[重载入口 reload_user_config](https://github.com/openai/codex/blob/80e0b51c9e44853471fae105032fa000c77d3e4a/codex-rs/app-server/src/request_processors/config_processor.rs#L356)。

> 🔬 2026-10-06 宿主实测（daemon 0.160.1、CLI 0.160.x）：`workers/` 下四个各自带 `.git` 的平行工作克隆，父级 `workers/.codex/config.toml` 对克隆内会话无效（源码推演 + 目录标记核对）；逐克隆放置 `.codex/config.toml`（512K/440K 上下文、禁两个本地 MCP、`sandbox_mode = "danger-full-access"`）后，新开对话按新层栈生效，TOML 经 `tomllib` 校验。未逐会话抓取生效快照，生效结论以新会话行为为准。

## 协作模式与结构化提问

Codex 会话可使用不同的协作预设，也提供面向长期任务的 Goal 工作流。这里把 Goal 一并列出是为了消歧：Default 与 Plan 是当前 harness 的协作模式，Goal 则是可暂停、恢复和调整的长期任务状态，并非与前两者同层的模式枚举。

| 模式 | 用途 | `ask user` 类工具 |
|---|---|---|
| **Default** | 直接调查、改代码、运行命令和测试 | 当前不可用，只能普通文本提问 |
| **Plan** | 先收集背景、结构化追问、形成实施计划 | 可用 |
| **Goal** | 持续执行明确目标，可暂停、恢复和调整 | 属于长任务机制，不是同层协作模式 |

> [Codex Best practices](https://learn.chatgpt.com/guides/best-practices) 说明 Plan mode 会先收集上下文、提出澄清问题并形成实施计划，可通过 `/plan` 或 Shift+Tab 切换；[Long-running work](https://learn.chatgpt.com/docs/long-running-work) 说明 `/goal` 所启动目标的暂停、恢复、编辑与清除语义。

### `request_user_input` 实测

> 🔬 2026-08-21 在当前 Codex 会话中实测：Default 模式调用 `request_user_input` 被 harness 拒绝，返回：
>
> ```text
> request_user_input is unavailable in Default mode
> ```

切换到 Plan 模式后，以相同工具展示结构化问题成功。用户通过客户端自动附加的自由输入选项回答 `hello`，工具返回：

```json
{"answers":{"next_task":{"answers":["None of the above","user_note: hello"]}}}
```

这组结果只证明当前会话所用 Codex harness 的实际行为；其他 Codex 版本、客户端或第三方 harness 是否提供相同模式与工具约束，应分别实测，不能由本记录外推。

## <a id="image-runtime"></a>生图工具的执行过程

Codex 的主模型负责理解任务、组织提示词和选择工具，内置 `image_gen.imagegen` 再请求图片后端。通过 MCP 或 SDK 驱动整个 Codex 时，外层调用还包含 Codex 自己的运行过程；直接请求订阅图片接口则是另一种接入方式，见 [调用路径](image-gen.md#routes)。

> 本节原始源码依据为 `openai/codex` 提交 `73a1148c9c775c2a4616ce5096291740a00ed68a`；图片模型和请求字段已按 2026-09-10 的稳定版、近期预发布版及主线补核，具体范围见[图片请求的构造](#image-request)。其他行为仍以各段所引版本为准。源码不能单独证明当前账户权限、线上模型映射或每次请求的实际效果。

### <a id="image-availability"></a>内置生图工具的启用条件

在 Codex 中找不到图片工具时，先检查工具注册条件，再检查上游权限。注册条件决定工具是否进入模型可见列表；它们通过之后，上游仍可能因为身份、额度或服务状态拒绝请求。

| 检查对象 | 所核版本的条件 | 排查时的含义 |
|---|---|---|
| 功能开关 | `Feature::ImageGeneration` 开启 | 单独开启开关不能越过后续条件 |
| 账户计划 | 缓存认证信息的计划不为显式 `Free` | 代码只说明这一客户端检查，不能据此概括所有订阅入口 |
| Provider 能力 | 同时声明 `image_generation` 和 `namespace_tools` | 能调用普通文本模型不代表已暴露图片工具 |
| 主模型输入能力 | `input_modalities` 包含 `Image` | 这里检查的是主模型能否接收图片，不是在选择图片模型 |
| 认证路径 | 使用 OpenAI actor authorization，或要求 OpenAI 认证且当前身份使用 Codex backend | 普通 API-key 认证本身不满足后一条路径 |

不满足上述条件时，注册过程跳过 `image_gen.imagegen`。认证条件也不能简化成“仅允许 ChatGPT OAuth”：`Chatgpt`、`ChatgptAuthTokens`、`Headers`、`AgentIdentity`、`PersonalAccessToken` 都被归为 Codex backend 身份，普通 `ApiKey` 和所列 Bedrock 身份不属于这一组。

> 源码：[可用性检查](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/tools/spec_plan.rs#L699-L735)、[注册过滤](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/core/src/tools/spec_plan.rs#L1435-L1445)、[认证类型的 backend 分类](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/protocol/src/auth.rs#L53-L63)。actor 分支另检查 provider 不要求普通 OpenAI 认证，且其 `http_headers` 中存在非空的 `x-openai-actor-authorization`；这是客户端的识别条件，不表示任意填写该 header 就能获得服务端授权，见 [actor helper](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/model-provider-info/src/lib.rs#L539-L547)。

> OpenAI 在 [2026-09-08 的 Images 2.5 公告](https://openai.com/index/introducing-chatgpt-images-2-5/)中说明覆盖 ChatGPT、ChatGPT Work 和 Codex 的所有档位，而上述客户端快照仍保留显式 Free plan 排除条件。公告的产品覆盖范围与这份客户端实现之间的差异尚未解释；不能由其中一条推断所有当前 Free 用户在任意客户端都可用或都不可用。

确定本机工具是否实际注册后，再进行有授权的功能验证；工具列表和配置解析都不能代替真实图片请求的验收。

### <a id="image-request"></a>图片请求的构造

需要控制参考图、尺寸或质量时，应分清两个步骤：主模型先把文字要求和参考图选择交给内置工具，Codex 再替它组装发往图片服务的 HTTP 请求。工具没有让主模型填写的字段，也可能由 Codex 自动补入；下表描述的是客户端行为，不是当前最新图片模型列表。

截至 2026-09-10，公共 API 已提供 GPT Image 2.5，但以下 Codex 版本的内置工具仍填写 `gpt-image-2`，并将 `size`、`quality`、`background` 设为 `auto`：

| 核对对象 | 版本或提交 | 图片请求字段的核对结果 |
|---|---|---|
| 最新稳定版 | `0.153.4`，提交 `3d2ee51ca2d5db578f328aa75e20aa22c0197c9a` | 模型常量、工具参数及生成／编辑请求构造与原记录一致 |
| 近期预发布版 | `0.154.0-alpha.6.1`、`0.154.0-alpha.11` | 上述内容一致；alpha 标签不等于稳定版 |
| 当日主线 | `9caddc5cf5bf4df5f114498e23bece90eaedb37b` | 上述内容一致；没有改为发送 2.5 模型名称 |

> 版本与源码：[稳定版发布](https://github.com/openai/codex/releases/tag/rust-v0.153.4)、[稳定版请求构造](https://github.com/openai/codex/blob/rust-v0.153.4/codex-rs/ext/image-generation/src/tool.rs#L409-L477)、[alpha.6.1 请求构造](https://github.com/openai/codex/blob/rust-v0.154.0-alpha.6.1/codex-rs/ext/image-generation/src/tool.rs#L409-L477)、[alpha.11 请求构造](https://github.com/openai/codex/blob/rust-v0.154.0-alpha.11/codex-rs/ext/image-generation/src/tool.rs#L419-L487)、[主线请求构造](https://github.com/openai/codex/blob/9caddc5cf5bf4df5f114498e23bece90eaedb37b/codex-rs/ext/image-generation/src/tool.rs#L419-L487)。这是源码片段对比，不是这些版本逐一进行过线上生图实测。公共 2.5 的实际模型名称见[公共 API 模型标识](image-gen.md#model-identifiers)。

主模型调用内置工具时，只能填写下面这些参数；图片请求中的其他字段由 Codex 补入。

| 工具参数 | 作用 | 所核版本的限制 |
|---|---|---|
| `prompt` | 图片生成或编辑要求 | 字符串；画面、比例、目标像素等意图在这里表达 |
| `referenced_image_paths` | 显式选择本地参考图片 | 最多五条绝对路径；通过当前 `ToolEnvironment` 的文件接口读取 |
| `num_last_images_to_include` | 从对话历史选择最近的图片 | 取值 1–5；不能与显式路径同时使用 |

参数结构拒绝未知字段，没有独立的 `model`、`size`、`quality`、`background` 或 `reasoning_effort` 参数。显式参考图路径受执行环境的访问能力约束，不等于可以读取任意本地文件；从历史中按最近张数选择时，也要核对图片身份，不能将它当作稳定的图片标识。

> 源码：[工具参数定义](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/ext/image-generation/src/tool.rs#L87-L95)、[参考图解析及互斥条件](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/ext/image-generation/src/tool.rs#L419-L487)。代码对无稳定引用的历史图片选择明确保留 best-effort 限制。

执行器根据是否带参考图片选择下游请求：无参考图时构造生成请求，带参考图时构造编辑请求。用户可以把任务描述为“参考这张图生成新画面”，但这个意图分类不会改变该实现带图时走编辑分支的事实。

以下是上述版本的 Codex **实际发给图片服务的字段**。生成请求不带参考图，编辑请求带参考图；两者的自动参数设置相同。

| 请求字段 | 字段的含义 | 生成请求填写什么 | 编辑请求填写什么 |
|---|---|---|---|
| `model` | 向后端请求的图片模型名称 | `gpt-image-2` | `gpt-image-2` |
| `prompt` | 画图或改图的文字要求 | 工具收到的文字 | 工具收到的文字 |
| `size` | 输出图片的像素尺寸 | `auto`，由图片服务选择 | `auto`，由图片服务选择 |
| `quality` | 图片生成的质量档位 | `auto`，未指定具体档位 | `auto`，未指定具体档位 |
| `background` | 透明或不透明等背景设置 | `auto`，由图片服务选择 | `auto`，由图片服务选择 |
| `n` | 希望返回的图片张数 | 不发送这个字段 | 不发送这个字段 |
| `images` | 提供给图片服务的参考图 | 不发送这个字段 | 发送参考图列表，每项使用 `image_url` 字段 |

`auto` 不是“最高质量”或“保证透明”，而是将对应选项交给图片服务决定。`n` 不发送也不是填了 0，不能仅据此断言服务端必定返回几张。`image_url` 是字段名，不一定是网上的图片链接；内置工具也会用 data URL 在这个字段中携带编码后的完整图片内容。

例如“把这张照片里的蓝色汽车改成橙色”，会成为一条带参考图和修改要求的编辑请求。Codex 会填写上述自动选项，但不会因为文字里写了“高清”就把独立的 `quality` 字段改成 `high`。

> 源码：[模型常量及工具参数](https://github.com/openai/codex/blob/9caddc5cf5bf4df5f114498e23bece90eaedb37b/codex-rs/ext/image-generation/src/tool.rs#L58-L95)、[生成和编辑请求构造](https://github.com/openai/codex/blob/9caddc5cf5bf4df5f114498e23bece90eaedb37b/codex-rs/ext/image-generation/src/tool.rs#L430-L487)、[请求字段的序列化](https://github.com/openai/codex/blob/9caddc5cf5bf4df5f114498e23bece90eaedb37b/codex-rs/codex-api/src/images.rs#L4-L36)。`n: None` 配合 `skip_serializing_if` 表示发出的 JSON 中省略该字段；这张表不适用于所有 CPA 配置或公共 API 客户端。

因此，“内置工具通过 prompt 表达尺寸意图”是这一工具入口的控制方式，不是图片模型的尺寸上限，也不是所有订阅 HTTP 客户端的规则。不要把下游带有 `size:"auto"` 的 JSON 当成模型可直接填写的工具参数；严格像素要求和实际输出的核对见 [图片参数对照](image-gen.md#model-parameters)。

同样，`gpt-image-2` 常量只能证明客户端发送了这个模型字符串。仅凭它不能判断服务端是否进行了别名映射、实际使用哪个模型快照，或是否已经承接某次产品升级。

> 主线的[图片响应结构](https://github.com/openai/codex/blob/9caddc5cf5bf4df5f114498e23bece90eaedb37b/codex-rs/codex-api/src/images.rs#L55-L72)包含图片数据、部分输出元数据及可选 `generation_id`。相比稳定版 0.153.4，主线新增了将生成 ID 保留到图片事件和分析记录的处理，见[对应提交](https://github.com/openai/codex/commit/929389f59696171f494e3105e56853ad2ec26c98)；这没有改变模型名称、尺寸或质量请求字段。生成 ID 用于关联图片，不是能够单独确认底层模型版本的证明。

### <a id="image-reasoning"></a>思考程度的作用范围

Codex 的思考程度控制主模型的推理过程。分析它对生图的影响时，要把主模型准备、选择和检查图片任务的工作，与图片请求自身的参数分开。

公共 Responses API 中，GPT-5.6 支持 `standard` 和 `pro` 两种 reasoning mode（推理模式），默认 `standard`。官方将 `pro` 用于需要更多模型计算、能够接受更高延迟和 token 用量的困难任务；`reasoning.effort` 独立控制所选模式中的推理强度。这是语言模型的 API 配置，Codex 或 ChatGPT 的选项仍需按各自客户端核对。

> 来源：[官方推理模式说明](https://developers.openai.com/api/docs/guides/reasoning)。图像输出档位见 [图片质量参数](image-gen.md#public-quality)。

在上述实现中，图片请求结构没有 `reasoning_effort`；`model_reasoning_effort=max` 不会被自动转换为 `quality=high`，也不是发给图片模型的计算档位。

| 情况 | 可以判断的影响 | 不能直接得出的结论 |
|---|---|---|
| 提示词、参考图和图片参数不变，只调整 Codex effort | 调整的是工具外的主模型推理配置 | 图片模型获得了更高计算预算 |
| 主模型改写了提示词 | 图片服务收到的输入发生变化，可能间接改变生成行为或耗时 | 提示词更长就一定更慢或画质更好 |
| 主模型检查结果后再次调用工具 | 图片请求次数增加，可能增加时间和额度消耗 | 每次新请求都是对上一张图的无成本优化 |
| 图片请求已经发出，再修改主模型配置 | 不会改写已经发出的这份图片请求 | 正在执行的图片任务会继承新的 effort |

> 此处是由 [内置请求构造](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/ext/image-generation/src/tool.rs#L430-L487)和 [请求字段](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/codex-api/src/images.rs#L4-L31)得出的客户端实现判断，不是 low/max 的画质对照实验。图片服务内部如何推理、调度和分配计算量，不能从这些字段反推。

判断某个任务是否需要更多前置推理，可以检查约束是否清楚、参考图角色是否明确、主模型是否在重复已有设计工作。需要量化收益时，应分别记录工具调用次数、最终发送的提示词、图片参数和结果；不要把这些同时变化的实验称为仅比较 effort。

### <a id="image-timing"></a>生图耗时的统计边界

“生图用了多久”取决于计时从哪里开始、在哪里结束。通过 MCP 驱动 Codex 时，外层工具耗时通常大于某一次内部图片请求，不能直接拿两者比较图片模型速度。

```text
上层调用方开始等待
  └─ MCP / SDK 驱动 Codex
       ├─ 启动或恢复、认证及任务准备（若发生）
       ├─ 主模型组织提示词、选择参考图
       ├─ image_gen.imagegen
       │    ├─ 参考图准备
       │    ├─ 图片 HTTP 请求与响应读取
       │    └─ 结果处理及产物保存
       ├─ 主模型检查、决定是否再调用、组织回复
       └─ 外层调用返回
```

| 测量位置 | 一般覆盖范围 | 比较时要注意什么 |
|---|---|---|
| 外层 MCP／SDK 调用 | 该次 Codex 任务中的准备、推理、工具调用和回复 | 一个外层调用可能包含多次图片请求；启动成本也可能因进程复用而不同 |
| 内部工具的完整执行 | 参数处理、参考图准备、图片请求及结果处理 | 不包含工具外的前后主模型推理，但仍不等于服务端纯生成时间 |
| 图片工具的开始／结束事件 | 由具体事件发出位置界定 | 不能不看实现就假定与完整工具执行窗口相同 |
| 图片 HTTP 请求 | 网络传输、上游等待、生成和响应接收等 | 没有服务端阶段数据时，无法可靠拆出纯模型计算时间 |

> 所核实现先执行 `request_for_call_args(...).await`，随后才发出图片开始事件并请求后端。因此从该开始事件计时，不包含此前的参考图准备，见 [事件发出位置](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/ext/image-generation/src/tool.rs#L141-L171)。

记录耗时时应同时说明入口、计时点、图片请求次数和实际发送参数。网络中断、上游排队以及结果丢失的处理见 [图片请求的运行管理](image-gen.md#lifecycle)；本地停止计时不能证明上游任务已经停止。

### <a id="image-api-fallback"></a>API-key fallback 入口

Codex 随附的 `imagegen` skill 还包含公共 API 调用脚本。这个 fallback 是另一条执行路径，必须与内置 `image_gen.imagegen` 分开理解，不能因为内置工具没有某个参数就认为官方脚本也没有。

| 项目 | 内置图片工具 | API-key fallback 脚本 |
|---|---|---|
| 入口 | `image_gen.imagegen` | 随附 imagegen skill 的 `scripts/image_gen.py` |
| 认证 | 满足内置工具门控的 Codex 身份／provider 路径 | `OPENAI_API_KEY`，实际目标还受 SDK 和环境配置影响 |
| 图片模型 | 所核执行器固定为 `gpt-image-2` | 独立 `--model`；所核默认值为 `gpt-image-2` |
| 尺寸 | 执行器发送 `auto` | 独立 `--size`；所核默认值为 `auto` |
| 质量 | 执行器发送 `auto` | 独立 `--quality`；所核默认值为 `medium` |
| 操作 | 根据参考图选择生成或编辑请求 | `generate`、`edit`、`generate-batch` |

脚本的 `--model` 是图片请求参数，不是 Codex 主模型的选择参数。脚本创建 `OpenAI()`／`AsyncOpenAI()` 客户端，把模型、尺寸和质量分别装入 payload，最后调用 `images.generate` 或 `images.edit`。这不证明订阅 Responses 端点或 CPA 接受完全相同的参数组合。

> 源码：[fallback 模式定义](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/SKILL.md#L12-L30)、[默认值](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/scripts/image_gen.py#L25-L35)、[CLI 参数及分发](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/scripts/image_gen.py#L928-L1025)、[生成和编辑调用](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/scripts/image_gen.py#L734-L859)。

该随附 skill 要求用户明确选择或确认 CLI／API 路径；普通尺寸、质量和保存位置要求，以及内置工具失败，都不意味着自动切换。切换时应说明身份、请求目标及计费路径发生变化，不能悄悄从订阅调用转成公共 API。

脚本的校验也可能落后于公共 API。所核版本对 `model == "gpt-image-2"` 且 `background == "transparent"` 的组合直接报错，并建议另选 `gpt-image-1.5`；它不会自动替换模型。这是这一脚本版本的本地限制，不是所有内置工具、公共 API 或底层图片模型的统一限制。

> [模型特定校验](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/scripts/image_gen.py#L181-L202)与 [显式切换要求](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/skills/src/assets/samples/imagegen/SKILL.md#L23-L30)需同时阅读。公共 Image 2／2.5 参数及其版本范围另见 [公共 API 对照](image-gen.md#model-parameters)，不能用旧脚本的拒绝信息代替当前接口规范。

## <a id="cc-switch-multi-account"></a>多账号目录与共享会话

不同账号使用独立 `CODEX_HOME`、认证和后台；设置及本地历史是否共享另行决定。Codex 原生支持这种隔离，不需要像只支持整个 `HOME` 隔离的程序那样同时改变 Git、SSH 等工具的家目录。账号可以按[原生目录的直接初始化](#native-account-initialize)一步建齐，也可以用 cc-switch 初始化后采用原生入口，或按[原生目录迁移](#native-account-migration)从既有目录迁出；多供应商模型目录、线程绑定与跨宿主对照见 [多账号与多模型控制](accounts-models.md#codex)。

下列 cc-switch 初始化流程使用 [SaladDay/cc-switch-cli](https://github.com/SaladDay/cc-switch-cli/tree/v5.11.1)，不是同名桌面客户端；于 2026-10-22 在 Linux / WSL、cc-switch `5.11.1`、Codex `0.163.0` 下实测，其他版本先核对 `--help`。后台选择与兼容恢复另按本文 `0.165.0` 的版本说明。

> `--shared-sessions` 自 5.11 起提供，5.10.1 报 `unexpected argument '--shared-sessions' found`。升级走官方自更新 `cc-switch update`（下载 release 资产并校验 updater 签名，2026-10-28 实测 5.10.1 → 5.11.3），或 install.sh（目标已存在时非交互覆盖需 `CC_SWITCH_FORCE=1`，Linux 自动选 musl 静态构建）。

> 新版首次写数据库时会把 `~/.cc-switch/cc-switch.db` 迁移到新 schema；有其他 cc-switch 进程（TUI / proxy worker）开着库时迁移拒绝执行并报出占用 PID，先退出这些进程再升级。旧版二进制打不开迁移后的库，回退前先备份整个 `~/.cc-switch/`。

### <a id="cc-switch-storage"></a>账号与存储边界

`CODEX_HOME` 只重定向 Codex 自身的数据，不替换整个 `HOME`。这里隔离的是文件式认证；环境变量或外部宿主另行注入的身份仍须核对，不能仅凭目录不同判定账号不同，见 [凭据的存储形式](#auth-storage)。cc-switch 的 `start codex … --shared-sessions` 为每个 provider 建立持久目录，默认形态为 `<source-home>/.cc-switch-launches/<SHA256(provider-id)>`；实际位置以 `--dry-run` 返回值为准。

| 对象 | `--shared-sessions` 的处理 |
|---|---|
| `config.toml`、`auth.json`、`.auth-source` | 留在各 provider 的独立目录；生成配置指定 `cli_auth_credentials_store = "file"` |
| 会话、归档、线程写锁、rollout 迁移目录 | 分别软链接到源目录的 `sessions`、`archived_sessions`、`thread-writer-locks`、`rollout-migrations` |
| `.tmp/rollout-maintenance.lock` | 链接到源目录的维护锁 |
| SQLite 会话索引 | 用 `sqlite_home` 指向按源配置解析出的共享目录，不必等于源 `CODEX_HOME` |
| `session_index.jsonl` | 各目录保留本地缓存，不做软链接；Codex 会原子替换它 |
| 用户级主指令 | 共享目录清单未包含 `AGENTS.md` 或 `AGENTS.override.md`；按实际 `CODEX_HOME` 单独配置 |

共享历史意味着不同账号入口可访问同一批本地会话内容，归档、删除等操作也会影响这批共享数据。它适用于已获准共享历史的账号，不是用户间的数据隔离。创建新账号入口时保持凭据为空，由用户在新入口独立登录；不要复制或链接已有账号的认证文件，也不要把整个源目录复制一遍。

**区分共享存储与列表可见性。** 上游在 2026-11-02 的 [PR #58918](https://github.com/openai/codex/pull/58918)（提交 `8806313db4c82c89efcae3e6ac682bed6f4d6a66`）为新建线程记录账号作用域和创建者身份，并让 TUI 恢复列表默认发送 `currentAccountOnly: true`。因此两个 ChatGPT OAuth 入口即使共享会话文件和 SQLite，裸 `resume` 也可能不列出另一账号创建的线程；`resume --all` 仅解除工作目录过滤，并不解除账号过滤。旧的未标记会话可能仍共享可见。按 UUID 显式恢复仍是原生支持的路径；恢复不会重写原创建者身份。同一已获准共享历史的目录中出现“列表找不到、指定 ID 可以恢复”时，应先区分账号、工作目录、provider 和归档过滤，不要因此改写会话归属或重建共享索引。

> 📖 [账号过滤变更](https://github.com/openai/codex/commit/8806313db4c82c89efcae3e6ac682bed6f4d6a66)；2026-12-09 在 Codex CLI `0.174.0` 的原生多账号目录上观察到上述列表与显式 UUID 恢复的差异，源代码与本机二进制均包含 `currentAccountOnly`。

共享设置或数据库不等于共享后台。官方订阅请求的额度由后台实际采用的上游身份及工作区规则决定；把名为账号 B 的客户端强制连接到已登录账号 A 的后台，单改客户端 `CODEX_HOME` 不会自动把 B 的认证交给远端。多账号方案应逐个核对后台读回的身份与所属目录，而不只看函数名或独立文件。相同授权分散到多个后台仍不会增加上游额度，代理入口也不是额度池。跨账号恢复还要分别处理旧后台的写锁与 goal 的继续状态：Interrupt 不等于释放会话，打开历史也不等于授权 goal 继续，具体检查顺序见[多账号恢复与 goal 生命周期](#account-resume)。

> 账号用量与第三方本地统计的边界见[账号活动与额度](#usage-accounting)。一个账号后台承载多条会话，与每条会话各建一套后台是不同的资源组织方式，见[普通启动的连接方式](#app-server-routing)。

> 源码：[目录命名与共享配置](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L98-L165)、[共享目录、索引与维护锁](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L217-L253)。同一授权被复制到不同目录仍可能竞争刷新，见 [访问令牌的刷新](#auth-refresh)。

### <a id="cc-switch-initialize"></a>创建与初始化

先确认当前 shell 的 `CODEX_HOME`、已有启动函数及 cc-switch 的默认 provider，记录现有配置状态；确认账号隔离和历史共享范围后，再执行创建。下面的 `<provider-id>`、`<account-label>` 都需替换，ID 应选尚不存在的值：

```bash
cc-switch -a codex provider list
cc-switch -a codex provider current
cc-switch -a codex provider add --template openai-official \
  --id '<provider-id>' --name '<account-label>'
cc-switch start codex '<provider-id>' --shared-sessions --dry-run
cc-switch start codex '<provider-id>' --shared-sessions -- --help
```

`--dry-run` 只预览，不生成启动目录；最后一条才初始化持久目录、共享链接和空凭据来源标记，并运行原生 Codex 帮助后退出，不执行登录或模型任务。这两条启动命令不切换全局当前 provider。若只需要完全独立的历史，可以直接使用专用 `CODEX_HOME`，无需引入共享目录结构。

`--dry-run` 会打印解析出的 `CODEX_HOME` 与 `Shared history:` 源目录；5.11.3 生成的 launch `config.toml` 也会显式写入解析出的 `sqlite_home`。初始化后把这两处与源配置、[账号与存储边界](#cc-switch-storage)的表格互相核对，即可确认共享范围符合预期。

通常各账号共用同一套设置时，可以在初始化后，把各自的 `$CODEX_HOME/config.toml` 软链接到默认配置。先核对配置差异，确认共用的权限策略，备份并移走已有配置，再建立链接；下面两个目录都替换为实际绝对路径，源目录通常是 `~/.codex`：

```bash
ln -s '<source-codex-home>/config.toml' '<isolated-codex-home>/config.toml'
```

以后统一维护源配置，修改会影响所有使用它的入口；`auth.json` 继续各自独立。沿用本节的共享历史方案时，建立配置软链接前，须在源配置的顶层显式保留同一个数据库目录，或由各入口通过启动参数指定；下面替换为已有共享数据库的实际绝对路径，通常为源 `CODEX_HOME`，以原配置为准：

```toml
sqlite_home = "<shared-sqlite-home>"
```

仅有 `sessions` 软链接不足以共享历史数据库。丢失 `sqlite_home` 后，新进程会改用各自 `CODEX_HOME` 下的数据库并补建会话索引，可能在启动时提示 `state db backfill is running`、等待或超时。恢复时先核对新库是否有原共享库没有的会话，再把配置指回已有共享数据库；切换路径本身不迁移或合并数据，保留新库供核对。完成后验证新进程实际解析出的数据库路径和交互式启动，不能只检查配置语法或已有进程。

每个独立 `CODEX_HOME` 还需要用户级主指令入口。共用本仓规则时，将主文件链接到 `<repo>/AGENTS.md`；`<repo>` 是实际的 skills 仓库根目录。先核对源文件与目标入口，保留已有内容，并检查非空 `AGENTS.override.md` 是否会优先生效。确认目标入口不存在后执行：

```bash
ln -s '<repo>/AGENTS.md' '<isolated-codex-home>/AGENTS.md'
```

共享 `config.toml` 与用户级指令是两条独立的加载路径。Codex `0.165.0` 内部记录文件来源，但模型可见消息会合并指令正文；单个项目环境的外层目录来自该环境的 cwd，仅有全局指令时可省略目录。本仓共享主文件明确要求读取固定的 `~/.agents/AGENTS.local.md`，各账号共用这份普通文件；本地补充的位置由当前用户家目录确定。这样保留“主文件要求继续读取本地补充”的约定，并明确补充文件的查找依据。

> 源码：[用户级读取与来源记录](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/codex-home/src/instructions/mod.rs#L40-L83)、[模型可见正文拼接](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/core/src/agents_md.rs#L377-L419)、[外层目录与内部来源列表](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/core/src/agents_md.rs#L473-L498)。完整安装约定见[共享指令与发现入口](../../../../README.md#agent-instructions)。

官方订阅入口使用 `openai-official` 模板，它以空 `auth` 和配置创建 provider；这里不需要填写 API key 或 Base URL。`5.11.1` 的官方模板不接受 `--config` / `--config-file` 或模型、API 字段覆盖，模型等本地设置在初始化后单独配置。默认的 `custom` 创建路径按第三方端点校验，把只含原生官方设置的 `{"auth": {}, "config": "…"}` 直接传给它会因缺少有效 Base URL 被拒绝；应改选官方模板，而不是给订阅入口编造端点。

> 源码：[官方模板的空初始配置](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/commands/provider_input.rs#L519-L529)、[凭据与配置的构造](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/commands/provider_input.rs#L2744-L2759)、[官方模板的字段限制](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/commands/provider.rs#L1620-L1650)。上述 `custom` 校验错误也在本次初始化中实测。

### <a id="cc-switch-launch"></a>启动入口与多开

两种入口的管理职责不同：

| 入口 | 启动与退出时的处理 | 同 provider 多开 |
|---|---|---|
| `cc-switch start codex '<provider-id>' --shared-sessions` | 从 provider 重新生成配置，持有目录级 `.lock`；原生进程退出时将登录状态回写到该 provider | `5.11.1` 对同目录第二个此类启动直接报已有活动实例 |
| 包装函数指定已初始化的 `CODEX_HOME`，直接运行 `codex` | 使用目录现有配置与凭据；不经过 cc-switch 的配置生成、目录级启动锁和退出回写 | 可沿用原生 Codex 的多实例机制，但同一线程仍受共享写锁约束 |

如果需要原生多开，可给每个账号建立直接入口。下面仅示意已完成登录、确认使用官方 provider 的账号目录；文件式认证在该目录的用户级配置中设置 `cli_auth_credentials_store = "file"`，新会话可使用原生默认 `openai`：

```bash
codex-account() {
    CODEX_HOME='<isolated-codex-home>' command codex "$@"
}
```

实际入口若依赖显式代理，应在调用 `codex` 前准备环境，见[启动环境与后台托管](#app-server-environment)。函数只在加载过它的 shell 中可用；需要让非交互 SSH、Agent 等调用时，可以把同样的入口放入 PATH 内的可执行脚本。两种形态都不依赖 cc-switch 运行时。只有继续使用 cc-switch 初始化或同步的部署，才需要用 provider id 对应其哈希目录；原生目录可以使用自己的稳定名称。

旧 cc-switch 历史可能保存 `custom` provider。`0.165.0` 中，普通用户配置文件内的 `model_provider = "openai"` 不等于恢复请求的显式覆盖，服务端可能继续采用线程持久化的 provider。对已确认应恢复为官方入口的旧线程，可使用以下兼容路线：

```bash
CODEX_HOME='<account-home>' codex app-server daemon start &&
CODEX_HOME='<account-home>' codex --remote unix:// \
    -c 'model_provider="openai"' resume '<thread-id>'
```

先启动后台再显式连接，才能同时保留覆盖与共享后台；仅保留 `-c` 会触发[隐式路线排除](#app-server-routing)。已有入口若一直依赖该覆盖，可在 `resume`／`fork` 兼容分支中应用它；恢复按 UUID 查找可避开名称／列表的 provider 过滤。这个覆盖还会采用当前配置的模型和强度，因此需要保留各线程原设定的部署，应只对确认需要兼容的历史启用。第三方端点保留其原路由，不能统一强制为 `openai`。

> 来源：[显式 provider 的来源判定](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app_server_session/provider_selection.rs#L8-L37)、[恢复请求携带 provider](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app_server_session/rollout_history.rs#L167-L222)、[模型组覆盖](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/tui/src/app_server_session.rs#L2258-L2291)。活动或仍有订阅者的已加载线程可能忽略不兼容覆盖，见[重连与重载条件](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L4691-L4745)；不能靠改标题或客户端参数认定它已经换了路由。

> 源码：[目录级启动锁](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L186-L215)、[受管启动的退出回写、provider 与存储覆盖](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L283-L309)。共享模式还拒绝透传 `-c` / `--config`、`--profile` 和 `--oss`，见 [参数门禁](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L25-L40)；需要这些覆盖时先选择并理解直接启动方式。

模型、思考强度和 `[tui]` 等非凭据设置可以按需单独配置；终端显示见 [终端界面与 Zellij Web 复制](#terminal-clipboard)。权限策略也应单独确认：`--sandbox danger-full-access --ask-for-approval never` 会授予全权限并关闭确认，不是多账号隔离的前提，不能从旧账号默认照搬。不同入口使用同一账号时，不要同时让 cc-switch 重新生成目录配置；同一共享线程也只允许一个活动写者。

### <a id="cc-switch-sync"></a>配置与凭据同步

cc-switch 的 provider 数据和持久目录是两个维护位置。直接启动后，Codex 的登录与刷新留在该目录，**不会自动执行 cc-switch 的退出回写，也不等于进入了 `cc-switch auth` 管理的账号库**。判断此入口是否登录，应执行同一包装函数的 `login status`。

再次经过 cc-switch 启动时，`config.toml` 会按 provider 配置重新生成，仅保存在持久目录的模型或界面修改可能被覆盖。认证另用 `.auth-source` 记录 provider 凭据的摘要：摘要未变时保留目录内的刷新 / 退出登录结果；provider 侧凭据显式变化时重新同步，变为空时会移除原认证文件。因此维护时应先确认实际入口、配置来源和活动进程，保留非凭据配置差异，再决定同步方向；不要用“重新启动”代替这一步判断。

若 `config.toml` 已软链接到共享配置，重新生成前还应核对链接及其目标，防止覆盖共享源文件；重建后复核链接是否保留。

> 源码：[配置重建与凭据来源检测](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L253-L279)、[退出时仅回写认证](https://github.com/SaladDay/cc-switch-cli/blob/v5.11.1/src-tauri/src/cli/codex_shared_launch.rs#L283-L309)。本节不提供直接改写 cc-switch 数据库的流程。

### <a id="native-account-initialize"></a>原生目录的直接初始化

未部署 cc-switch 的机器可直接建立 `$HOME/.codex-homes/<account>`，共享默认 `~/.codex` 的设置、会话和 SQLite 索引，同时保持凭据与后台独立。动手前先检查默认目录是否有正在执行的会话或后台任务，保持活动任务不受干扰。

1. **补齐源目录共享目标**：全新或尚未使用归档、迁移功能的源目录可能缺少部分子目录与维护锁。建立软链接前先在源目录补齐，使新账号链接立即有效：

   ```bash
   mkdir -p ~/.codex/sessions ~/.codex/archived_sessions \
     ~/.codex/thread-writer-locks ~/.codex/rollout-migrations ~/.codex/.tmp
   touch ~/.codex/.tmp/rollout-maintenance.lock
   chmod 600 ~/.codex/.tmp/rollout-maintenance.lock
   ```

2. **配置共享源 `config.toml`**：在 `~/.codex/config.toml`（权限 `0600`）顶层显式固定共享数据库路径与文件式认证存储；沙箱与审批策略按目标用户的实际边界确认，不默认照搬全放行配置：

   ```toml
   sqlite_home = "/home/<user>/.codex"
   cli_auth_credentials_store = "file"
   ```

3. **建立独立账号目录与共享链接**：创建 `$HOME/.codex-homes/<account>`（权限 `0700`）及其 `.tmp`、`tmp` 子目录，将设置、主指令和共享会话目录软链接到源位置；`auth.json` 保持缺省待用户独立登录，`session_index.jsonl` 保留为非软链接普通文件（需要立即看到既有会话标题时可复制一份初始副本）：

   ```bash
   acct_home="$HOME/.codex-homes/<account>"
   mkdir -p "$acct_home/.tmp" "$acct_home/tmp"
   chmod 700 "$HOME/.codex-homes" "$acct_home" "$acct_home/.tmp" "$acct_home/tmp"

   ln -sfn "$HOME/.codex/config.toml" "$acct_home/config.toml"
   ln -sfn "$HOME/.agents/AGENTS.md" "$acct_home/AGENTS.md"
   ln -sfn "$HOME/.codex/sessions" "$acct_home/sessions"
   ln -sfn "$HOME/.codex/archived_sessions" "$acct_home/archived_sessions"
   ln -sfn "$HOME/.codex/thread-writer-locks" "$acct_home/thread-writer-locks"
   ln -sfn "$HOME/.codex/rollout-migrations" "$acct_home/rollout-migrations"
   ln -sfn "$HOME/.codex/.tmp/rollout-maintenance.lock" "$acct_home/.tmp/rollout-maintenance.lock"
   ```

4. **配置交互函数与可执行脚本**：在 `~/.bashrc` 定义 `codex-<account>` 包装函数，并在 `~/.local/bin/codex-<account>`（权限 `0755`）放置同等逻辑的可执行脚本，使交互终端、窗格管理器及非交互子进程均使用同一 `CODEX_HOME` 与已核对的启动环境。

### <a id="native-account-migration"></a>既有账号迁到原生目录

已初始化的账号目录可以脱离 cc-switch 使用。先定位实际入口、认证存储、共享配置与 SQLite、后台进程和会话树，再迁到稳定的独立目录，例如 `$HOME/.codex-homes/<account>`；迁移目录本身不创建新授权，也不改变上游额度。

1. **协调使用者**：检查该账号所有 CLI、后台、子会话、工具进程、持久队列和 goal。运行任务继续保留；确认空闲后通过原生退出关闭旧使用者，验证旧进程与写者已释放，再移动。不要复制活跃认证后让两份实例并行刷新同一授权。
2. **保留状态**：文件式认证可随原目录迁移，保持所有权、权限和内容；有效授权通常无需重新登录，过期／吊销或 keyring 存储另行处理。保留历史链接、维护锁、SQLite 设置、主指令和 override，不能只搬认证文件。数据库仍有使用者时，不把单独复制主文件当成完整 WAL 快照。
3. **兼容历史路径**：检查共享索引是否记录旧目录前缀。需要时在旧位置保留用于旧路径读取兼容的历史链接，使已记录 rollout 路径继续可读；软链接仍按共享目标权限读写，不提供只读隔离。旧入口退出使用，不把整个旧目录软链到新账号家目录而继续让 cc-switch 改写。不要为了搬家批量重写历史正文或 SQLite 路径。
4. **切换入口**：更新函数／脚本到新 `CODEX_HOME`，由该账号创建自己的后台。原子替换脚本后重新核对所有者与可执行位，配置和凭据维持私有权限；不要假定文本写入工具保留了文件模式。已有交互 shell 需重新加载函数，非交互调用核对实际脚本；默认账号和无关后台保持不动。共享数据库和写锁仍只允许同一线程一个后台写者，跨账号续聊前需通过原生生命周期释放旧后台的占用。
5. **分层验证**：先核认证与共享路径，再从实际终端环境验证新后台身份、代理和历史读取，使用确认已空闲的持久会话测试恢复，最后在获准后单独验证模型请求。空白 TUI 尚未产生持久 rollout 时，退出提示中的 UUID 不足以构成有效 resume 测试。

> 🔬 2026-10-28，Linux／WSL、Codex `0.165.0`：三个账号目录以保持认证文件内容与 inode 的方式迁移，共享设置和历史保留；新后台身份与代理读回匹配，TUI 启动和一条既有会话恢复通过，默认后台未重启。未提交新模型任务，未逐条启动所有历史，也未做系统冷启动或大规模会话压力测试。曾遇到空白诊断线程没有持久 rollout，改用刚完成且无队列／goal 的既有会话验收。

共享默认配置时还要核对文件的加载层级。以用户家目录为 cwd、将默认目录的配置链接给另一个 `CODEX_HOME` 时，同一文件也可能被发现为项目层；该环境曾对冗余 `model_provider` 报 `Ignored unsupported project-local config keys`。新官方会话沿用原生默认值即可，需要选择其他 provider 时按实际用户配置与来源验证，不靠忽略警告判断生效。

> `0.165.0` 的 Unix 控制 socket 在账号目录中公布别名，实际绑定路径在受保护的临时目录中按规范化路径哈希生成，因此“账号目录长就一定无法启动 daemon”不适用于该版本。短目录便于管理，但不应把软链改名或缩短路径当成已证实的路由超时解法，见[绑定与别名](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-transport/src/transport/unix_socket.rs#L101-L142)及[物理端点生成](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/app-server-transport/src/transport/unix_socket.rs#L354-L367)。

### <a id="herdr-session-binding"></a>Herdr 与 Ovis 窗格会话绑定及 Hook 信任

在 Herdr `0.9.x` 与 Ovis 管理的终端窗格中运行 Codex（宿主服务与反代配置由 `software` skill 的 Herdr 与 Ovis 主题维护），需要让每个窗格内的会话启动事件向当前窗格准确上报 `agent_session_id`，并让 Ovis 读取到对应的会话记录：

1. **窗格内启用 `--no-daemon`**：Herdr 为窗格 shell 注入 `HERDR_ENV=1`、`HERDR_PANE_ID` 与 `HERDR_SOCKET_PATH`。若沿用默认共享 daemon，后台在窗格外或首个窗格启动，后续窗格复用该后台时，`SessionStart` hook 在后台进程内执行，缺少当前窗格的 `HERDR_PANE_ID` 或沿用旧窗格标识，导致会话与窗格绑定失效。统一包装器在检测到 `HERDR_ENV` 非空时，对普通会话启动自动前置 `--no-daemon`（显式传入 `--no-daemon`、`--remote*`，或执行 `queue`、`agents`、`app-server`、`exec-server`、`remote-control` 子命令时保持原参数）；共享 `config.toml` 同时设 `daemon_auto_start = false`，兼顾新账号首次 `/login` 时避免后台缓存未登录状态：

   ```bash
   _codex_wrap() {
       local bin="$1"; shift
       if [ -n "${HERDR_ENV:-}" ]; then
           local inject=1 a
           for a in "$@"; do
               case "$a" in
                   --no-daemon|--remote*|queue|agents|app-server|exec-server|remote-control)
                       inject=0; break ;;
               esac
           done
           [ "$inject" = 1 ] && set -- --no-daemon "$@"
       fi
       command "$bin" "$@"
   }
   ```

2. **按 `CODEX_HOME` 分别安装 Hook 并共享 `sessions`**：默认目录与每个独立 `$HOME/.codex-homes/<account>` 各自读取本目录下的 `hooks.json`。先在未建立 `config.toml` 软链接前执行 `CODEX_HOME='<codex-home>' herdr integration install codex`，生成各自的 `herdr-agent-state.sh` 与 `hooks.json`（权限收紧为 `0600`），再移除独立目录中由安装器生成的临时 `config.toml` 并改建指向源配置的软链接。Ovis 根据上报的 `agent_session_id` 在 `~/.codex/sessions` 下检索 rollout 文件；独立账号通过前文的 `sessions` 软链接写回同一目录后，Ovis 可直接展示结构化聊天视图，各账号也能互读和恢复会话。

3. **开启 `hooks` 特性并写入 `trusted_hash`**：Codex `0.166.0+` 要求在 `[features]` 中设置 `hooks = true`，并对非受管用户级 `hooks.json` 校验 `[hooks.state."<hooks.json绝对路径>:session_start:0:0"]` 的 `trusted_hash`；缺少或哈希不匹配时标记为 `Untrusted`／`Modified` 并跳过执行。`herdr integration install codex` 不会自动写入 `trusted_hash`，预填时按 `NormalizedHookIdentity`（`event_name` 为 `"session_start"`，handler 补齐默认 `"async": false`，对象键递归排序后序列化为紧凑 JSON）计算 SHA-256：

   ```python
   import hashlib, json

   data = json.load(open("<codex-home>/hooks.json", encoding="utf-8"))
   handler = dict(data["hooks"]["SessionStart"][0]["hooks"][0])
   handler.setdefault("async", False)
   ident = {"event_name": "session_start", "hooks": [handler]}
   trusted_hash = "sha256:" + hashlib.sha256(
       json.dumps(ident, sort_keys=True, separators=(",", ":")).encode("utf-8")
   ).hexdigest()
   ```

   将默认目录与各独立账号目录计算出的 `trusted_hash` 一并写入共享 `~/.codex/config.toml`：

   ```toml
   [features]
   hooks = true
   daemon_auto_start = false

   [hooks.state."/home/<user>/.codex/hooks.json:session_start:0:0"]
   trusted_hash = "sha256:<default-hook-sha256>"

   [hooks.state."/home/<user>/.codex-homes/<account>/hooks.json:session_start:0:0"]
   trusted_hash = "sha256:<account-hook-sha256>"
   ```

> 源码：[Hook 信任状态与 `hook_hash`](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/hooks/src/engine/discovery.rs#L836-L1029)、[配置规范化指纹 `version_for_toml`](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/config/src/fingerprint.rs#L54-L65)。🔬 2026-11-13，Ubuntu Linux、Codex CLI `0.166.0`（受管后台组件 `0.167.2`）、Herdr integration `v10`：默认目录与两个原生多账号目录按上述流程配置后，`herdr integration status` 均识别为 `current (v10)`，交互函数与非交互脚本的代理及 `--no-daemon` 注入验证通过。

### <a id="cc-switch-verification"></a>验收

把配置完成、用户登录和真实模型请求分开验收：

- **配置完成**：shell 语法检查通过，实际终端能解析包装函数，`--version` / `login --help` 正常；独立目录和认证路径不是指向其他账号的软链接，共享链接与 `sqlite_home` 均指向预期位置；原启动函数、配置及全局当前 provider 不变。
- **指令加载**：核对每个实际 `CODEX_HOME` 的主文件与 override，确认链接有效且内容可读；有本地补充时，核对固定路径 `~/.agents/AGENTS.local.md`，并从仓库外核对主文件注入与补充文件的读取。将主文件自动注入、本地补充由模型继续读取、已实际完成读取分别报告，文件存在本身只证明入口已配置。
- **登录前**：在空凭据、文件存储且无其他认证注入的方案下，初始化后没有认证文件，`codex-account login status` 返回 `Not logged in` 和退出码 1。此时还没有验证账号或模型可用性。
- **用户登录后**：用户通过 `codex-account` 内的登录入口或 `codex-account login --device-auth` 独立授权，再检查同入口的登录状态和账号；不让用户把 token 粘贴进对话。
- **实际使用**：在获准后做最小模型请求，并分别核对所需历史可见性、resume 和不同线程并行使用；初始化、帮助命令及配置文件存在都不能替代这些测试。

> 2026-10-22 的实测范围包括空凭据初始化、共享链接 / 配置检查、shell 入口和原生帮助、未登录状态，以及既有配置和默认 provider 未变化的核验；未代用户登录，也未验证登录后的模型请求或所有 resume / 并行场景。

### <a id="orca-shared-oauth"></a>Codex 与 Orca 共用 OAuth 账号

- **不使用 Orca。** 各 OAuth 账号使用独立 `$CODEX_HOME`，各自保留普通文件 `auth.json`。用软链共享 `~/.codex` 下的 `config.toml`、`sessions`、`archived_sessions`、`rollout-migrations`、`thread-writer-locks` 和 `AGENTS.md`。
- **与 Orca 共用 OAuth 账号。** 保留 `~/.codex` 作为 `System default` 和公共配置编辑源。其余 OAuth 账号使用 Orca 受管的 `<userData>/codex-accounts/<uuid>/home`。外部 CLI 和 Python SDK 通过只存入口映射与校验信息的注册表取得规范真路径，旧路径可保留为整目录软链。

在各端独立登录、Orca 受管目录加外部注册表、修改 Orca 以支持外部目录三种方案中，单机共存优先采用受管目录加轻量注册表。沿用原版 Orca，每号只维护一份活跃凭据。

1. Codex `0.172.0` 对显式 `CODEX_HOME` 执行 `canonicalize()`，整目录软链与规范真路径命中同一份 `auth.json` 和 `auth.lock`。
   Unix socket 路径过长时保持 `daemon_auto_start = false`。锁的范围见[刷新令牌轮换与目录共享](#codex-oauth-rotation)。
2. 统一编辑 `~/.codex/config.toml`，由 Orca 在启动准备时镜像公共设置。外部入口读取当时的镜像。禁止把受管目录的 `config.toml` 或 `hooks.json` 改成软链。
3. 注册表校验目标目录、归属标记和普通文件 `auth.json`。任一项缺失或校验失败就报错，禁止静默回退到 `~/.codex`。
4. 移交前先停止旧目录的所有写入，经 Orca 本地 owner RPC `accounts.addCodexFromHome` 一次性导入有效登录。
   成功后立即封存旧目录并切换入口，可免重新登录并避免两份凭据同时刷新。严禁对移交后的旧授权执行 `codex logout`。

## <a id="subscription-auth"></a>订阅登录凭据

复用 Codex 订阅登录时，先确认身份从哪里取得、谁负责更新以及调用方会写回什么。通过 SDK 运行完整 Codex runtime 的接法见 [现有登录态与多账号目录](#sdk-auth)；下面介绍图片代理等外部组件接入时的凭据结构与刷新边界。能读取一份登录材料，只说明取得了凭据，不等于它适用于任意 OpenAI 端点，也不等于可以让多个程序独立刷新同一授权。

### <a id="auth-storage"></a>凭据的存储形式

Codex 的身份可能来自文件、系统凭据存储或外部宿主。先检查所用客户端的认证来源，再设计适配；不要把“没有某个本地文件”直接判成未登录。

文件式认证使用 `$CODEX_HOME/auth.json`。所核 `AuthDotJson` 可以表示 API key、ChatGPT tokens、Agent Identity、Personal Access Token 等不同形态；`tokens` 是可选字段，不能要求所有合法登录文件都包含同一套 OAuth 字段。

| 文件式 ChatGPT 登录字段 | 含义 | 图片接入时的处理 |
|---|---|---|
| `auth_mode` | 认证模式 | 用于识别当前身份形态，不能仅靠文件名判断 |
| `tokens.access_token` | 访问令牌，供上游验证请求身份 | 只发往预期且被授权的服务目标，不写入提示词或普通日志 |
| `tokens.refresh_token` | 刷新访问令牌的凭据 | 由明确的刷新组件持有，不因另一个程序需要生图就整份复制 |
| `tokens.id_token` | 登录身份声明 | 不能当作访问图片接口的 bearer token 随意替换 |
| `tokens.account_id` | 可选的账户／工作区标识 | 使用经核实的当前账户；字段缺失时由认证组件按支持的方式解析，不猜测 |
| `last_refresh` | 最近刷新记录 | 是维护信息，不独立证明访问令牌当前有效 |

> 源码：[认证文件结构](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/login/src/auth/storage.rs#L39-L65)、[嵌套 TokenData](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/login/src/token_data.rs#L10-L25)。这些是该文件式登录结构，不是对所有外部认证来源的字段要求。

解析凭据时应检查 JSON 是否为对象、所需字段的类型是否正确，并区分格式错误、缺少身份和上游认证失败。读取 JWT 的 `exp` 可用于本地到期诊断，但解码 payload 不等于校验签名或证明权限；其他合法身份形态也不应被一个只支持 JWT 的适配器误判为无效。

共享文件的更新还涉及缓存。所核 `AuthManager` 不会在任意外部文件变化后立即更新全部内存状态，调用方需要使用其重载机制；不能因为文件已换成新令牌，就假定所有常驻客户端已经采用它。

> [AuthManager 的缓存说明](https://github.com/openai/codex/blob/73a1148c9c775c2a4616ce5096291740a00ed68a/codex-rs/login/src/auth/manager.rs#L2045-L2068)将外部变化的观察与显式 `reload()` 区分开来。文件格式、缓存更新和网络请求是不同失败位置，应分别给出诊断。

### <a id="auth-refresh"></a>访问令牌的刷新

访问令牌用于发请求。Codex `0.172.0` 在取用自身托管的 ChatGPT 登录状态时，优先检查访问令牌 JWT 的 `exp`，距到期至多 5 分钟或已经到期时尝试刷新。只有取不到 `exp` 时才改用 `last_refresh`，距上次刷新超过 8 天才触发。一个实测 JWT 样本的 `exp - iat` 为 10 天，实际有效期以该次签发的声明为准。业务请求返回 HTTP `401` 时，恢复流程会先按现有账户重读凭据、用读回的状态重试，仍有需要时才向授权服务刷新。由外部宿主提供的认证走宿主自己的重载或刷新接口。 [取用认证](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L2699-L2717) · [到期判断](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L3660-L3678) · [401 恢复](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L2174-L2218)

#### <a id="codex-oauth-rotation"></a>刷新令牌轮换与目录共享

授权服务兑换 `refresh_token` 后可能返回新值，并以 `refresh_token_reused` 拒绝再次使用旧值。`400 invalid_grant` 也是该版本识别的终止刷新错误，可以有多种原因。运维上按一次性凭据处理，每条授权只安排一个刷新方，服务端返回新值后以新值为准。客户端允许刷新响应省略 `refresh_token`，此时保留现有值。 [错误分类](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L1832-L1887) · [OpenAI 的刷新运维说明](https://learn.chatgpt.com/docs/auth/ci-cd-auth#operational-rules-that-matter)

文件式登录在主动刷新前按账户重读，发现凭据已更新就跳过本次兑换。`AuthManager` 自身的信号量串行化实例内刷新。网络兑换成功后，持久化才取得同一 `$CODEX_HOME/auth.lock` 的跨进程文件锁，再重读核对原登录和令牌，写入临时文件并原子替换 `auth.json`。这把文件锁保护落盘时的读、比较和写入，两个进程仍可能在落盘前同时向授权服务兑换。多个原生客户端需要共用一条登录时，由同一个后台持有它。 [刷新前重读](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L3475-L3521) · [兑换与落盘顺序](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L3742-L3797) · [持锁比较与保存](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/manager.rs#L1759-L1803) · [文件锁与原子替换](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/storage.rs#L194-L295)

| 布局 | 刷新与落盘行为 |
|---|---|
| 原地共用同一 `CODEX_HOME` | 进程读取同一认证文件并使用同一个落盘锁，也共用目录中的配置和状态。常驻进程仍在相应重载时才看到更新。 |
| 独立目录之间只链接 `auth.json` | `0.172.0` 写入前解析末端软链，替换目标文件并保留链接。按链接路径直接 `rename` 的其他写入器则会用普通文件替换链接，造成分叉。两个目录各自有 `auth.lock`，单文件链接无法共享写入锁。 |
| 复制 `auth.json` 到另一个目录或导入 DSH 等独立凭据池 | 各端保存、刷新各自的快照。轮换后，新值只在写入端可见。另一端可能在当前访问令牌到期或更早遇到 `401` 时尝试兑换旧值，报错并要求登录，重新导入同一授权还会重现这种分叉。 |

需要 Codex 和 DSH 等工具各自长期运行时，为各工具独立完成 OAuth 登录，由各自持有并维护其授权。 [软链解析与写入检查](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/storage_file.rs#L10-L58) · [文件替换](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/login/src/auth/storage.rs#L259-L299)

### <a id="auth-sharing"></a>跨程序复用凭据

给其他工具或 CPA 等代理接入 Codex 身份时，可以按凭据所有权区分方案。下面是接入条件的比较，不表示任意组件都提供了全部方式。

| 方式 | 谁维护登录和刷新 | 新组件得到什么 | 需要核对的条件 |
|---|---|---|---|
| 由宿主提供认证 | 已有宿主或认证服务 | 当前可用身份，必要时通过宿主请求刷新 | 宿主接口、授权范围、取消和错误传播是否清楚 |
| 只读现有登录，提取短期访问令牌 | 原登录环境 | 所需 access token 和经核实的账户信息 | 不回写原文件；过期后由原持有者刷新，并让新组件重新读取或同步 |
| 新组件独立完成授权 | 各组件维护各自取得的授权 | 各自的凭据和保存位置 | 确认是新的授权流程，而非复制同一个 refresh token；同时遵守上游会话政策 |

只读短期令牌可以避免新组件争抢刷新，但它本身不是永久无人值守续期方案。需要适配格式时，应只提取必要字段，并为输出凭据设置独立、受限的存储位置；不要让另一套程序直接写回不兼容的原始文件。

CLIProxyAPI v7.2.155 是格式差异的一个例子：其 Codex 文件认证采用顶层字段，不直接消费 Codex 原文件的 `tokens.*` 结构。

| 含义 | Codex 文件式登录 | CPA 扁平凭据 |
|---|---|---|
| Provider 类型 | 由认证模式及运行配置识别 | `type: "codex"` |
| 访问令牌 | `tokens.access_token` | `access_token` |
| 账户信息 | `tokens.account_id`，或由认证组件核实 | `account_id` |
| 刷新令牌 | `tokens.refresh_token` | 仅在 CPA 拥有该授权的刷新责任时提供 `refresh_token` |

不提供刷新令牌的独立扁平凭据，其最小结构可以表示为：

```json
{
  "type": "codex",
  "access_token": "<ACCESS_TOKEN>",
  "account_id": "<ACCOUNT_ID>"
}
```

`expired`、`last_refresh`、`request_retry` 等字段属于时效或策略信息，不应与上表的身份字段混为一谈。在未配置其他刷新来源的扁平凭据分支中，无 refresh token 的 CPA 刷新调用会返回原认证对象，不会替它取得新访问令牌；令牌到期后仍需由既有持有者刷新并重新同步。

> CPA 源码：[访问令牌读取及刷新分支](https://github.com/router-for-me/CLIProxyAPI/blob/7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974/internal/runtime/executor/codex_executor_auth.go#L15-L69)。该函数先尝试其他认证来源的刷新入口，再处理扁平 `refresh_token`，所以“没有顶层 RT”不能概括所有 CPA 认证接入方式。上述最小结构只讨论独立扁平凭据；没有在此承诺后台自动续期。

不能把 CPA 的 `auth-dir` 指向或软链接到 Codex 原登录目录来代替适配。格式不同，而且拥有刷新能力的组件还可能写回令牌。复制 RT 到新目录只隔开了文件，不会把原授权变成两个独立授权。

> CPA 有 RT 时更新访问令牌、刷新令牌和到期等信息，并由其认证存储落盘，见 [刷新后的元数据](https://github.com/router-for-me/CLIProxyAPI/blob/7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974/internal/runtime/executor/codex_executor_auth.go#L23-L54)及 [文件存储写回](https://github.com/router-for-me/CLIProxyAPI/blob/7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974/sdk/auth/filestore.go#L123-L149)。单一刷新所有者是协调这种接入的设计方式，不是 CPA 自动强制建立的跨进程独占关系。

凭据准备完成后，再进入 [CPA 配置和图片接口调用](image-gen.md#cpa)。CPA 的调用方 key 只保护本机代理入口，应与上游订阅凭据分别管理；参数转换成功、登录文件未被改动和真实图片请求成功，也应作为不同验收项记录，见 [接入验证](image-gen.md#verification)。

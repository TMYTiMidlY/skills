# Orca 运行时、无头部署与远程接入

Orca 是 `stablyai/orca` 提供的 Agent 工作区。执行宿主可运行终端会话（Terminal PTY）、结构化 Chat（Native Chat）和 Bot，并持有项目与 Agent 凭据；桌面客户端、浏览器和 Orca Mobile 均可作为接入端。Debian 或 Ubuntu 无头主机需要同时提供浏览器和手机接入时，用官方桌面 `.deb` 安装，再以 `orca-ide serve` 启动服务。

## <a id="common-commands"></a>常用命令速查

先替换命令中的尖括号占位符。除安装和升级外，在执行宿主以 Orca 实例所属的用户、使用同一实例数据根运行这些命令。

| 用途 | 命令 | 使用要点 |
| --- | --- | --- |
| [安装与升级](#linux-packages) | `sudo apt -o Binary::file::APT::Sandbox::User=root install -- '<path>'` | 将 `<path>` 换成已下载的官方 `.deb` 路径。升级前停止使用同一安装的实例。 |
| [安装无头常驻服务](#headless-service) | `orca-ide serve service install --bind 127.0.0.1 --port '<port>' --refuse-public` | 换成该实例的本地端口。 |
| [查看服务与实例状态](#headless-service) | `orca-ide serve service status`<br>`orca-ide status` | 分别核对服务单元与 Orca 实例。 |
| [浏览器配对](#browser-pairing) | `orca-ide pair --address wss://<orca.user.example.com>` | 先在同一浏览器配置中打开裸 HTTPS 首页，通过反代 OAuth 后再打开生成的邀请。 |
| [在远程工作区打开网页](#remote-browser-placement) | `orca-ide tab create --worktree 'id:<workspace-id>' --url '<url>' --focus --json` | 精确选定工作区，在该工作区内显示新标签页。 |
| [手机直连配对](#mobile-direct) | `orca-ide pair --mobile --address wss://<orca.user.example.com>/orca-m-<random>` | 用 Orca Mobile 扫码。轮换未使用的邀请时，在原命令末尾加 `--rotate`。 |
| [手机 Relay 配对](#mobile-relay) | `orca-ide auth login`<br>`orca-ide pair --mobile --relay` | 先完成 Orca Cloud 登录，再生成邀请。 |
| [Codex 多账号](#codex-accounts) | `orca-ide account add --agent codex`<br>`orca-ide account list --agent codex`<br>`orca-ide account select --agent codex --account '<account-id>'` | 认证端点需要代理时，先在运行 `account add` 的终端加载出站代理。 |
| [应急重置主机配对身份](#mobile-direct) | `orca-ide serve reset-identity` | 先停服。重启后，所有设备都要重新配对。 |

> 发行包与源码示例默认以 [Orca v1.4.283](https://github.com/stablyai/orca/releases/tag/v1.4.283) 为准。Item 专篇另核对了 [Orca v1.4.288](https://github.com/stablyai/orca/releases/tag/v1.4.288) 的源码及运行包。`v1.4.283` 指向 [3842d9b](https://github.com/stablyai/orca/commit/3842d9b4e5272236ccafd4bbec54bd40305d6aec)。

## <a id="linux-packages"></a>Linux 发行包与升级

桌面 `.deb` 提供普通浏览器与 Orca Mobile 各自所需的资源。无头启动时，CLI 会把包内的 Web 资源目录交给服务进程。v1.4.283 的 `orca-server-linux-x64.tar.gz` 实测含 `mobile-web/index.html`，用于 Orca Mobile 的应用内界面，归档里找不到普通浏览器所需的 `web-index.html`。server-only 包适合只接 Orca Mobile 或 Orca 桌面客户端的机器。Linux 桌面包安装的命令是 `/usr/bin/orca-ide`，Ubuntu 上的 `/usr/bin/orca` 则属于 GNOME 屏幕阅读器。

> [官方 server-only 发行说明](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/remote-servers.mdx#L200-L218)、[CLI 传入 Web 资源目录](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/launch.ts#L179-L223)、[浏览器入口文件检查](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/web-client/bundled-web-client-root.ts#L5-L27)、[Linux CLI 安装路径](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/install.mdx#L126-L130)。

首次安装和每次升级，从对应的 GitHub Release 下载带版本号的 `orca-ide_<version>_amd64.deb` 或 `orca-ide_<version>_arm64.deb`，由管理员用 apt 安装本地包并解析依赖。保留官方包的更新方式，构建源码仅用于需要验证自有改动的场景。升级前停止使用同一安装的 Orca 实例，装完逐用户启动并检查 `orca-ide --version` 与服务状态。

```bash
sudo apt -o Binary::file::APT::Sandbox::User=root install -- '<path>'
```

`<path>` 换成已下载且核对过来源的本地包绝对路径。该选项只对本次安装的本地文件访问使用 root，适用于 `_apt` 无法进入下载目录的情况。要一并补齐无头环境的常用 X11 位图字体，可在包路径后加 `xfonts-100dpi xfonts-75dpi`。需要预览依赖变更时，先用 `apt-get --simulate` 检查。

> [官方 Linux 安装及更新命令](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/install.mdx#L94-L124)、[桌面包的 Xvfb 依赖](https://github.com/stablyai/orca/blob/v1.4.283/config/electron-builder.config.cjs#L865-L880)。

### <a id="headless-upgrades"></a>Linux 无头服务的更新机制

在 Orca v1.4.295 中，默认的 Node `orcad` 未接入应用更新器。切换到 Electron 无头运行时也无法启用 Linux 服务的应用内或配对客户端远程更新，更新接管仅在 macOS 实现。Linux 桌面 AppImage 支持应用内更新，`.deb` 和 `.rpm` 由系统包管理器安装，官方签名 APT/YUM 仓库仍在上游跟踪。

> [orcad 的更新能力](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/hosts/management/remote-server-updater.ts#L61-L64)、[无头更新接管条件](https://github.com/stablyai/orca/blob/v1.4.295/src/main/updater/serve-update-handoff.ts#L29-L31)、[远程更新状态](https://github.com/stablyai/orca/blob/v1.4.295/src/main/updater/lifecycle/updater-remote-status.ts#L36-L48)、[Linux 发行包更新策略](https://github.com/stablyai/orca/blob/v1.4.295/docs/site/content/docs/install.mdx#L102-L132)、[签名包仓库跟踪](https://github.com/stablyai/orca/issues/18086)。

无头 AppImage 由外部下载安装，监督进程在文件被替换后接管新版本。桌面客户端通过 SSH 托管的精简 `orcad` 有独立更新流程，适用范围是该客户端管理的部署，这类部署不含普通浏览器入口 `web-index.html`。

> [AppImage 文件换版检测](https://github.com/stablyai/orca/blob/v1.4.295/src/cli/runtime/serve/updates/serve-appimage-update.ts#L24-L107)、[受管 orcad 更新流程](https://github.com/stablyai/orca/blob/v1.4.295/src/main/managed-server/lifecycle/orcad-managed-auto-update.ts#L44-L90)。

独立常驻的 `.deb` 服务可用本地升级命令保留既有 systemd 用户单元。命令先从官方发布读取适合架构的 `latest-linux*.yml`，按 `.deb` 条目下载并核对 SHA-512，再预演 APT。正式升级从独立 SSH 发起，确认共用此安装的所有实例均无在途 Chat 或 Worker 后，停服、安装系统包、逐用户启服，并检查服务状态、运行版本和回环 HTTP 响应。为日常核查提供只读模式，停服影响见[无头 Orca 服务重启](#headless-restart)。

## <a id="headless-service"></a>多用户常驻与双层 Caddy

Orca 与 DSH 都由每个 Linux 用户的 `systemd --user` 管理，通过 `~/.config/systemd/user/*.service` 配合 `Linger=yes` 让各自的实例常驻，见 [DSH 的 systemd 用户服务](dsh-deploy.md#systemd-user-service)。

各 Linux 用户共用系统安装的程序，各自保有数据根、Bot Home、工作区和 Agent 凭据。为每个用户分配固定端口并确认 `loginctl show-user <user> -p Linger` 返回 `Linger=yes`，使用户服务在退出登录后继续运行。以对应用户身份执行下列命令，将 `<port>` 换为其端口。

```bash
orca-ide serve service install --bind 127.0.0.1 --port '<port>' --refuse-public
systemctl --user status orca-serve.service
```

默认数据根下，安装器写入 `~/.config/systemd/user/orca-serve.service`，启用并启动该单元。不同数据根的单元名带路径散列。单元以绝对路径设置 `ORCA_USER_DATA_PATH`，标准 Linux 默认值是 `~/.config/orca`。启动参数包含 `--supervise --no-pairing`，启动日志不会发放配对邀请，运行中仍可从同用户终端调用 `orca-ide pair`。生成的单元设置 `KillMode=process` 和 `TimeoutStopSec=90`。

> [生成单元的环境、路径和启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/serve/supervision/serve-service-unit.ts#L32-L88)、[systemd 停止与重启设置](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/serve/supervision/serve-service-unit.ts#L153-L174)、[启动时是否发放配对邀请](https://github.com/stablyai/orca/blob/v1.4.283/src/main/server/serve-pairing-readiness.ts#L15-L45)。

交互终端的 `~/.bashrc` 包装函数只影响经这些函数启动的进程，覆盖不到结构化 Chat / Bot、后台配额探针与 `orcad` 自身的 HTTP 请求。常驻无头服务需要显式出站代理时，通过 systemd drop-in 为服务统一注入所需的代理变量。使用支持内建环境代理的 Node.js 时，按需设置 `NODE_USE_ENV_PROXY=1`。请求 IPv6 回环地址时，在 `NO_PROXY` 和 `no_proxy` 中包含 `[::1]`。

公网 Caddy 终结 TLS，再把原始站点 Host 和 HTTPS 访问信息转发到服务机 Caddy。内层按每用户站点应用 `caddy-security` 授权策略，并把网页和 WebSocket 转发到相应的 `127.0.0.1:<port>`。Orca 会看到 Caddy 的回环连接，公网请求的入口授权由 Caddy 执行，设备授权由 Orca 执行。上线前为每个实例确认回环端口、首页响应、站点证书及用户间的访问拒绝结果。

- 按 UID 分配端口、启用 linger、维护 systemd 用户服务，以及同机 Herdr、Zellij 的部署参照见 `software` skill。
- 双层 Caddy、按需签发 TLS 证书的域名允许列表、`caddy-security` 和 WebSocket 的 `stream_timeout 24h` 见 `network` skill。流超时为两层代理的长连接设定寿命上限。链路静默中断时，它也限制服务端推送流及 Caddy 转发 goroutine 的滞留时间。

公网入口使用 `caddy-security` 的本地身份库 `users.json` 时，已实测配置变动后的 `systemctl reload caddy` 可因新旧安全运行时同时占用身份文件而被管理 API 以 HTTP 400 拒绝，日志包含 `identity file already belongs to a security runtime`。在入口机用实际运行的 Caddy 构建和配置执行 `caddy validate`，校验通过后安排 `systemctl restart caddy`，让旧进程先退出。重启会中断现有连接，完成后复测登录和 WebSocket 重连。

### <a id="headless-restart"></a>无头 Orca 服务重启

- **终端窗格及 CLI Agent。** 已由独立 `orca-daemon-*.scope` 托管的 PTY 在正常服务重启时可继续运行：`KillMode=process` 只向 supervisor 发送停止信号，由其停止 `orcad`，`orcad` 通过 `disconnectOnly()` 仅断开与 PTY daemon 的连接，待同一数据根的新后端启动后再重新接回存活的 PTY。但在退化模式下，由 `orcad` 进程内 provider 托管的 PTY 会随 `orcad` 一同退出。 [独立 scope](https://github.com/stablyai/orca/blob/v1.4.283/src/main/daemon/process-scopes/daemon-cgroup-scope.ts#L10-L24) · [终端 daemon 启停](https://github.com/stablyai/orca/blob/v1.4.283/src/main/orcad/daemon/orcad-daemon-supervision.ts#L22-L68) · [只断开 daemon](https://github.com/stablyai/orca/blob/v1.4.283/src/main/daemon/providers/lifecycle/daemon-provider-state.ts#L121-L132) · [启动恢复顺序](https://github.com/stablyai/orca/blob/v1.4.283/src/main/backend/core-runtime-activation.ts#L215-L265)
- **结构化 Chat 与客户端。** Linux 和 macOS 桌面可通过 provider relay 把受支持的 Chat 子进程交给 daemon，但该路径要求 `!state.isServeMode`，因此纯 Node `orcad` 和无主窗口 Electron serve 均无这种 relay 保活。服务重启会关闭后端的 WebSocket 连接，并可能中止在途的结构化 Chat 回合（含 Bot 和结构化 Worker）；客户端可重连，已落盘的聊天历史与 `orchestration.db` 会保留，符合续做条件的回合可在重启后继续。 [relay 安装条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/pty-startup/main-process-pty-startup.ts#L219-L253) · [回合关闭与交接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/termination/structured-agent-session-host-lifetime.ts#L246-L307) · [恢复 Chat](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/lifecycle/structured-agent-session-launch-continuation.ts#L108-L185) · [编排数据库](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/orchestration-db-file.ts#L1-L6) · [WebSocket 关闭](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/transports/websocket/node-websocket-lifecycle.ts#L115-L143)

#### <a id="headless-restart-diagnosis"></a>重启前的故障核对

Orca v1.4.309 中，单页关闭返回 `browser_host_command_page_terminal` 时，这次请求因该页已有关闭标记，在发给浏览器宿主前被拒绝。先前的关闭请求是否执行成功仍未知。用 `orca-ide tab list --environment local --worktree all --json` 按稳定的 `browserPageId` 核对页面是否仍在列表。更换索引或界面入口仍可能遇到同一标记。 [页面命令的关闭标记与顺序校验](https://github.com/stablyai/orca/blob/v1.4.309/src/main/runtime/browser-host/commands/browser-host-command-state.ts#L76-L117)

遇到浏览器渲染进程持续占满核心时，记录 PID、进程归属和采样区间。归因到具体标签或自动浏览，需要另有能把进程与页面、操作对应起来的证据。核对 Swap 时，分别取服务单元与独立 PTY scope 的 `memory.swap.current`。该值包含子 cgroup，只汇总互不包含的组。用 `vmstat -y 1 5` 的 `si`、`so` 观察当下的换入、换出速率。已保留的 PTY 仍可占用 Swap，重启服务后以速率采样判断是否仍有频繁换页。 [Linux cgroup v2 的 Swap 计量](https://docs.kernel.org/6.18/admin-guide/cgroup-v2.html#memory-interface-files) · [`vmstat` 采样与字段](https://man7.org/linux/man-pages/man8/vmstat.8.html)

#### <a id="headless-restart-verification"></a>用户服务重启与验收

1. 故障处置时，确认没有可用的局部恢复办法并取得用户授权后，才重启受影响的实例。暂停新派工，尽量等在途编排任务和结构化 Chat 回合收尾。最后一次快照记录活动 Chat 的 Orca 会话 ID、Worker 的 Task 和 Dispatch ID、PTY 实例 ID，以及可见浏览器页的 `browserPageId`。核对采集范围是否覆盖目标工作区、结果是否截断。
2. 从 Orca 之外的独立 SSH 会话或本机 shell 执行 `systemctl --user restart orca-serve.service`。使用目标用户和数据根对应的实际单元名，并保留独立的恢复通道。启动期间 `orca-ide status --environment local --json` 可能短暂返回 `stale_bootstrap`。等 `runtime.state` 为 `ready` 后确认客户端能重连。若持续未就绪，从独立通道核对该单元和日志。 [CLI 的运行时状态判定](https://github.com/stablyai/orca/blob/v1.4.309/src/cli/runtime/status/status.ts#L23-L65)
3. 对照 `terminal list`、`agent list` 和原 Dispatch 的回执，按原 PTY 实例 ID、Orca 会话 ID 逐一验收。终端 handle 从新列表重新获取。已结案的任务无需重跑。结果未知的操作先核对原会话的最后一次成功操作、已有产物和回执，再从原会话续做仍未完成的工作。
4. 对浏览器单独用 `tab list` 比对重启前的页面 ID。查找恢复记录时，可按 ID 只读核对运行时、浏览器侧车的 `profile-state.db` 及可用快照，按核查范围报告结果。有保存记录的旧标签在激活时可能建页并导航到原地址，核查阶段保持只读。

> Linux 无头服务 v1.4.309 的一次实测中，重启前最后一次快照的 93 个 PTY 有 90 个按原实例接回，另 3 个经回执确认已完成并释放。旧的高 CPU 渲染进程退出，服务组 Swap 降至零，独立终端组的占用基本持平。重启后的五秒采样只有少量换入、无换出。
>
> 重启前在列的 18 个浏览器页面随后均未出现在本机列表。当前运行时和浏览器侧车均未找到这 18 页的可恢复页面记录，仅在一份旧的运行时快照里找到目标页的客户端托管记录，其余 17 页在已核对的本机快照里无匹配。配对客户端是否另有记录未知，浏览器页面能否恢复以逐页核对为准。

### <a id="launch-modes"></a>Orca 启动方式对照

Linux 桌面包的 `orca-ide serve` 优先选用纯 Node `orcad`，但在部分场景下（例如检测到该实例保存了 SSH target 时）会回退到 Electron；Linux server-only 包自带 Node，固定运行 `orcad`。下表中，“SSH target 控制端”指由该实例管理已保存的 SSH 目标，“结构化 Chat relay 保活”指由终端 daemon 托管 Agent 子进程的 provider relay。

| 启动方式 | Web 客户端静态资源 | Orca Mobile | `PluginService` | SSH target 控制端 | 结构化 Chat relay 保活 |
| --- | --- | --- | --- | --- | --- |
| Orca Desktop | 随桌面包提供 | 支持配对 | 有 | 支持 | Linux / macOS 桌面在 daemon 可用时支持适配的 Agent |
| 桌面包的 `orca-ide serve`（默认选 `orcad` 时） | CLI 从桌面包传入 | 支持配对 | 无 | 无 | 无 |
| 桌面包的 `ORCA_SERVE_RUNTIME=electron orca-ide serve`（无主窗口，Linux 需 X11 / Xvfb） | 从桌面包加载 | 支持配对 | 有 | 支持 | 无 |
| Linux server-only `.tar.gz` | 无普通 Web 客户端，含 `mobile-web` | 支持配对 | 无 | 无 | 无 |

> [serve 运行时选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/orcad/serve-startup/orcad-local-serve-selection.ts#L59-L81) · [server-only 启动器](https://github.com/stablyai/orca/blob/v1.4.283/config/scripts/orcad-distribution/server-artifact/pack-orcad-server-artifact.mjs#L125-L160) · [server-only 的 Web 与移动资源](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/remote-servers.mdx#L200-L218)、[移动资源打包](https://github.com/stablyai/orca/blob/v1.4.283/config/scripts/orcad-distribution/server-artifact/pack-orcad-server-artifact.mjs#L78-L92) · [Node Web 资源参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/launch.ts#L195-L216) · [Electron Web 资源参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/runtime-startup/main-process-runtime-launch.ts#L59-L91) · [Mobile 配对](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/remote-servers.mdx#L259-L284) · [桌面 SSH 注册](https://github.com/stablyai/orca/blob/v1.4.283/src/main/window/attach-main-window-services.ts#L151-L156) · [Electron serve SSH 注册](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/runtime-startup/launch-serve-mode.ts#L81-L92) · [结构化 Chat relay 安装条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/pty-startup/main-process-pty-startup.ts#L236-L253)。

## <a id="plugins-and-mcp"></a>插件运行时、热生效与 MCP 注入

### <a id="plugin-runtime"></a>后台插件与 CLI

Orca v1.4.295 的纯 Node `orcad` 仍未挂载 `PluginService`。所有 Orca 插件都受这个限制，包括带界面面板、只运行后台逻辑或仅用 `contributes.mcpServers` 声明 MCP 的插件。针对该后端执行 `orca plugin list` 或 `orca plugin enable` 会返回 `Plugin service is not available on this runtime`。`orca plugin install` 对应的安装 RPC 会返回 `Plugin installs are not available on this runtime`。

> [Node 入口](https://github.com/stablyai/orca/blob/v1.4.295/src/main/orcad/host-runtime/orcad-entry.ts#L11-L28) · [Node 后端服务](https://github.com/stablyai/orca/blob/v1.4.295/src/main/orcad/host-runtime/orcad-runtime-attachments.ts#L28-L76) · [插件 RPC 的服务槽默认值](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugin-rpc-slots.ts#L28-L32) · [服务检查](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugins.ts#L40-L46)、[列表](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugins.ts#L70-L91)、[启用](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugins.ts#L129-L155) · [安装服务检查](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugin-install-methods.ts#L47-L57)、[安装入口](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/plugins/plugin-install-methods.ts#L82-L97)。

独立 MCP Server 和外部桥接程序均可在同一宿主上运行，无需 `PluginService`。Agent 可通过自身的 MCP 配置连接独立服务，外部桥接程序可通过 `orca` CLI 调用 `orcad` 提供的命令。

> [Agent 自有 MCP 配置](https://github.com/stablyai/orca/blob/v1.4.295/docs/site/content/docs/agents/mcp-servers.mdx#L51-L55) · [供外部程序读取的 CLI 输出](https://github.com/stablyai/orca/blob/v1.4.295/docs/site/content/docs/cli/reference.mdx#L36-L44)。

需要无主窗口运行后台插件时，可从桌面包以 `ORCA_SERVE_RUNTIME=electron orca-ide serve` 启动：Electron 会初始化插件服务并注册 RPC，而 `serve` 分支会跳过主窗口。Linux 下需要可用的 X11；若服务继承了无效的 `DISPLAY`，启动前应将其清除，让 Orca 查找或自动启动 Xvfb。切换后端涉及[服务重启](#headless-restart)。

> [显式选择 Electron](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/launch.ts#L179-L188) · [插件服务初始化](https://github.com/stablyai/orca/blob/v1.4.283/src/main/core-desktop/desktop-core-composition.ts#L254-L265) · [绑定插件 RPC](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/plugin-startup/main-process-plugins.ts#L217-L231) · [无主窗口启动分支](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/runtime-startup/main-process-runtime-launch.ts#L240-L250) · [Linux 显示探测与 Xvfb](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/linux-display/ensure-virtual-display.ts#L160-L246)、[显示不可用时退出](https://github.com/stablyai/orca/blob/v1.4.283/src/main/startup/main-process-preflight.ts#L321-L329)。

插件安装、启用、更新、禁用、卸载以及 `orca plugin dev watch` 的代码刷新均可热生效，无需重启 Orca 或暂停在途的终端会话、结构化 Chat 或 Run。受影响插件的 worker 可按需启动、停止或换版，正在该 worker 内执行的请求可能中断。权限发生变化时，仍须核对新版本的授权。

> [启停与授权](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/activation/plugin-enablement.ts#L79-L114) · [更新批准](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/catalog/plugin-update-approval.ts#L101-L131) · [刷新插件与 worker](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/plugin-service.ts#L143-L210)、[worker 换版](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/workers/plugin-worker-controller.ts#L138-L166) · [卸载刷新](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/installation/plugin-uninstall.ts#L30-L61) · [开发目录监听](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/development/plugin-service-housekeeping.ts#L35-L49)、[`dev watch` 命令](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/plugin.ts#L161-L189)。

发布版 CLI 没有 `orca plugin invoke`，插件也无法注册顶层 `orca <新命令>` 或给 `orca agent read` 增加旗标。正式插件命令通过 RPC `plugins.invokeCommand` 调用，该接口需经认证并要求 `host-admin` 权限；开发态下的 `orca plugin dev request` 则面向已获准的开发插件，用于调用其通过 `orca.panels.handle` 注册的请求处理函数。

> [内置命令与旗标验证](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/index.ts#L84-L118)、[插件 CLI 路由](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/plugins/plugin-handler-groups.ts#L3-L65)、[`agent read` 旗标](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/agent-conversations.ts#L32-L42) · [正式插件命令 RPC](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/plugins/plugins.ts#L298-L306) · [开发请求入口](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/plugin-dev-request.ts#L21-L34)。

### <a id="plugin-mcp-servers"></a>插件 MCP 与主机名单

自 v1.4.276 起，插件可用 `contributes.mcpServers` 声明 stdio 或 Streamable HTTP 服务器；该清单为公开内容，字段不接受机密请求头。执行宿主启用 `ORCA_MCP_SERVERS=1` 后，Orca 会把已启用且获准的插件条目同步到自身的主机名单 `<userData>/mcp-servers/.orca/bot-tools.json`。启动 Agent 时，Orca 按 Agent 和工作区筛选该名单，经各自的原生入口传递配置，同时保留用户原有的 MCP 配置文件。

> [清单版本与字段](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/plugins/contributions/plugin-mcp-server-contribution.ts#L11-L68) · [宿主开关](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/mcp-servers-feature.ts#L1-L12) · [插件资格](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/contributions/plugin-mcp-server-sync.ts#L28-L59)、[同步条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/plugins/contributions/plugin-mcp-server-sync.ts#L71-L105) · [名单路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/mcp-host-list-folder.ts#L1-L5) · [Agent 与工作区筛选](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/mcp-host-list-launch.ts#L21-L52)。

| Agent | 结构化 Chat | Orca 新启动的终端 Agent | 源码 |
| --- | --- | --- | --- |
| Codex | 在 `app-server` 的 `thread/start` 或 `thread/resume` 请求中，通过 `config` 传入 `mcp_servers.<name>.*`。 | 为 Codex 传入 `-c mcp_servers.<name>.*` 参数。 | [Chat 配置](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-tools-codex.ts#L20-L56) · [新建与恢复](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/threads/codex-structured-thread-open.ts#L89-L129) · [终端参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/terminal/codex-terminal-mcp-args.ts#L46-L110) |
| Claude Code | 通过 Claude Agent SDK 的 `mcpServers` 传递，SDK 采用 CLI 参数投递。 | 从 Orca 生成的启动配置文件读取，路径由 `--mcp-config=<path>` 传入。 | [Chat SDK 选项](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/structured/launch/claude-bot-session-options.ts#L25-L50) · [终端适配](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/terminal/terminal-mcp-claude-adapters.ts#L16-L33) |
| Pi | 用 `--extension` 加载 Orca 生成的 `orca-bot-tools.ts`，通过 `ORCA_PI_BOT_TOOLS` 传递配置，由扩展调用 `pi.registerMcpServer`（Pi 0.99+）。 | 在本机 Pi 的 Agent 目录写入带 Orca 标记的扩展（默认路径为 `~/.pi/agent/extensions/orca-mcp-servers.ts`，并保留同名用户文件），配置经 `ORCA_PI_MCP_SERVERS` 传入；WSL 下通过 `--extension` 加载启动文件。 | [Chat 扩展](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-tools-pi.ts#L1-L35) · [Chat 启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/launch/rpc-launch.ts#L185-L199) · [终端扩展](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/terminal/terminal-mcp-pi-adapter.ts#L23-L102) |
| Antigravity / ACP | `agy acp` 通过 ACP 新建或恢复会话时接收 `mcpServers` 字段。 | Antigravity 终端会话无自动注入，沿用 `agy` 自身的 MCP 配置。 | [Antigravity 启动](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-acp-launch-spec.ts#L94-L105) · [ACP 会话请求](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/start/acp-structured-handshake.ts#L115-L134)、[恢复握手](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/start/acp-structured-handshake.ts#L188-L200) · [终端适配器目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/terminal/terminal-mcp-adapters.ts#L248-L260) |

**MCP 变更何时生效。** 当名单变化涉及当前结构化 Chat 且本轮工作已结束时，同一 Chat 会在下一轮自动更换 Agent 子进程并接续会话；在途回合以及继续未完成工作的输入仍沿用原进程。终端 Agent 则需重新启动才会收到更新。自动投递仅适用于由 Orca 发起、可识别且有适配器的新启动；恢复已有终端、原始 SSH relay 或在普通 shell 中手动运行命令均不经过该路径。

> [判断名单变化是否影响当前 Chat](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/session-mcp-launch.ts#L144-L189) · [新回合更换进程](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-input-handover.ts#L88-L110)、[在途工作条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-delivery-loop-deps.ts#L85-L121) · [终端注入条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/mcp-servers/terminal/terminal-mcp-launch.ts#L134-L166) · [重启过期终端](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/mcp-servers.ts#L312-L325)。

## <a id="browser-pairing"></a>浏览器 OAuth 与 Orca 设备配对

Herdr、Ovis、Zellij 的部分 Web 接入可由 Caddy 代持上游会话。Orca 的普通 HTTP 仅提供页面和静态资源。Orca 的设备认证发生在 WebSocket 升级之后，Curve25519 与 NaCl 建立端到端加密通道，设备令牌或设备签名在加密帧中验证。此版本的 `serve` 没有 `--no-auth` 或 trusted-proxy 身份映射开关，Caddy 注入上游 Cookie 或 Bearer 也无法代替设备配对。

> [静态资源处理](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/transports/websocket/static-web-client-handler.ts#L44-L74)、[加密通道与设备认证](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/mobile/e2ee/e2ee-channel.ts#L199-L274)、[serve 参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/serve.ts#L8-L54)。

1. **先从裸 HTTPS 首页完成 OAuth。** 在要配对的浏览器中打开 `https://<orca.user.example.com>/`，完成 `caddy-security` 登录并回到该站点。跨域 302 的 `Location` 缺少片段时，浏览器可能把原 URL 的配对片段继承到登录地址。登录后再打开配对链接。[RFC 9110 §10.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.2)
2. 在服务端用该实例所属的 Linux 用户和同一数据根执行 `orca-ide pair --address wss://<orca.user.example.com>`。在已通过 OAuth 的同一浏览器配置中打开输出的 `https://<orca.user.example.com>/web-index.html#pairing=...`，等 Orca 连接到宿主。配对链接按设备凭据保管。
3. 在支持 WebCrypto 和 IndexedDB 的 HTTPS 浏览器中，Orca 会为该站点持久化不可导出的设备密钥。换浏览器配置、清理站点数据或重置主机身份后，需要重新配对。

> [CLI 输出浏览器配对链接](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/server/pair.ts#L34-L81)、[浏览器导入配对信息](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/web/main.tsx#L35-L82)、[浏览器设备密钥与兼容处理](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/web/runtime/security/web-runtime-device-key-migration.ts#L12-L49)。

### <a id="pairing-lifetime"></a>配对后的有效期

直连（`local-only`）手机 App 和 HTTPS 浏览器完成持久配对后，Orca 的设备授权**没有固定到期日**，长期不用也不会自动失效。直连 App 将换发凭据存入原生 SecureStore，iOS 使用 Keychain。浏览器用 IndexedDB 保存 WebCrypto 生成的 Ed25519 私钥，用 `localStorage` 保存连接环境。Zellij Web 的会话令牌有固定有效期，Orca 的持久配对无需通过修改设备注册表或数据库来延长。

> [Orca 的设备授权校验](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/server/pairing/device-entry.ts#L94-L195)、[手机端凭据存储](https://github.com/stablyai/orca/blob/v1.4.283/mobile/src/host-credentials/host-device-token-store.ts#L21-L42)、[浏览器的 Ed25519 密钥](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/web/runtime/security/web-device-key.ts#L20-L65)、[浏览器的连接环境](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/web/pairing/web-runtime-environment.ts#L84-L100)、[Zellij v0.43.1 的 Web 会话有效期](https://github.com/zellij-org/zellij/blob/v0.43.1/zellij-utils/src/web_authentication_tokens.rs#L125-L195)。

`caddy-security` 的 OAuth Cookie 到期只需重新登录 OAuth。同一浏览器配置和站点保留 Orca 配对数据时，登录后会自动重连。移动端 Safari 的普通标签页受 WebKit ITP 影响，累计使用 Safari 7 天且期间未与该站点交互，可能清理 `localStorage` 和 IndexedDB，届时需要重新配对。添加到主屏幕并作为独立 Web App 打开时，其第一方存储与 Safari 独立，并享受这项清理豁免。原生 Orca Mobile App 不受这项限制。

> [WebKit 的 7 天存储规则](https://webkit.org/blog/10218/full-third-party-cookie-blocking-and-more/)、[主屏 Web App 豁免与存储隔离](https://webkit.org/tracking-prevention/#home-screen-web-application-domain-exempt-from-itp)。

尚未使用的桌面 UI 邀请有单独时限，手机为 10 分钟，Web 或桌面客户端为 1 小时。无头 CLI 的直连邀请默认无固定时限。Relay 恢复凭据仅用于 Relay 模式，有 30 天滑动窗口，Relay 确认使用仍有效的当前凭据后可续期。

> [桌面与无头邀请时限](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/server/pairing/pairing-offer-expiry.ts#L11-L49)、[Relay 恢复凭据的时限](https://github.com/stablyai/orca/blob/v1.4.283/cloud/packages/relay-contract/src/protocol-limits.ts#L8-L17)、[Relay 续期条件](https://github.com/stablyai/orca/blob/v1.4.283/cloud/apps/relay/src/credentials/credential-store.ts#L596-L666)。

公网反代可按准确 Host 匹配，仅向 Orca 返回的 HTML 响应追加 `Content-Security-Policy`。
用 `connect-src wss://<host> https://<host> blob: data:` 将页面的 WebSocket 和 Fetch 网络目标限制在本站，
同时保留图片预览和富文本读取所需的本地 `blob:` 与 `data:`。策略只作用于该 Orca 站点。

### <a id="pair-helper"></a>系统级网页配对辅助服务

把 helper 代码和静态资源安装到 `/usr/local/libexec/orca-pair-helper/`。文件归 `root:root`，目录为 `0755`、文件为 `0644`。为每个 Linux 用户启用系统级 `orca-pair-helper@<user>.socket`，由 systemd 按连接激活同名 `.service`。

```ini
[Socket]
ListenStream=/run/orca-pair-bridge/%i/http.sock
DirectoryMode=0755
SocketUser=%i
SocketGroup=caddy
SocketMode=0660
Accept=no
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
```

PID 1 创建 `root:root` 的 socket 父目录。Caddy 通过 `0660` socket 的属组获准连接，helper 再用 `SO_PEERCRED` 核对服务属主、Caddy 和 root 的 UID。代码、静态资源与监听节点都在系统目录，家目录点目录和穿越 ACL 可从这套部署中移除。由 socket 单元持有路径与监听 fd，服务重启时可继续使用原路径。[systemd.socket](https://www.freedesktop.org/software/systemd/man/255/systemd.socket.html)

服务单元声明对应 socket 的 `Requires=` 和 `After=`，以 `User=%i` 运行，使用 `NoNewPrivileges=yes`、`UMask=0077` 和 `LimitCORE=0`。为每实例固定站点 Host 和与 `orca-serve` 一致的绝对 `ORCA_USER_DATA_PATH`，例如按实际家目录布局用 `/home/%i/.config/orca`。系统管理器中的 `%h` 仍展开为 `/root`，`User=%i` 控制的是服务进程身份。[systemd.unit 说明符](https://www.freedesktop.org/software/systemd/man/255/systemd.unit.html#Specifiers)

在 Caddy 的站点 OAuth 门禁后代理 `/pair` 和 `/pair/*`，设置固定上游 Host，剥离代理身份头。由用户在 `/pair` 点击配对或重新配对，才发出同源 `POST /pair/issue`。helper 校验 Origin、操作头、固定小正文和 CLI 的同源结果。签发结果只经 `Cache-Control: no-store` 的 JSON 响应交给发起浏览器。

### <a id="pair-root-redirect"></a>精确根路径引导

在 OAuth 之后、Orca 默认反代之前，仅将精确的 `GET /` 和 `HEAD /` 文档请求送给本站 helper。用 `path /` 和 `expression {http.request.uri.path} == '/'` 共同匹配，分别排除带任意 `Upgrade` 头和 `Connection` 列表含 `upgrade` 的请求。HTTP/2 Extended CONNECT 由方法条件排除。反代时用 `rewrite /?` 只向 helper 传根路径，浏览器仍可读取原 query 和 fragment。[Caddy 请求匹配器](https://caddyserver.com/docs/caddyfile/matchers) · [Caddy 反代重写](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#rewrites)

根文档只加载同源外置脚本并提供 `/pair`、`/web-index.html` 两条手工链接。脚本优先识别显式配对邀请，其次检查已保存的首选端点是否为同源 `wss://<host>`。这两种情况用 `location.replace` 进入 `/web-index.html` 并保留原 query 和 fragment，其余进入 `/pair`。直接访问 `/pair` 会停在配对页，可进入工作区或手动重新配对。自动引导只执行导航，签发由点击触发。Orca 上游 HTML 正文原样透传。

给 `/`、`/web-index.html` 和配对页跨域 OAuth 3xx 的无片段 `Location` 补上 `#orca-login`，防止原配对片段继承到登录域。根脚本将这个内部标记排除在邀请判断之外。旧 query 在通过授权之后可原样传给 Orca，接入层访问日志应跳过或过滤配对入口的敏感 URL。

### <a id="chrome-mixed-content"></a>Chrome 主动混合内容排查

Chrome 158 上，HTTPS 页面尝试向旧局域网 `ws://` 地址拨号时，可能在证书与 TLS 均有效的情况下显示红色「× 不安全」。DevTools 的 Security 概览会显示「资源 - 主动型混合内容」，CDP 标记为 `ran-mixed-content`。即使 WebSocket 随后失败，浏览器也可能已标记该页。同一浏览器进程中的后续同源标签可继承该状态，复测可用独立浏览器进程。[Chromium 158 WebSocket 混合内容检查](https://github.com/chromium/chromium/blob/158.0.8127.89/third_party/blink/renderer/core/loader/mixed_content_checker.cc#L791) · [DevTools Security 状态](https://chromium.googlesource.com/devtools/devtools-frontend/%2B/9c07567fdd366e841906c5c90cb1037b352c1452/front_end/security/SecurityPanel.ts)

排查 Chrome 158 及后续版本时，先保存故障标签页并查看 Security 概览，再通过 Network 的 WS 请求确认协议、主机和端口。若指向旧 Orca 局域网记录，在 Runtime Environments 中移除那一条，用当前站点的 HTTPS 和同源 WSS 重新配对。用新文档核对安全状态和工作区连通性。处置范围限于已确认的连接记录，保留 Chrome Profile 的其他数据。按 DevTools 的实际证书错误码决定是否转入证书链排查。

## <a id="mobile-pairing"></a>Orca Mobile 接入

已自建公网双层 Caddy，希望手机无需加入私网且不依赖 Orca Cloud 时，优先选自有域名上的专用 WebSocket 路径，代价是为该路径开放有限的公网升级入口。希望所有自有站点流量都经过 Caddy OAuth，且主机和手机能稳定连接 Orca Cloud 时，可走官方 Relay。手机已接入 Tailscale 或 WireGuard 时，可直接连接 Orca 公布的私网地址，回环绑定的服务可由私网代理转发。

### <a id="mobile-direct"></a>自有域名直连

手机在 Orca Mobile 内扫码后，每次直连以一次 `GET` WebSocket 升级开始，配对全程无须从该站点加载网页或调用普通 HTTP API。升级后，手机用二维码内固定的主机 Curve25519 公钥建立端到端加密通道，再提交 192 位随机设备令牌完成认证。HTTP 101 只表示协议升级，认证通过后才开放 Orca RPC。

> [手机打开直连 WebSocket](https://github.com/stablyai/orca/blob/v1.4.283/mobile/src/transport/rpc/rpc-client-socket-session.ts#L58-L68)、[手机加密认证帧](https://github.com/stablyai/orca/blob/v1.4.283/mobile/src/transport/rpc/direct-socket-framing.ts#L85-L150)、[24 字节设备令牌](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/server/pairing/device-credential.ts#L6-L34)。

为每用户的精确站点 Host 生成独立的高熵路径 `/orca-m-<random>`，用随机十六进制串作后缀，只配置在相应站点和发给手机的配对地址上。把以下分支放在执行 `authorize with` 的同一层 Caddy 站点内。仅当路径完全匹配、方法为 `GET`、`Connection` 含 `upgrade` 标记且 `Upgrade` 为 `websocket` 时，才在 OAuth 前转发。两个请求头的值均不区分大小写。普通 GET、根路径 `/`、静态资源及其他路径的 WebSocket 都进入原有授权策略。外层 Caddy 保留路径和升级请求。

```caddyfile
@orca_mobile {
    path_regexp ^/orca-m-<random>$
    method GET
    header_regexp Connection "(?i)(^|,)\s*upgrade\s*(,|$)"
    header_regexp Upgrade "(?i)^websocket$"
}
route {
    reverse_proxy @orca_mobile 127.0.0.1:<port> {
        stream_timeout 24h
    }
    authorize with <policy>
    reverse_proxy 127.0.0.1:<port> {
        stream_timeout 24h
    }
}
```

把 `<random>`、`<port>` 和 `<policy>` 换成该用户的实际值。先验证匿名访问首页、普通 GET 访问专用路径、尝试升级其他路径都进入 OAuth，再在服务端以该用户执行 `orca-ide pair --mobile --address wss://<orca.user.example.com>/orca-m-<random>`。打开 Orca Mobile 的配对扫描器扫码，确认可见宿主工作区，并在手机蜂窝网络上复测从后台回到前台时的重连。

- **路径与设备权限。** 同一 Orca WebSocket 监听器接受 mobile 和 runtime 两类有效凭据。高熵路径缩小曝光面，持有浏览器或桌面 runtime 凭据的客户端也能经这个入口认证。务必保密路径、二维码和浏览器或桌面配对链接，访问日志中的专用路径也要按私密信息处理。需要强制所有公网 runtime 客户端先过 OAuth 时，手机改用 Relay 或私网。
- **未认证连接。** Orca 对每个非回环来源默认限制 64 条并发未认证连接。内层 Caddy 到 Orca 的回环来源豁免此限制，转发的客户端 IP 不参与计算。依靠高熵路径和 Orca 10 秒认证期限缩短匿名占用，必要时在能看到真实客户端 IP 的入口加升级或连接限流。
- **邀请轮换与撤销。** 无头 CLI 直连邀请默认无有效期。未扫码的邀请泄露时，用原命令加 `--rotate` 更换。桌面设置可撤销单设备，配对 Web 和公开 CLI 暂无对应入口。应急时可先停服，再由所属用户对同一数据根执行 `orca-ide serve reset-identity`，重启后重新配对所有设备。

> [同一监听器处理升级请求](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/transports/websocket/ws-transport.ts#L221-L267)、[按设备权限分派 RPC](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/mobile/mobile-socket-wiring.ts#L219-L279)、[回环豁免与来源上限](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/transports/websocket/source-admission/ws-unauthenticated-source-cap.ts#L5-L40)、[认证期限](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/transports/websocket/ws-transport.ts#L26-L35)、[无头邀请期限与轮换](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/server/pairing/pairing-offer-requests.ts#L88-L116)、[Web 设备管理限制](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/web/preload-api/host-capabilities/web-mobile-api.ts#L4-L21)、[重置主机身份](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/remote-servers.mdx#L248-L257)。

### <a id="mobile-relay"></a>Orca Cloud Relay

以运行实例的用户执行 `orca-ide auth login`，完成该主机的 Orca Cloud 登录并确认有 Relay 权益。再运行 `orca-ide pair --mobile --relay`，在 Orca Mobile 内扫码。主机和手机均主动向 `relay.onorca.dev` 的调度服务及分配到的 `*.relay.onorca.dev` 节点发起 HTTPS 或加密 WebSocket 连接。主机绑回环且邀请未发布公网直连地址时，手机会通过 Relay 到达主机，Caddy 无需为手机配置例外。

Relay 配对另有约 10 分钟有效的中继邀请，每张邀请最多 5 次尝试。中继转发端到端加密的 Orca 流量，只需处理外层路由与授权。主机用长期 Curve25519 密钥参与建立每次会话的加密通道，因此缺少完全前向保密，主机私钥失陷后，过去录下的握手和密文也可能受影响。

> [无头服务发放 Relay 邀请](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/remote-servers.mdx#L259-L284)、[Relay 出站域名](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/mobile.mdx#L123-L143)、[邀请有效期和尝试上限](https://github.com/stablyai/orca/blob/v1.4.283/cloud/packages/relay-contract/src/protocol-limits.ts#L1-L19)、[主机侧密钥派生](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/mobile/e2ee/mobile-e2ee-v2-desktop-session.ts#L39-L79)。

v1.4.283 部署应先验证扫码、发送消息和蜂窝网络后台重连，再决定 Relay 能否承担主力。核对时，上游仍有配对或主机注册失败、频繁断连、已认证但终端挂起和后台恢复失败的开放报告，因此建议保留可用的直连路径。依赖 HTTP 代理的主机还须单测 Relay 的实际 WebSocket 长连接，该版本的 `ws` 连接不会随 `HTTPS_PROXY` 和 `NODE_USE_ENV_PROXY` 自动走代理，普通 HTTPS 请求成功也可能出现 `relay_network`。

> 主机注册与配对 [#48050](https://github.com/stablyai/orca/issues/48050)、[#51532](https://github.com/stablyai/orca/issues/51532)、[#51682](https://github.com/stablyai/orca/issues/51682)。流与恢复 [#51044](https://github.com/stablyai/orca/issues/51044)、[#50452](https://github.com/stablyai/orca/issues/50452)、[#49957](https://github.com/stablyai/orca/issues/49957)。代理 [#48209](https://github.com/stablyai/orca/issues/48209)。

## <a id="remote-federation"></a>桌面跨机接入与编排

**生命周期归属。** 独立 Remote Orca Server 由执行机自行启停和维护。SSH 托管 `orcad` 的 `environment status/update/rollback/recover/stop/forget` 由部署它的桌面 runtime 执行。无头实例也可用 `orca-ide environment add` 配对并编排另一台独立 Server。

**单向配对。** A 添加 B 后，A 可访问 B 的 runtime，`send --on B` 和 `worker-start --on B` 的回复沿原会话回到 A。
双向主动访问须各配一次。工作区的未推送改动与账号凭据各自保留在执行机。

| 路由入口 | 用途 |
| --- | --- |
| `orca-ide host list` / `--host ssh:<id>` | 列出并选定 SSH target。 |
| `--environment <id-or-name>` | 将整条支持全局路由的命令发往目标 runtime。 |
| `orca-ide orchestration worker-start --on <server>` / `orca-ide orchestration send --on <server>` | Run 和邮箱留在调用方，由目标 Server 执行并回传结果。 |

**回环服务接入。** 只监听 `127.0.0.1:<port>` 的独立 Linux 服务可沿用现有监听端口和实例。

- **直连 WSS。** 通过已配置的直连路径，用 `orca-ide pair --address wss://<host>/<path>` 生成运行时邀请，在桌面 **Add server** 中导入。
- **外部 SSH 转发。** 将桌面本地端口转发至服务端回环端口，用 `orca-ide pair --address 127.0.0.1:<port>` 公布桌面侧转发端口，添加时勾选 **I reach this address through an SSH tunnel**。
- **内建 SSH 路由。** 独立 Server 已登记且无外部隧道标记时，从桌面菜单选 **Connect through SSH…**，填远端实际端口。

WebSocket 默认端口为 `6768`，占用时可回退，固定监听用 `--port` 和 `--bind`，对外公布连接端点用 `serve --pairing-address` 或 `pair --address`。

### <a id="remote-computer-use-pairing"></a>远程 Computer Use 配对与网络入口

**方向、授权与验收。** 由 A 控制 B 的桌面时，被控主机 B 签发带桌面控制授权的 runtime 链接，调用端 A 导入或原位更新；反向配对仅授予 B 访问 A，不会为 A 控制 B 补授权限。Orca v1.4.295 中 `desktop-control` 在配对时固定写入设备记录：修改系统权限、变更地址或仅签发新链接均不改变既有配对权限；旧配对缺该授权时，即使被控主机本机图形会话、录屏与辅助功能均正常，调用端仍会报 `forbidden`（`needs the 'desktop-control' permission, which this paired client was not granted when it paired`）。`computer capabilities` 仅需 `workspace` 权限、只反映 provider 支持，验收须用已保存的 `--environment <name>` 执行 `computer list-windows` 或 `computer get-app-state`。

**在被控主机重新签发。** 初配未开启桌面控制或无头初配尚未就绪导致旧配对缺权限时，在被控主机本机（本机终端或经授权的远端 shell，以运行 Orca 的用户身份）直接向运行中的实例重签，无需另起 `orca serve` 或重启服务；执行前核对所用版本 `pair --help`（Linux 会话外用 `orca-ide`），并确认被控主机桌面会话、系统权限与 provider 正常：

```bash
orca pair --environment local --grant-desktop-control --address <客户端可达地址>
```

**网络入口与手机配对区分。** 签发前先向用户确认内网或公网，已明确选择则沿用。`--address` 仅指定客户端拨号地址，回环绑定服务须经既有认证反代或受保护转发承接：内网直连 LAN、WireGuard、Tailscale 等私网地址；公网复用受保护 TLS / `wss://` 入口并从客户端验证 WebSocket 升级（HTTP `101`），禁止直接公网暴露 Orca 端口（HTTPS 页面可达或重定向到 OAuth 仅验证 HTTP 层）。手机配对见[Orca Mobile 接入](#mobile-pairing)——外网常走 [Orca Cloud Relay](#mobile-relay) 或安全 WSS（见[自有域名直连](#mobile-direct)），同私网/组网也可直连；`--mobile` / `--mobile --relay` 用于手机授权，`--grant-desktop-control` 仅用于另一台 Orca 的 runtime 链接，二者均按网络拓扑选私网或受保护公网。

> 权限与签发：[权限校验与 `desktop-control`](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/callers/rpc-caller-scope.ts#L38-L87) · [`computer` 方法权限](https://github.com/stablyai/orca/blob/v1.4.295/src/main/runtime/rpc/methods/computer/computer.ts#L32-L101) · [`pair` 标志与属主约束](https://github.com/stablyai/orca/blob/v1.4.295/src/cli/server/pair.ts#L77-L114) · [Remote Servers 文档](https://github.com/stablyai/orca/blob/v1.4.295/docs/site/content/docs/remote-servers.mdx#L287-L300)（在线入口 [orca.dev/docs/remote-servers](https://orca.dev/docs/remote-servers)）。

**客户端原位更新与无头 CLI 限制。** 客户端优先原位 Re-pair 以保留环境 ID、别名与历史（桌面端可在 **Settings → Remote Orca Servers** 重新导入同主机链接）。在 Orca v1.4.295 中，无头 CLI 的 `environment add` 仅支持新增且拒绝覆盖已有主机，删除后重加会更换随机环境 ID，禁止默认删除已保存环境或撤销被控端旧设备。单次 `--pairing-code` 直连成功不等于保存记录已更新；无头 v1.4.295 若须保留原环境 ID，可先保留可恢复状态、核对新链接对应同一主机公钥（重启后 `runtimeId` 可能变化，主机身份以密钥为准）并验证新权限，交换配对票据后调用应用内置的 `updateEnvironmentFromPairingCode` 原位更新（按所用版本核验内部入口，不手改存储文件），最后以原别名复测验收。

> 跟踪与实现：[无头 CLI 刷新已有配对 #52599](https://github.com/stablyai/orca/issues/52599) · [重复主机替换保护](https://github.com/stablyai/orca/blob/v1.4.295/src/shared/remote-runtime/host-store/runtime-environment-pairing-replace-guards.ts#L29-L59) · [新增与 `updateEnvironmentFromPairingCode`](https://github.com/stablyai/orca/blob/v1.4.295/src/shared/remote-runtime/host-store/runtime-environment-store-operations.ts#L65-L204)。

### <a id="remote-browser-placement"></a>远程工作区的浏览器渲染与出网

Orca Desktop 的 **Settings → Browser → Remote server workspaces** 可选 **This device** 或 **Server (streamed)**。前者由配对桌面的内嵌 Chromium 渲染，网页流量和 DNS 经远端执行宿主。后者在服务端运行浏览器，客户端接收画面。Orca Web 查看受管网页依赖运行时的画面串流能力，桌面本地渲染的标签页留在承载它的 Desktop 上。

> [渲染与网络出口](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/components/browser-pane/assemble-chrome/feedback/browser-egress-indicator.tsx#L163-L206)、[Web 客户端的串流条件](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/lib/workspace/creation/surface-policy/client-creation-action-policy.ts#L39-L75)。

服务端 Agent 使用 `tab create` 时，命令携带目标工作区和 URL。只要由同一个宿主执行同一条命令，从 Web 发提示或让其他 Agent 转达都走同一套设备选择逻辑。服务端向桌面询问时，先询问最近登记的候选，收到明确拒绝后再问下一台。若从已有承接资格的多个桌面中选择，优先已有该工作区网页的桌面，再按登记新旧排序。标签页创建后，用 `--page <id>` 操作会继续路由到承载该页的桌面。

> [CLI 创建参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/browser/browser-tab.ts#L86-L109)、[询问顺序](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/browser-host/leases/browser-host-request-registry.ts#L105-L135)、[工作区优先顺序](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/browser/client-pages/browser-client-page-opening.ts#L236-L303)、[已有页面的命令路由](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/browser/client-pages/runtime-browser-client-automation.ts#L129-L155)。

**现场验证。** 在 Linux Server 运行 Orca v1.4.283 并配对 macOS Desktop 的环境中，对同一 PDF 标签页读取 `navigator.platform` 和 `navigator.userAgent`，确认渲染端是 macOS Electron。连续请求原始 PDF，同时在 Linux 上用 `ss -ntpi` 观察归属于 Orca 进程的代理连接。三次响应的时点和字节增量均对应同一条连接。再让同一标签页与 Linux 上经同一代理的 `curl` 访问同一公网 IP 回显端点，核对回显一致。连接观测验证目标文件流经执行宿主，回显只验证该测点所见的公网出口。

### <a id="remote-file-upload"></a>配对服务器的文件上传路径与体积上限

以下入口、保存位置和大小限制依据 Orca v1.4.295 源码。

| 客户端入口 | 目标位置 | 单文件上限 | 用途与行为 |
| --- | --- | --- | --- |
| Orca Mobile 的 **Files → 上传到这里** 或聊天文件选择 | 选中的工作区目录或服务器聊天附件存储 | `18 MiB`（`18,874,368` 字节） | 两个入口都在手机选取与暂存阶段校验大小，超限时界面提示 `18 MB`。 |
| 桌面客户端的远程工作区右侧 **Files** | 拖入的远程工作区目录 | `2 GiB`（单批总计 `8 GiB`） | 从系统文件管理器把本机文件拖到目标目录即可上传原件。 |
| 桌面客户端或配对网页版的原生 Chat 回形针 | 服务器聊天附件存储（`agent-session-attachments`） | `50 MiB` | 上传后可在聊天中引用文件。 |

通过 Orca Mobile 向配对服务器原样传输超过单文件上限的文件时，可在本地按该上限分卷上传后再于服务器合并，或改用桌面客户端打开同一远程工作区并拖入右侧 **Files** 目标目录。

> 手机端选取与暂存上限见 [Files 上传错误提示](https://github.com/stablyai/orca/blob/v1.4.295/mobile/src/files/explorer/use-mobile-file-explorer-uploads.tsx#L66-L81)、[原生媒体暂存校验](https://github.com/stablyai/orca/blob/v1.4.295/mobile/src/platform/media-picking/native-media.ts#L144-L170)、[移动端选取上限](https://github.com/stablyai/orca/blob/v1.4.295/mobile/src/platform/media-picking/media-picker-contract.ts#L48-L82)和[字节上限计算](https://github.com/stablyai/orca/blob/v1.4.295/src/shared/clipboard/clipboard-image.ts#L1-L4)。
> 桌面远程目录导入见 [Files 拖拽导入](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/components/right-sidebar/file-explorer/mutations/useFileExplorerImport.ts#L127-L140)和[远程导入上限](https://github.com/stablyai/orca/blob/v1.4.295/src/main/ipc/runtime-transfers/runtime-import-limits.ts#L1-L3)。
> 聊天附件上传见[附件存储与上限](https://github.com/stablyai/orca/blob/v1.4.295/src/shared/agent-session/agent-session-attachments.ts#L1-L8)、[桌面端上传校验](https://github.com/stablyai/orca/blob/v1.4.295/src/main/ipc/agent-attachments/agent-session-attachment-upload.ts#L199-L222)和[网页版上传校验](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/web/preload-api/agents/web-agent-session-attachment-upload.ts#L108-L135)。

## <a id="architecture-and-bots"></a>对象分层、Bot 与编排工作区

```text
Bots                                  Projects
`-- Bot                               `-- Project
    |-- Home Chat                         `-- Workspace (Git worktree or folder)
    |-- Side Chats                            |-- Terminal PTY
    |-- Items                                 `-- Native Chat
    `-- Automations

Bot Chat or eligible workspace session -> Orchestration Run
                                          `-- Task
                                              `-- Dispatch -> Worker (Native Chat or Terminal PTY)
Item -- links one or more Dispatches when work is delegated
```

Home Chat 是 Bot 的默认入口，Side Chat 有独立的会话历史；Item 记录用户要验收的交付物、进展和待决事项，Automations 可按计划或事件唤醒会话。Bot Chat，以及普通工作区中的结构化 Chat 或具备受管身份的终端，都可担任协调者。Run 保存一次协作的任务和协调者邮箱，Task 保存要求、依赖与结果，Dispatch 记录 Task 的一次执行尝试，Worker 则是在工作区实际执行的 Chat 或终端会话。 [Bot 的 Chat 与自动化](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L33-L47) · [Automation 唤醒规则](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L67-L72) · [Run 绑定调用者](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/runs/runs.ts#L31-L64) · [Task 与 Dispatch 记录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/orchestration-records.ts#L264-L330)

### <a id="bot-worker-workspaces"></a>Bot Home 与 Worker 工作区

Bot Home 通常在 `~/.orca/bots/<slug>/`，同名时可带编号后缀。Orca 将其注册为隐藏 **Bots** 分组里的 Folder Workspace，**Projects** 不显示该分组及其 Bot Home。隔离实例的路径见[配置、持久化与 Bot](#state-and-bots)。 [Bot Home 注册](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-home-workspace.ts#L9-L61) · [工作区目录过滤](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/workspaces/catalog/runtime-visible-catalog.ts#L45-L56)

Bot 默认通过 `orca orchestration worker-start --worktree new-child --repo <项目> …` 派发需要本地改代码、开分支或开 PR 的任务。其中 `--repo` 指向目标代码仓，Orca 在该仓登记 Git worktree，并另存一条以 Bot Home 为父的工作区关系。若从 Bot Home 用 `--worktree current` 启动结构化 Worker，其会话会落在 Bot Home 文件夹工作区内；在 v1.4.283 中，`bots.chats` / `bots.chatTree` 不会按 `dispatch` 归属过滤这些会话，因此会将其直接渲染为 `origin: side` 的 Side Chat，造成侧栏膨胀。对于只读研究、独立审阅、结果落盘或远端编译等无需改写项目分支的短工，应改为显式指向目标仓已有工作树（`--worktree id:<repoId>::<path>` 或 `path:<abs>`），既避免新建 Git worktree 的磁盘与超时开销，也不污染 Bot 的 Side Chat 列表。默认前言要求 Bot 使用自身对应的 Agent 派发代码任务，并避免自行查看项目文件，同时通过 `Unless SOUL.md says otherwise` 允许在 `SOUL.md` 中声明例外；跨模型派工策略与允许前台直接执行的轻量只读范围，显式写入各 Bot 的 `SOUL.md` 即可生效。 [Bot 派工规则与例外](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L76-L82) · [Folder Workspace 的目标仓和父级](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/worker/start/placement/worker-worktree-creation.ts#L52-L66) · [Git worktree 创建](https://github.com/stablyai/orca/blob/v1.4.283/src/main/git/worktrees/creation/worktree-add.ts#L229-L281)

工作区选项的 **Filters** 默认开启 **Hide bot workspaces**，Bots 已列出的 Worker 工作区会从 Projects 隐去。关闭该筛选后，由于 Bot Home 仍是隐藏的父级，可见的子 worktree 会在 **Projects → 目标项目** 下独立出现。**Bots → Chats** 按启动 Worker 的 Chat 聚合，**Bots → Items** 按 `--item <n>` 登记的 Dispatch 链接聚合，两侧都可定位同一 Worker 和工作区。 [显示筛选](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/components/bots/use-bot-listed-worktree-identities.ts#L13-L33) · [筛选默认值](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/store/slices/ui/ui-slice-bot-preference-actions.ts#L5-L15) · [隐藏父级与可见子项](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/sidebar-list/lineage/worktree-lineage-placement.ts#L222-L270) · [Chat 的 Worker 投影](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-chat-tree-host.ts#L171-L228) · [Item 链接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-item-worker-links.ts#L1-L6)

| 维度 | Bot 协调者 | 普通工作区协调者 |
| --- | --- | --- |
| 项目范围 | 从独立的 Bot Home 按项目派工，可协调多个项目 | 从当前工作区起步，也可显式选择其他项目 |
| 跨回合上下文 | Bot Home 保存共享记忆，可由 Automations 定时或按事件唤醒 | 沿用当前会话和项目规则，可由编排消息唤醒 |
| 交付和决定 | 在 Item 汇总 Worker 结果，通过 **Needs you** 向用户提问 | 通过协调会话和 Run 汇报，可用编排决策门 |
| 侧栏入口 | 从 Bots 的 Chats 或 Items 找 Worker，关闭相应筛选可从 Projects 打开同一工作区 | 从 Projects 打开工作区，按 Run 或 Dispatch 查派工 |

两者共用同一套 Orchestration Run、Task、Dispatch 和 Worker 调度。 [派工目标解析](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/worker/start/placement/worker-worktree-creation.ts#L35-L82) · [Bot 记忆、卡片和结果规则](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L50-L60) · [编排决策门](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/decision-gates/decision-gate-store.ts#L56-L128)

### <a id="project-worktree-config"></a>Project 注册、工作树初始化与仓库设置

**Git Project 与 Folder Workspace 的边界。** 将代码仓注册为 Git 类型的 Project 后，Orca 才能为其托管隔离的 `git worktree` 生命周期：Bot 与编排可通过 `orca orchestration worker-start --worktree new-child --repo <项目>`（或 `new-top-level`）按基准分支切出独立目录，自动执行初始化配置，并提供内置 diff、PR 关联、按工作树休眠与清理。未注册或以普通文件夹（Folder Workspace）打开的目录仍可在终端与会话中执行 Git 命令，但不具备托管工作树能力：`--repo` 只解析已注册的 Git 仓库，Folder Workspace 不会新建 Git checkout 或执行 `orca.yaml` / `.worktreeinclude` 规则；同一目录内并行运行多个写文件 Agent 时容易互相覆盖未提交改动与索引。父文件夹包含多个独立 Git 子仓且仅以文件夹打开时，需高频多分支并行开发的子仓应单独注册为 Git Project（可归入 Project Group）；只读调研或低频单分支仓库按需保留未注册或文件夹模式即可，避免侧栏冗余。

> [工作树模型与多仓分组](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/worktrees.mdx#L8-L24)、[文件夹工作区限制](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L6-L9)、[Folder Workspace 派工需指定目标仓](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/worker/start/placement/worker-worktree-creation.ts#L52-L66)。

**忽略路径的共享与复制。** 新建本地 Git worktree 为干净检出，主工作树中被 `.gitignore` 忽略的缓存、依赖和本地配置默认不会随检出出现。Orca 按 **Settings 共享路径 → `orca.yaml` 共享目录 → `.worktreeinclude` 复制** 的顺序补齐（仅作用于新建本地 Git worktree，复用已有 worktree 不重跑，前面已共享的路径不再重复复制）：

| 机制 | 存放位置与归属 | 作用对象 | 在新 worktree 中的形态 | 适用场景 |
| --- | --- | --- | --- | --- |
| `Settings → Repository → Worktree Shared Paths` | 本机个人设置（不入 Git） | 主工作树中已存在的文件或目录 | macOS APFS 优先写时复制 clone，其余系统（含 Linux）创建符号链接 | 仅当前机器需要复用的本地路径 |
| `orca.yaml` 的 `worktree.sharedDirectories` | 仓库根 `orca.yaml`（入 Git 共享） | 主工作树中已存在且被 `.gitignore` 忽略的**目录** | 始终创建软链接指向主工作树（Windows 优先目录联接），编辑直接影响源目录 | 可共享的大体积缓存或依赖目录（如 `.cache`） |
| `.worktreeinclude` | 仓库根纯文本（入 Git 共享，每行一个字面相对路径，跳过 `*`/`?` 与 `!`） | 主工作树中已存在且被 `.gitignore` 忽略的文件或目录 | 始终复制独立私有副本（APFS 优先 clone，不退化为软链接），单次上限 2 GiB 与 50,000 项 | 各工作树需独立修改的 `.env`、局部编辑器配置 |

> [共享与复制规则及预算](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L117-L143)、[工作树忽略路径机制](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/worktrees.mdx#L38-L50)。

#### <a id="orca-yaml-lifecycle"></a>`orca.yaml` 工作区自动化生命周期

提交到仓库根目录的 `orca.yaml` 用于共享本地 Git worktree 的初始化、默认标签页、单据开工、归档清理与按工作区隔离环境配方，所有字段均可选。下面的最小配置涵盖常用工作树生命周期键与忽略目录共享：

```yaml
scripts:
  setup: |
    pnpm install
  archive: |
    ./scripts/cleanup-worktree.sh
setupAgentStartupPolicy: wait-for-setup
defaultTabs:
  - title: Agent
  - title: Git status
    command: git status --short
    color: "#3b82f6"
issueCommand: |
  echo "Linked item: {{artifact_url}}"
worktree:
  sharedDirectories:
    - .cache
```

**读取来源、严格解析与信任审批。** 各字段按用途分别从**新 worktree 检出分支**或**主工作树（primary checkout）**读取：

| 读取来源 | 对应配置 | 生效要点 |
| --- | --- | --- |
| 新 worktree 检出分支的 `orca.yaml` | `scripts.setup`、`setupAgentStartupPolicy`、`defaultTabs` | 随目标分支修订生效；仅在创建 worktree 时应用，不同步已有标签页 |
| 主工作树的 `orca.yaml` 及本地文件 | `worktree.sharedDirectories`（及源目录）、`.worktreeinclude`（及源文件）、`scripts.archive`、`issueCommand`（先查 `.orca/issue-command`）、`environmentRecipes`（创建框 **Run on**） | 功能分支的改动须合回主工作树后，才对后续新建工作树或 **Run on** 列表生效 |

`orca.yaml` 采用严格解析：任意语法错误、重复键名、非映射根、超出别名展开预算（`maxAliasCount: 100`）或整文件超过 256 KiB 均会整份拒收，不保留重复键的最后一个值；单字符串字段超过 64 KiB 时仅丢弃该字段，`defaultTabs` 与 `environmentRecipes` 超过 256 项则整表丢弃，`worktree.sharedDirectories` 仅取前 100 项。`setupRunPolicy` 与 `commandSourcePolicy` 属于本机仓库设置，并非 `orca.yaml` 的合法键。仓库共享脚本与命令模板受 Orca 信任审批门禁保护，检出分支脚本变动后须重新批准才会执行；本机设置里的本地脚本与 `.orca/issue-command` 按用户自写配置直接生效。

> [配置示例、键定义、解析上限与读取来源](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L14-L74)、[创建工作树时的信任哈希核验](https://github.com/stablyai/orca/blob/v1.4.283/src/main/workspace-hooks/created-worktree-setup-trust.ts#L11-L40)。

**`scripts.setup`（新建初始化脚本）。** 新建本地 Git worktree 且启用 setup 时，在 **Setup** 终端以该新工作树为当前目录执行。macOS 与 Linux 由 Bash 以 `set -e` 运行（首行 `#!` 中受支持的 shell 选项会一并重放）；原生 Windows 默认按 `.cmd` 逐行执行并在出错时中止，仅当本机配置且可用 Git Bash 时才由 POSIX `#!` 切入 Bash，否则 `.cmd` 运行器会在执行前拒绝（将终端设为 PowerShell 不会把脚本转为 PowerShell 语法）。运行器注入 `$ORCA_ROOT_PATH`（主工作树路径，另提供兼容别名 `CONDUCTOR_ROOT_PATH` 与 `GHOSTX_ROOT_PATH`）、`$ORCA_WORKTREE_PATH`（新工作树路径）与 `$ORCA_WORKSPACE_NAME`（工作树目录 basename，而非重命名后的显示标题）；Windows `.cmd` 中对应使用 `%VAR%` 语法。脚本读自**新 worktree 检出分支**，走信任审批并受命令源设置约束；CLI 创建工作树支持 `--setup run|skip|inherit`（`inherit` 沿用本机设置，`--setup run` 仅改变本次运行决策，不覆盖 **Local only** 命令源）。

**`setupAgentStartupPolicy`（Setup 与 Agent 启动顺序）。** 读自**新 worktree 检出分支**，接受 `start-immediately`（默认，Agent 与 setup 并发启动）或 `wait-for-setup`（等待 `scripts.setup` 成功退出后再启动 Agent）。只要 `orca.yaml` 或本机仓库设置任一侧开启等待即生效；该字段只控制启动顺序，不控制是否运行 setup。

**`scripts.archive`（移除前清理脚本）。** 读自**主工作树**，但在本地移除工作树前以**待移除的 worktree** 为当前工作目录执行，适合停止临时容器或服务、清理工作区外资源，并受命令源设置与信任审批约束。归档脚本失败时默认阻断工作树移除以防遗漏清理，除非调用方显式接受失败；使用 CLI 删除工作树须传入 `--run-hooks` 才会触发执行。

**`defaultTabs`（初始终端标签页）。** 读自**新 worktree 检出分支**，在新建 worktree 时一次性创建默认终端标签页；每项至少包含 `title`、`command`、`color`（`#RGB` 或 `#RRGGBB`）之一。跳过命令执行时，`title` 与 `color` 仍会生效；标签页命令跟随 setup 的运行决策，并在命令源设为 **Local only** 时被抑制。

- **桌面创建框首栏让位**：在桌面创建框启动 Agent 时，Agent 接管首个模板标签页，该首项预设的 `command` 不会运行；将首栏留给 Agent（仅写 `title`），把其他自启命令放在后续标签页。本地 CLI 通过 `--agent` 创建时会另开独立启动终端，此时所有获准的模板命令都会执行。
- **与 `scripts.setup` 并发执行**：标签页命令启动时不等待 `scripts.setup` 完成；依赖装包结果的进程安排在 setup 完成后再启动，直接放入 `defaultTabs` 的命令限于 `git status --short` 这类无安装依赖的轻量操作。

**`issueCommand`（关联单据开工模板）。** 在创建框关联 GitHub 或 GitLab 单据时提供开工命令模板，支持 `{{artifact_url}}`（关联条目的 URL）及兼容占位符 `{{issue}}`（单据编号）。解析只读**主工作树**且独立于 setup / archive 的命令源设置：非空的 `.orca/issue-command` 优先级高于 `orca.yaml`，清空该本地文件即可恢复共享模板。`orca.yaml` 中的模板走共享命令信任审批（可复用已保存信任），`.orca/issue-command` 视为个人本地覆盖，直接生效。

**`environmentRecipes`（按工作区临时环境配方）。** 对应界面中的 **Settings → Experimental → Cloud VM**，用于为每个工作区按需拉起独立容器、云沙箱（如 Vercel Sandbox、Fly、Modal）、VM 或远端 SSH 环境；供应商账号、镜像与账单均由用户自备（BYO），并非 Orca 托管 VPS。在 `orca.yaml` 中为配方声明 `id`、`name` 及在本地从仓库根运行的生命周期脚本：

```yaml
environmentRecipes:
  - id: cloud-sandbox
    name: Cloud Sandbox
    create: ./scripts/orca-vm/create.sh
    suspend: ./scripts/orca-vm/suspend.sh
    resume: ./scripts/orca-vm/resume.sh
    destroy: ./scripts/orca-vm/destroy.sh
```

其中 `create` 必填，须向 stdout 打印单个 JSON 结果对象（进度与错误写往 stderr）；`suspend` 与 `resume` 成对可选，从 stdin 读取生命周期 JSON，且 `resume` 须重新打印最新配方 JSON；无需自动销毁时显式设 `destroy: none`（旧键 `command`、`cleanup` 仍映射至 `create`、`destroy`）。可选字段 `timeoutSeconds`（统一秒数或按步骤映射，1–86400 秒）限制单步超时；`passEnv` 按精确变量名或 `PREFIX_*` 收缩传给脚本的环境变量（默认继承 Orca 完整环境，配置后仍保留基础系统变量与 `ORCA_*`）。按连接协议分为两种模式：

- **Orca-server 模式**：`create` 在目标环境内启动 `orca serve --port "$PORT" --project-root "$ABS_REPO_PATH_ON_REMOTE" --pairing-address "$EXTERNAL_WSS_URL" --recipe-json`，向 stdout 输出含 `pairingCode`、`projectRoot`（及可选 `userData`）的 JSON。
- **SSH 模式**：不运行 `orca serve`，`create` 输出含 `connection`（`type: "ssh"`）的连接块由 Orca 直连；仅当需要由临时环境自行准备最终检出目录时，在直连 SSH 下显式配置 `checkoutMode: provisioned-root`（需 `schemaVersion: 2`）。

创建框的 **Run on** 仅从**主工作树**的 `orca.yaml` 读取 recipe，开发阶段可在任意分支运行静态校验与环境排障：

- **配方静态校验与端到端自测**：在宿主运行 `orca vm recipe doctor <recipe-id> --repo-path <repo> --json` 做纯静态检查（不启动环境，校验本地宿主、仓库路径、配方 ID、脚本解析、`suspend`/`resume` 配对与 POSIX 可执行权限；存在 `warn` 时 `ok` 仍可能为 `true`，先清零 `fail` 与 `warn`），确认后再加 `--provision`（同义 `--connect`）执行 `create` → JSON 校验 → `destroy` 实测。
- **环境内运行态检查**：工作区运行于该环境后，在环境内终端执行 `orca vm env doctor --json` 核查必备 CLI、Agent 登录态、Git fetch / dry-run push、`scripts.setup`（加 `--run-setup` 重跑并按退出码门禁）及剩余磁盘。完整脚手架与各供应商模板见内置指南 `orca-per-workspace-env`（见[Orca 内置指南](#bundled-skill-guides)）。

> [Setup、Archive、环境变量、`defaultTabs` 与 `issueCommand`](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L75-L115)、[`--setup run` 与 `Local only` 边界](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L146-L148)、[本地 `.orca/issue-command` 优先级](https://github.com/stablyai/orca/blob/v1.4.283/src/main/workspace-hooks/issue-command-file.ts#L37-L60)（[清空恢复](https://github.com/stablyai/orca/blob/v1.4.283/src/main/workspace-hooks/issue-command-file.ts#L132-L145)）、[Cloud VM 定位与主工作树读取](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/ways-to-run.mdx#L74-L113)、[Cloud VM 实验性开关](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/settings.mdx#L183)、[`environmentRecipes` 连接模式](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orca-per-workspace-env.md#L32-L42)（[脚本契约](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orca-per-workspace-env.md#L274-L368)、[doctor 诊断](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orca-per-workspace-env.md#L370-L397)）。

#### <a id="repository-settings"></a>图形界面仓库设置

打开 **Settings → Repository** 进入目标项目页后，可按仓库调整：

1. **基础与工作树**：配置默认基础分支（base ref）、新工作树存放目录、侧栏图标与徽章颜色。
2. **脚本与命令源（Command source & `orca.yaml`）**：选择 setup 运行策略（默认运行 / 询问 / 默认跳过，对应 CLI `--setup inherit`），添加仅保存于本机的 setup / archive 脚本，并在 `orca.yaml only`、`Local only` 与 `Run both`（先 `orca.yaml` 再本地）间指定来源；未显式选择时，非空本地脚本优先于 `orca.yaml`。
3. **工作树共享路径（Worktree Shared Paths）**：直接添加主工作树相对路径，无需修改仓库文件即可在新工作树自动链接。
4. **同页项目级覆盖**：按项目开关已装 MCP 服务器、绑定专用 `gh` 账号、指定内置浏览器配置文件以及源代码控制 AI / 格式化规则。

> [仓库设置项说明](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/settings.mdx#L156-L163)、[脚本运行策略与命令源](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L75-L88)。

### <a id="item-task-dispatch"></a>Item、Task 与 Worker 的流转

一张 Item 可以链接多个并行 Worker 的 Dispatch。每项可并行的工作单独建立 Task，同一个 Task 同一时刻只允许一个活跃 Dispatch；重试时保留原 Task，并创建新的 Dispatch。向已完成且可续做的 Worker 发送后续要求时，Orca 会创建后续 Task，并尽量复用原会话。大批量并行扇出时，应按主题或波次聚合为粗粒度 Item（一卡多 Dispatch，避免按单个短工 1:1 建卡膨胀），并将 `--chat new` 留给真正需要多轮独立跟进的子协调 Side Chat。 [Task 启动检查](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/tasks/task-start-claim.ts#L18-L120) · [Worker 续做](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/messaging/worker-follow-up.ts#L157-L219)

Item 仅有 `Planned`、`In progress`、`Waiting`、`Needs you`、`Done`、`Canceled` 六个实际状态；界面中的 `Closed` 汇总后两种终态，`Snoozed` 与 `Stale` 则按提醒时点、空闲时长及关联 Worker 状态派生。所属 Bot 执行 `worker-start --item <n>` 时，可将 `Planned`、`Waiting` 或无开放题组的 `Needs you` 自动移回 `In progress`（仍有开放问题时，其他获批 Worker 可挂在同一张 `Needs you` 卡片上并行执行）；同 Bot 显式 `item link` 新增挂载 Dispatch 也会将 `Waiting` 移回 `In progress`。Item 的 Dispatch 链接同时记录初始绑定的 `ref` 与投影出的 `latest`：当同一 Worker 后续被复用执行新 Task 时，`latest` 与运行态展示可随新 Dispatch 变为 `working`，而原 Item 的 `version` 保持不变，核查终态需同时对照原 Task / Dispatch 记录（`1.4.288` 运行包核对一致）。 [状态与派生视图](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-items.ts#L6-L28) · [Snoozed 与 Stale 计算](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-items.ts#L311-L357) · [关联 Worker 自动迁移](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-writes.ts#L110-L155) · [Worker 链接投影](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-link-join.ts#L188-L209)

例如，Bot 为一次修复新建一张 Item 卡片，前后端各派一个 Worker，均通过 `--item <n>` 关联到该卡片。Worker 用 `worker_done` 回报，Bot 将结果汇入卡片。两个依赖 Task 都完成后，复核 Task 会从 `pending` 变为 `ready`，再由协调者显式执行 `worker-start --task <id>` 启动。需要用户决定时，可在原卡片设置 **Needs you**；满足验收条件后由 Bot 关单。 [Orca 分享示例](https://share.orca.dev/a/RlGUVfn1ZhPG) · [依赖状态更新](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/tasks/task-store.ts#L209-L234) · [协调者启动就绪任务](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orchestration/references/coordinator-loop.md#L3-L20)

#### <a id="item-permissions"></a>Item 归属校验及读写权限

- **归属字段与建卡入口**。普通 `bot item add` 将调用会话所属 Bot 与会话谱系根 ID（`/clear` 后仍沿用同一根 ID）写入 `owner_bot_id` 与 `chat_id`，事件记录另存实际发起写入的会话。`add --chat <id>` 可替同 Bot 的另一会话建卡；`add --for bot:<name> [--chat <id>]` 向另一 Bot 发起 handoff（默认投至对方 Home Chat），受理后卡片归目标 Bot 和实际收信会话并记录 `madeBy`，被拒则不建卡。截至 `1.4.288`，公开 CLI 无修改已有卡片所属 Bot 或 `chat.id` 的命令。 [建卡与跨 Bot 请求](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items-add.ts#L28-L85) · [归属视图投影](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-item-views.ts#L15-L63) · [Item CLI 规格](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/bot-items.ts#L16-L40)
- **查询范围与写身份校验**。已具备目标运行时访问权限时，`item show <n>` 可直接按卡号或 UID 读取任意 Bot 的卡片；`item list` 默认列出调用者所属 Bot 的开放卡（跨全部 Chat，加 `--all` 含终态，按游标分页），`--bot <name>` 切换目标 Bot，`--chat <id>` 按会话筛选，`--here` 则要求调用者为本 Bot 自有结构化 Chat 并按其根 ID 筛选。一般 `bot item` 写操作先校验宿主确认的本地结构化 Bot Chat 身份：普通终端、非 Bot 工作区会话、编排启动的结构化 Worker（即使落在 Bot Home 内）以及原生 Look-around / Tidy-up 均被拒绝代入该写身份。 [list 与 show 方法](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items.ts#L24-L90) · [调用者读写校验](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items-caller.ts#L44-L101) · [宿主写者提取](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items-write-support.ts#L36-L50) · [Worker 身份排除](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-own-chat.ts#L13-L36)

| 同实例调用入口 | Orca `1.4.288` 的权限与限制 |
| --- | --- |
| 卡片所属 Chat、同 Bot 其他 Side Chat、同 Bot Home Chat | 对本 Bot 卡片具有相同的 `set`、`done`、`cancel`、`comment`、`link` 写权限（一般编辑、结单与关联受开放态限制，独立 `comment` 可用于终态卡）；宿主不按 `item.chat.id` 拦截同 Bot 兄弟会话写卡，单会话维护需靠上层协作规则约束。 |
| 另一个 Bot 的常规写操作 | `set`、`done`、`cancel` 与常规 `comment` 均返回 `not_owner`；仅当调用方是当初以 `--for` 建卡的 maker Bot 且原目标会话仍可收信时，可用独立 `comment` 向目标会话发请求并留评。 |
| 另一个 Bot 的 `link` / `worker-start --item` | 可向开放卡挂载调用 Bot 自己启动的 Dispatch（宿主逐一校验启动者归属，且外 Bot 挂载不触发卡片状态自动迁移），以及 PR、URL、文件和 Automation 引用。 |
| `orchestration send --to bot:<target> --item <n>` | `handoff` 与 `question` 沿 `item.chat.id` 发起唤醒投递（不可达时回退目标 Bot Home）；跨 Bot 或同 Bot 跨会话的 `--type status` 仅在相关开放卡记入被动状态附注且不唤醒对方（若已有待本方回复的请求，须改用 `reply`）。 |

> [归属与关联校验](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-tables.ts#L270-L322) · [评论、结单与关联写入](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-writes.ts#L28-L120) · [maker 评论投递](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items-maker-comment.ts#L15-L48) · [按卡片路由 Bot 消息](https://github.com/stablyai/orca/blob/v1.4.288/src/main/runtime/rpc/methods/orchestration/messaging/bot-chat-address.ts#L47-L111)。

#### <a id="item-wakeup-routing"></a>Item 关联事件的投递路由

卡片答复、关联 Worker 回执与一次性等待各自走独立的唤醒和回退路径：

| 事件类型 | 正常投递目标 | 原会话无法收信时的回退与边界 |
| --- | --- | --- |
| 用户在卡内答复、评论或触发通知的改状态 | 按 `item.chat.id` 投至该会话当前活跃 session（休眠或移入后台的会话仍可收信；当前会话自写不回声，同 Bot 兄弟会话普通写卡仅记被动条目）。 | 原会话已关闭、删除或退出房间导致不可收信时，后续 item mail 回退投至**同一 Bot 的当前 Home Chat**；`item.chat.id` 保持原值，此前已投进旧会话的消息不会自动迁出。 |
| 关联 Worker 的 `worker_done` 及编排上报 | 按 Dispatch 结算并投至仍活跃的上级创建者 Dispatch 或所属 Run 邮箱，由该 Run 当前协调者消费；`--item` 不会把另一会话所派 Worker 的回执改投给 `item.chat.id`。 | 普通协调会话关闭至不收信时，仍绑定它的 Run 无自动替代收件者；删除会话或替换旧 Home 会解绑退役协调者的 Run，需另行确认接管（房间成员会话关闭有转交当前 Home 的专用路径）。 |
| 一次性等待（`--once` / `--by` / 事件触发） | 按 **Automation 自身配置的运行目标**唤醒（合格 Side Chat 内创建默认沿用该会话，外部创建的普通 Bot wait 默认指向 Home）；`--status waiting --note` 仅改卡面，挂载 `automation:<id>` 仅建链接。 | 默认沿用发起 Side Chat 的目标带 `homeIfGone`，不可达时回退 Home；显式指定的 `chat:<id>` 关闭后会拒绝运行。无 `--by` 的等待约 30 天未触发会到期停用，并向原目标 Chat 或 Home 留一条被动提示。 |

> [卡片邮件回声与投递](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/bots-items-mail.ts#L107-L215) · [Home 回退与房间例外](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-mail-chat.ts#L14-L71) · [会话收信可达性](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/mailbox/routing/structured-session-mail-address.ts#L66-L110) · [Dispatch 回执邮箱选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/workers/reports/dispatch-report-mailbox.ts#L25-L46) · [Run 邮箱托管判定](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/mailbox/routing/structured-session-mail-target.ts#L101-L134) · [退役协调者解绑](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/runs/retired-coordinator-runs.ts#L11-L53) · [到期执行调度](https://github.com/stablyai/orca/blob/v1.4.283/src/main/automations/automation-due-runs.ts#L64-L96) · [默认运行会话](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/automations/runs-in-caller-chat.ts#L16-L49) · [显式会话失效拒绝](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-automation-sessions.ts#L80-L126) · [到期会话提示](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-waits.ts#L17-L44)。

Orca `1.4.288` 会在等待运行结束、取消或到期时给关联卡写入 `wait_ended` 活动记录。该记录不发送 Item 邮件，也不迁移卡片状态。用量上限另有平台分支，额度恢复时只恢复平台以 `usage-limit` 原因挂起的卡。 [运行与到期记录](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-waits.ts#L53-L78) · [取消记录](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-wait-cancel.ts#L72-L102) · [活动写入与额度恢复](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-writes.ts#L170-L214)

#### <a id="item-question-state"></a>待答问题组及条件写入机制

- **默认前言与动态回合提示**。Orca 默认 `## Rules` 要求 Bot 维护承诺对应的 Item 并用 `--expected-version` 更新依赖既有状态的卡片；当当前会话名下存在 `Needs you` 卡片时，回合上下文还会注入动态提示列出这些卡片，交由模型判断普通聊天消息是否已回答其中某项、先运行 `item show` 再带版本更新卡片。普通聊天回复本身不会由宿主自动生成原生 Item 答复事件。 [Bot 默认卡片规则](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L50-L62) · [会话内待答提示注入](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-unanswered-question-note.ts#L76-L105)
- **题组配对与同状态下的旧题行**。宿主仅从卡片内的用户答复生成结构化 `answers` 与 `skipped` 字段：首次部分作答即可触发 `Needs you → In progress`，其余未答行仍保持开放；写入新 `--ask` 题组会替换旧组未答行，显式迁移至其他状态或关单通常结束旧题组等待，而用户以普通附言发送评论时可保留原开放提问。`1.4.288` CLI 无单独清除某条题行或将普通聊天文本登记为用户卡内答复的参数；若卡片已处于 `In progress` 且剩余问题在普通聊天答完，重复执行 `set --status in-progress --comment ...` 因状态未变不会产生新的状态事件，旧题行在下次真实状态迁移前可能继续在界面显示开放。 [卡内答复与状态迁移](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-owner.ts#L68-L135) · [题组配对与结束判定](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-item-question-answers.ts#L51-L64)（[回放细节](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-item-question-answers.ts#L138-L220)） · [同状态写入分支](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-edits.ts#L134-L145)
- **单卡条件写入与终态保护**。`bot item set --expected-version <v>` 在单卡数据库事务中校验版本，并组合提交文本字段、评论、`--ask` 题组及状态变更（含 `set --status done --note ...` 与 `set --status canceled --reason ...`），版本过期返回 `item_changed`；快捷子命令 `done`、`cancel` 以及独立 `comment`、`link` 均无 `--expected-version` 选项，跨两张卡的写入也无原子事务。宿主拒绝 Bot 将 `Needs you` 直接改为 `Waiting`；终态卡一般仅允许追加独立 `comment`，适用卡片可由 Bot 以 `planned` 或 `in-progress` 重开，但用户亲自取消的卡片受硬保护拒绝 Bot 重开。 [set 事务与等待限制](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-edits.ts#L83-L110)（[版本校验](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-edits.ts#L193-L203)） · [终态与取消保护](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-tables.ts#L149-L175) · [CLI 子命令参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/bot-items.ts#L42-L127)

## <a id="agents"></a>Agent 探测与执行协议

锁定提交的目录包含 44 个终端界面条目，其中 22 个 Agent 可作为 Bot 的运行器。Orca 在执行宿主按预定义的命令名、别名和依赖探测，通常从 `PATH` 查找可执行文件，未命中时再查常见安装目录。安装、版本、登录、模型是四项检查。找到可执行文件只确认入口存在，结构化适配器再验证版本和登录状态，通过各自接口查询模型列表。模型预设或缓存仅供选择，消息是否能发送由实际账号和模型服务决定。

> [终端目录](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/catalog/tui-agent.ts#L1-L45)、[Bot 运行器目录](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-record-schemas.ts#L18-L50)、[已安装 Agent 探测](https://github.com/stablyai/orca/blob/v1.4.283/src/main/preflight/installed-agent-detection.ts#L69-L145)、[CLI 版本探测](https://github.com/stablyai/orca/blob/v1.4.283/src/main/agent-launch/preflight/agent-cli-version-probe.ts#L20-L54)、[Codex 账号和模型探测示例](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/catalog/codex-model-catalog-probe.ts#L160-L226)。

| 使用入口 | 启动与通信 | 源码 |
| --- | --- | --- |
| 终端窗格 | 在宿主的伪终端（Terminal PTY）内运行 Agent 的交互式命令。 | [终端启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/ipc/pty/spawn/spawn-options-assembly.ts#L135-L165) |
| Codex 结构化 Chat / Bot | 显式启动 `codex app-server`，以标准输入输出交换 JSON-RPC。 | [Codex 启动](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/launch/codex-structured-launch-resolution.ts#L201-L249)、[握手](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/app-server/codex-app-server-handshake.ts#L1-L23) |
| Claude Code 结构化 Chat / Bot | 由 Claude Agent SDK 启动 CLI，用 `stream-json` 交换消息。 | [Claude SDK 连接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/claude-stream-json-connection.ts#L102-L136) |
| Pi 结构化 Chat / Bot | 以 `pi --mode rpc` 启动，通过 Pi RPC 通信。 | [Pi 启动](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/launch/rpc-launch.ts#L176-L185) |
| Antigravity、Kimi、MiMo 等结构化 Chat / Bot | 通过 ACP（Agent Client Protocol）接入。 | [结构化运行器注册](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/installation/structured-agent-runtime-metadata.ts#L161-L210)、[ACP 适配器目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/launch/acp-launch-registry.ts#L170-L193) |
| Copilot 结构化 Chat / Bot（v1.4.295） | 启动宿主的 `copilot --acp`，使用标准输入输出交换 ACP 消息；最低 CLI 版本 `1.0.88`。 | [Copilot ACP 启动规格](https://github.com/stablyai/orca/blob/v1.4.295/src/main/copilot/copilot-acp-launch-spec.ts#L30-L67) |
| ZCode 终端窗格 | 从执行宿主 `PATH` 解析 `zcode` 并预检 TUI 能力，待输入框就绪后向 PTY 写入首条提示。 | [ZCode 启动、Hooks 与恢复](zcode.md#orca) |

Windows 上直接打开的普通 WSL 工作区需启用实验性 **WSL distros as hosts**，并将项目加入该宿主后才能使用结构化 Chat；Linux 上若 Antigravity 面板提示缺少 `secret-tool`，安装 `libsecret-tools` 可恢复单账号读取（终端窗格可继续直接运行 `agy`）。

### <a id="copilot-acp"></a>Copilot Chat 接入、用量路径与模型选择

**Chat 运行路径与启动环境。** Orca 原生 Chat 启动宿主的 `copilot --acp` 并通过标准输入输出交换 ACP 消息；普通终端窗格中的 Copilot CLI 走交互终端，不经过 ACP。Chat 沿用宿主的 `COPILOT_HOME`（默认 `~/.copilot`），与终端共享原生会话存储，并将按 Agent 配置的启动环境注入 `copilot --acp` 子进程；同时，v1.4.295 启动规格会主动清除 `COPILOT_ALLOW_ALL` 与 `COPILOT_ASSISTED_APPROVAL`，防止继承的权限放行环境变量影响 Chat 面板权限模式或中止 ACP 启动。在 Linux 宿主实测（Orca `1.4.295`、Copilot CLI `1.0.123`），按既有启动设置新建的 Chat 可列出 21 个模型及 `Auto` 并收到实际模型回复；验证 Copilot Chat 连通性应以新建会话的模型列表与实际回复为准，不以 Accounts 页状态替代。

> [Copilot ACP 启动规格与环境清理](https://github.com/stablyai/orca/blob/v1.4.295/src/main/copilot/copilot-acp-launch-spec.ts#L30-L58) · [ACP 启动环境合并](https://github.com/stablyai/orca/blob/v1.4.295/src/main/acp/launch/acp-structured-launch-resolution.ts#L146-L167)。Copilot CLI 最低支持 `1.0.88`，`1.0.119+` 通过 ACP `allow_all` 选项区分 `off` / `auto` / `on` 权限模式，旧版（`1.0.88–1.0.118`）回退到逐请求审批。

**Accounts 用量与 Chat 认证边界。** 设置里的 **Accounts → GitHub Copilot** 属于 AI 额度面板，与 Copilot Chat 启动和认证是两条独立路径，不读取 Copilot Chat 的 Agent 启动环境。宿主端通过读取 Copilot CLI 的非凭据登录元数据（`config.json` 中的 `lastLoggedInUser`、`loggedInUsers` 或 `logged_in_users`）或满足条件的 CLI 缓存 `copilot-user-cache.json` 识别登录身份；额度解析优先经 `gh` 查询并核对同一登录身份，否则在缓存有效时回退到同身份的 `copilot-user-cache.json`。页面中关于令牌的说明仅描述这套额度查询路径的实现，与 Copilot Chat 的启动认证无关。

在网页配对客户端中，账号详情接口直接返回 `signedIn: false` 及仅限宿主读取的提示（界面会同时提示未在此电脑上找到 Copilot CLI 登录信息，以及登录详情仅可在运行 Orca 的电脑上读取），不向宿主查询 CLI 登录详情；这只是网页账号详情页的显示限制，不影响宿主上的 Copilot Chat 正常回复。网页端的额度刷新另经宿主的 `rateLimits` 快照路径完成，网页账号详情的受限提示仅作用于登录详情显示，不意味着网页客户端无法显示 Copilot 额度。

> [CLI 登录元数据读取](https://github.com/stablyai/orca/blob/v1.4.295/src/main/rate-limits/providers/copilot/copilot-cli-config.ts#L130-L158) · [CLI 用户缓存校验](https://github.com/stablyai/orca/blob/v1.4.295/src/main/rate-limits/providers/copilot/copilot-cli-config.ts#L160-L219) · [用量解析与 `gh` 身份核对](https://github.com/stablyai/orca/blob/v1.4.295/src/main/rate-limits/providers/copilot/copilot-fetcher.ts#L115-L280) · [本地账号状态读取](https://github.com/stablyai/orca/blob/v1.4.295/src/main/rate-limits/providers/copilot/copilot-fetcher.ts#L282-L310) · [网页账号详情的 host-only 返回](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/web/preload-api/agents/web-agent-accounts-api.ts#L92-L109) · [网页额度快照刷新路径](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/web/preload-api/agents/web-rate-limits-api.ts#L152-L215)。

**模型发现与启动示例。** Copilot 仅在会话内返回套餐允许的模型且不支持通过 ACP 删除会话，因此 Orca `v1.4.295` 采用按需探测策略：在私有临时目录中拉起探测会话读取可用模型，退出后清理该会话文件。

在已登记的工作区中，可直接通过 Orca CLI 启动指定模型的 Copilot Chat（`agent launch` 的通用语义、工作区选择器、回退与重试选项由版本匹配的官方 `orca-cli` skill 维护，可通过 `orca skills get orca-cli` 读取，索引见[Orca 内置指南](#bundled-skill-guides)）：

```bash
orca agent launch --agent copilot --surface chat --model gemini-4-neon
```

这里的 `--model` 属于 Orca 会话级选项，由 CLI 写入会话启动选项并在发送首条消息前经 ACP 应用到该会话；聊天界面内也可直接通过模型菜单切换。在 Linux 宿主实测（Orca `1.4.295`、Copilot CLI `1.0.123`），以 `--model` 指定受支持模型启动 Chat 时，已从 Copilot 回复日志确认实际按指定模型响应，随首条消息经 Orca 会话接口提交其他受支持模型同样生效。相对地，**Settings → Agents → GitHub Copilot → Arguments** 中的 `--model` 会被 `v1.4.295` 的 Copilot ACP 参数过滤器连同其取值一并丢弃，与 `orca agent launch --model` 语义不同。同环境实测中，未指定模型的空白新会话及直接运行 `copilot --acp` 对照均未沿用 Copilot TUI 保存的默认模型，这属于空白 ACP 会话的默认行为，不表示显式指定的模型会被覆盖。

> [按需私有目录模型发现](https://github.com/stablyai/orca/blob/v1.4.295/src/main/copilot/copilot-acp-launch-spec.ts#L59-L67) · [CLI 组装会话模型选项](https://github.com/stablyai/orca/blob/v1.4.295/src/cli/agents/agent-launch-request.ts#L72-L107) · [发首条消息前应用 ACP 选项](https://github.com/stablyai/orca/blob/v1.4.295/src/main/acp/session/acp-structured-session-adapter.ts#L149-L172) · [Copilot ACP 参数白名单与 `--model` 丢弃](https://github.com/stablyai/orca/blob/v1.4.295/src/main/copilot/copilot-acp-user-launch-args.ts#L5-L69)（[过滤逻辑](https://github.com/stablyai/orca/blob/v1.4.295/src/main/copilot/copilot-acp-user-launch-args.ts#L99-L125)）。

**用户设置与协议边界。** ACP 原生启动仍读取用户级 `settings.json`，其中推理档位、上下文档位、Git 署名、技能与 MCP 等有显式的运行时加载路径，但 TUI 专属设置和 Chat 权限显示需分别核对，不能假定完全一致。禁用会话云端导出与自动 Git 提交署名的具体配置及验收边界见 [Copilot CLI 用户设置](copilot-cli.md#session-export-and-git-attribution)。Copilot CLI `1.0.123` 的 `help acp` 还区分人驱动与自动化 ACP 客户端。

> 来源：Copilot CLI `1.0.123` 的 `help acp`、`help config` 及原生包 `cli-main.js` 中的 `user.settings.loadForConfigDir` / `pBn`。

### <a id="agent-cwd-and-config-home"></a>工作目录与用户级规则

在同一项目工作区或 Bot Home 启动新 Chat 时，Codex、Claude、Pi 和 Antigravity 共用该工作区的 CWD：项目使用工作区目录，Bot 使用 `~/.orca/bots/<slug>/` 或该实例配置的 Bot Home；已有会话若固定了启动子目录，恢复时会沿用该目录。登录态与用户级规则则从各 Harness 的配置根读取，例如 `~/.codex`、`~/.config/orca/codex-accounts/<UUID>/home`、`~/.claude`、`~/.pi/agent` 和 `~/.gemini/config`。 [工作区与固定启动目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/launch/agent-session-launch-directory.ts#L37-L60) · [共用 CWD 的启动路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/launch/structured-agent-launch-composition.ts#L267-L274) · [Codex 受管目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex-accounts/managed-homes/codex-managed-home-path.ts#L34-L49)

在 v1.4.283 中，Codex Bot 保留用户级 `AGENTS.md` 的加载入口；Claude Code Bot 保留 `user` 规则来源，共用的 `AGENTS.md` 可经用户级 `CLAUDE.md` 导入；使用宿主 Google 登录的 Antigravity Bot 走宿主 `agy acp`，沿用宿主的全局规则发现。 [Codex 用户指令同步](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/configuration/homes/codex-home-paths.ts#L88-L108) · [Claude 用户级配置来源](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/structured/launch/claude-discovery-options.ts#L6-L41) · [Antigravity 宿主启动](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-acp-launch-spec.ts#L95-L120) · [Antigravity 全局规则布局](antigravity.md#global-rules-layout)

- **Pi Bot。** Orca 通过 `--append-system-prompt` 传入 Bot 前言；Pi 1.7.0 会优先使用这一参数并跳过自动发现的 `~/.pi/agent/APPEND_SYSTEM.md`，但仍按独立路径加载用户级 `AGENTS.md`。 [Orca 启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/launch/rpc-launch.ts#L176-L189) · [Pi 的提示参数优先级](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/src/core/resource-loader.ts#L697-L717) · [Pi 的用户级指令发现](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/src/core/resource-loader.ts#L262-L276)
- **Antigravity 独立配置根。** Orca 自管的 `--gemini-dir` 路径只复制旧入口 `~/.gemini/GEMINI.md`，未迁入 `~/.gemini/config/AGENTS.md` 和 `config/rules/`。 [独立目录参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-agy-orca-home.ts#L55-L59) · [用户规则复制](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-chat-user-skills.ts#L163-L190)

### <a id="codex-accounts"></a>Codex 账号、包装器与守护进程

**交互终端。** 外部交互终端和 Orca 终端窗格遵循同一套 Codex 隔离规则。包装器用 `CODEX_HOME` 选中独立账号目录，可在对应配置的 `[features]` 下设 `daemon_auto_start = false`，或在交互启动时传 `--no-daemon`。Orca 对识别到的 `codex` 也会检测该参数是否受支持，再为适用的普通终端启动添加它。自定义命名的包装器应自行保留这套隔离逻辑。

**结构化 Chat / Bot。** Orca 显式启动的 `codex app-server` 不接受交互启动用的 `--no-daemon`。让包装器在处理 `app-server` 子命令时跳过这个参数，并保留标准输出给协议帧，就能兼容这两类启动方式。包装器若自行覆盖 `CODEX_HOME`，Orca 跟踪的账号、模型或会话归属仍可能与子进程实际使用的目录不同。

> [Orca 终端的隔离条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pty/shell-startup/codex-no-daemon-launch-command.ts#L26-L90)、[结构化会话账号目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/environment/structured-agent-account-home.ts#L49-L97)、[Codex 守护进程与多账号目录](codex.md#app-server-routing)；跨 Agent 的 Orca Chat 与命令行模型选型对照见 [多账号与多模型控制](accounts-models.md#orca-chat)。

**OpenAI Codex OAuth 账号。** 宿主的 **System default** 通常直接使用 `~/.codex`。使用文件存储时，Orca 启动的 Codex 与同一用户的默认 CLI 共享 `auth.json`，可以在刷新前重读对方已写入的新凭据，两个进程同时提交刷新请求时仍可能冲突。将同一登录态复制到两个独立存储后，一方轮换 `refresh_token`，另一方仍可能持旧令牌，刷新时被拒。Orca 检测到自定义 `CODEX_HOME` 时，System default 走 `codex-runtime-home/home/` 兼容镜像，凭据以文件复制并按归属和同步基线有条件地回写。仍在运行的旧镜像窗格另有兼容同步。

> [System default 启动路由](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex-accounts/runtime-home/routing/runtime-home-service-launch.ts#L54-L115)、[镜像凭据同步](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex-accounts/runtime-home/credentials/runtime-home-service-auth-sync.ts#L73-L97)、[Codex 刷新前重读登录态](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/login/src/auth/manager.rs#L3475-L3521)。

在执行宿主以 Orca 实例所属的用户运行下列命令，按终端提示完成独立登录，再从列表选账号。新开的终端使用当前选择，已经启动的窗格保留启动时的账号。结构化 Chat 和 Bot 随宿主账号选择切换，活跃回复可以先结束，后续发送再切换。

```bash
orca-ide account add --agent codex
orca-ide account list --agent codex
orca-ide account select --agent codex --account '<account-id>'
```

> [Codex 原生热切换](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/agents/codex-hot-swap.mdx#L5-L36)、[账号命令](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/account.ts#L5-L55)、[添加账号时单独登录](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/accounts/account.ts#L192-L220)。

已有 OAuth 登录需要与外部 CLI 或 Python SDK 共用时，按[Codex 与 Orca 共用 OAuth 账号](codex.md#orca-shared-oauth)移交并统一账号入口。

**第三方模型提供商。** 按 `CODEX_HOME` 区分的 `codex-*` 包装器不会自动注册成独立 Agent。Settings → Agents 下的 Command Override 只有一个全局 Codex 槽位，适合替换该内置入口。要复用多个包装器，用 Quick Commands 的 **Terminal（终端）** 模式保存各自的命令。运行时在交互式终端窗格中打开 Codex TUI，效果与直接执行 `codex-*` 相同；结构化 Chat 则有独立的启动入口。网页标签栏和手机会话菜单的快捷入口只在 Git 工作树会话显示，普通文件夹工作区不显示。将 **Saved on（保存于）** 设为配对宿主，网页和手机 App 才能共用这份命令列表。

> [Codex 的默认探测命令](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/catalog/tui-agent-config.ts#L64-L72)、[按 Agent 保存命令设置](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/settings/global-settings-types.ts#L374-L405)、[Quick Commands](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/terminal.mdx#L170-L176)。
> [网页快捷入口的工作树限制](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/components/tab-bar/quick-commands/TabBarQuickCommandsButton.tsx#L156-L174)、[手机会话菜单](https://github.com/stablyai/orca/blob/v1.4.283/mobile/src/session/MobileSessionHeaderMoreMenu.tsx#L63-L75)、[按所选宿主保存](https://github.com/stablyai/orca/blob/v1.4.283/src/renderer/src/components/settings/quick-commands/QuickCommandsPane.tsx#L235-L250)、[手机读取宿主命令](https://github.com/stablyai/orca/blob/v1.4.283/mobile/src/terminal/quick-commands/mobile-quick-command-operations.ts#L11-L29)。

#### <a id="codex-account-dispatch"></a>按账号派发 Codex 任务

用户指定账号时，先确认工作区的执行宿主，并把用户给的名称解析到该宿主的准确账号 ID 或已配置的启动入口。启动回执里的 Agent 名、任务标题和标签名只用于显示。要核对实际身份，读取 Orca 为该终端记录的账号 ID，或核对目标 Codex 进程实际使用的 `CODEX_HOME` 与账号映射。无法核实指定账号时，报告卡点并保留该任务，避免按当前默认账号启动。

Orca v1.4.283 的 `agent launch` 和 `orchestration worker-start` 都没有单次 `--account`。`worker-start --agent codex` 按执行宿主当前选中的账号启动，`worker-start --terminal <handle>` 可以把任务交给已经运行且被 Orca 识别的 Codex。换版本后按目标宿主支持的参数选择路径。

> [Agent 启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/agent-launch.ts#L4-L25)、[Worker 启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-worker-specs.ts#L5-L49)、[单次账号绑定提案](https://github.com/stablyai/orca/pull/25762)。

- **复用对应账号的 CLI。** 若已有空闲且适合本任务的 Codex CLI，会话通过账号核对后用 `worker-start --terminal` 派发，无需切换宿主选号。
- **用进程级入口启动。** 若宿主提供按账号隔离的启动命令，可用 `orca terminal create --command '<账号入口>'` 打开 CLI，再核对进程的凭据目录以及 Orca 是否已识别它，最后按终端句柄派发。即使入口复用了 Orca 受管账号目录，自定义命令的实际账号也可能与 Orca 给外层终端记录的账号不同，需核对 Codex 进程；关闭原生 hooks（`hooks = false`）的第三方包装器应在目标宿主端到端验证 Orca 终端识别后再用于派单，且不要将全局 Settings 的 Command Override 用作临时切号槽位。
- **用 Orca 内置启动。** 同一执行宿主上的多个 Bot 或会话共用一个活跃选号，启动或续派前须用 `account list --agent codex` 核对实时选择。可以暂时改变宿主选号时，先记下原选择，再依次用 `account select` 与 `agent launch --agent codex --surface terminal`（或 `worker-start --worktree new-child --agent codex`）启动各账号的 Worker，核对新进程的 `CODEX_HOME` 后立即恢复原选择（保留期间外部已作出的新选择）。终端型 Worker 在启动时锁定 `CODEX_HOME`；结构化 Chat Worker 仅首轮沿用启动选号，后续经 `orchestration send` 续做时会跟随宿主最新选号切换。多轮且须固定账号的任务优先用终端型 Worker，或在每次续派前重新核对宿主选号。
- **复用句柄的参数约束与回执处理。** 使用 `worker-start --terminal <handle>` 时省略 `--worktree` 以沿用该终端自身的工作区（传 `current` 会指向协调者工作区）；`--terminal` 不可与 `--agent`、`--model` 或 `--effort` 同用，模型与推理档位在启动终端时确定。多行任务规格使用 `--spec-file` 传入以规避 heredoc 阻塞；启动回执返回 `outcome_unknown`（`turn_start_unobserved`）时等待唤醒并用 `worker-show` / `worker-read` 核验同一 Dispatch，不重复派单。

> [可复用终端的识别条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/worker/start/placement/explicit-worker-terminal-validation.ts#L55-L69)、[CLI 与 Chat 切换行为](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/agents/codex-hot-swap.mdx#L15-L25)、[复用终端与参数约束](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-worker-specs.ts#L44-L49)、[规格文件与未知回执](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-worker-specs.ts#L62-L64)。

## <a id="skills"></a>Skill 发现、管理与运行时加载

### <a id="bundled-skill-guides"></a>Orca 内置指南

`orca-ide skills list` 列出本机二进制内置的指南，`skills get <name>` 按需读取同版本正文和参考页，指南正文随 Orca 二进制升级。`skills install` 写入引导 Agent 调用当前 Orca CLI 的简短 `SKILL.md`，默认全局安装，传 `--local` 时写入当前项目；`skills update` 更新已安装的受管入口，默认保留自改或同名自管副本。当多个共享入口指向同一实体时，安装或更新该实体会影响所有指向它的入口。 [指南读取、安装与更新](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L33-L81) · [安装目标去重](https://github.com/stablyai/orca/blob/v1.4.283/src/main/skills/bundled-skill-install/bundled-skill-targets.ts#L59-L113)

v1.4.283 的 CLI 与源码目录均列出 11 个指南。

| 指南 | 用途 |
| --- | --- |
| `orca-cli` | 工作树、终端、自动化、嵌入浏览器和工作区交接 |
| `orchestration` | Run、任务、受监督的 worker、消息与决策门禁 |
| `orca-computer-use` | 通过 `orca computer` 后台操作桌面应用窗口 |
| `orca-emulator` | macOS 上的 iOS Simulator 操作 |
| `orca-emulator-android` | 通过 adb 操作 Android 模拟器或设备 |
| `orca-jira`、`jira-tickets` | 通过 Orca 已保存的 Jira 连接读写工单 |
| `orca-linear`、`linear-tickets` | 通过 Orca 操作 Linear 工单，后者为兼容名称 |
| `orca-per-workspace-env` | 配置和诊断按工作区创建的临时执行环境 |
| `orca-plugin-authoring` | 开发、测试和发布 Orca 插件 |

> [二进制指南目录](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/skills/bundled-skill-guides.ts#L5256-L5334)。

### <a id="user-project-bot-skills"></a>用户、项目和 Bot 自有 Skills

- **发现与盘点。** Skills 管理页盘点执行宿主的用户级入口（如 `~/.agents/skills`、`~/.claude/skills`、`~/.gemini/config/skills`、`~/.codex/skills`）和工作区入口，也支持安装共享包和管理已装版本。项目可在 `.agents/skills/<name>/SKILL.md` 维护自有技能，具体 Agent 也可有各自的发现目录；Orca 按 `SKILL.md` 的真实路径去重。全局盘点未设默认的 `~/.orca/skills`，包装器的私有 `CODEX_HOME` 也不在扫描范围内；实际加载仍由对应 Agent 执行，例如 Codex Chat 的 Slash 选择器会读取 App Server 的 `skills/list`。 [发现目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/skills/discovery/skill-discovery-sources.ts#L46-L310) · [发现去重](https://github.com/stablyai/orca/blob/v1.4.283/src/main/skills/discovery/skill-native-discovery.ts#L170-L210) · [Skills 管理页](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L83-L95) · [Codex 技能列表](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/catalog/codex-skill-list.ts#L11-L86)
- **Bot 自有目录。** 可在 **Settings → Bots → 目标 Bot → Skills** 中查看；标准目录为 `~/.orca/bots/<folder>/skills/<name>/SKILL.md`，隔离数据根下的路径见 [Bot Home](#state-and-bots)。Orca 会为 Bot 目录中的 `.agents/skills` 和 `.claude/skills` 补齐软链，并保留已有的同名入口。 [Bot 自有技能与链接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-own-skills.ts#L31-L60) · [软链生成](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-own-skills.ts#L101-L130)
- **Bot 关联项目。** 通过同页的 **Link a project** 可关联同一执行宿主上已登记的项目。每个项目仅扫描 `.agents/skills`，未找到可用技能时再回退到 `.claude/skills`；Orca 在 profile 下组装只含技能链接的目录，项目的 `AGENTS.md`、插件、命令及其他配置均留在原项目中。 [扫描和链接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-skill-projects.ts#L87-L157)

| Bot 后端 | 关联项目技能的加载方式 |
| --- | --- |
| Codex | App Server 通过 `skills/extraRoots/set` 接收额外技能根。 [Codex 加载](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/launch/codex-structured-skill-roots.ts#L131-L173) |
| Claude | SDK 通过 `additionalDirectories` 读取仅含技能链接的附加目录。 [Claude 附加目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/structured/launch/claude-discovery-options.ts#L22-L36) |
| Pi | 启动时用 `--skill <目录>` 加载。 [Pi 启动参数](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/launch/rpc-launch.ts#L177-L189) |
| Antigravity | v1.4.283 的 ACP 接入未注入额外技能目录，Orca 改在会话指令中列出名称、简介和 `SKILL.md` 路径，由模型按需读取。 [Antigravity 启动规格](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-acp-launch-spec.ts#L95-L162) · [ACP 指令回退](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/launch/acp-structured-launch-resolution.ts#L229-L259) · [说明文字的内容](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/native-chat-skill-roots.ts#L44-L67) |

**Share Bundle。** 在 **Skills → Share skills** 或通过 `orca skills share --skill <名称或发现 ID>` 打包显式选中的已发现技能，范围包括自写、第三方或已发现的官方入口；CLI 可用 `orca skills installed --json` 查询选择器，并重复传入 `--skill`。发布前需登录 Orca，使用 CLI 时还须在 **Settings → Share Skills** 开启允许 Agent 和 CLI 发布的开关。压缩包经 Orca Cloud（`share.onorca.dev`）上传并生成未列出的分享链接，持链接者均可查看和安装。包内文件按原内容打包且无自动脱敏，发布前逐项核对脚本、凭据和私有内容。 [分享与授权](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L89-L102) · [打包文件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/skills/bundle-archive/skill-bundle-creation.ts#L73-L102) · [云服务地址](https://github.com/stablyai/orca/blob/v1.4.283/src/main/artifacts/artifact-cloud-config.ts#L1-L11)

## <a id="state-and-bots"></a>配置、持久化与 Bot

`D` 指实例数据根。Linux 下 `orca-ide` 优先用显式的 `ORCA_USER_DATA_PATH`，否则用 `${XDG_CONFIG_HOME:-$HOME/.config}/orca`，通常是 `~/.config/orca`。`orca-ide serve` 再以 `ORCA_USER_DATA` 将该路径传给 `orcad`。直接启动 `orcad` 则优先取 `ORCA_USER_DATA`，其次是已设置的 `$XDG_DATA_HOME/Orca`，最终回退到 `~/.orca`。同一 `D` 的活动 profile 由 `D/orca-profile-index.json` 选择，Web 和本地 CLI 应操作同一个实例。

> [CLI 数据根](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/profile/metadata.ts#L72-L102)、[启动时传递数据根](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/serve/startup/serve-orcad-launch.ts#L75-L105)、[orcad 数据根](https://github.com/stablyai/orca/blob/v1.4.283/src/main/orcad/host-runtime/orcad-app-paths.ts#L8-L30)、[profile 索引](https://github.com/stablyai/orca/blob/v1.4.283/src/main/orca-profiles/profile-index-store.ts#L167-L200)。

| 对象 | 用途与位置 | 源码 |
| --- | --- | --- |
| `D/profiles/<id>/profile-state.db` | SQLite 持久化用户全局设置、UI、工作区、Bot 定义和 Automation 规则及运行记录。旧 `orca-data.json` 用于迁移、导出或恢复。 | [持久化状态类型](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/orca-profiles/persisted-state-types.ts#L63-L144)、[数据库结构](https://github.com/stablyai/orca/blob/v1.4.283/src/main/persistence/profile-state/database/profile-state-database-schema.ts#L8-L63)、[旧 JSON](https://github.com/stablyai/orca/blob/v1.4.283/src/main/persistence/profile-state/legacy-json/README.md#L1-L44) |
| Bot Home | 标准布局为 `~/.orca/bots/<folder>/`，隔离数据根用 `D/bots/<folder>/`。`SOUL.md` 定义角色，`MEMORY.md` 和 `memory/` 保存记忆，`AGENTS.md`、`CLAUDE.md` 与 `bot.json` 由 Orca 生成。`skills/` 放 Bot 自有 skills，`.orca/bot-tools.json` 配置 Bot 的 MCP 工具。 | [Bot Home 路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-home.ts#L93-L125)、[生成的 Bot 文件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-home.ts#L149-L202)、[Bot 工具文件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-tools-path.ts#L6-L18) |
| Bot 与 Automation 事件 | 可由手动 Chat、定时规则或外部事件驱动。原生事件源包括 Slack、GitHub、Linear、Webhook、Gmail、Calendar，按执行宿主的连接器、账号及云能力启用。原生注册表暂无 Telegram、Discord 或飞书。 | [Automation 定义](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/automations/automation-definition.ts#L19-L120)、[事件源注册表](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bot-event-sources.ts#L20-L153) |
| 项目级配置 | 仓库根的 `orca.yaml`、`.worktreeinclude` 与 `Settings → Repository` 控制工作树初始化、归档、共享目录、默认标签页、单据开工与临时环境（详述见[`orca.yaml` 工作区自动化生命周期](#orca-yaml-lifecycle)与[Project 注册、工作树初始化与仓库设置](#project-worktree-config)）。入口按 YAML 解析，仓库根的 `orca.json` 不在此查找范围；`.orca/issue-command` 提供本地 issue 命令覆盖；`environmentRecipes` 的静态与环境排障分别使用 `vm recipe doctor` 与 `vm env doctor`。 | [项目 YAML 与文件约定](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/model/orca-yaml.mdx#L32-L151)、[本地 issue 命令优先级](https://github.com/stablyai/orca/blob/v1.4.283/src/main/workspace-hooks/issue-command-file.ts#L37-L60) |
| `D/orca-devices.json` 与 `D/orca-e2ee-keypair.json` | 分别存配对设备登记和主机端到端加密密钥。两者及其备份均按凭据保护，Unix 文件应仅属主可读写。需要保留现有配对的迁移应成组处理。 | [设备登记文件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/server/pairing/mobile-pairing-files.ts#L1-L9)、[主机密钥文件](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/remote-runtime/host-store/runtime-e2ee-keypair-file.ts#L1-L12)、[安全文件权限](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/secure-storage/secure-file.ts#L107-L145) |
| `~/.orca/` | 除默认 Bot Home，还存桌面快捷键 `keybindings.json` 和 `orcad-secret-store-<machine-hash>.json` 等密封密钥文件。迁移数据根时也要单独检查这些位置。 | [快捷键路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/keybindings/keybinding-file.ts#L27-L31)、[密封密钥路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/orcad/credentials/orcad-secret-key-record.ts#L87-L96) |

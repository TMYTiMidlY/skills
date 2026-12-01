# ZCode CLI 运行时

本文对应智谱 ZCode 源码标签 `v4.0.0` 的 standalone CLI `0.18.0` 与 Orca `v1.4.283`，文中路径和协议均按对应版本的源码核对，Linux 运行结果另注明实测条件。 [ZCode 快速开始](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/01-quickstart.md#L1-L39) · [Orca 对 ZCode 的支持](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/agents/supported.mdx#L69-L87)

## <a id="distribution"></a>CLI 分发与桌面包

Orca 在执行宿主上查找 `zcode` 命令，且要求该发行物能够打开 TUI。官方仓库在 `apps/zcode-cli` 下同时提供 CLI 与 `@zcode/tui`：按该标签对 Node 和 pnpm 的要求安装锁定依赖后，从仓库根目录运行 `pnpm --filter '@zcode/cli...' build`，即可用 Node 启动构建产物 `apps/zcode-cli/packages/cli/dist/zcode.cjs`。部署该产物时须保留相邻的工作区依赖，也可按上游文档打包为 SEA。 [构建与打包说明](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/01-quickstart.md#L7-L43) · [CLI 构建脚本](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/cli/scripts/build.mjs)

npm 上的 `zcode-app-cli` 属于社区包，其运行配置路径与官方源码构建有所不同；Orca 的 `composer_ready` 测试样本包含该包 `3.18.2-47` 的输出，具体分发来源可按 npm 元数据和发布证明核对。 [npm 版本元数据](https://registry.npmjs.org/zcode-app-cli/3.18.2-47) · [npm 发布证明](https://registry.npmjs.org/-/npm/v1/attestations/zcode-app-cli@3.18.2-47) · [Orca 样本元数据](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/__fixtures__/zcode-app-cli-composer-ready.meta.json)

Linux 实测可将源码构建的包装器置于用户 `PATH` 前端，同时保留系统的桌面 `zcode` 命令。若以桌面包内的 `resources/glm/zcode.cjs` 单独运行交互入口，探测结果为 `missing-tui`，而源码构建产物为 `interactive`。部署时应在 Orca 后台实际使用的环境中核对命令解析结果，尤其是终端与服务进程使用不同 `PATH` 的情形。 [Orca 发行物说明](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/agents/supported.mdx#L69-L87) · [探测实现](https://github.com/stablyai/orca/blob/v1.4.283/src/main/zcode/interactive-capability.ts#L15-L104)

## <a id="config"></a>运行配置、模型配置与数据目录

| 资源 | 默认位置 | 启动覆盖 |
| --- | --- | --- |
| 用户运行配置 | `~/.zcode/cli/config.json` | 官方 CLI `0.18.0` 实测拒绝 `--settings`；项目运行配置从 `zcode.json`、`.zcode/config.json` 发现。 |
| 个人 provider 和模型选择 | `~/.zcode/v2/provider_config.json` | `ZCODE_PERSONAL_PROVIDER_CONFIG_FILE`，或通过 `ZCODE_DATA_BASE_DIR` 改变数据基目录。 |
| 登录凭据 | `~/.zcode/v2/credentials.json` | `ZCODE_CREDENTIALS_FILE` 优先，其次是数据基目录下的 `.zcode/v2/credentials.json`。 |
| CLI 存储和日志 | `~/.zcode` 下的 CLI 存储及 `cli/log` | `ZCODE_STORAGE_DIR`、`ZCODE_LOG_DIR`。 |
| 会话库 | `~/.zcode/cli/db/db.sqlite` | `ZCODE_SESSION_DB_PATH`，旧别名为 `ZCODE_SESSION_DB`。 |

> 上述路径各自使用独立的解析器，排查时应按运行配置、存储、个人模型与凭据分别核对；社区包使用的 `ZCODE_CLI_SETTINGS_FILE` 则由 Orca 在 Hook 管理中单独识别。 [配置说明](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/03-config.md#L3-L16) · [共享凭据路径](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/adapters/src/auth/shared-credentials.ts#L402-L417) · [会话持久化](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/design/v2/session-persistence.md#L55-L66) · [Orca Hook 路径](https://github.com/stablyai/orca/blob/v1.4.283/src/main/zcode/hook-settings.ts#L42-L65)

运行配置通常按内置默认、用户、项目、环境变量和入口参数组合，MCP 等字段另有合并规则。个人模型文件缺失时可能从旧用户配置迁移一次；若该文件已存在，编辑模型或 provider 应在个人模型配置层进行。此外，CLI 支持 `ZCODE_HTTP_PROXY`、`ZCODE_NO_PROXY` 和 `ZCODE_AGENT_CA_CERT`，并会从有效 cwd 向上查找 `.env`，同时保留启动环境中已有的变量。 [配置层、迁移及网络变量](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/03-config.md#L61-L96)

`ZCODE_HOME` 供遥测初始化查找设备状态；需要切换账号时，须同时检查上表列出的各项配置与数据路径。 [遥测初始化](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/telemetry/src/bootstrap.ts#L119-L131)

## <a id="multi-account"></a>多账号及会话隔离

在 Linux 上，可用 `bubblewrap` 为每个入口绑定不同的私有目录以覆盖进程内的 `$HOME/.zcode`，同时让真实 `HOME` 和 cwd 继续供 shell、项目及其他工具使用。每份私有目录各自保存 `cli/config.json`、`v2/provider_config.json`、凭据文件和会话库，并显式设置上表的路径变量；各账号目录使用 `0700` 权限，配置和凭据文件使用 `0600` 权限。包装器应原样保留调用参数与退出码，并清除会覆盖私有路径或身份的继承变量。

使用 `bwrap --bind / / --dev-bind /dev /dev --bind "$profile_zcode" "$HOME/.zcode" -- <CLI>` 可隔离 ZCode 的默认文件读取路径，但真实家目录与网络仍对进程可用，共用的 `~/.agents/skills` 和项目内指令也依旧可能被发现。若需要隔离这些资源，可按上游批量运行说明为每次运行提供独立的 `HOME`、数据目录和工作目录。 [上游批量任务说明](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/13-automation.md#L3-L15)

默认 `zcode` 可委托给固定账号的包装器，`zcode-<profile>` 则用于显式选择账号。Linux 实测中，各独立入口分别写入各自的 SQLite 会话库，同一会话 ID 仅出现在创建它的库中，因此恢复会话时须沿用创建时的入口、数据库与工作目录；可通过 `zcode --resume <session-id>` 精确恢复，或用 `-c` 选择当前目录最近的会话。无头入口 `zcode -p '<prompt>' --json` 会返回包含会话 ID、回复和投影状态的结果，验证时应同时检查退出码与预期回复。 [CLI 参数](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/02-cli-reference.md#L3-L53) · [保存与恢复](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/06-sessions.md#L3-L29)

## <a id="bigmodel"></a>BigModel Coding Plan 的身份与协议

个人账号使用个人套餐 API Key，团队成员则从团队套餐的「我的套餐」获取团队套餐 Key。浏览器授权可从 `zcode login bigmodel --no-browser` 发起，由 CLI 输出授权地址、等待授权完成并管理登录凭据；静态 API Key 模式则使用私有个人模型配置文件，其中 `access.type` 可为 `zhipu-coding-plan-api-key`，并由 `access.apiKey` 保存 Key。 [智谱套餐 Key 获取说明](https://docs.bigmodel.cn/cn/coding-plan/extension/coding-tool-helper) · [登录实现](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/cli/src/login-command.ts) · [静态 Key schema](https://github.com/zai-org/ZCode/blob/v4.0.0/packages/provider/src/config/provider-data-schema.ts#L31-L72)

内建 Coding Plan 的 Anthropic 兼容链路使用 `anthropic-messages`，典型 BigModel base URL 为 `https://open.bigmodel.cn/api/anthropic`；自定义 provider 也支持 `openai-responses`，其可用性由上游 Responses 路由和模型决定。Linux 实测中，以 `https://open.bigmodel.cn/api/v1` 和已开通套餐的静态 Key 运行 `glm-5.4` 时，个人与团队 Key 在模型请求未添加团队头的情况下均有直连成功样本；但响应成功只验证该次模型请求本身成功，扣额归属仍需独立取证。 [Anthropic 路由](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/adapters/src/model/official-coding-plan-gateway.ts#L1-L22) · [自定义 provider 到模型适配器](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/adapters/src/model/model-execution.ts#L379-L425)

模型调用与用量查询应分别验证：团队额度查询可要求 `type=2` 及成对的 `Bigmodel-Organization`、`Bigmodel-Project` 请求头，具体按实际额度接口核对。自定义 provider 的 `api.headers` 支持传递静态请求头，模拟端点实测也能够接收这两个头；但该版本的模型诊断按请求头名称执行脱敏，标准认证头虽在覆盖范围内，组织与项目头名称却未列入脱敏规则。若实际部署要求向模型上游传入此类私有标识，应先验证日志不会将其记录，或改由具备凭据隔离与日志脱敏的本地网关注入。采用本地网关时，由网关按账号固定上游和授权并保留所选协议的流式与工具语义，其中模型转发需走相应的模型协议路由，额度查询仍通过独立接口完成。 [模型头传递](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/adapters/src/model/model-execution.ts#L399-L425) · [诊断脱敏规则](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/packages/adapters/src/model/runner-network-headers.ts#L1-L40) · [额度接口及响应](https://github.com/zai-org/ZCode/blob/v4.0.0/docs/bigmodel-coding-plan-usage-quota.md#L7-L34)

## <a id="orca"></a>Orca 启动、Hooks 与恢复

Orca `v1.4.283` 通过 `zcode` 启动终端窗格，并在运行时将其进程名识别为 `zcode-cli`；在同一工作区内，既可使用界面的 ZCode 入口，也可运行 `orca agent launch --agent zcode --surface terminal`。Orca 会在无 TTY 且 stdin 为 EOF 的条件下运行裸命令作能力预检，以区分 `interactive` 与明确的 `missing-tui`；命令无法解析或探测超时记为 `unknown`，带前置参数或自定义命令名的 ZCode 命令覆盖同样返回 `unknown`。虽然 ZCode 自带的 `app-server` 提供 stdio 协议入口，但 Orca 在此版本标签下通过 PTY 集成 ZCode。 [终端命令目录](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/catalog/tui-agent-config.ts#L319-L328) · [能力预检](https://github.com/stablyai/orca/blob/v1.4.283/src/main/zcode/interactive-capability.ts#L15-L104) · [Orca 结构化运行器](orca.md#agents)

新启动时默认的免确认参数为 `--mode yolo`；首条提示经 PTY 写入，Orca 通过备用屏幕或界面帧中的输入框标记判断 `composer_ready`，以避免将启动动画当成就绪。Linux 实测中，源码构建产物已通过预检、原扫描器及实际 Orca 终端启动验证；单纯运行 `zcode --version` 仅验证 CLI 入口。 [权限参数映射](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/permissions/tui-agent-permissions.ts#L27-L43) · [输入框就绪扫描](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/startup/readiness/draft-paste-ready-scanner.ts#L106-L115)

配置 Hook 时，Orca 会为官方 CLI 写入宿主 `~/.zcode/cli/config.json` 的 `hooks.events` 并开启 `hooks.enabled`，若已存在社区包的 `setting.json` 也会一并处理；对应的 POSIX 脚本位于 `~/.orca/agent-hooks/zcode-hook.sh`，回传所需的环境由 Orca 窗格提供。若默认账号覆盖了整个 `~/.zcode`，应使 Orca 写入的宿主配置与默认包装器读取的配置指向同一个物理文件：可先检查并保留原配置，再将宿主配置路径软链至默认账号下的运行配置，这样私有挂载内仍能看到常规文件，且此版本 Orca 会在原子写入前解析软链目标。迁移后应核对 `orca agent hooks status` 与实际事件，并检查其他客户端保存配置时是否保留该软链。 [Hook 文件选取与安装](https://github.com/stablyai/orca/blob/v1.4.283/src/main/zcode/hook-service.ts#L108-L191) · [Hook 窗格回传](https://github.com/stablyai/orca/blob/v1.4.283/src/main/zcode/hook-service.ts#L58-L77) · [软链写入](https://github.com/stablyai/orca/blob/v1.4.283/src/main/agent-hooks/installation/configuration/hook-config-write-path.ts#L8-L23)

由于原生恢复命令为 `zcode --resume <session-id>`，默认 `zcode` 应稳定指向该会话所在账号；其他账号可在 Orca 普通终端里运行相应的 `zcode-<profile>`，恢复时显式使用其入口和原 cwd。另外，Orca 的默认 Hook 安装针对宿主路径，为命名账号配置 Hook 时需写入对应的私有运行配置；AI Vault 源码也默认扫描宿主和 WSL 家目录下的标准 SQLite 路径，私有数据库须另有明确的发现入口。 [恢复参数生成](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/startup/agent-resume-argv.ts#L69-L75) · [AI Vault 的 ZCode 数据源](https://github.com/stablyai/orca/blob/v1.4.283/src/main/ai-vault/scanners/zcode/session-scanner-zcode-sources.ts#L11-L31)

## <a id="discovery"></a>指令、Skills、MCP 与 Hooks 的发现

| 资源 | 按当前入口核对 |
| --- | --- |
| 指令 | 先加载 `~/.zcode/AGENTS.md`，再加入工作区发现的项目 `AGENTS.md`，实际项目范围取决于有效 cwd。 [指令与记忆](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/11-memory.md#L3-L9) |
| Skills | 来源包括用户与项目的 `.zcode/skills`、`.agents/skills`，以及启用的插件和 `skills.roots`；在 Git 工作区内上溯至工作树根，同级 `.zcode` 优先。可用 `zcode skills list --cwd <path> --json` 核对来源，TUI 中可用 `/skill` 显式调用，模型可见性受重名、元数据预算、特性及单项开关影响。 [技能发现与调用](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/08-skills.md#L5-L42) |
| MCP | 在运行配置的 `mcp.servers` 中声明 `stdio`、`http` 或旧 `sse` 传输，并核对 `features.mcp`、插件与同名项，其中用户配置的同名 server 优先于项目。可用 `/mcp` 查看连接，再核对目标工具是否进入会话。 [MCP 配置及验证](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/07-mcp.md#L1-L38) |
| Hooks | 用户、项目和插件均可声明，须在配置中开启 `hooks.enabled`，并将项目 Hook 与 `--mode yolo` 的权限模式分别检查。可用 `zcode hooks trust review --workspace <path> --json` 查看项目 Hook，再观察指定事件的实际触发。 [Hook 事件与信任](https://github.com/zai-org/ZCode/blob/v4.0.0/apps/zcode-cli/docs/usage/09-hooks.md#L3-L72) |

跨宿主的检查顺序见 [资源发现](discovery.md#diagnostic-order)。

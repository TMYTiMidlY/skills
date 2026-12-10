# 多账号与多模型控制

本篇横向比较各 coding agent 如何在同一配置或不同配置根下管理多套凭据、自定义多个模型与显示名、控制推理强度（effort），以及接入 Orca Chat 与命令行时的实际边界。各宿主的完整目录结构、鉴权文件格式与排障细则仍维护在对应专题页；账号池配额调度、白名单派工与跨任务统筹见 `superagent` skill。

## <a id="identity-and-catalog"></a>身份、Provider 与模型目录分层

排查“为什么没命中预期账号、显示名没出来、或 effort 没生效”时，先拆清四层独立对象，避免把目录展示当成实际出站结果：

1. **登录与计费身份（Account / Home）**：由配置根、凭据文件、OS 密钥环或环境变量决定，控制计费账本、配额与后台守护进程身份。
2. **协议与端点（Provider）**：绑定 `base_url`、线协议（OpenAI Responses、OpenAI Chat Completions、Anthropic Messages 等）与鉴权来源。
3. **选单目录与别名（Catalog / Alias / Display Name）**：供 TUI、ACP、SDK 或 Orca 下拉菜单列出的选项 ID、标签和声明支持的 effort 列表。
4. **出站模型与推理参数（Wire Model / Effort）**：实际写入 HTTP 请求体的 `model`、`reasoning.effort` / `reasoning_effort` / `output_config.effort` 与 `thinking` 字段。

前置统一网关时还要再分两层：客户端带给网关的占位或网关凭据，与网关按请求 `model` 路由后真正消耗的上游厂商凭据。网关返回 `200` 也不自动证明命中了预期上游（未知模型可能落入默认兜底路由），需核对响应体 `model` 与实际路由。

## <a id="harness-matrix"></a>多 Key、自定义模型与 Orca 体验对照

### <a id="coding-plan-matrix"></a>OpenCode v2、Kimi Code、Codex 与 Claude Code 对照

以“把三家独立套餐 Key（如 MiniMax、GLM、Kimi）接进同一个 harness 并在 Orca 聊天模式切换自定义模型与 effort”为对照基准：

| 对照维度 | OpenCode v2（`opencode2`） | Kimi Code（`kimi`） | Codex（`codex`） | Claude Code（`claude`） |
| --- | --- | --- | --- | --- |
| 同一配置直连多把独立 Key（免网关） | 支持。复用内置套餐 provider 或自建多 `providers`，各自绑定独立 Key。 | 支持。`config.toml` 配置多个 `[providers.*]`，各自指定协议、端点与 Key。 | 聊天内不支持，需前置 OpenAI Responses 网关。配置可写多套 `[model_providers.*]` 按线程分流，但单线程绑定 provider 且 Orca 菜单不切 provider。 | 不支持。单进程仅认一套 API 地址与鉴权；同菜单跨厂商需前置 Anthropic Messages 网关按 `model` 路由。 |
| 自定义多个模型与显示名 | 支持（含中文名，可为同一上游模型建多个别名）。 | 支持（含中文名，可为同一上游模型建多个别名）。 | 支持（`model_catalog_json` 或 `model_catalog_url` 可自定义中文 `display_name`；`slug` 原样发往上游，同模型多别名需上游或网关改写）。 | 支持（`modelPicker.options` 配多条 `model` 与 `label`，可设 `replaceBuiltInOptions` 替换内置列表）。 |
| Orca 聊天模式识别自定义名称 | 支持。本机 `opencode2 acp` 隔离验证四条自定义名，Orca `1.4.295` 源码消费 ACP 目录。 | 支持。隔离 `orcad 1.4.295` 结构化 Chat 跑通三条标签与流式回复。 | 支持。隔离 `orcad 1.4.295` 结构化 Chat 与 `orca agent models` 均列出四条中文标签。 | 支持。CLI `list_models` 与 Orca 随附 SDK `0.3.330` 初始化目录均返回自定义标签；真实 `orcad` 端到端待验。 |
| Orca 聊天模式识别与切换 effort | 支持。GLM、Kimi 内置带档位；MiniMax M4 需显式补 `variants` 映射 `output_config.effort` 才出现五档。 | 支持，有展示错位。从高档位集合模型（如 `xhigh`）切回仅含 `low/high/max` 的模型时，菜单仍显 `xhigh`，实际按目标默认 `high` 发送；重选即恢复一致。 | 支持，有超范围实发风险。从 `xhigh` 只切模型到仅声明 `low/high/max` 的模型时，菜单与实际 HTTP 均保留并发送 `xhigh`；切模型后须手动重选。 | 支持（依赖网关与上游）。隔离模拟发出五档 `output_config.effort` 与 `thinking.type: adaptive`；真实服务端可能合并、改写或触发兼容重试。 |
| Orca CLI 启动时指定 `--model` / `--effort` | `opencode2` 不支持。Orca `1.4.295` / `1.4.304` 启动目录只注册 `opencode`，进 Chat 后再切。 | 不支持。`agent models` 报 `capability_unsupported`，带参启动被拒；省略参数启动后在 Chat 内切。 | 支持。已验 `--surface chat --model <slug> --effort <level>`；CLI 不按目标模型上限拦截档位。 | 支持。按 CLI 能力向 SDK 透传 `model` 与 `effort`。 |
| 已验基线与未覆盖项 | OpenCode `2.5.1`、Orca `1.4.295`。真实三家套餐端点与桌面点击待验。 | Kimi `2.8.1` / `2.10.0`、Orca `1.4.295`。真实套餐端点与桌面点击待验。 | Codex `0.175.0`、Orca `1.4.295`。真实套餐端点与桌面点击待验。 | Claude CLI `2.1.327`、Orca `1.4.295`（SDK `0.3.330`）。真实 Orca Chat 图形选单、GLM Messages 路由与上游实际推理档位待验。 |

> 选型取舍：希望不额外维护中转网关、在 Orca 聊天窗口直切多把独立 Key 与自定义显示名时，优先 **OpenCode v2**（档位状态最干净，注意给 MiniMax 显式补 `variants`）或 **Kimi Code**（`2.10.0` 已修复 OpenAI 兼容线路工具续轮字段透传）；使用 **Codex** 或 **Claude Code** 在单聊天窗口跨多把独立 Key 时，按各自线协议前置统一路由网关（Responses vs Anthropic Messages）。

### <a id="other-harnesses"></a>其他 Harness 的账号与模型入口

| Harness | 账号与配置根隔离 | 自定义模型与 effort 控制 | 专题入口 |
| --- | --- | --- | --- |
| Copilot CLI | `COPILOT_HOME` / `--config-dir` 与 SDK `baseDirectory`、`mode: "empty"`；注意共享 OS keychain 与 `gh` 凭据。 | 原生 `--model`、`--effort`、`--context` 与 `settings.json` 固定默认值；动态选最高档或覆盖组织默认需版本补丁。 | [Copilot 鉴权与复用](auth.md#cli-storage) · [原生默认与补丁](copilot-patch.md#native-defaults) · [Orca Copilot ACP](orca.md#copilot-acp) |
| Pi | `PI_CODING_AGENT_DIR` 隔离配置；单 provider 凭据优先级为 `--api-key` > `auth.json` > 环境变量 > `models.json` / 扩展。 | `~/.pi/agent/models.json` 原生声明多 provider、自定义模型与 `thinking` 三层映射（能力 / 档位 / 线格式方言）。 | [Pi 凭据](pi.md#provider-creds) · [Pi 自定义模型与验证](pi-custom-model.md#models-fields) · [Thinking 三层](pi-custom-model.md#thinking-layers) |
| Antigravity CLI | 隐藏旗标 `--gemini_dir` 重定向实例目录，配合独立 `DBUS_SESSION_BUS_ADDRESS` 屏蔽 keyring；不替换 `$HOME`。CLI OAuth 不可供 Python SDK 复用。 | `--model` 选模型；Python SDK 支持 `GEMINI_API_KEY`、Vertex 与任意 OpenAI 兼容端点。 | [双账号与隔离](antigravity.md#multi-account) · [Python SDK](antigravity.md#sdk) |
| MiniMax Code（`mcode`） | `MINIMAX_DATA_DIR` / `MAVIS_DATA_DIR` 重定向数据根；OAuth 键绑定 `<dataDir>/auth` 路径哈希且单次滚动刷新，`logout` 会吊销整条授权链。 | `provider list/use/add`、`--model <provider/model>`、`exec --effort`；多账号共享历史时 `v2` 与 `v2/migration` 不可为软链。 | [mcode 鉴权与轮换](mcode.md#auth-storage) · [mcode 多账号隔离](mcode.md#multi-account-isolation) |
| ZCode CLI | 私有挂载或 `ZCODE_*` 隔离具名账号配置与 SQLite；恢复会话沿用原入口与 cwd。 | 运行配置与 `provider_config.json` 分离；区分内置 Anthropic Messages 与自定义 Responses 路由。 | [ZCode 多账号](zcode.md#multi-account) · [BigModel 协议](zcode.md#bigmodel) · [Orca 入口](zcode.md#orca) |
| Cursor Agent | OAuth 存 `~/.config/cursor/auth.json`（含 `storedIn` 托管格式），`--api-key` / `CURSOR_API_KEY` 可覆盖；macOS 纯 SSH 受登录钥匙串锁定影响。 | `cursor-agent --list-models` 随账号变化；支持扁平 ID 或 `--model '<family>[context=...,effort=...,fast=...]'`。 | [Cursor 鉴权与配置](cursor.md#auth-and-config) · [模型选择](cursor.md#model-selection) |
| DeepSeek Harness（DSH） | `DSH_HOME` 隔离实例与 `.credentials.yaml`；同 `DSH_HOME` 下多 Profile 共享凭据与会话。 | Web **Settings → Models** 配内置与自定义 provider，已知 provider 目录受已安装 `pi-ai` 版本约束；自有与社区 route ID 须防冲突。 | [DSH 模型配置](dsh.md#model-configuration) · [多实例部署](dsh-deploy.md#multiple-instances) · [DSH 认证与路由调研](dsh-research.md#2026-08-26-subscription-auth-surfaces) |
| Hermes | `-p` / `--profile` 或 `HERMES_HOME` 切换独立状态根，systemd 需显式注入环境。 | 内置 provider 协议与 `base_url` 强绑定，`.env` 优先级高于临时 shell 覆盖；`hermes auth` 管理凭据重置。 | [Hermes Profile 隔离](hermes.md#profiles) · [Provider 配置与实测](hermes.md#provider-configuration) |

## <a id="account-isolation"></a>多账号隔离与会话归属

跨宿主并行运行多个账号时，遵循三条共性边界：

- **重定向专用数据根，不改写 `$HOME`**：改写 `$HOME` 会连带偏移系统回收站、缓存与工具链路径，造成隐形影子目录与数据丢失风险（见 [Antigravity 双账号隔离](antigravity.md#multi-account)）。优先使用各宿主专用目录参数或环境变量（如 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`、`KIMI_CODE_HOME`、`COPILOT_HOME`、`--gemini_dir`、`MINIMAX_DATA_DIR`、`PI_CODING_AGENT_DIR`、`DSH_HOME`、`HERMES_HOME`）。
- **目录隔离不等于鉴权隔离**：
  - **OS 密钥环与共享代理**：Copilot CLI / SDK、Antigravity 与 macOS 上的 Cursor 会读取系统钥匙串或 D-Bus secret service，仅改目录仍可能串号或被锁定的钥匙串拦截（见 [Copilot SDK 隔离](auth.md#sdk-isolation) · [Antigravity keyring 屏蔽](antigravity.md#multi-account)）。
  - **守护进程缓存与令牌轮换**：Codex 的常驻 `app-server` 可能缓存旧登录态，改盘后需核对实际进程身份（见 [守护进程认证缓存](codex.md#daemon-auth-cache)）；具备单次滚动刷新的 OAuth（如 Codex 与 `mcode`）严禁把同一份 refresh token 拆成两份独立刷新副本，共享登录态应指向同一规范凭据文件并保护并发锁（见 [Orca 与外部共享 OAuth](codex.md#orca-shared-oauth) · [mcode 刷新轮换与吊销](mcode.md#oauth-rotation)）。
  - **外接运行时环境**：通过 `forUri`、daemon 或网关连接既有进程时，真正生效的凭据与环境变量属于服务端进程而非当前客户端 shell（见 [Copilot 跨客户端复用](auth.md#reuse) · [Codex 进程归属](codex.md#app-server-ownership)）。
- **共享历史与单写者边界**：多个账号目录可选共享会话归档（如 Codex 的 `--shared-sessions` 与 `mcode` 的 `v2/` 子项软链），但**同一时刻对同一会话线程或可写 SQLite 只保留一名活跃写者**；跨账号接管前先确认旧进程已释放写锁、新旧 provider 兼容、以及目标版本是否按账号过滤列表（见 [Codex 多账号共享会话](codex.md#cc-switch-multi-account) · [跨账号恢复核查](codex.md#account-handoff-checks) · [mcode 共享运行所有权](mcode.md#shared-runtime-ownership) · [工作区写者边界](sdk.md#workspace-ownership)）。

## <a id="provider-configuration"></a>多供应商与自定义模型配置

下方示例统一使用占位环境变量与公开厂商端点，仅保留能区分凭据、别名、协议与 effort 的关键字段；按实际账号区域（中国区 / 国际区）与套餐类型（Coding Plan / 开放平台）替换端点。

### <a id="opencode-v2"></a>OpenCode v2

- 通过 `providers.<id>` 绑定多个独立 Key，可复用内置套餐供应商（如 `zhipuai-coding-plan`、`kimi-code-plan-cn`、`minimax-cn-coding-plan`），也可自建 provider 显式声明 `env`、`package` 与 `settings.baseURL`。 [OpenCode 自定义 Provider](https://opencode.ai/docs/providers/#custom) · [别名](https://opencode.ai/docs/models/#aliases) · [Variants](https://opencode.ai/docs/models/#variants)
- `providers.<id>.models.<alias>` 的键名是本地选择 ID，`name` 决定菜单显示名（支持中文），`modelID` 决定实际发往上游的模型 ID；同一上游模型可挂多个别名。
- 实测（OpenCode `2.5.1`）中 GLM 与 Kimi 内置条目开箱即带 `low` / `high` / `max` / `default`；**MiniMax M4 内置目录默认无 effort**，须在模型条目下显式声明 `variants` 数组，将每个档位 `id` 映射到 `body.output_config.effort`，ACP 才能列出五档并准确出站（未声明的档位会返回 `-32602`）。

```json
{
  "providers": {
    "minimax-cn-coding-plan": {
      "env": ["MINIMAX_PLAN_KEY"],
      "models": {
        "mmx-m4": {
          "name": "MiniMax M4",
          "modelID": "MiniMax-M4",
          "variants": [
            { "id": "low", "body": { "output_config": { "effort": "low" } } },
            { "id": "medium", "body": { "output_config": { "effort": "medium" } } },
            { "id": "high", "body": { "output_config": { "effort": "high" } } },
            { "id": "xhigh", "body": { "output_config": { "effort": "xhigh" } } },
            { "id": "max", "body": { "output_config": { "effort": "max" } } }
          ]
        }
      }
    }
  }
}
```

> 抓包核对 effort 时注意：OpenCode 的自动生成会话标题请求可能额外发出一次 `low` 档调用，核对时以主对话回合的出站载荷为准。

### <a id="kimi-code"></a>Kimi Code

- `config.toml` 原生支持多组 `[providers.<name>]` 与 `[models.<alias>]`。`2.8.1` 起各 provider 支持用 `api_key_env` 显式指定要读取的环境变量（与 `api_key`、`oauth` 互斥，但仍不会隐式读取未声明的 `KIMI_API_KEY`）；变量须进入 Orca 或子进程环境，若在配置中直接写 `api_key` 则保持 `0600` 权限。 [Kimi 2.8.1 配置文件参考](https://github.com/MoonshotAI/kimi-code/blob/62402f173c5a838a1c1f8fa263b637a22486fa39/docs/en/configuration/config-files.md#L121-L174)
- `[models.<alias>]` 的表键是 `--model` 与 ACP 使用的选择 ID，`display_name` 为显示名（支持中文），`model` 为出站模型 ID，`support_efforts` 与 `default_effort` 声明档位（建议让 `default_effort` 落在 `support_efforts` 内）。OAuth 托管与额度查询细节仍见 [Kimi Code CLI 运行时](kimi.md#auth-modes)。

```toml
default_model = "kimi-main"

[thinking]
enabled = true

[providers.kimi-plan]
type = "kimi"
base_url = "https://api.kimi.com/coding/v1"
api_key_env = "KIMI_PLAN_KEY"

[providers.glm-plan]
type = "openai"
base_url = "https://open.bigmodel.cn/api/coding/paas/v4"
api_key_env = "GLM_PLAN_KEY"

[providers.minimax-plan]
type = "openai"
base_url = "https://api.minimax.cn/v1"
api_key_env = "MINIMAX_PLAN_KEY"

[models.kimi-main]
provider = "kimi-plan"
model = "k3.1-pro"
display_name = "Kimi K3.1 Pro"
max_context_size = 262144
capabilities = ["thinking", "always_thinking", "tool_use"]
support_efforts = ["low", "high", "max"]
default_effort = "high"
```

- **版本与排障要点**（`2.8.1` 与 `2.10.0` 同条件 A/B 隔离实测）：
  - **OpenAI 兼容工具续轮修复**：`2.9.1`（[#5871](https://github.com/MoonshotAI/kimi-code/pull/5871)，合入 `2.10.0`）修复了第三方 OpenAI 兼容端点在工具调用续轮时丢失扩展字段（`extra_content`）导致二次请求报 HTTP `400` 的问题；使用第三方 OpenAI 兼容供应商时建议升级至 `2.10.0+`。
  - **跨模型切回后的 effort 展示偏差**：`2.8.1` 与 `2.10.0` 的 ACP 切换均保留上一模型的 `currentThinkingLevel` 并将其追加进菜单（例如从 MiniMax `xhigh` 切回仅声明 `low/high/max` 的 Kimi 时，选项仍显示 `xhigh`，实际请求按目标默认 `high` 发送）；显式重选目标模型支持的档位后恢复一致。 [2.10.0 ACP 模型切换](https://github.com/MoonshotAI/kimi-code/blob/1597e9c3553f7e1cebbf534717275237f39da741/packages/acp-server/src/session.ts#L896-L949) · [ACP 档位生成](https://github.com/MoonshotAI/kimi-code/blob/1597e9c3553f7e1cebbf534717275237f39da741/packages/acp-server/src/config-options.ts#L25-L44)
  - **第三方 Anthropic 端点的 `?beta=true` 开关**：采用 `type = "anthropic"` 且开启 `adaptive_thinking = true` 时，默认 `[thinking].keep = "all"` 会触发 `anthropic-beta: context-management-2025-06-27` 与 `/v1/messages?beta=true`；若第三方兼容端点拒收该测试头，在 `[thinking]` 中设 `keep = "off"` 可退回标准 `POST /v1/messages` 并继续保留 `thinking.type: adaptive` 与 `output_config.effort`（注意该选项作用于整个 Kimi 配置的推理保留策略）。 [Kimi `keep` 配置](https://github.com/MoonshotAI/kimi-code/blob/1597e9c3553f7e1cebbf534717275237f39da741/docs/en/configuration/config-files.md#L296-L309) · [Anthropic beta 路由](https://github.com/MoonshotAI/kimi-code/blob/1597e9c3553f7e1cebbf534717275237f39da741/packages/core/src/llm/builtin/protocol/anthropic/lower.ts#L358-L389)
  - **Orca 菜单修改 `config.toml` 后不自动刷新**：Orca `1.4.295` 存在两层缓存——服务端 `KIMI_LAUNCH_SPEC` 未将 `config.toml` 登记入 `modelConfigFiles`，编辑配置后工作区仍复用 `agent-model-catalog.db` 旧探测缓存（浮层内小刷新按钮仅对 Antigravity 开放）；前端模型菜单也未订阅「设置 → Agents → 刷新」事件，Composer 预读（`HarnessSwitcherWarmUp`）会继续持有旧列表而不触发服务端重探，因此**单点设置页「刷新」无法让当前浮层变出新模型**。实测最稳妥的做法是：在目标执行主机上直接调用带 `relist: true` 与 `waitForListing: true` 的 `agentSession.modelCatalog` RPC 刷新服务端目录（单机隔离环境中，调用设置页对应的 `preflight.refreshAgents` 后再由新请求触发重探亦可生效，但远程配对桌面端点击路径未实证），随后**退出重开桌面客户端（或硬刷新网页）**清空前端预读列表再重开菜单。 [Kimi 启动声明](https://github.com/stablyai/orca/blob/v1.4.295/src/main/kimi/kimi-acp-launch-spec.ts#L24-L50) · [模型菜单失效事件](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/runtime/native-chat/model-catalogs/model-menu-invalidation.ts#L38-L87) · [Composer 保留预读](https://github.com/stablyai/orca/blob/v1.4.295/src/renderer/src/components/native-chat/session/options/controls/HarnessSwitcherWarmUp.tsx#L40-L54) · [目录重列触发](https://github.com/stablyai/orca/blob/v1.4.295/src/main/native-chat/agent-model-catalog/agent-model-catalog-lookup.ts#L47-L69)

### <a id="codex"></a>Codex

- **为什么同配置能写多 Key、但在 Orca Chat 里仍需网关**：Codex `0.175.0` 的 `config.toml` 允许定义多套 `[model_providers.*]`（各自指定 `base_url`、`env_key` 与 `wire_api = "responses"`），同一个 `codex app-server` 也能在 `thread/start {modelProvider}` 或 `thread/fork {modelProvider}` 时为不同线程绑定不同厂商和 Key；但**单线程的 provider 一旦建立即固定**——`turn/start` 没有 `modelProvider` 字段，`thread/resume` 更改 provider 会返回 `-32600`。而 Orca `1.4.295` / `1.4.304` 的结构化 Chat 既不向 `model/list` 传 `modelProvider`，也不从模型菜单向 `thread/start` 传 `modelProvider`，因此要在同一个 Orca Chat 内直切多厂商，需把 Codex 指向一个按 `model` 分发并附带上游凭据的 OpenAI Responses 网关。 [协议与凭据定义](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/model-provider-info/src/lib.rs#L120-L182) · [线程参数](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L60-L72) · [回合参数](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L265-L287) · [Orca 目录与开线程](https://github.com/stablyai/orca/blob/4bc25c26e6925c18d440acee96522eb1917e4468/src/main/codex/structured/threads/codex-structured-thread-open.ts#L111-L134)
- **终端 `--profile` 边界**：`codex exec --profile <name>` 可叠加 `$CODEX_HOME/<name>.config.toml` 切换 `model_provider`、`model` 与 `model_reasoning_effort`，但 `0.175.0` 的 `codex --profile <name> app-server` 明确拒绝该参数；项目层 `.codex/config.toml` 也不能改写 `model_provider`、`model_providers` 或 profiles（见 [配置层栈](codex.md#config-layering) · [CLI profile 限制](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/cli/src/main.rs#L2019-L2047)）。
- **自定义模型目录与显示名**：静态 `model_catalog_json`（全局共享）或各 provider 的 `model_providers.<id>.model_catalog_url`（按 provider 独立返回 `{"models":[...]}`）均可定义多个模型条目、中文 `display_name`、`default_reasoning_level` 与 `supported_reasoning_levels`。注意 `slug` 直接作为 HTTP `model` 发出，给同一上游模型建多个别名时需上游或网关完成改写。 [模型条目 schema](https://github.com/openai/codex/blob/e238de1bcd1053af0d24da373a37391f5dd4df63/codex-rs/protocol/src/openai_models.rs#L422-L464)
- **切模型后的 effort 残留实发**：隔离实测（Codex `0.175.0` + Orca `1.4.295`）中，从 `xhigh` 仅切换模型到只声明 `low/high/max` 的模型时，Chat 不仅保留显示 `xhigh`，实际 HTTP 请求也会原样发出 `reasoning.effort: "xhigh"`；通过 CLI `--effort` 传入超出模型声明的档位同样会直接发出。切换模型或命令行启动时均须按该模型目录显式选档。

> Codex 的 `service_tier`（标准 / `fast` / `ultrafast`）独立于 `reasoning.effort`，计费与额度边界见 [服务档位](codex.md#service-tier)；多账号目录、共享会话与守护进程归属见 [Codex 运行时笔记](codex.md#cc-switch-multi-account)。

### <a id="claude-code"></a>Claude Code 与 Messages 网关

- **自定义选单**：`2.1.243` 起支持在用户级 `settings.json`、`--settings` 或托管设置中配置 `modelPicker.options`（多条 `{ model, label, description? }`），配合 `replaceBuiltInOptions: true` 替换内置列表；`2.1.257` 起支持 `behavesAs` 继承已知模型能力与默认档位（`ANTHROPIC_CUSTOM_MODEL_OPTION` 仅能单条追加，`modelOverrides` 仅重映射内置别名）。若改走 `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1` 动态读 `/v1/models`，文档要求 ID 包含 `claude` 或 `anthropic`，且 `replaceBuiltInOptions: true` 会隐藏动态条目，因此接入第三方裸模型 ID 时优先使用静态 `modelPicker`。 [modelPicker 参考](https://code.claude.com/docs/en/settings-reference#modelpicker) · [网关发现协议](https://code.claude.com/docs/en/llm-gateway-protocol#model-discovery)

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "http://<gateway-host>:<port>",
    "ANTHROPIC_API_KEY": "<gateway-token-or-placeholder>"
  },
  "model": "MiniMax-M4",
  "modelPicker": {
    "replaceBuiltInOptions": true,
    "options": [
      { "model": "MiniMax-M4", "label": "MiniMax M4" },
      { "model": "glm-5.4", "label": "GLM 5.4" },
      { "model": "k3.1-pro", "label": "Kimi K3.1 Pro" }
    ]
  }
}
```

> 当网关本身免鉴权时，空白配置的 Claude Code 仍会停在本地登录检查（`Not logged in`），在 `ANTHROPIC_API_KEY` 或 `ANTHROPIC_AUTH_TOKEN` 中填入非空占位值即可启动；同时须为 `Default` 及辅助别名安排有效路由。

- **Anthropic Messages 网关的协议失配诊断**：Claude Code 始终发 Anthropic `POST /v1/messages`。实测统一网关（对照公开源码 [Flexgate v0.14.0 入口](https://github.com/Agony5757/flexible-gateway/blob/v0.14.0/flexgate/server.py#L35-L106) 与 [转发逻辑](https://github.com/Agony5757/flexible-gateway/blob/v0.14.0/flexgate/proxy.py#L78-L103)）时，若某模型的路由配置为 OpenAI `wire: responses` 且网关未做 Messages → Responses 转换，`/v1/messages` 会直接把 Anthropic 请求体原样发给上游 `/responses`，从而触发 HTTP `400`（如 `input is required` 或 `messages must not be empty`），而同一模型改走 `/v1/responses` 却返回 `200`。解决途径只有两条：在网关为该模型改配指向厂商 Anthropic Messages 兼容端点的路由，或由网关实现完整的 Messages ↔ Responses 双向请求、流式事件与工具历史转换。
- **厂商直连与 effort 映射差异**：不经过网关时，可为不同厂商各自准备独立的 `CLAUDE_CONFIG_DIR` 启动隔离会话。真实上游对 Claude Code 发出的五档 `output_config.effort` 存在改写或合并（如 Kimi K3.1 Pro 将 `medium`/`high` 均映射为 `high`、`xhigh`/`max` 均映射为 `max`；MiniMax 文档注明部分 Claude 版本会把 `xhigh` 发成 `high`），且 Claude Code 遇服务端拒绝 beta/effort 字段时会触发自动去掉字段重试，须以网关与上游实际收到的最终请求为准。 [Kimi Claude 接入](https://www.kimi.com/code/docs/en/third-party-tools/claude-code.html#switching-thinking-effort) · [MiniMax Claude 接入](https://platform.minimax.io/docs/m-plan/claude-code) · [Claude 兼容重试](https://code.claude.com/docs/en/llm-gateway-protocol#automatic-retry-and-error-forwarding)

## <a id="orca-chat"></a>Orca Chat 与命令行选型

### <a id="orca-runtime-selection"></a>会话内发现与切换

- **发现协议差异**：Orca 结构化 Chat 对不同 Agent 采用不同目录协议——`opencode2`、`kimi` 与 `copilot` 走 ACP（读取 `category: model` 与 `thought_level`，`opencode2` 将选单 `provider/model#variant` 映射为 ACP `provider/model/variant`）；`codex` 走 App Server `model/list`；`claude` 在启动前走 CLI `list_models`、启动后读 SDK `initializationResult()`（在 `value == resolvedModel` 时保留 `displayName`），运行时用 `setModel()` 和 `applyFlagSettings({effortLevel})` 切换。 [Orca ACP 选单](https://github.com/stablyai/orca/blob/v1.4.295/src/main/acp/options/acp-model-menu.ts#L25-L85) · [Orca Claude 目录解析](https://github.com/stablyai/orca/blob/4eaacae04356849f4e104fa013bbd31551631ed6/src/main/claude/structured/launch/claude-structured-model-catalog.ts#L23-L114) · [Orca Claude 运行时控制](https://github.com/stablyai/orca/blob/4eaacae04356849f4e104fa013bbd31551631ed6/src/main/claude/structured/launch/claude-structured-options.ts#L138-L175)
- **账号粘性与配置根**：Orca 按执行宿主上对应账号的配置根启动后端（如 Codex 受管 `CODEX_HOME`、Claude `CLAUDE_CONFIG_DIR`、Kimi `KIMI_CODE_HOME`、Copilot `COPILOT_HOME`）。注意 Codex 终端在启动时绑定当时活跃账号，而结构化 Chat 后续动作可能跟随全局当前账号变化；账号注册、切换与多会话防串号详见 [Orca 账号探测与 Codex 多账号](orca.md#codex-accounts) 与 [按账号派发 Codex 任务](orca.md#codex-account-dispatch)。

### <a id="orca-launch-selection"></a>CLI 启动选项边界

`orca agent models --agent <id>`、`orca agent launch --model … --effort …` 与 `orca orchestration worker-start` 的启动参数校验独立于会话内切换能力，不可从后者直接外推（基于 Orca `1.4.295` 实测及 `1.4.304` 锁定源码）：

| Agent ID | CLI 启动选 `--model` / `--effort` | 关键限制与依据 |
| --- | --- | --- |
| `codex` | 支持 | 传入目录 `slug` 与 effort；不按目标模型上限拦截超范围 effort。 |
| `claude` | 支持 | `model` 直接传 SDK；`effort` 经 CLI 能力探测支持后传入，否则在首条消息前按运行控制应用。 [Claude 启动参数](https://github.com/stablyai/orca/blob/v1.4.295/src/main/claude/structured/launch/claude-structured-spawn-options.ts#L32-L53) |
| `copilot` | 支持 `--model` | ACP 模式会过滤 UI `Arguments` 里的 `--model`，空白 ACP 也不自动沿用 TUI 默认模型。详见 [Orca Copilot ACP](orca.md#copilot-acp)。 |
| `opencode` / `opencode2` | `opencode` 支持模型；`opencode2` 不支持 CLI 启动选型 | `1.4.295` 与 `1.4.304` 启动目录仅注册 `opencode`（未映射 `opencode2`），对 `opencode2` 传 `--model` / `--effort` 会走 `invalid_argument`，需省略参数进 Chat 后经 ACP 切换。 [1.4.295 启动目录](https://github.com/stablyai/orca/blob/v1.4.295/src/shared/agent-session/options/agent-session-option-catalog.ts#L26-L39) · [1.4.304 ID 映射](https://github.com/stablyai/orca/blob/v1.4.304/src/shared/agent-session/options/option-catalog-agent.ts#L1-L4) |
| `kimi` | 不支持 | `agent models --agent kimi` 返回 `capability_unsupported`，带参启动被拒（`1.4.304` 源码仍无启动目录）；省略参数后在 Chat 内切。 [1.4.304 参数校验](https://github.com/stablyai/orca/blob/v1.4.304/src/shared/agent-launch/choices/agent-launch-model-preferences.ts#L62-L91) |

> `worker-start` 无单次 `--account` 覆盖，且 `--terminal` 与 `--model`、`--effort` 互斥；需固定非默认账号时通过专用终端入口启动并核验进程实际环境后再挂接，见 [按账号派发 Codex 任务](orca.md#codex-account-dispatch)。

## <a id="verification"></a>验收顺序与证据边界

把多账号或多供应商配置接入生产前，按以下顺序逐层验证，每层只证明对应边界（不拿目录出现替代出站成功，不拿模拟端点替代真实上游兼容）：

1. **配置根与进程身份**：核对目标进程实际生效的配置目录、环境变量、密钥环可见性与真实账号标识，避免后台守护进程残留旧登录态。
2. **目录与默认值**：通过客户端列表命令、ACP `initialize` / `options`、App Server `model/list` 或 SDK 初始化结果确认自定义显示名、默认模型与声明档位。
3. **启动参数与会内切换**：先验证无参启动与显式 `--model` / `--effort`（若支持），再在**同一会话内**连续跨模型、跨档位切换并回读选项状态，专门检查从高档位集合切回少档位集合后的显示与出站值。
4. **出站线协议核对**：先对本地模拟端点捕获实际 HTTP 路径、请求头、模型 ID、`thinking` / `effort` 字段与是否发生静默去参数重试（协议与端点探针方法见 [Pi 自定义模型验证](pi-custom-model.md#verify)）。
5. **真实上游与工具回环**：换入真实授权凭据后，依次验证响应体返回的实际 `model`、用量/计费归属（注意独立 Tool 或插件调用可能走不同 provider，见 [DSH 读图用量归属](dsh-research.md#read-image-provider-ownership)）、以及至少两轮带工具调用的续轮对话（覆盖推理字段与扩展字段回传）。
6. **缓存与上下文代价**：同一会话中途切换**不同底层模型**会导致 Prompt Cache（KV Cache）失效并重算历史上下文，仅改同底层模型别名时不必然失效；详细成本与机制见 [模型切换与上下文缓存](model-switch-caching.md#cache-reuse)。

> 职责边界：本篇维护运行时可配置性、隔离机制与协议事实；账号池准入红线、白名单自动路由与跨任务派工策略归 `superagent` skill。

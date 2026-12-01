# 指令、Skills、MCP 与 Hooks 的发现

本篇比较各宿主从哪里发现资源，以及已发现的资源怎样进入会话；完整路径、版本和验证依据维护在对应宿主参考页。仅有官方文档依据的闭源行为以对应产品端为准，本地运行待验证。Skill 的包结构和可移植字段见 [Agent Skills 规范与私有扩展](agent-skills.md)。

## <a id="diagnostic-order"></a>排查顺序

1. **环境、目录与信任。** 确认实际执行机器、客户端或后端、会话启动目录（cwd）、worktree、配置根和项目授权状态；若为恢复的会话，还需检查它实际保留的启动目录与配置。
2. **候选来源与遍历边界。** 按资源类型分别检查用户、项目、内置、插件和显式追加的来源，确认从 cwd 向上遍历的终止位置、是否按需进入子目录、候选目录内的扫描深度，以及软链在执行端能否解析；安装结果与运行时扫描结果分别核对。
3. **去重、优先级与可调用性。** 核对同一真实路径的去重规则，以及同名项的优先级或命名空间；分别确认用户入口、模型调用策略和权限；Hooks 还需核对触发事件与匹配条件。
4. **请求构造、预算与刷新。** 核对模型实际收到哪些规则、技能名称、描述、正文和工具 schema，确认预算裁剪的是描述还是整项，以及目录变更、配置保存或恢复会话何时生效。MCP 依次验证有效配置、连接、工具发现和会话注册，Hooks 则以目标事件验证实际触发。

## <a id="resource-matrix"></a>跨宿主资源发现

| 宿主 | 指令／规则 | Skills | MCP | Hooks | cwd 与遍历边界 |
| --- | --- | --- | --- | --- | --- |
| Codex | 实际 `CODEX_HOME` 中的用户指令，以及从项目根到 cwd 的项目指令。按 [指令加载源码](https://github.com/openai/codex/blob/494c43b0c53d946a7e9ea7226116413fa5b74af5/codex-rs/core/src/agents_md.rs#L1-L18) 核对。 | 仓库 `.agents/skills` 以及用户、系统和插件来源。见 [Codex 技能发现](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)。 | 从 TOML 配置层和插件发现，项目层受信任状态约束。见 [Codex MCP 配置](mcp.md#codex-config-discovery)。 | 跟随活动配置层，也可由插件提供。见 [Hooks 配置](https://learn.chatgpt.com/docs/hooks)与[信任实测](codex.md#herdr-session-binding)。 | `.codex` 项目配置向上查至最近的项目根标记，仓库 skills 查至仓库根；分别按 [配置层](codex.md#config-layering) 和技能加载器核对。 |
| Claude Code | 用户指令和 cwd 的祖先指令，子目录 rules 可按需加载。见 [指令与规则](https://code.claude.com/docs/en/memory)。 | 个人、项目、托管和插件来源。见 [技能来源](https://code.claude.com/docs/en/skills#choose-where-skills-load)。 | 用户、项目及按当前项目路径保存的 local 配置，另有插件和连接器。见 [Claude MCP 配置](mcp.md#claude-config-discovery)。 | 用户、项目和托管设置、插件及技能等各有作用域。见 [Hook 位置](https://code.claude.com/docs/en/hooks#hook-locations)。 | 项目技能上溯至仓库或 worktree 根，子目录在访问时加载；向主检出回退有条件限制，见 [monorepo 与 worktree](https://code.claude.com/docs/en/skills#load-skills-in-monorepos-and-subdirectories)。 |
| Copilot CLI | 用户指令与项目指令分别发现，项目还可索引嵌套指令。见 [指令发现](copilot-discovery.md#instructions)。 | 项目、个人、自定义与内置来源。见 [技能发现](copilot-discovery.md#skills)。 | 用户、项目、插件和单次启动注入。见 [MCP 配置](copilot-discovery.md#mcp)。 | 用户配置及项目根入口。见 [Hooks 发现](copilot-discovery.md#hooks)。 | Skills 和 MCP 在仓库内上溯到 Git 根，Hooks 只查项目根。仓库外的回退按 [各子系统边界](copilot-discovery.md#discovery-boundaries) 核对。 |
| ZCode CLI | 先加载用户 `~/.zcode/AGENTS.md`，再加入工作区发现的项目指令。 | 用户与项目的 `.zcode/skills`、`.agents/skills`，以及附加根和插件来源。 | 运行配置的 `mcp.servers` 与插件来源，用户配置的同名 server 优先于项目。 | 用户、项目和插件来源，其中项目 Hook 另有信任检查。 | Git 工作区的技能发现上溯至工作树根，各类细节见 [ZCode 资源发现](zcode.md#discovery)。 |
| Antigravity CLI | 实例个人配置和项目规则。CLI／App 与 IDE 入口分别核对，见 [全局规则布局](antigravity.md#global-rules-layout)。 | 实例个人、项目与内置来源，发现清单可筛选指定来源。见 [技能优先级](antigravity.md#skills-discovery)和[发现清单](https://antigravity.google/docs/customization-discovery#discovery-manifests)。 | 官方列出个人、项目和插件来源。CLI 的同名合并待验证，见 [配置发现](https://antigravity.google/docs/customization-discovery#where-antigravity-looks)。 | CLI 从工作区、全局配置和插件合并，见 [CLI Hooks](antigravity.md#cli-hooks)。 | 规则及技能从 cwd 上溯至 Git 根，仓库外只查当前目录。见 [目录遍历](antigravity.md#customization-discovery)。 |
| Pi | 用户指令和祖先 `AGENTS.md`／`CLAUDE.md`，项目系统提示词另受信任门控。见 [配置与指令](pi.md#config-discovery)。 | 用户、项目、设置和包提供的技能，项目资源受信任状态约束。见 [技能加载](pi.md#skill-mechanism)。 | 通过扩展适配，选定工具可直接注册。见 [MCP adapter](pi.md#mcp-adapter)。 | 由扩展订阅运行时事件。见 [扩展事件](pi.md#extension-events)。 | 指令可上溯至文件系统根，项目 `.agents/skills` 在仓库内止于 Git 根。见 [配置与信任](pi.md#config-discovery)。 |
| DSH | 全局指令以及从项目根到会话 cwd 的目录链，访问更深文件时再发现子目录指令。见 [指令发现](dsh.md#instruction-discovery)。 | 文件系统 provider 和其他注册来源，按 Agent 作用域解析。见 [技能来源](dsh.md#skills)。 | Cordis 插件从 Profile 或 Agent preset 接入，也可挂到单个 Agent。见 [MCP 作用域](dsh.md#mcp)。 | 插件通过 Host 或 Agent 的作用域注册事件。独立的文件式 Hooks 发现待验证，见 [插件加载](dsh-dev.md#plugin-loading-paths)。 | 文件 provider 按会话 cwd 取最近的 Git 根，无该标记时以 cwd 为根；技能目录只探测一层。见 [文件 provider](dsh.md#skills)。 |
| Hermes | cwd 可影响上下文文件的选择。见 [项目上下文](hermes.md#project-skill-discovery)。 | 内置、Hub、本地和外部目录。见 [技能来源](hermes.md#skills)。 | 从 profile 配置及插件发现。见 [MCP 配置](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp)。 | 通过 profile 配置、插件或网关入口注册。见 [事件 Hooks](https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks)。 | 项目上下文文件随 cwd 变化，技能根由 profile 或显式目录决定。见 [项目技能边界](hermes.md#project-skill-discovery)。 |
| Grok Build Terminal UI | 用户规则以及从 Git 根到 cwd 的项目规则；以随版本分发的手册为依据，参见 [Terminal UI 设置](https://docs.grok.com/build/settings)。 | 用户、项目、兼容目录和插件等，未信任项目有发现门控。见 [技能配置](https://docs.grok.com/build/features/skills-plugins-marketplaces#skills)。 | 用户或项目 TOML，项目配置从 cwd 上溯至 Git 根。见 [MCP 项目作用域](https://docs.grok.com/build/features/mcp-servers#project-scope)。 | 用户和项目 Hooks 可读取兼容来源，项目执行需获信任。见 [Terminal UI Hooks](https://docs.grok.com/build/features/hooks#configuration)。 | 技能从 cwd 上溯至仓库根，同时有固定用户级入口。仓库外的扫描和兼容根详见随版本分发的手册，运行待验证。 |
| Cursor Agent | CLI 文档列出了项目根主指令和项目 rules，具体匹配待验证。见 [CLI 规则入口](https://cursor.com/changelog/cli-jan-08-2026#rules-generation-and-management)。 | CLI 与编辑器均支持技能，编辑器文档记录了项目、用户和兼容根；CLI 的根目录细节待验证，见 [技能发布说明](https://cursor.com/changelog/2-4#skills)。 | 用户配置、项目和父目录配置，也可由分发机制提供。见 [Cursor MCP 配置](mcp.md#cursor-config-discovery)。 | CLI 支持生命周期 Hooks。各配置根的发现次序待验证，见 [CLI 发布说明](https://cursor.com/changelog/cli-jan-08-2026)。 | MCP 明确从 cwd 向父目录发现。CLI 的技能、规则及 Hooks 的遍历边界待验证，先核对 [CLI 运行入口](cursor.md)。 |
| Orca | 指令取决于实际 Agent 及启动方式，Bot 关联项目仅带入技能。见 [Bot 关联项目](orca.md#user-project-bot-skills)。 | 管理页盘点执行端的用户和项目根，运行时由所选 Agent 加载。见 [用户、项目与 Bot 技能](orca.md#user-project-bot-skills)。 | 按所选 Agent 的实际配置核对，Orca 各结构化后端的额外注入待验证。见 [执行协议](orca.md#agents)。 | Agent Hooks 按后端核对，Orca 对会话的额外配置待验证。见 [执行协议](orca.md#agents)。 | 核对实际 worktree／Folder Workspace 上的启动目录，再用后端的规则判断范围。见 [Folder Workspace 排查](#folder-workspace)。 |

## <a id="skill-matrix"></a>跨宿主技能发现

| 宿主 | 追加根 | 同名处理 | 用户与模型调用 | 描述预算与刷新 |
| --- | --- | --- | --- | --- |
| Codex | Orca 的 Codex Chat 有 App Server 追加根入口，见 [Bot 加载方式](orca.md#user-project-bot-skills)。其他入口待验证。 | 同名项可并列出现在选择器，实际选择需核对来源。见 [本地技能发现](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)。 | 区分显式选择、禁用条目和包内的隐式调用策略。见 [技能配置源码](https://github.com/openai/codex/blob/494c43b0c53d946a7e9ea7226116413fa5b74af5/codex-rs/config/src/skills_config.rs#L19-L60)和[技能调用文档](https://learn.chatgpt.com/docs/build-skills)。 | 模型目录受预算限制，渲染路径可能裁掉描述或整项；文件自动检测与已有线程的配置重载分别核对。见 [目录渲染源码](https://github.com/openai/codex/blob/494c43b0c53d946a7e9ea7226116413fa5b74af5/codex-rs/ext/skills/src/render.rs#L123-L155)和[线程配置](codex.md#config-layering)。 |
| Claude Code | `--add-dir` 和 SDK 的附加目录可加载技能，设置中的附加访问权限只扩展文件访问。见 [附加目录](https://code.claude.com/docs/en/skills#load-skills-from-a-directory-outside-the-project)。 | 普通同名项按企业、个人、项目的优先级选取，嵌套和插件项可使用限定名。见 [同名解析](https://code.claude.com/docs/en/skills#resolve-skills-that-share-a-name)。 | 手工入口、模型隐式调用和设置中的可见性各有控制。见 [私有字段](agent-skills.md#harness-extensions)和[可见性覆盖](https://code.claude.com/docs/en/skills#override-skill-visibility-from-settings)。 | 目录超出预算时可保留名称并删减描述；常规会话会监视本地技能目录，见 [描述裁剪](https://code.claude.com/docs/en/skills#skill-descriptions-are-cut-short)和[会话内刷新](https://code.claude.com/docs/en/skills#edit-a-skill-during-a-session)。 |
| Copilot CLI | 通过环境变量或 `/skills add` 追加目录。见 [技能发现](copilot-discovery.md#skills)。 | 项目覆盖个人同名技能，其他来源间的完整顺序待验证。见 [技能发现](copilot-discovery.md#skills)。 | 可用 `/skills` 核对发现结果，手工入口与模型调用的细分策略待验证。 | 描述预算及会话内刷新待验证。 |
| Antigravity CLI | 支持显式个人自定义目录和发现清单，也可追加工作区目录。见 [技能优先级](antigravity.md#skills-discovery)和[发现清单](https://antigravity.google/docs/customization-discovery#discovery-manifests)。 | 项目可覆盖共享个人配置，CLI 专有全局根有更高优先级。见 [覆盖顺序](antigravity.md#skills-discovery)。 | 内置技能受特性与模式门控，目录列表与实际注入分别核对；通用技能的用户／模型控制待验证，见 [技能加载](antigravity.md#skills-discovery)。 | 文件变化在后续回合生效，交互列表可手动刷新。技能描述预算待验证，见 [刷新](antigravity.md#skills-discovery)。 |
| Pi | 可通过设置和 `--skill` 提供路径。见 [技能加载](pi.md#skill-mechanism)。 | 首次命中优先，显式 `--skill` 放在候选序列末尾。见 [发现与冲突](pi.md#skill-mechanism)。 | 显式 `/skill:`、命令发现和自动模型选择分别控制。见 [技能加载](pi.md#skill-mechanism)和 [Pi 调用文档](https://github.com/earendil-works/pi/blob/7c6aa9112e1e3335868d6b8edf3997d90c01d997/packages/coding-agent/docs/skills.md#L43-L55)。 | 提示词携带技能元数据，可用 `/reload` 重载资源；目录总预算待验证，见 [资源重载](pi.md#resource-reload)。 |
| ZCode CLI | 通过 `skills.roots` 追加目录。 | 同级目录中 `.zcode` 优先于 `.agents`。 | 可用 `skills list --json` 核对发现结果，在 TUI 中通过 `/skill` 显式调用。 | 元数据预算与启用状态会影响可见集合，改动后以新进程核对。见 [ZCode 技能发现](zcode.md#discovery)。 |
| DSH | 文件 provider 支持显式自定义根，preset 可组合 provider。见 [技能来源](dsh.md#skills)。 | 文件 provider 内先按根顺序取胜者；跨 provider 时先比较 Agent 作用域，同层再比较提供方优先级。见 [技能来源](dsh.md#skills)和[注册表](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/skill/skill/README.zh.md#L5-L9)。 | 用户调用与模型调用分开控制，模型目录取决于实际启用的技能工具。见 [文件 provider 调用字段](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/skill/skill-filesystem/README.zh.md#L53-L59)和[目录可见性](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/skill/tool-skill/README.zh.md#L9-L17)。 | 目录限制单条描述长度，变更后按观察结果更新目录，正文在调用时重读。见 [目录生命周期](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/skill/tool-skill/README.zh.md#L9-L17)。 |
| Hermes | `external_dirs` 或独立 profile 决定额外来源。见 [外部根](hermes.md#external-skill-roots)。 | 本地目录优先于外部目录。见 [同名遮蔽](hermes.md#external-skill-roots)。 | 模型按索引读取正文，用户也可在启动时预加载。见 [预加载](hermes.md#skill-preload)。 | 默认目录包含名称和描述，总预算及本地目录热刷新待验证。容器同步限制见 [Backend 和预加载](hermes.md#skills)。 |
| Grok Build Terminal UI | 通过 `[skills] paths` 追加目录，路径排除与按名禁用分开配置。见 [技能配置](https://docs.grok.com/build/features/skills-plugins-marketplaces#skills)。 | 随版本分发的手册描述按名称取更高优先级来源，完整顺序的运行结果待验证。 | 用户入口、模型自动调用和停用项各有策略，具体字段行为依版本核对。见 [技能元数据](https://docs.grok.com/build/features/skills-plugins-marketplaces#skills)。 | 随版本分发的手册描述文件变动会触发重载；描述预算及各会话入口的刷新时机待验证。 |
| Cursor Agent | CLI 的额外本地根和插件技能来源的实际扫描行为待验证。 | 同名技能优先级待验证。 | CLI 与编辑器支持模型按需调用和 slash 显式调用。CLI 对具体 frontmatter 门控的行为待验证，见 [技能支持](https://cursor.com/changelog/2-4#skills)。 | 描述预算及当前 CLI 会话热刷新待验证。 |
| Orca | Bot 通过后端的追加根、附加目录或会话指令提供技能。见 [Bot 加载方式](orca.md#user-project-bot-skills)。 | 管理页按真实路径去重。会话里的同名优先级按后端核对，见 [发现与盘点](orca.md#user-project-bot-skills)。 | Codex Chat 的 slash 选择器读取 App Server 技能列表，模型调用按实际后端核对。见 [会话发现](orca.md#user-project-bot-skills)。 | 模型目录预算与刷新由后端决定。管理页和会话选择器何时同步刷新待验证。 |

## <a id="diagnostic-cases"></a>常见排障入口

### <a id="folder-workspace"></a>Folder Workspace 可见子仓文件，子仓技能未加载

先核对 Orca 传给 Agent 的实际启动目录。Folder Workspace 通常以所选目录作为 cwd，恢复的会话可能保留固定的启动目录；从多仓父目录启动时，向上发现的宿主只会遍历父目录自身及适用的祖先目录。需要加载子仓技能时，从该子仓或 worktree 启动，再按宿主发现范围核对；支持子目录按需加载的宿主另行检查触发条件。 [Orca 启动目录](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/agent-session/launch/agent-session-launch-directory.ts#L37-L60) · [Antigravity 遍历实测](antigravity.md#customization-discovery) · [Claude 子目录发现](https://code.claude.com/docs/en/skills#load-skills-in-monorepos-and-subdirectories)

### <a id="slash-and-implicit-invocation"></a>Slash 菜单有技能，模型未自动调用

Slash 菜单验证的是手工入口。先手动调用确认命中的来源，再用普通任务描述单独检查隐式调用开关、模型可见的描述和预算裁剪情况；例如 Claude 的 `user-invocable-only` 会保留 slash 项，但在模型侧隐藏该技能。 [技能调用对照](#skill-matrix) · [Claude 可见性覆盖](https://code.claude.com/docs/en/skills#override-skill-visibility-from-settings)

### <a id="mcp-tool-visibility"></a>MCP 配置已列出，模型未收到工具

先在目标会话的 cwd 和配置根下核对有效 server，再依次检查批准或启用状态、连接与认证、`tools/list` 和当前会话的工具注册。例如 Codex CLI 的 `mcp list` 用于枚举配置，活动会话的 `/mcp` 才用于检查初始化状态。 [MCP 发现与枚举](mcp.md#config-discovery) · [Codex MCP 状态](mcp.md#codex-config-discovery)

## <a id="maintenance-boundary"></a>运行时发现与安装维护

`harness` 维护运行时的发现范围、优先级、请求注入与生效时机。`manage-skills` 负责探测安装目标、选择落点、管理兼容链接和安装验收。

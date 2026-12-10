# Skills 与通用指令的安装维护

安装、维护或卸载本仓及其他已授权技能源的 skills，以及配置 `AGENTS.md` 等主指令入口时读取本文件。`<repo>` 表示实际 skills 仓库根目录，`<target>` 表示本次目标家目录或项目根目录；结合用户已说明的范围确定，未明确的关键范围再询问。

## <a id="environment-discovery"></a>环境探测

每次调用都重新探测，先读取环境与现有入口，再决定写入位置。用户级安装检查当前用户的工具配置根；项目级安装检查目标项目已有的工具目录。可执行文件、启动脚本和运行进程可帮助确认工具与配置根，实际入口以对应进程或启动方式使用的配置为准。

- 自动接入只处理已经存在的工具配置根。某个工具目录不存在时，跳过它的兼容入口并报告；用户明确要求初始化该工具时，才创建所需工具目录。共享 `.agents/` 是本仓安装目标，其存在本身不证明任何特定 harness 已安装。
- 项目级安装按项目已有入口处理；用户级发现结果用于说明本机有哪些工具，不据此向每个项目扩散工具目录。
- 读取 `CODEX_HOME`、`DSH_HOME`、`DSH_AGENTS_HOME`、`CLAUDE_CONFIG_DIR`、`COPILOT_HOME`、`PI_CODING_AGENT_DIR` 等适用覆盖，识别隔离的 `HOME` 与自定义配置根。只查看完成定位所需的配置，不回显认证材料。
- Codex 除默认配置根外，还需逐个核对通过启动函数、脚本或 `.cc-switch-launches` 初始化的独立账号入口及其主指令文件；Antigravity 除 `~/.gemini` 外，从启动函数或脚本核对 `--gemini_dir` 并解析各实例的 `config` 落点——指向同一 `config` 目录的实例共享其中的 skills 与规则，彼此独立的 `config` 目录则分别验收。
- 对每个候选入口使用能识别失效链接的检查，同时核对链接目标、文件类型、可读性和现有内容。工具目录整体是链接时，先确认真实落点，防止在链接内部再建同名子链接。

将发现结果分为已接入、缺少入口、失效链接、存在冲突、未发现工具配置根。新工具以后生成配置目录后，再次调用本 skill 即可重新发现并补齐；本流程在调用时运行。

## <a id="installation-plan"></a>安装范围与差异处理

以用户选定的 skills、目标范围和已有安装为准，分别计算共享 skills、工具兼容目录和主指令入口的差异。用户请求安装或维护时，缺少的授权范围内入口可直接补齐；只咨询或审查时保持只读。

| 现有状态 | 处理 |
| --- | --- |
| 目标缺失，所属工具配置根已存在 | 创建本次所需的链接或下级目录 |
| 链接正确且目标可读 | 保持现状，报告已就绪 |
| 失效链接能核实属于本仓既有安装 | 按删除规则回收旧链接，再按当前源路径重建 |
| 目标是普通文件、已有非链接目录，或指向其他来源 | 保留内容，说明差异并确认迁移或替换范围；其他独立事项继续处理 |
| 同名 skill 或同能力的另一实现已存在 | 说明来源与差异，由用户决定保留哪份 |
| 工具配置根未发现 | 跳过该工具的兼容入口，报告跳过原因 |

维护调用沿用已安装、已选定的 skills，并补齐新发现工具所需的入口；按用户要求扩展或缩小范围。安装共享 skills 与通用主指令分别核对：请求两者时都完成，只请求其中一项时按该项执行。

### <a id="project-and-bot-scope"></a>项目与 Bot 的技能作用域

- 随单个项目演进的 skill 放在项目仓内按项目范围发现；Orca Bot 可关联同一执行主机上的该项目，直接复用其中的技能源码，关联结果作用于该 Bot 的会话。Orca 优先扫描项目的 `.agents/skills/`，未找到可用技能时再回退到 `.claude/skills/`；关联仅带入技能，项目指令、设置、插件和命令仍由在该项目中运行的会话加载。 [Orca 项目技能扫描](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-skill-projects.ts#L87-L100) · [关联与加载](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-skill-projects.ts#L174-L230)
- Orca 1.4.283 的 Antigravity 接入不支持额外技能根的原生加载，关联技能通过会话中的路径索引按需读取 `SKILL.md`。需要项目的原生发现、规则或工具配置时，直接在该项目中启动对应 agent 并验收实际加载。 [Antigravity 启动配置](https://github.com/stablyai/orca/blob/v1.4.283/src/main/antigravity/antigravity-acp-launch-spec.ts#L94-L162) · [会话索引回退](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/launch/acp-structured-launch-resolution.ts#L229-L259)
- 归单个 Bot 所有、服务于运维或跨项目个人流程的 skill 放在该 Bot 自有目录 `~/.orca/bots/<folder>/skills/<name>/`。`skills/` 和其下的一级技能目录都须是真目录，`SKILL.md` 须为普通文件。Orca 会为支持的宿主补齐缺失的兼容链接。 [Bot 自有技能扫描](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-own-skills.ts#L26-L46) · [兼容链接](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-own-skills.ts#L101-L130)

### <a id="portable-skill-links"></a>协作仓库的技能软链

可提交的技能软链使用相对路径，且整条链接链、实际目标和技能依赖的文件均由同一仓库追踪。由于 Git 只保存链接的路径字符串，指向本机绝对路径或经相对路径越出仓库的软链一律留在本机。

项目需要引用其他仓库的 skill 时，可由 Bot 关联其来源项目，或在本机项目的发现目录挂接完整技能目录。经授权配置本机挂接时，用 `git rev-parse --git-path info/exclude` 找到本地排除文件，仅排除该未跟踪的入口（如 `/.agents/skills/<name>`），再用 `git check-ignore -v -- <入口>` 验证。已经跟踪的路径须先处理其 Git 记录。

跨机需要实际安装时，通过 Orca Share Bundle 或该技能的官方安装 CLI 分发，并在接收端选择工具支持的作用域。Orca Share Bundle 安装的是已发布的版本，持有未撤销链接的人都可查看和安装。 [Orca Share Bundle 与接收端作用域](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L89-L102)

## <a id="skills-discovery"></a>Skills 目录与安装

### <a id="skill-ownership"></a>维护归属

| 类型 | 维护与更新 | 安装来源 |
| --- | --- | --- |
| 原创或独立源码仓维护的 skill | 在源码仓修改和拉取更新 | 链接整个源目录，例如本仓的 `<repo>/skills/.curated/<name>` |
| 保留本地适配的外部 Git skill | 维护者通过 `graft-skill` 同步上游，按 `patches/<name>/series` 重放已有补丁 | 链接本仓成品 `<repo>/skills/<name>`，试验版位于 `<repo>/skills/.experimental/<name>` |
| 随 CLI 版本提供的入口或官方套件 | 由对应 CLI 安装和更新，例如 Orca 的 `orca-cli`、`orchestration` 和飞书的 `lark-suite` | 直接使用 CLI 安装的入口，公开主仓记录安装方法 |

仓库维护的 skill 链接整个目录，保留其相对引用。已有同名安装时，先按[安装范围与差异处理](#installation-plan)确认当前归属。

### <a id="cli-managed-skills"></a>官方 CLI 安装与更新

随 CLI 发行的技能交由对应 CLI 维护，直接使用其管理的实体目录，并将全局安装登记到 [`~/.agents/` 本地仓库](#agents-home-git)；需要项目作用域时，先核对该 CLI 支持的安装与更新目标。若项目需要复用官方技能并维护独立版本或本地补丁，可由仓库维护者独立同步上游并审查变更，再按[协作仓库的技能软链](#portable-skill-links)发布和引用。CLI 自管路径须指向其独立安装，避免 CLI 更新与仓库维护同时改动同一份文件。

#### <a id="orca-managed-skills"></a>Orca

Linux 在 Orca 会话外使用 `orca-ide`。在 Orca 会话内优先用会话提供的 `ORCA_CLI_COMMAND`，其他平台使用安装时提供的 Orca CLI。先列出当前版本附带的指南和安装预演，核对目标目录与兼容链接，再运行安装。下面以 Linux 全局安装为例。

```bash
orca-ide skills list
orca-ide skills install --skill orca-cli --skill orchestration --dry-run
orca-ide skills install --skill orca-cli --skill orchestration
orca-ide skills get orca-cli
orca-ide skills get orchestration
```

Orca 将发现入口写入共享 skills 目录，并为检测到的宿主补齐所需链接。更新 Orca 后，可用桌面端 **Update skills** 或以下命令同步已安装入口。`skills get` 从当前 CLI 读取版本匹配的正文。 [Orca 安装与更新](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L53-L81) · [指南命令](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/reference.mdx#L422-L437)

```bash
orca-ide skills update --skill orca-cli --skill orchestration --dry-run
orca-ide skills update --skill orca-cli --skill orchestration
```

在目标项目中运行 `skills install --local` 或 `skills update --local` 可改用项目作用域。更新仅处理 CLI 识别到的已有安装；若将共享安装的技能目录换成指向源码仓的软链，Orca 1.4.283 会将其视为其他来源，需要覆盖时可用 `install --force` 备份并替换入口。提交项目配置前，核对 CLI 生成的兼容链接是否符合[同仓相对路径规则](#portable-skill-links)。 [Orca 项目作用域](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L53-L81) · [软链识别](https://github.com/stablyai/orca/blob/v1.4.283/src/main/skills/bundled-skill-install/bundled-skill-classification.ts#L75-L97)

> 从本仓旧版迁移时，先记录共享入口及兼容链接的实际目标。按适用的删除规则移出已确认指向本仓的旧共享软链，再重新预演并安装。已有指向共享入口的兼容链接可继续使用。预演发现独立副本或改过的内容时，按[差异处理](#installation-plan)核对来源。

#### <a id="lark-managed-skills"></a>飞书 / Lark

已有 npm 全局安装时，在原 npm 前缀升级 `@larksuite/cli`，避免 PATH 中出现两份 CLI。首次使用 npm 时，第一条命令也可用于安装。其他安装方式按对应发行说明升级。然后切换到 `suite` 布局，并检查同步状态。

```bash
npm install -g @larksuite/cli@latest
lark-cli update --skills-layout suite
lark-cli update --check --json
```

`suite` 将业务域放在 `lark-suite` 内部，宿主只需发现和链接这一项。`1.0.100` 的官方套件只有一个 `SKILL.md`，业务域使用 `GUIDE.md`，可避免递归发现重复入口。按业务域命名的指南更新时，宿主链接仍指向 `lark-suite`。迁移旧平铺布局后，核对宿主目录是否残留指向旧 `lark-*` 子技能的兼容链接，按[卸载与失效链接](#uninstall-repair)处理核实过的旧入口。后续使用 `lark-cli update` 同步，CLI 会沿用已登记的布局。 [官方发布](https://github.com/larksuite/cli/releases/tag/v1.0.100) · [布局选择和同步](https://github.com/larksuite/cli/blob/v1.0.100/internal/skillscheck/layout.go#L25-L81) · [递归发现修复](https://github.com/larksuite/cli/pull/2634)

`lark-cli` 1.0.100 的 `update` 负责管理用户级安装，支持布局选择，但不提供项目路径或 `--local` 更新选项，各宿主通过兼容入口链接到 CLI 管理的实体目录。使用 npm 路线时，安装器可能替换 `lark-suite` 单项软链；若整个共享 skills 目录链接到源码仓，更新会直接写进该仓。 [更新参数](https://github.com/larksuite/cli/blob/v1.0.100/cmd/update/update.go#L96-L124) · [全局套件安装命令](https://github.com/larksuite/cli/blob/v1.0.100/internal/selfupdate/updater.go#L329-L377) · [发行包安装目标](https://github.com/larksuite/cli/blob/v1.0.100/internal/skillscheck/prepared.go#L120-L130)

飞书还提供开源的 `larksuite/lark-openapi-mcp`。MCP 客户端可接入这个服务调用飞书开放平台的 API 工具，并通过 `-t` 选择单项工具或 preset 工具集。需要现成的业务工作流、命令和脚本指南时，可使用 `lark-cli` 与 `lark-suite`。两种接入的能力粒度和覆盖范围各有侧重。 [飞书 OpenAPI MCP](https://github.com/larksuite/lark-openapi-mcp/blob/21920354ec6e3966b52e89152620c5085e496b55/README_ZH.md#L13-L17) · [工具集配置](https://github.com/larksuite/lark-openapi-mcp/blob/21920354ec6e3966b52e89152620c5085e496b55/README_ZH.md#L150-L177)

### <a id="well-known-skills"></a>Well-known 归档分发

发行方可以在 HTTPS 站点的 `/.well-known/agent-skills/index.json` 提供索引，供支持该机制的安装器查找并下载归档或文件。Vercel `skills` CLI 的全局 `.skill-lock.json` 可记录来源与内容摘要等安装状态。飞书 CLI 从官方索引获取套件，并用自己的布局状态管理后续同步。Git 源码软链则始终读取本地检出目录，内容随该检出的更新生效。 [Well-known 索引与归档](https://github.com/vercel-labs/skills/blob/cc5fb50a1b3235bc30c330fa03471d5b2c69363b/src/providers/wellknown.ts#L15-L69) · [全局安装锁](https://github.com/vercel-labs/skills/blob/cc5fb50a1b3235bc30c330fa03471d5b2c69363b/src/skill-lock.ts#L15-L74) · [飞书官方套件索引](https://open.feishu.cn/lark-cli/skills/isolated/.well-known/agent-skills/index.json)

### <a id="multiple-skill-sources"></a>多技能源汇聚与私有仓库记录边界

除公开主仓外，用户还可从有权限访问的其他独立仓库（包括托管在自建 Gitea、Forgejo、GitLab 等需登录认证的 Git 服务上的仓库）分别克隆技能源，核对源目录结构与 `name` 无冲突后，统一将各完整 skill 目录软链接汇入同一共享发现目录（如 `~/.agents/skills/<name>`）。跨仓库遇到同名或同能力 skill 时，按[安装范围与差异处理](#installation-plan)说明差异并由用户决定保留哪一份。

本机实际挂载了哪些私有技能仓库、克隆路径与认证入口属本机私有环境信息，统一记录在[本机补充](#local-instructions)（`~/.agents/AGENTS.local.md`）中，不写入公开仓库的 `README.md` 或 `grafted-skills.json`。

先将选定 skill 安装到 `<target>/.agents/skills/<name>`。以下绝对路径示例用于本机用户级安装，项目级安装按[协作仓库的技能软链](#portable-skill-links)选择路径并确认目标缺失：

```bash
mkdir -p "<target>/.agents/skills"
ln -s "<源 skill 目录的绝对路径>" "<target>/.agents/skills/<name>"
```

下表是本地运行、默认配置下的已核对发现范围；项目级向上查找的边界与同名冲突处理仍按各工具实现。只为已经探测到的工具选择对应操作。

| Harness | 用户级 `~/.agents/skills/` | 项目级 `.agents/skills/` |
| --- | --- | --- |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/skill/skill-filesystem/README.zh.md#L29-L67) | 是 | 是 |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | 是 | 是 |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | 是 | 是 |
| [Cursor](https://cursor.com/changelog/2-4#skills) | 是（直读 `~/.agents/skills/`，无需另挂 `~/.cursor/skills/`） | 是（CLI 不向上回溯，应置于启动工作区根；项目外链在 `/skill` 菜单会被拦，详见 `harness` skill） |
| [Amp](https://ampcode.com/docs/customize/skills) | 是 | 是 |
| [pi](https://github.com/earendil-works/pi/blob/8479bd8/packages/coding-agent/src/core/skills.ts#L295-L306) | 是 | 是 |
| [Cline](https://github.com/cline/cline/blob/f817e59f698f01487920c00ede2dbecad5c0fa50/apps/vscode/src/core/storage/skill-directories.ts#L1-L41) | 是 | 是 |
| [Warp](https://docs.warp.dev/agents/capabilities/skills) | 是 | 是 |
| [Windsurf / Cascade](https://docs.windsurf.com/windsurf/cascade/skills) | 是 | 是 |
| [Roo Code](https://docs.roocode.com/features/skills) | 是 | 是 |
| [Claude Code](https://code.claude.com/docs/en/skills#where-skills-live) | 使用 `~/.claude/skills/` | 使用 `.claude/skills/` |
| [Antigravity](https://antigravity.google/docs/customization-discovery) | 使用 `~/.gemini/config/skills/` | 是 |

> Google 于 2026-06-18 将 Gemini CLI 的免费个人及 Google AI Pro／Ultra 通道迁移至 Antigravity CLI（`agy`），Gemini Code Assist 企业许可与部分付费 API 用法仍见上游，详见 [Google 迁移公告](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)。

原生读取共享目录的工具直接使用已安装的 skills。Claude Code、Antigravity 等使用自有目录的工具，在其配置根已存在且目标缺失时，将自有 skills 目录链接到相应共享目录。例如用户级 Claude Code 与 Antigravity：

```bash
ln -s ../.agents/skills "$HOME/.claude/skills"

mkdir -p "$HOME/.gemini/config"
ln -s ../../.agents/skills "$HOME/.gemini/config/skills"
```

Antigravity 链接到 `config/skills` 可保留工作区技能高于个人全局技能的优先级，并在多账号将 `config` 软链到 `~/.gemini/config` 时同步生效；文件变更按轮次自动加载，若在当前交互式 CLI 会话内需立即刷新列表可执行 `/skills reload`。

其他已知的自有安装入口如下。操作前按所用版本核对原生共享发现能力，已有共享支持时优先使用共享目录。

| 工具 | 用户级兼容目录 | 项目级兼容目录 |
| --- | --- | --- |
| Goose | `~/.config/goose/skills/` | `.goose/skills/` |
| Junie | `~/.junie/skills/` | `.junie/skills/` |
| [Kiro CLI](https://kiro.dev/docs/skills/) | `~/.kiro/skills/` | `.kiro/skills/` |

> Goose、Junie 的目录见 [`skills` CLI 的工具映射](https://github.com/vercel-labs/skills/blob/cc5fb50a1b3235bc30c330fa03471d5b2c69363b/src/agents.ts#L379-L431)，用于选择兼容安装位置。Hermes 使用专门的 skill 安装与外部目录机制，转由 `harness` skill 核对其当前行为。

同名目录已存在时，先清点内容并处理差异，再决定整体链接或保留工具内的独立安装。相对链接按链接所在目录解析。项目级 Copilot CLI 使用 `.github/skills`、`.agents/skills` 或 `.claude/skills`。

Windows 在本地 NTFS 目录间链接整个 skill 目录时，可在已获准且 symlink 不可用的情况下使用 junction；文件入口仍按文件链接处理：

```powershell
New-Item -ItemType Junction -Path "<target>\.agents\skills\<name>" -Target "<源 skill 目录>"
```

Junction 用于目录挂接，按 `<name>/SKILL.md` 访问会落到实际 skill 目录。网络路径或文件入口按平台支持选择相应链接方式；安装后核对解析结果与可读性。

## <a id="instructions-discovery"></a>主指令入口

Skills 与主指令分别发现。下表的配置根必须先经过[环境探测](#environment-discovery)；其存在才进入自动补齐范围。默认路径以当前进程的用户家目录为准，覆盖变量与实际账号入口优先。

| Harness | 已有配置根的默认位置 | 主指令安装入口 | 原生读取 `~/.agents/AGENTS.md` |
| --- | --- | --- | --- |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.1-rc.2/packages/context/agent-instructions/README.zh.md#L28-L68) | `~/.dsh`，或实际 `DSH_HOME` | `~/.agents/AGENTS.md`，或实际 `DSH_AGENTS_HOME` 下的入口 | 是 |
| [Codex](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/codex-home/src/instructions/mod.rs#L40-L83) | `~/.codex` 和已核实的独立 `CODEX_HOME` | 各实际配置根下的 `AGENTS.md` | 否 |
| [Claude Code 本地 CLI](https://code.claude.com/docs/en/memory#choose-where-to-put-claude-md-files) | `~/.claude`，或实际 `CLAUDE_CONFIG_DIR` | 该根下的 `CLAUDE.md` | 否 |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#custom-instructions-locations) | `~/.copilot`，或实际 `COPILOT_HOME` | 该根下的 `copilot-instructions.md` | 否 |
| [Antigravity CLI](https://antigravity.google/docs/rules) | `~/.gemini/config`，或 `--gemini_dir` 所指目录下的 `config` | 该目录下的 `AGENTS.md`，可与自定义 `GEMINI.md` 并行加载 | 否 |
| [Amp](https://ampcode.com/docs/customize/agents-md) | `~/.config/amp`，或核实的实际配置根 | 该根下的 `AGENTS.md` | 否 |
| [pi](https://github.com/earendil-works/pi/blob/8479bd8/packages/coding-agent/src/core/resource-loader.ts#L67-L120) | `~/.pi/agent`，或实际 `PI_CODING_AGENT_DIR` | 该根下的 `AGENTS.md` | 否 |
| [Cursor](https://cursor.com/changelog/cli-jan-08-2026) | `~/.cursor` 或项目已有的 `.cursor` | Desktop 用户规则在设置管理；CLI 从主工作目录向上遍历至 FS 根的 `AGENTS.md`（仅项目位于 `$HOME` 内时才顺带命中 `~/AGENTS.md`，`~/.agents/AGENTS.md` 与 `~/.cursor/AGENTS.md` 均非独立 CLI 用户级入口） | 否（CLI 无独立用户级文件入口） |

用户级安装通用指令统一经 `~/.agents/AGENTS.md` 中转收敛：仅共享主文件 `~/.agents/AGENTS.md` 软链到 `<repo>/AGENTS.md`，其余各已发现配置根按读取能力只保留**唯一一处**兼容入口并统一软链到 `~/.agents/AGENTS.md`，使仓库路径调整时只需维护一处，同时确保每个工具直接读到完整规则且只加载一份：

1. **原生读取 `~/.agents/AGENTS.md` 的工具**（如 DSH）：直接使用共享主文件，不在自身配置根再建指向主 `AGENTS.md` 的同源链接；`$DSH_HOME/AGENTS.md`（默认 `~/.dsh/AGENTS.md`）留作本机补充注入入口（见[本机补充](#local-instructions)）或 DSH 专用要求。
2. **读取自身配置根下 `AGENTS.md` 的工具**（如 Codex 及各独立 `CODEX_HOME`、Amp、pi）：将该配置根下的 `AGENTS.md` 软链接到 `~/.agents/AGENTS.md`。Antigravity CLI 采用下方的[共享配置布局](#antigravity-instructions)。
3. **使用自有指令文件名的工具**（如 Claude Code 的 `CLAUDE.md`、Copilot CLI 的 `copilot-instructions.md`）：将该专属文件名软链接到 `~/.agents/AGENTS.md`。

```bash
# 确认共享入口缺失后安装
mkdir -p "$HOME/.agents"
ln -s "<repo>/AGENTS.md" "$HOME/.agents/AGENTS.md"

# 仅在对应配置根已存在、目标缺失或已获准替换时执行：
# 保持同名 AGENTS.md（Codex、Amp、pi 等）
ln -s "$HOME/.agents/AGENTS.md" "<实际配置根>/AGENTS.md"

# 自有指令文件名（Claude Code、Copilot CLI）
ln -s ../.agents/AGENTS.md "$HOME/.claude/CLAUDE.md"
ln -s ../.agents/AGENTS.md "$HOME/.copilot/copilot-instructions.md"
```

链接前先核对目标位置、同级指令文件（如 Codex 的 `AGENTS.override.md`）以及用户家目录根目录下的遗留入口（如 `~/AGENTS.md`、`~/CLAUDE.md`），先保留独有规则并确认合并范围；经确认可替换的旧包装、重复入口或绕过 `~/.agents/AGENTS.md` 的旧链接按删除规则回收，只保留指向共享主文件的单一入口。项目级安装则使用项目实际支持的 `AGENTS.md`、`CLAUDE.md` 等入口，并保留已有项目规则。

> Claude Code 新版可按设置读取项目级 `AGENTS.md`；用户级兼容安装仍使用上表入口。更深入的配置发现与版本差异由 `harness` skill 维护，安装时按所用版本核实。

> 上表针对本地会话。Claude Cowork 等运行形态对工作目录外链接有额外限制，文件链接与导入边界见[官方共享文件说明](https://code.claude.com/docs/en/memory#share-one-file-with-other-coding-tools)。按实际运行形态验收，用户级入口可用性单独核对。

### <a id="antigravity-instructions"></a>Antigravity CLI 共享配置

在已探测到的 `~/.gemini/config/` 或实际实例的 `config/` 下接入以下规则；每个共享目录只需配置一次：

| 路径 | 内容 |
| --- | --- |
| `AGENTS.md` | 软链至 `~/.agents/AGENTS.md` |
| `GEMINI.md` | 可选的自定义补充规则（可直接放置文件，或软链至已有源文件） |
| `rules/agents-local.md` | 以 `always_on` 内联 `~/.agents/AGENTS.local.md` |

当本机补充存在且目标入口空闲时，将以下内容写入 `rules/agents-local.md`：

```markdown
---
trigger: always_on
---
@[AGENTS.local.md](~/.agents/AGENTS.local.md)
```

迁移已有顶层入口时，先保留自定义规则，确认新布局下每份规则正文都已完整注入，并核对当前使用的全部客户端（含 IDE 或扩展）后再回收不再需要的顶层旧链接。规则发现、IDE 兼容边界与预算限制见 `harness` skill 的 Antigravity 部分。

## <a id="local-instructions"></a>本机补充

本机相关内容统一保存在 `~/.agents/AGENTS.local.md` 普通文件中；安装与维护时检查其位置、可读性与单文件体积，保留已有内容，确有本机内容需要保存时再创建。维护边界、精简原则与未注入时的条件兜底读取约定见主指令 `AGENTS.md`。

### <a id="agents-home-git"></a>`~/.agents/` 本地 Git 追踪

将 `~/.agents/` 维护为本机 Git 仓库，用 `README.md` 说明规则入口、技能来源和重新安装方式；需要异地备份时使用获准的私有仓库，并核对本机路径和私有信息的可见范围。

- 追踪 `README.md`、`AGENTS.local.md`、拆分出的本机文档、`AGENTS.md` 入口及仓库维护的技能软链。通过软链修改源码正文时，在实际源仓记录其变更。
- 对[官方 CLI 自管的技能](#cli-managed-skills)，在 `.gitignore` 中精确排除其生成目录（如 `/skills/lark-suite/`、`/skills/orca-cli/` 和 `/skills/orchestration/`），并版本化一份轻量清单（如 `cli-managed-skills.json`），登记技能名、管理工具、实测版本、作用域、安装路径与更新命令；清单可关联到 `README.md` 中对应的更新命令，`README.md` 也注明各目录的管理归属。包管理器锁文件、缓存和临时文件按实际需要单独排除，保留应追踪的规则、清单与其他技能软链。
- Agent 每次修改全局规则、链接布局或管理清单时，都应留下一条说明变更原因的本地 `git commit`，便于审计和回滚；提交前按现行 Git 授权核对变更与暂存区，获准后仅提交本次相关改动，未获授权时则报告待提交的变更。

### <a id="local-native-injection"></a>各 Harness 原生自动注入

对已探测到配置根并支持额外全局规则入口的宿主，在 `~/.agents/AGENTS.local.md` 存在且目标位置空闲时配置原生注入；若目标已有独立文件或指向其他来源，先说明差异并征得确认：

| Harness | 原生注入入口 | 说明与边界 |
| --- | --- | --- |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.2-alpha.2/packages/context/agent-instructions/README.zh.md#L30-L76) | `$DSH_HOME/AGENTS.md`（默认 `~/.dsh/AGENTS.md`）软链至 `~/.agents/AGENTS.local.md` | 与原生读取的 `~/.agents/AGENTS.md` 同轮加载；`$DSH_HOME/AGENTS.md` 排在共享主文件之前，`dsh-v0.2.2-alpha.2` 起用户全局链独享 65,536 字节预算 |
| [Antigravity CLI](https://antigravity.google/docs/rules) | `~/.gemini/config/rules/agents-local.md` | 以 `trigger: always_on` 与 `@[label](path)` 语法内联 `~/.agents/AGENTS.local.md`，随共享 `config` 同步生效；详见[共享配置](#antigravity-instructions) |
| [Claude Code 本地 CLI](https://code.claude.com/docs/en/memory#user-level-rules) | `<配置根>/rules/agents-local.md`（默认 `~/.claude/rules/agents-local.md`）软链至 `~/.agents/AGENTS.local.md` | 官方支持用户级 `rules/` 软链、无需审批弹窗，无 frontmatter 即无条件加载 |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) | `<配置根>/instructions/agents-local.instructions.md`（默认 `~/.copilot/instructions/agents-local.instructions.md`）软链至 `~/.agents/AGENTS.local.md` | 链接名使用 `.instructions.md` 后缀，目标保持普通 `.md` 且无需 frontmatter；具体发现与去重行为归 `harness` skill |
| [pi](https://github.com/earendil-works/pi/blob/e86102f18/packages/coding-agent/src/core/resource-loader.ts#L1037-L1049) | `<配置根>/APPEND_SYSTEM.md`（默认 `~/.pi/agent/APPEND_SYSTEM.md`）软链至 `~/.agents/AGENTS.local.md` | 追加至系统提示；若受信任项目自带 `.pi/APPEND_SYSTEM.md`，项目级会覆盖全局这份 |
| Gemini CLI / Amp | 按工具语法配置导入或列表 | Gemini CLI 可通过 `settings.json` 的 `context.fileName` 数组或 `GEMINI.md` 内 `@` 导入接入；Amp 可在 `~/.config/amp/AGENTS.md` 中使用 `@` 导入 |
| [Codex](https://github.com/openai/codex/blob/rust-v0.165.0/codex-rs/codex-home/src/instructions/mod.rs#L40-L83) | 仅保留主入口软链至 `~/.agents/AGENTS.md` | `$CODEX_HOME` 下 `AGENTS.override.md` 覆盖而非叠加 `AGENTS.md`，无原生第二全局文件槽位；保持单一主入口，由主指令条件兜底触发按需读取 |

```bash
# 仅在对应工具配置根已存在、~/.agents/AGENTS.local.md 存在且目标缺失时执行：
ln -s "$HOME/.agents/AGENTS.local.md" "$HOME/.dsh/AGENTS.md"

mkdir -p "$HOME/.claude/rules"
ln -s "$HOME/.agents/AGENTS.local.md" "$HOME/.claude/rules/agents-local.md"

mkdir -p "$HOME/.copilot/instructions"
ln -s "$HOME/.agents/AGENTS.local.md" "$HOME/.copilot/instructions/agents-local.instructions.md"

ln -s "$HOME/.agents/AGENTS.local.md" "$HOME/.pi/agent/APPEND_SYSTEM.md"
```

> 若 `~/.agents/AGENTS.local.md` 接近或超过宿主单文件上限（例如 Antigravity 的 24,000 字节），将详细的架构记录、历史存档或长命令清单拆到 `~/.agents/docs/` 等独立文件，在 `AGENTS.local.md` 中保留简短摘要与索引路径。

## <a id="uninstall-repair"></a>卸载与失效链接

卸载只回收用户指定的安装链接，保留仓库实体、工具内的独立安装和其他工具入口。使用当前环境要求的回收站工具；确认目标确属本次卸载范围后，例如：

```bash
trash-put "<target>/.agents/skills/<name>"
```

维护时检查既有共享目录中的链接，即使目标已不存在也要识别到该入口。路径重命名导致的本仓失效链接，核实当前源目录后回收旧入口并重建；来源不明或包含独有内容的目标先保留并确认。

## <a id="validation"></a>验收与报告

- 核对选定 skills 的目录链接、`SKILL.md` 可读性和相对引用；工具侧目录新建的非链接条目只留在该位置，检查真实落点后再判断是否属于仓库维护。
- 用户级维护时，核对 [`~/.agents/` 的 Git、README 和清单](#agents-home-git)，确认规则、清单与仓库维护的链接均处于可跟踪状态且 CLI 生成目录已正确忽略；项目级维护时，核对[链接的可移植性](#portable-skill-links)。
- 分别核对共享 skills、各实际配置根的主文件、override、本机补充原生注入软链与文件字节数（如 Antigravity 24,000 字节上限）。可用时用 harness 的原生目录或上下文查看功能确认发现结果；将入口已配置、主文件已注入、本机补充已自动注入或条件兜底读取分别报告。
- 报告本次新增、修复、保持不变、存在冲突和跳过的项目。再次运行时重新探测，仅处理当前差异；已正确的入口保持原样。
- 用户只要求说明安装方法时给出发现结果与操作方案；用户要求执行时完成授权范围内的安装和验证，再报告实际结果。

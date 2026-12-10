---
name: harness
description: 需要理解、比较或排查 Copilot、Claude Code、Codex、Cursor Agent CLI、DeepSeek Harness、Hermes、pi、ZCode 等 coding agent 的 runtime（harness）与调用接口时使用。介绍单个 agent 的运行循环、配置、工具注入、权限和会话机制，以及 CLI / SDK / JSON-RPC 接入方式。
---

# Harness

本 skill 介绍 coding agent 的启动、控制、扩展、工具接入、恢复、取消与观察，也给出外部 runner 管理多个独立工作区的执行契约。面向用户的任务委派与交付统筹见 `superagent` skill。

## 名词解释：harness / agent harness

"harness" 在 agent 语境下被重载成两种指向不同层的用法，先分清；**本 skill 讲的是 ① agent harness**，② 只为消歧。

- **harness 本义**：英文指马具 / 挽具、束线束——套在动力源外面、把它的力**约束并引导**为我所用的那层装置；动词义即"驾驭、为我所用"（to harness ＝ to put to use）。下面两种引申都由此而来。
- **① agent harness / coding harness（向内，本 skill 主要用这个义）**：把模型撑成 agent 的那层执行框架——agentic loop（多轮工具循环）、prompt 拼装、tool-calling 胶水与参数校验、上下文 / 记忆管理、sandbox、权限、会话存储。一句话 **模型 + harness ＝ agent**，"没有 harness 只有建议，有 harness 才有执行"（OpenAI DevEx 的 [Codex = Model + Harness + Surfaces](https://www.linkedin.com/pulse/how-i-think-codex-gabriel-chua-ukhic)；Pi 作者 Armin 称 Pi / Claude Code 为 "coding harness"，说 harness ["校验参数、执行编辑、把结果喂回模型"](https://lucumr.pocoo.org/2026/7/4/better-models-worse-tools/)）。
- **② test / evaluation harness（向外，经典软件义）**：从外部驱动、运行被测物的 runner。经典软件工程里 [test harness](https://en.wikipedia.org/wiki/Test_harness) 即"stubs + drivers 组成、模拟运行环境、自身不含测试内容"的外层基础设施；用在 LLM 上就是 EleutherAI 的 [`lm-evaluation-harness`](https://github.com/EleutherAI/lm-evaluation-harness/tree/f4d4b3de3ee6741a7151a9fe74945ee515262f4c)、SWE-bench 的 [`swebench.harness.run_evaluation`](https://github.com/SWE-bench/SWE-bench/tree/f7bbbb2ccdf479001d6467c9e34af59e44a840f9)——**拿 agent 产物评分、把 agent 当黑盒外部件**；SEC-bench 更直接命名 ["Evaluation harness for OpenCode agent"](https://github.com/SEC-bench/SEC-bench-Pro/blob/f497600d25b300c3e81db6fc0e570dc754a8f20f/harness/eval_opencode.py#L1-L14)（起容器、跑 agent、收结果）。
- **两义靠限定词分**：几乎没人在一篇里明说二者之别，全靠限定词——带 "evaluation / test" 的指向外 runner，不带限定或说 "agent / coding harness" 的指向内 scaffolding。所以"从外面驱动一个 agent 的那层"是真概念，但准确叫法是 **orchestrator / runner**（评测场景叫 evaluation harness），不叫 "agent harness"。本 skill 的 [sdk.md](references/sdk.md) 讲的 CLI 子进程 / SDK client / extension host 等**接入形态**，就是你的 orchestrator 从外部接上一个自带 ①义 harness 的 agent；而用 API SDK 自写循环时，你是在造一个自定义的 ①义 harness——如 [CompileBench](https://simonwillison.net/2025/Sep/22/compilebench/) 在 OpenAI Go 库上写 agentic loop + 一个工具。
- **近义词**：`scaffolding`（脚手架，研究 / 评测圈如 METR 常用）≈ ①义 harness（实践者常用）；`ACI`（agent-computer interface，SWE-agent 提出）特指 ①义里"工具接口"那块；`elicitation`（METR）是"不断调 scaffolding 把模型能力引出来"的**过程**、非 scaffolding 本身。厂商侧：Anthropic 说 "agentic systems / orchestration"、GitHub 叫 "coding agent"。harness 广为理解、但非厂商官方词。
- **为什么这层重要**：同一模型只换 ①义 harness，agent 实测能力能差出一大截——工具 schema、编辑工具、循环设计都影响成败（见上文 Armin 分析与 METR 的 elicitation 研究）。决定 agent 好不好用的，往往是这层壳而非模型本身。
- **在本 skill 里**：讲各家 coding agent（Copilot / Claude Code / Codex / DeepSeek Harness）这层壳（①义）怎么运转、怎么被程序驱动、怎么调试；以及从外部接上 / 驱动它们时，在 CLI 子进程 / SDK client / extension host / JSON-RPC / HTTP 几种**接入形态**间怎么取舍。

## Agent 的运行原理

Coding agent 不是一次模型请求，而是 harness 持续编排的多轮循环。每一轮都从当前状态构造上下文，让模型决定下一步；如果模型请求工具，harness 执行并把 observation 放回下一轮，直到任务完成或触发终止条件。

```text
用户目标 / 上层事件
          │
          ▼
Harness 组装上下文
  ├─ system / user instructions
  ├─ conversation 与 session state
  ├─ 按需加载的 skills
  └─ 当前可用 tools 的 schema
          │
          ▼
Model 生成回复或 tool call
          │ tool call
          ▼
Harness 校验 schema / policy / approval / sandbox
          │ dispatch
          ▼
Tool 执行 ──▶ 文件、shell、API、数据库等外部系统
          │ result / error
          ▼
Harness 记录状态并把 observation 放回上下文
          │
          └──────────────▶ 下一轮或终止
```

每轮循环包含几类职责：

- **上下文组装**：harness 把目标、指令、历史、工作区状态、相关 Skill 和可用 tool schema 放进本轮输入；未加载的知识或未暴露的工具不会自动进入模型视野。
- **模型决策**：model 生成直接回复或结构化 tool call。tool call 是执行请求，不代表已经通过权限检查。
- **执行门禁**：harness 校验参数，应用身份、scope、sandbox、用户确认、超时、取消和并发策略，再决定是否 dispatch。
- **工具执行**：tool 把一项有边界的操作映射到函数、CLI、HTTP API 或 MCP server；外部系统作最终权限与状态判定。
- **结果回填**：harness 把成功结果或结构化错误记入 session，并作为 observation 交给模型继续判断。
- **终止与恢复**：完成答复、用户取消、预算耗尽、不可恢复错误或 harness policy 都可以结束当前 turn；持久化 session 让后续 turn 从已有状态恢复。

MCP 2025-06-18 的 host/client/server 架构同样把 context aggregation、安全策略和授权决策放在 host，把专门能力放在 server；tool 是 server 暴露、模型可请求调用的 primitive。[MCP Architecture](https://modelcontextprotocol.io/specification/2025-06-18/architecture) [MCP Tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

在这条闭环里，model 负责生成下一步，agent 是围绕目标持续决策的整体行为，harness 拥有循环和生命周期，tool 提供单项执行能力，Skill 提供按需注入的操作知识，外部系统保存真实状态和授权。角色仍取决于观察边界：coding-agent CLI 对直接用户是 harness；被上层 orchestrator 通过 subprocess 或 SDK 驱动时，整套 runtime 可以成为父 harness 的 agent-as-tool，接入形态见 [sdk.md](references/sdk.md)。

单个 tool 的命名、schema、执行契约、错误、重试与 CLI/API/MCP adapter 归 `tool` skill；本 skill 介绍这些能力如何被 harness 组织进单个 agent runtime。目标委派、任务依赖、额度分配与交付统筹归 `superagent` skill。

## 范围

- Copilot CLI 本体行为、SDK 入口、MCP 配置注入、会话 / 导出、逆向笔记。
- Cursor Agent CLI 的分发、鉴权与 Git 署名开关、无头参数、原生 worktree 和周期额度接口。
- 对照 Claude Code、Codex、DeepSeek Harness 的 runtime 模型，做 harness 取舍。
- 解释 coding agent 自身的 daemon、进程生命周期与程序调用接口。
- 在 CLI 子进程、SDK client、extension host、JSON-RPC、HTTP/webhook 几种集成形态间选型。
- 从外部控制持久会话与回合，验证接口能力和终态，再把这些原语组合成可停止、可接管的工作区循环。
- 介绍单个 agent runtime 从上下文组装、模型决策、tool 执行、observation 回填到终止的运行闭环；工具契约转用 `tool` skill，多任务统筹与无人值守推进转用 `superagent` skill。

## References

- [指令、Skills、MCP 与 Hooks 的发现](references/discovery.md)。资源在磁盘上却未生效，或需要比较宿主的扫描范围、同名优先级和模型可见性时，按这页的顺序定位并跳到宿主细节。
- [多账号与多模型控制](references/accounts-models.md)。需要横向比较各宿主的多账号隔离、同一配置接入多把独立 Key、自定义模型与显示名、effort 控制，以及 Orca Chat 与命令行启动选型边界时，按这页的对照表与验收顺序定位并跳到宿主专题。
- [Orca 运行时、无头部署与远程接入](references/orca.md)。需要在 Linux 上同时提供网页与手机接入时，查阅[发行包与升级](references/orca.md#linux-packages)、[多用户服务与双层 Caddy](references/orca.md#headless-service)、[无头重启](references/orca.md#headless-restart)、[浏览器配对](references/orca.md#browser-pairing)和[手机直连与 Relay](references/orca.md#mobile-pairing)。“让 Orca 用指定 Codex 账号做某个任务”读[按账号派发 Codex 任务](references/orca.md#codex-account-dispatch)。另含[远程 Computer Use 配对与网络入口](references/orca.md#remote-computer-use-pairing)、[Agent 探测及 Codex 多账号](references/orca.md#agents)、[Copilot Chat 接入与用量路径](references/orca.md#copilot-acp)、[Skill 发现与加载](references/orca.md#skills)、[插件与 MCP 注入](references/orca.md#plugins-and-mcp)、[对象分层与 Bot 派工](references/orca.md#architecture-and-bots)、[Project 注册与工作树初始化](references/orca.md#project-worktree-config)、[`orca.yaml` 工作区自动化生命周期](references/orca.md#orca-yaml-lifecycle)以及[配置和 Bot](references/orca.md#state-and-bots)。
- [Coding Agent 程序化接入](references/sdk.md)覆盖接入层级、传输、官方 Agent SDK 与多用户服务化。[非交互 CLI 接入](references/sdk.md#headless-cli)用于预检能力、核对账号、输入与回合终态。[外部执行器](references/sdk.md#external-runner)用于管理运行快照、工作区写者、预算和接管。
- [Codex 会话控制与监控](references/codex.md)按入口组织。[SDK](references/codex.md#programmatic-control)与[原生协议](references/codex.md#native-session-control)覆盖事件订阅、线程绑定、同轮追加、队列、目标和中断。[CLI 会话旁路监控与恢复](references/codex.md#cli-session-monitoring)覆盖 rollout、队列、JSON 终态、限流遥测和 [exec 恢复](references/codex.md#exec-resume)，并给出[跨账号接管](references/codex.md#account-handoff-checks)与[按需外部维护](references/codex.md#manual-session-maintenance)的检查顺序。
- [ZCode CLI 运行时](references/zcode.md)覆盖[源码构建与桌面共存](references/zcode.md#distribution)、[配置与多账号](references/zcode.md#multi-account)、[BigModel 鉴权与模型协议](references/zcode.md#bigmodel)及 [Orca 启动、Hooks 与恢复](references/zcode.md#orca)。
- [Copilot CLI 运行时笔记](references/copilot-cli.md)：分发形态与源码定位、[关闭云端会话导出及自动 Git 提交署名](references/copilot-cli.md#session-export-and-git-attribution)、Bash 工具的执行环境（env 过滤 / stdio）、Git 认证、权限模型（目录边界 / tool 授权）、终端与交互（配色 / 键位 / steer 与 queue）、会话状态与导出（`/rewind`、resume ID、`/share html`）。
- [会话跨机迁移与备份（Copilot / Claude / Codex）](references/migrate.md)：把**可 resume**的会话搬到另一台机（换 home / cwd / 用户名）要搬什么、改什么——三家磁盘形态与每行 jsonl 形状对照；DB/目录并集枚举（完整、空壳、dir-only、DB-only）与整目录 session files，含 `rewind-snapshots` 排除/冷归档/恢复语义的现场取舍；Copilot 的 db/yaml/**文件 mtime** 分工实测（名字来自 workspace.yaml、时间/排序/prune 全看文件 mtime、DB 只管 `/chronicle`、DB 无 `name` 列）；resume 解析（Copilot 目录驱动不查 sqlite / Codex sqlite 可选、扫文件名兜底）；cwd 三处 + `git_root` 的结构化改写、历史正文旧路径不应全文替换、`resume-auto-cd` 告警与 `COPILOT_DISABLE_RESUME_AUTO_CD`；可读 JS `pruneOldSessions` RPC、把用户 `/session delete` 误判成隐藏 prune 的纠错、`cp -p` 旧 mtime 的真实影响；btime 不可改、不可变时间清单；**云端同步副本**（`mc_*` 挂钩、`/session delete --remote` 连删云端 vs `--local-only` 只删本地、逐字搬 yaml 致源/目标共享同一云端 task、批量删务必 `--local-only`）；`COPILOT_HOME`/`--config-dir` 隔离测试但不代替 cwd 映射；项目树与会话状态的独立边界、两阶段 rsync cutover、软链接分类、DB 增量合并、六层验收矩阵；resume 历史可见性的四层诊断（events / 内存 timeline / TUI 5000 渲染行 / 模型 context）与 `/chronicle` 派生索引边界；quarantine→trash-put→独立核验→trash-rm 的源端彻底清理、临时 SSH key 去重语义、NVM 非交互 PATH 假阴性；归档≠迁移；`pexpect`/`TIOCSCTTY` 无头驱动 TUI 实测法。含 🔬实测 / 📖锁版本源码 / 🧭现场三档置信标注。
- [Copilot CLI 运行时补丁](references/copilot-patch.md)提供 `scripts/patch-copilot-cli.py`，自动定位版本目录中的 `cli-main.js`（1.0.105+）或 `app.js`，按运行时结构适配。native 适配覆盖至 1.0.116，包括启动与覆盖层、选择器、会话内切换和非交互默认档位。默认选模型当前可用的最高 effort 和长上下文，用户显式默认模型优先于组织下发默认模型并同步默认标记。支持识别裸 `/model` 的 native 预填值并保留用户显式选档。整组入口须同时命中，写入前校验语法并备份，再原子替换。旧版保留重试、effort 与 context 的 JavaScript 锚点及验证方法。
- [Copilot CLI 配置发现](references/copilot-discovery.md)：walk-up（向上查找）机制、Custom Instructions（指令文件）、全局补充规则软链与指令自检、Hooks、MCP 配置、Skills 发现。
- [Copilot 登录凭据与跨机 / 跨客户端复用](references/auth.md)：CLI / SDK / pi 的凭据存储、环境变量优先级和隔离；pi 的直接 key 与 OAuth 路径；账号 `endpoints.api`、token 类型和模型协议的分别判定。包含 421、`unsupported_api_for_model` 的诊断及低请求量复现；`gho_` 前缀或单次失败不能证明必须交换 token，账号地址也不能由 `internal` 或“企业”标签推断。
- [各客户端对 MCP 的支持](references/mcp.md)：讲 MCP 的协议模型（Anthropic 公告与官方 spec 口径、三类能力与控制方），再逐能力对照 Copilot CLI / Claude Code / Codex / Gemini CLI（历史与企业兼容参考） / Cursor（DSH 为第六对照点，细节指向 dsh.md）：Tools 的命名与前缀规则（六家都取本地配置的 server 标识）、Resources / Prompts 的消费入口（@ 引用 vs 工具桥接 vs 无）、工具结果内容块的各客户端处理、配置发现与枚举修改；区分闭源实测、官方文档与开源源码证据。
- [Agent Skills 官方规范、目录与加载差异](references/agent-skills.md)：可移植 skill bundle 的 6 个官方 frontmatter 字段，`SKILL.md` 与 `scripts/` / `references/` / `assets/` 的分野，官方生态的平铺分组方式，以及各 harness 私有扩展；`has-sub-skill` 是 Kimi Code 私有层级机制，跨工具移植时保持平铺最兼容。
- [Worktree 支持横向对照](references/worktree.md)：Copilot CLI / Codex / Claude Code 三家谁有原生 git worktree 工具、谁只是"感知"、谁完全没有——`--worktree`/`EnterWorktree`/`isolation: worktree`/`/batch`（Claude Code 官方文档逐字核实）、Codex 的 worktree 探测与 `multi_agents` 共享 cwd（读源码 file:line 核实）、obra/superpowers `using-git-worktrees` skill 的跨宿主兜底三段式，以及第三方 worktree CLI 与 agent 编排器的分类依据（谁拥有 agent 生命周期）与选型（`worktrunk` / `claude-squad` / `workmux`，含 worktrunk `wt merge` 无 `-m`、未配 LLM 时静默兜底等源码级核实）。
- [Cursor Agent CLI（`cursor-agent`：分发 / 鉴权 / 无头参数 / 额度 / 资源发现）](references/cursor.md)：`~/.local/bin/cursor-agent` 指向 `~/.local/share/cursor-agent/versions/<ver>/` 的 bash 启动器，由同目录 Node 执行 `index.js`（命令面记录于 `2026.11.17-f532c45` 🔬，[资源发现](references/cursor.md#discovery)核实于 `2026.12.02-8b70b6c`）。OAuth 在 `~/.config/cursor/auth.json`（`0600`），偏好在 `~/.cursor/cli-config.json`；`--api-key` / `CURSOR_API_KEY` 可覆盖，默认端点 `https://api2.cursor.sh`，流式后端 `agentn.global.api5.cursor.sh`。`attribution.attributeCommitsToAgent` 与 `attributePRsToAgent` 保持 `false`，抑制 commit / PR 自动 trailer。交互式包装在调用前注入 `http_proxy` / `https_proxy`，调试输出遮住 `--api-key`；非交互子进程不读 `~/.bashrc`，要自行导出代理。`-p` / `--print` 默认含写文件与 shell，只读才用 `--mode plan` 或 `--mode ask`；`--output-format json|stream-json`、`--trust`、`--yolo`（`-f` / `--force`）、`create-chat` + `--resume`、`--workspace` / `--add-dir`，以及 `-w` / `--worktree`（`~/.cursor/worktrees/<repo>/<name>`，对照 [worktree.md](references/worktree.md)）。模型用扁平 id（如 `grok-4.7-xhigh` 与 `-fast`）或 `--model '<family>[context=...,effort=...,fast=false]'`。周期额度走 `GetCurrentPeriodUsage`：`autoPercentUsed` 为 Cursor Models（成员见 `autoBucketModels`），`apiPercentUsed` 为 Other Models。资源发现涵盖规则祖先/嵌套遍历、Skills 模型目录与 slash 两套去重与外链限制、MCP 单项目根替换与 Hooks 并发合并。
- [安装与分发形态](references/install.md)：Codex / Claude Code / Copilot CLI 的"壳包 + 平台二进制子包"打包普查——各家壳包 `bin`/体积、平台子包命名与个数（Codex 6 个无 musl vs 另两家 8 个含 musl）、真身工具链（Codex=Rust / Claude=Bun `--compile` / Copilot=Node SEA，含下载二进制实测判据）、libc 分叉判据与"静态 musl 单二进制通吃"反例、curl/brew/winget/npm 四路安装方案（照官方 README 核对）、npm "软弃用"（README 标 deprecated 但 registry 无标记、照装照用）与"编成单文件⇒才敢弃 npm"的因果、source-map 泄露旁证、agent 侧采用度快照（周下载量名次周周变）。通用打包模式本身见 `software` skill 的"npm 当跨平台二进制安装器：壳包 + 平台子包"章节。
- [DeepSeek Harness（dsh）运行时](references/dsh.md)：产品定位与运行模式、Web 访问控制与会话凭据、Cordis 插件框架概览与 Profile 内现成 Plugin 的安装卸载、Agent preset（含创造模式）、Agent loop、[AGENTS.md 指令发现与加载](references/dsh.md#instruction-discovery)（全局／项目入口与子目录按需加载）、Session persistence、会话统计条（轮／步、计时、输入输出、缓存命中与子代理／fork 口径）、模型 / Skills / MCP / Subagent、ACP / SDK，以及 Host Plugin、工具沙箱、[子进程环境筛选与代理补充](references/dsh.md#child-process-environment)、MCP 进程和遥测的信任边界。直接远程访问 Web 的参数、认证、反代与客户端兼容统一读 [dsh-public-web README](https://github.com/TMYTiMidlY/dsh-public-web)。
- [DeepSeek Harness（dsh）安装、服务部署与维护](references/dsh-deploy.md)：首次安装、固定项目与全局／源码／打包／容器方案，系统与用户服务、启动环境、[启动环境与运行时核查](references/dsh-deploy.md#startup-environment)、[出站 HTTP 代理](references/dsh-deploy.md#dsh-outbound-http-proxy)（实例环境文件与启动器注入）、数据和多实例；按真实入口、平台与权限升级，每次绑定当次最新 pi-ai，验收全部实例并保留可恢复的旧组合。
- [DeepSeek Harness（dsh）Plugin 开发](references/dsh-dev.md)：Cordis 插件框架的具体结构与开发主入口——Plugin / Context / Fiber、module / Loader entry / package、Bundle / Profile / Agent preset、配置合成与加载路径、Loader entry 的 id / insert / 按 id 覆盖，以及临时原型、源码工程、模型可调用操作、底层服务、协议、Web 界面和 Session 扩展、分层验证、打包安装和版本维护。
- [DeepSeek Harness（dsh）Plugin 调研记录](references/dsh-research.md)：维护现成 Plugin 与社区生态快照，覆盖桌面应用、终端界面、插件市场、浏览器文件传输、产物交付、模型 Tool 的请求与额度归属、MiniMax 与 Z.ai 的剩余额度显示插件，以及 `web_search` 搜索提供方（官方 web 包家族与社区 provider 生态）、底层服务、Web 界面和协作流程；按日期保留专题检索的候选仓库、固定源码证据、阶段结论和证据边界，通用开发方法再整理进 Plugin 开发 reference。
- [DeepSeek Harness Superagent](references/dsh-superagent.md)：官方研究原型（`dsh-superagent-prototype`）与标准 DSH Web 的宿主＋外装插件关系、进程级环境改写与同用户多实例隔离（`DSH_HOME` / `stateDir` / 端口）、专用 GitHub 账号与单仓边界、提交作者与推送凭据解耦、飞书 `strict-mode bot` 接入，以及源码构建 `link:` 安装和面板配置速览。
- [pi：极简可扩展编码 agent（harness / runtime 参考）](references/pi.md)：Mario Zechner 的 pi（`earendil-works/pi`，原 `badlogic/pi-mono`）——"primitives, not features" 的终端 agent。runtime 架构（agent loop、JSONL 会话**树** `id`/`parentId`、配置/指令发现只认 `AGENTS.md`/`CLAUDE.md` 走 **FS 根**、**无 `PI.md`**、信任≠沙箱）；五种调用形态 TUI/print/JSON/**RPC**（31 条命令）/**SDK** `createAgentSession`（OpenClaw 即嵌 SDK，核心无内置 Web）；`/login` 提供 OAuth 与 API key/token 两类鉴权，覆盖 Claude/Copilot/Kimi/Codex/OpenRouter/Radius/xAI 等 provider，两类凭据的计费 / 额度关系按 provider 分别说明；切模型 / 上下文 / effort / 自定义模型接入均见下条 `pi-custom-model.md`；扩展系统（jiti 加载、Bun `virtualModules` vs Node alias、**33 事件其中 15 可拦截/改写**、`ToolDefinition`、发布到 npm `pi-package` keyword + `pi.dev/packages` 画廊）、skill/prompt/theme（`name` 可选 `description` 必需、`{baseDir}` 已移除、跨 harness 复用 `~/.claude`/`~/.codex/skills`）；多 agent（🟨 `pi-orchestrator` / 🟦 subagent 示例扩展 spawn `pi --mode json` / ⬜ `pi-subagents`·`pi-dynamic-workflows` / tmux）；手机远控（🟧 `pi-telegram`、`pi-chat` + Gondolin 微 VM + 两套密钥系统、Termux `--ignore-scripts`、⬜ pocket-pi 走 `--mode rpc`）；含容器化三模式（Gondolin/Docker/OpenShell）与生态热门插件下载排行。全文 runtime 主体源码引用锚定 `earendil-works/pi@8479bd8`，Provider 鉴权补充复核到 v0.84.3。
- [给 pi 接自定义模型：配置 + 验证](references/pi-custom-model.md)：把任意 OpenAI/Anthropic 兼容端点接进 pi（`~/.pi/agent/models.json`，不走 `/login`）的一站式——provider/model 全字段与默认值、在 pi 里选/切模型（`Ctrl+L`/`--model`/scoped）、上下文长度与压缩（`contextWindow`/`compaction`/`PI_CACHE_RETENTION`）、**两入口 openai-completions ↔ anthropic-messages 对照**（`api` 选型、baseUrl 带不带 `/v1` 及 `…/v1/v1/messages` 404 坑、thinking 路径、cache/image/tool 字段差异）、effort/thinking **三层**（`reasoning` 能力声明 / `thinkingLevelMap` 档位 / `compat.thinkingFormat` 线格式方言 `deepseek`/`zai`/`qwen`…）、`cost` 每百万费率 + **缓存命中靠服务端 `usage` 自报**（openai `cached_tokens` / anthropic `cache_read/creation_input_tokens`）的计费机制、以及接入前的**端点真伪探针**（非法值探针辨校验层、`system_fingerprint` vs LiteLLM `provider_specific_fields` 指纹、枚举集合比对、随机多色图 / 工具闭环 / 缓存）；含 USTC LiteLLM 网关 2026-07 实测快照（别名↔后端路由、5 模型规格·图片·¥ 费率、图/工具/缓存/thinking 端到端、两协议各 5 模型最终配置、5 种之外别名）。每项标来源【pi 文档/源码 · 厂商 · 平台转贴 · 实测】、就近用 `>` 给出处、无脚注。
- [Hermes（NousResearch/hermes-agent）运行时](references/hermes.md)：Python CLI 的 coding agent 框架，把**多后端命令执行**与**常驻服务化**做进核心——systemd 常驻服务（`gateway` 消息平台 / `dashboard` Web UI、`HERMES_HOME` 决定身份与读写位置、systemd 不继承交互 shell PATH 的坑）、terminal backend（`local`/`ssh`/`docker`/`modal`/`daytona`/`singularity`，`config.yaml` vs `.env` 优先级、session 级隔离走 profile 而非环境变量、`SSH_AUTH_SOCK` 继承坑、编程调用 / 后台子会话的关键 flag）、provider 接入实测（MiniMax `minimax-cn` 的 base_url 坑、Gemini AI Studio OpenAI 兼容端点与 `AQ.` 前缀 key、`hermes auth` 重置速查）、以及自成一套的 skill 体系（`builtin`/`hub`/`local` 三种来源、`install`/`uninstall` 装前安全扫描 verdict、其余 `hermes skills` 子命令面、`external_dirs` 只读挂外部目录、无 walk-up 发现下按项目激活的近似解、跨 backend 的 symlink 处理差异、`--skills` 预加载与渐进式披露）。整份从 harness 视角写，源码引用锚定 `nousresearch/hermes-agent`。
- [Kimi Code CLI（Moonshot 官方编码 agent：runtime / 鉴权 / 额度 / 审批模式）](references/kimi.md)：MIT 开源 `MoonshotAI/kimi-code`（Node SEA 单文件、TUI 建在 pi-tui 上）。`~/.kimi-code` 数据目录与 `config.toml`（provider `managed:kimi-code` / models / services）；两套鉴权——Kimi Code 托管 **OAuth**（设备码 `auth.kimi.com`、token 存 `credentials/kimi-code.json`（0600、access ~15 分钟靠 refresh 续）、`oauth/kimi-code` 只是 proper-lockfile 并发锁**不是 token**、失效写 tombstone）vs **静态 API key** 直连 `api.kimi.com/coding/v1`（`type=kimi`、`0.27.0` 凭证优先级为 `api_key 字段 > [providers.<n>.env] 子表 > 报错`，`2.8.1+` 新增显式 `api_key_env`，未声明的变量及默认 `KIMI_API_KEY` 仍不自动认领；官方支持"分发 key"自建 provider，多 Key 与 Orca Chat 实测另见 [accounts-models.md](references/accounts-models.md#kimi-code)）；两个 base_url 别混（`KIMI_CODE_BASE_URL`→coding vs `KIMI_BASE_URL`→moonshot.ai，Coding key 走 "Kimi Platform (API key)" 档会被拒）；**额度 / 余额用 key 也能查**——`GET /coding/v1/usages`（认 `METHOD_API_KEY`，字段 `usage`/`limits`/`parallel`/`boosterWallet`；`/meta`、`/usage` 单数是 404 坑），但 **TUI 余额面板走 `ensureFresh` 的 OAuth token 且只认 `managed:` provider，静态 key 进不去面板**。审批模式：YOLO 自动批常规调用但敏感文件 / Plan 退出 / 提问仍停，Auto 全无人值守（含敏感文件、Plan 退出自动批、不提问）。源码锚定 tag `@0.27.0`（commit `5cc1949`）、标 🔬 为本机实测。
- [模型切换与上下文缓存](references/model-switch-caching.md)：对话中途换模型时 prompt caching 为何必然失效——缓存的是与模型架构强绑定的 KV Cache，`opusplan` 自动切换与手动 `/model` 切换代价相同；含 `opusplan` 下 Opus 被限为 200k 的推测、按 2026-04 定价快照推算的切换代价构成（切回旧模型最贵、输出差价补不回缓存惩罚），以及"质量分层而非省钱方案"的定位。
- [Codex 运行时笔记](references/codex.md)：app-server 的进程内和独立运行形态、`0.165.0` 原生 daemon 自动启动、启动环境与代理（含 [VS Code 扩展 app-server 代理](references/codex.md#vscode-codex-proxy)）、PID／systemd 托管边界、进程归属及升级；[SDK 与程序化调用](references/codex.md#programmatic-control)说明 Python／TypeScript SDK 与 app-server 的层次、最小调用、[工作目录、持久化与并发线程](references/codex.md#sdk-threads-and-cwd)、[原生子代理的配置与事件](references/codex.md#sdk-task-delegation)、[子线程关联与生命周期观测](references/codex.md#sdk-subagent-lifecycle)、[SDK 沙箱参数与配置继承](references/codex.md#sdk-sandbox-overrides)、现有登录态和多账号 `CODEX_HOME` 复用、[账号额度、重连事件与跨账号恢复](references/codex.md#sdk-fleet-backpressure)，以及旧官方 MCP server 的迁移；另含[Zellij Web 选中复制](references/codex.md#terminal-clipboard)（`alternate_screen` 与 `SSH_TTY`）、[桌面端 projectless 目录与提示词](references/codex.md#desktop-projectless)（原始函数、完整 prompt 和开源证据边界）、`/usage` 云端账号活动图、额度窗口及第三方客户端的统计边界，[上下文窗口、自动压缩与自定义压缩提示词对照实测](references/codex.md#context-compaction)，[配置层栈与项目级 `.codex` 发现](references/codex.md#config-layering)（git 根截断与守护进程逐会话现读）、协作模式、内置生图工具、[多账号目录与共享会话](references/codex.md#cc-switch-multi-account)（[原生目录直接初始化](references/codex.md#native-account-initialize)、cc-switch 初始化与迁移、[Herdr 与 Ovis 窗格会话绑定及 Hook 信任](references/codex.md#herdr-session-binding)、旧 provider 恢复、共享设置／历史与独立凭据边界），以及订阅登录凭据。任务委派与多账号编排策略见 `superagent` skill。
- [Codex 订阅生图接入](references/image-gen.md)：先区分生成、编辑和请求提交方式，再说明遮罩制作、接口支持及模型参数，独立对照代表项目的接入方式和验证范围；重点说明脚本直接调用 CPA、DSH 通过生图插件或 MCP 工具连接 CPA，含生成、编辑及遮罩请求示例、独立实例／Home 模式的并发行为，以及精简的结果处理和验收说明。
- [Antigravity CLI / Desktop / SDK（`agy`）](references/antigravity.md)：Google Antigravity 的终端 CLI、桌面版与独立 Python SDK。CLI（Go 闭源二进制，Windsurf / Codeium 代码栈沿袭）与 Desktop 共用后端引擎；鉴权存储在 `~/.gemini/antigravity-cli/antigravity-oauth-token` 单文件（含 refresh token，复制即恢复登录 🔬）、多进程覆盖竞争与退出时机、**双账号并行根治方案是利用二进制内置隐藏旗标 `--gemini_dir`（`main.init.1` 注册、被 `hideFlagsForExternal` 从 `--help` 隐藏）只重定向 `.gemini` 目录并配合 `DBUS_SESSION_BUS_ADDRESS` 屏蔽 keyring，严禁替换 `$HOME`（旧版替换 `$HOME` 会导致 `trash-put` 在假 `HOME` 下产生 55 GB 隐形影子回收站及 22 GB 重复 `.cache`，逐个补软链/`XDG_*` 只是治标）** 🔬；**权限体系两套独立**——工具权限预设（`toolPermission: always-proceed` / `proceed-in-sandbox` 等 + `action(target)` 规则与 `/permissions`）管 write/bash/web，执行模式（`agentMode` / `Shift+Tab`）管文件编辑 diff，full access 三键组合（另加 `allowNonWorkspaceAccess`）；**[配置、Rules 与 Skills 发现](references/antigravity.md#customization-discovery)**——`agy 1.5.17` 从实际实例的 `config/` 统一加载 `AGENTS.md`、可选的自定义 `GEMINI.md` 与 `rules/*.md`，多账号共享 `config` 即可同步整套规则；另含工作区遍历与 skills 优先级、`rules/*.md` 与 `rules.json` 的 `trigger` 校验、`@[label](path)` 先展开后按 24,000 字节单文件上限检查、常驻规则 20,000 token 聚合预算、以及 CLI／App 与 IDE 扩展的全局入口差异；**上下文压缩 ~256K 上限**由服务端 Unleash 实验档下发（默认 `max_token_limit 256000`，claude-1m 灰度 840K），CLI 无本地配置项，压缩与预截断两种丢弃机制及 AGENTS.md 缓解；Python SDK（`pip install google-antigravity`，自带 localharness）认证仅 GEMINI_API_KEY / Vertex / 任意 OpenAI 兼容端点三条路，**CLI 的 OAuth token 不可复用**（实测 ValueError 拦在 Python 层），14 内置工具与 CLI 同族，mock OpenAI 端点可无凭据端到端验证 agent loop 与工具执行；[会话数据与本地保留上限](references/antigravity.md#session-storage)（`transcript.jsonl` 的 token 字段、本地 `conversations/<id>.db` 自动淘汰与云端仅同步摘要边界、`agy -p` 独立 `--gemini_dir` 防冲刷，以及已淘汰会话的三类残余恢复）。
- [MiniMax Code CLI（mcode）](references/mcode.md)：`@minimax-ai/code`（内部代号 `mavis`）的[安装形态与 CLI 能力](references/mcode.md#cli-capabilities)、[鉴权存储与多进程行为](references/mcode.md#auth-storage)、[与 `mmx` 的 OAuth 登录态对照](references/mcode.md#mmx-oauth)、[多账号并行隔离](references/mcode.md#multi-account-isolation)、[账号身份与套餐额度接口](references/mcode.md#account-and-quota-api)及[会话数据与 Skills 发现](references/mcode.md#session-and-skills)。原生支持 **`MINIMAX_DATA_DIR`**（及 `MAVIS_DATA_DIR`）只重定向自身数据目录而不改 `$HOME`（底层残留的 `--profile` 未在公开 CLI 注册）；Token Plan OAuth（`auth/prod/<region>/mcode-public/auth.json`）的记录键绑定 `<dataDir>/auth` 绝对路径 SHA-256、Refresh Token Rotation 单次滚动刷新、以及 `mcode logout` 调用 `/oauth2/revoke` 吊销整条授权链的边界（迁移凭据后清空原目录须本地移走 `auth.json`/`auth-state.json` 而非执行 `logout`）；多账号共享历史会话时 `<dataDir>/v2` 与 `v2/migration` 的 `lstatSync` 防软链校验及 `v2/{sqlite,sessions,mcode,plugin-cache}` 子项软链方案。

## Claude Code / Codex 横向对照

语言覆盖与接口见 [SDK 横向对照](references/sdk.md#official-sdks)。Codex 的后台、控制接口与现有会话监控各有对应参考，按上面的入口读取。

- **Claude Code**：与 Copilot 一样闭源、minified 分发，行为靠逆向；会话存档在 `~/.claude/projects/*.jsonl`。
- **Codex**：`openai/codex` 真开源（Apache-2.0），优先引官方源码与发布文档，而非本地逆向；会话存档在 `~/.codex/sessions/`。
- 三家原生 worktree / 并行隔离支持的详细对照见 [worktree.md](references/worktree.md)。

## 边界

本 skill 负责 coding agent 的 runtime、CLI / SDK / JSON-RPC 接入及运行器如何控制会话和工作区。单项工具的接口、执行和授权契约归 `tool` skill；跨任务的委派、依赖、资源统筹和交付归 `superagent` skill；一般的本地软件运维归 `software` skill。

- **安装 / 分发的划分**：通用的"包管理器 / npm 壳包 + 平台二进制"打包模式属包管理器话题，在 `software` skill 的"npm 当跨平台二进制安装器：壳包 + 平台子包"章节；**三家 coding agent 具体怎么打包 / 安装 / 用什么工具链编**（Codex / Claude / Copilot 普查）在本 skill 的 [install.md](references/install.md)。
- **Hermes 的归属**：Hermes 是 coding agent runtime，它的常驻服务 / terminal backend / provider 接入 / skill 体系虽然看着像"本地软件运维"，但整体归本 skill（见上 References 的 hermes.md）；`software` 不再保留任何 Hermes 内容。

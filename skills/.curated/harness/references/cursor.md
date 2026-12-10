# Cursor Agent CLI（Cursor 官方编码 agent：runtime / 鉴权 / 额度）

> **harness skill 的 reference。** 面向要在终端或上层 runner 里驱动 Cursor Agent、核对它的登录与 Git 署名、排查资源发现边界，或只读查询 Cursor Pro 周期额度的工程师。覆盖分发形态、OAuth 与 CLI 配置、受限网络下的代理包装、无头参数与原生 worktree、模型档位、`GetCurrentPeriodUsage`，以及 [资源发现（指令、Skills、MCP 与 Hooks）](#discovery)。
>
> 命令面以 `2026.11.17-f532c45` 的 `--help` 为记录版本，并在 `2026.11.19-f005e9d` 上复核同一份帮助文本；[资源发现](#discovery)基于 Linux x86-64 的 **`2026.12.02-8b70b6c`** 分发包、原装 CLI 与隔离组件探针核实。标 🔬 的是本机实测。帮助文案的用法行写作 `agent`，磁盘上的可执行文件名仍是 `cursor-agent`。

## <a id="distribution"></a>二进制与分发

`~/.local/bin/cursor-agent` 是符号链接，指向 `~/.local/share/cursor-agent/versions/<ver>/cursor-agent`。版本目录随 `agent update` 更换，调用方不要把某一版的绝对路径写死。

该路径上的 `cursor-agent` 是 bash 启动器。它解析自身真实目录后，用同目录自带的 `node` 执行同目录的 `index.js`：

```bash
exec -a "$0" "$NODE_BIN" $NODE_FLAGS "$SCRIPT_DIR/index.js" "$@"
```

启动器要求这套 Node 能接受 `--disable-sigusr1`；两份已安装版本目录里的 `node --version` 都是 `v24.22.1` 🔬。因此分发形态是「版本目录里的 Node 运行时 + JS bundle」，外加同目录的原生插件（`.node`）。

## <a id="auth-and-config"></a>鉴权与配置存储

OAuth 的 access token 与 refresh token 落在 `~/.config/cursor/auth.json`，文件权限 `0600`，JSON 字段名为 `accessToken` 与 `refreshToken` 🔬。复制这个文件即可在另一台机器恢复同一登录；它等同于账号凭据，权限保持 `0600`，内容不进入日志、文档或提交。

CLI / agent 偏好在 `~/.cursor/cli-config.json`。单次调用可以用 `--api-key <key>` 或环境变量 `CURSOR_API_KEY` 覆盖文件里的登录态。默认 API 端点是 `https://api2.cursor.sh`，可用 `--endpoint` 或 `CURSOR_API_ENDPOINT` 改写。流式 agent 后端写在这份配置的服务端缓存里，本机读到的地址是 `https://agentn.global.api5.cursor.sh` 🔬。

提交与 PR 的自动署名由同一份 CLI 配置控制。要抑制 harness 自己追加的 agent trailer，保持：

```json
"attribution": {
  "attributeCommitsToAgent": false,
  "attributePRsToAgent": false
}
```

`attributeCommitsToAgent` 管 commit，`attributePRsToAgent` 管 PR。两项都为 `false` 时，CLI 不自动写入这类 trailer 🔬。仓库若另有 Git hook 剥离 trailer，那是第二道闸，不能代替这里的开关。

## <a id="proxy-wrapper"></a>代理与交互包装

交互终端可通过函数补充 `cursor-agent` 的启动环境。在已有变量为空时才载入相应的机构网络配置，再执行真实的 `cursor-agent`。调试跟踪若打印 argv，把 `--api-key` 的下一个参数以及 `--api-key=<value>` 换成占位符，避免密钥进 trace。

非交互子进程不读取交互式 `~/.bashrc`，因此其他 harness 拉起 `cursor-agent` 时带不上这个函数。那些调用要在子进程环境里直接导出 `http_proxy` 与 `https_proxy`。

## <a id="headless-and-worktrees"></a>无头调用与 worktree

`-p` / `--print` 把回复打到 stdout，供脚本和非交互使用。这条路径**默认拥有全部工具，包括写文件和 shell**。只读规划用 `--mode plan`（`--plan` 是同一模式的短旗标）；只读问答用 `--mode ask`。这两个模式不再改工作区。

无人值守执行同时加上：

- `--trust`：不再询问是否信任当前工作区。
- `--yolo`：等价于 `-f` / `--force`，自动放行命令，显式拒绝规则仍然生效。

`--output-format` 只在 `--print` 下生效，取 `text`、`json` 或 `stream-json`。`--stream-partial-output` 再要求格式为 `stream-json`，按文本增量往外吐。

会话先用 `create-chat` 拿到 chat id，再用 `--resume <chatId>` 接回去。工作区用 `--workspace <dir>` 指定目录或已保存的工作区名；`--add-dir <dir>` 可重复，用来加额外根目录。

原生 worktree 旗标是 `-w` / `--worktree [name]`。省略名字时 CLI 自己生成。目录落在 `~/.cursor/worktrees/<repo>/<name>`。`--worktree-base <branch>` 指定基线，默认当前 HEAD。仓库可以在 `.cursor/worktrees.json` 里放 setup 脚本；`--skip-worktree-setup` 跳过它们。

> 与 [worktree.md](worktree.md) 里三家宿主的差别：Claude Code 的 `--worktree` 建在仓库内 `.claude/worktrees/<value>/`，默认基线是 `origin/HEAD`。Cursor 的工作树在家目录下按仓库名分目录，默认基线是当前 HEAD。Codex 与 Copilot CLI 没有同等的原生建树旗标。

## <a id="model-selection"></a>模型与推理档位

`cursor-agent models` 与 `--list-models` 列出当前账号可用的模型 id。选用方式有两种：

- **扁平 id**：档位直接写进名字。例如 `grok-4.7-xhigh` 与 `grok-4.7-xhigh-fast`，以及 `muse-wonder-1.0-max`、`claude-opus-5-5-max`、`gemini-4-neon-xhigh`。带 `-fast` 的是另一条独立 id。
- **方括号参数**：`--model '<family>[context=...,effort=...,fast=false]'`。帮助文本给出的例子是 `--model 'claude-opus-4-8[context=1m,effort=high,fast=false]'`。整段用引号包住，避免 shell 拆开方括号。

`--list-models` 末尾也会重复这条方括号语法 🔬（`2026.11.19-f005e9d`）。

## <a id="period-usage"></a>周期额度接口

Cursor Pro 的当前账期用 Dashboard RPC 只读查询，不需要打开网页：

```sh
token=$(python3 -c 'import json, pathlib; print(json.loads((pathlib.Path.home()/".config/cursor/auth.json").read_text())["accessToken"])')
curl -sS -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
  -d '{}' \
  https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage
```

`Authorization` 使用 `auth.json` 里的 access token。请求体是空对象 `{}`。把 token 留在变量里，不写入命令回显、文档或提交 🔬。

与两个额度池直接对应的字段：

| 字段 | 池 | 读法 |
|---|---|---|
| `planUsage.autoPercentUsed` | **Cursor Models** | 成员名单以响应里的 `autoBucketModels` 为准 |
| `planUsage.apiPercentUsed` | **Other Models** | 不在 `autoBucketModels` 里的模型走这个百分比 |
| `planUsage.totalPercentUsed` | 两池合计 | 两个池仍各看各的百分比 |
| `billingCycleStart` / `billingCycleEnd` | 账期 | 纪元毫秒；JSON 里可能是字符串 |
| `planUsage.includedSpend` / `bonusSpend` / `limit` | 花费与包含额度 | 与百分比一起返回；`bonusSpend` 是套餐包含量之外、提供方另给的用量 |

2026-11-21 本机响应里，`autoBucketModels` 共 48 个 id，家族为 `default`、`composer-*`、`grok-4.5*`、`grok-4.6*`、`grok-4.7*`（含 `grok-4.7-xhigh` 与对应 `-fast`）、`cursor-grok-*`、`vega*`。同一次 `--list-models` 里的 `muse-wonder-1.0-*`、`claude-*`、`gemini-*`、`gpt-*` 不在这份名单中，因此算在 **Other Models**（`apiPercentUsed`）里。名单以当次响应为准，换账期或换计划后要重读 `autoBucketModels`。

> 百分比相对回合结束有延迟。本机观测是回合完成后大约 3–10 秒，`planUsage` 才计入这一轮；刚结束就读，会把尚未入账的消耗看成还没发生。

## <a id="discovery"></a>资源发现（指令、Skills、MCP 与 Hooks）

本节核查对象为 Linux x86-64 **Cursor Agent CLI `2026.12.02-8b70b6c`**，综合原装 CLI 隔离运行、分发包内组件直接探针（绕过登录与远端模型，执行同包解析器与合并器）以及 2026-12-11 官方文档快照。四种资源对主工作目录（`--workspace` / `cwd`）、`--add-dir` 与 Git 顶层根的处理各不相同，排查时先分清作用域再定位文件。

| 资源 | 扫描与合并范围 | 常见误区与边界 |
| --- | --- | --- |
| 指令与规则 | 从主工作目录向上遍历至**文件系统根**（越过 Git 根），读各层 `AGENTS.md`、`.cursor/rules/**/*.mdc`、`CLAUDE.md`、`CLAUDE.local.md`；处于 Git 仓库时再从主工作目录向下索引嵌套规则。旧 `.cursorrules` 仅取 Git 顶层（非 Git 取主工作目录）。 | 规则服务只认主工作目录，忽略 `--add-dir`。`~/.agents/AGENTS.md`、`~/.cursor/AGENTS.md`、`~/.claude/CLAUDE.md` 均**不是**独立用户级 CLI 入口；仅当项目位于 `$HOME` 内时，祖先遍历才会顺带读到 `~/AGENTS.md` 与 `~/.cursor/rules/*.mdc`。 |
| Skills（模型目录） | 遍历全部工作区根（`--workspace` 与可重复 `--add-dir`）和 `$HOME` 下的 `.cursor/skills`、`.claude/skills`、`.codex/skills`、`.grok/skills`、`.agents/skills`，外加 `~/.cursor/skills-cursor` 与已启用插件；Git 仓库内同时从各工作区根向下索引嵌套技能。 | **不向祖先目录回溯**：从 `repo/src` 启动不会发现 `repo/.cursor/skills` 或 `repo/.agents/skills`。直属技能根最大递归深度为 **10**，跳过隐藏目录及 `node_modules`/`__pycache__`/`dist`/`build`。 |
| Skills（`/skill-name`） | 由独立加载器按插件 → 内置 → 工作区根 → 用户根顺序装载，按 slash ID 后写覆盖前写。 | 从仓库根启动时**不包含**子目录嵌套技能（如 `sub/.cursor/skills`）；项目技能根内指向工作区外的目录软链会被 containment 检查拦截，用户级 `~/.cursor/skills` 外链可放行。 |
| MCP | 仅配对 `~/.cursor/mcp.json` 与单个主项目根（`gitTopLevel(cwd) ?? cwd`）的 `.cursor/mcp.json`，普通会话另接入插件/团队等来源。 | 不逐层遍历父目录，也不合并 `--add-dir`；项目同名 server **整项替换**用户配置（不混入用户 headers）。详见 [Cursor MCP 配置](mcp.md#cursor-config-discovery)。 |
| Hooks | 仅取单个主项目根（`gitTopLevel(primary) ?? primary`），合并 `/etc/cursor/hooks.json`（Linux）、`~/.cursor/hooks.json`、`<project>/.cursor/hooks.json`，以及 `~/.claude/settings.json`、`<project>/.claude/settings.json`、`<project>/.claude/settings.local.json`，另合入团队与插件来源。 | 不做父目录回溯也不枚举 `--add-dir`；项目 Hook 配置文件若包含符号链接会被直接拒绝。同事件下项目与用户原生 Cursor hooks 均保留并并发执行。 |

### 作用域与工作区参数

- `--workspace <path-or-name>` 决定主工作目录，重复 `--add-dir <dir>` 向工作区列表追加额外根目录；本地规则、MCP 与 Hooks 只使用主工作目录（或其所属 Git 顶层），Skills 则遍历全部工作区根。
- 原生 `--worktree` 会将工作区列表收束为新 worktree 单根；ACP 路径则以其当前目录建立单根规则与技能服务（未接普通 CLI 的插件技能装配）。
- 插件来源可通过 `--plugin-dir` 或 `workspaceOpen` hook 返回的绝对 `pluginPaths` 注入，重载后同步更新插件技能、命令、Hooks 与 MCP。

### 规则分类、去重与 `.cursorignore`

- `.mdc` 规则按 frontmatter 分为四类：`alwaysApply: true` → `global`、`globs` → `fileGlobbed`、非空 `description` → `agentFetched`、全缺省 → `manuallyAttached`；`AGENTS.md` / `CLAUDE.md` / `CLAUDE.local.md` 在本地目录中归为 `global`（未见 `AGENTS.override.md` 支持）。
- 祖先/后代或同目录内内容去首尾空白后相同的 Markdown 指令会去重，优先保留浅层，同深同目录优先 `AGENTS.md`；不同目录的同 basename `.mdc` 保持独立。
- `.cursorignore` 并非全通道统一过滤器：夹具中写入 `ignored/` 后，该目录下的 `AGENTS.md` 被跳过，但同目录嵌套 `.cursor/rules/*.mdc` 与技能仍出现在本地发现结果中。

### Skills 去重、门控、预算与刷新

- **模型目录 vs slash 菜单两套冲突语义**：
  - **模型目录**：先按 `SKILL.md` 的 realpath 去重（直接根先于嵌套），再在同一作用域内折叠五套配置目录（同一工作区内 `.cursor/skills` 胜出，压过 `.claude`/`.codex`/`.grok`/`.agents`）；但工作区、`--add-dir`、嵌套子项目与 `$HOME` 的独立同名技能会**并存**在目录中。模型标识取文件夹名，不能仅靠改 frontmatter `name` 消除同名冲突。
  - **slash 菜单（`/skill-name`）**：先按 realpath 去重，再按加载顺序后写覆盖前写，独立同名冲突时用户 `.agents/skills` 会覆盖用户 `.cursor/skills` 及项目同名项；同一技能根下的嵌套目录名拼连为 `<dir>-<name>`。
- **frontmatter 门控差异**：
  - 普通磁盘技能：`disable-model-invocation: true`（须为 YAML 布尔值，带引号的 `"true"` 无效）从模型本地可见性隐藏但保留 slash 入口，且允许空描述；`user-invocable: false`（含等价字符串）隐藏 slash 但保留模型目录；无描述的常规技能报错 `Description is required`。`alwaysApply: true` 会将技能转归兼容全局规则类并移出普通技能列表，但本构建普通 CLI 的规则服务未接入该兼容列表，不能假定自动注入。
  - 插件技能：实测 `user-invocable: false` 可隐藏 slash（但插件模型条目未复制该字段），共享可见性辅助函数对带插件身份的 `disableModelInvocation` 条目仍返回 `true`，排查插件技能时与普通磁盘技能分开核对。
- **描述截断与刷新**：客户端序列化模型目录时通常只发元数据不带正文，单条描述按 **1536 个 UTF-16 code units** 截断（不劈裂代理对；校验提示规范上限仍为 1024 字符，正文约 5000 tokens 建议按长度 ÷ 4 估算）。普通 CLI 装配给本地规则与技能服务传入 `undefined` watcher，新增或修改文件不会自动热刷新，需显式重载或重启会话。

### Hooks 合并与执行

- `loadProjectHooks: false` 会同时跳过项目 `.cursor/hooks.json` 与 `.claude/settings*.json`，仅保留用户层（普通 CLI 默认开启）。
- 兼容层会将 Claude `UserPromptSubmit`（`matcher: ""`）映射到 `beforeSubmitPrompt` 并去重映射进来的重复命令；原生 Cursor 项目与用户层的同名事件命令均保留。执行器依次收集企业、团队、项目、用户、运行时、Claude 各层及插件 hooks 后并发运行并按事件合并结果（收集序不等于同名覆盖或串行序）。

> **品牌与文档迁移说明（2026-11-30 起）**：官方将 Desktop 与 Grok Build Terminal UI 归于同一品牌，既有 `agent` / `cursor-agent` 调用继续有效；2026-12-11 实测 `cursor.com/docs/skills.md`、`/docs/cli/mcp.md` 等旧文档入口均 `HTTP 308` 跳转至 `docs.grok.com/build/...`，查阅时注意区分新版 Grok Build Terminal UI 与既有 `cursor-agent` CLI 构建。[Cursor 2.4 Skills](https://cursor.com/changelog/2-4#skills) · [CLI 2026-01-08 发布说明](https://cursor.com/changelog/cli-jan-08-2026) · [官方迁移公告](https://forum.cursor.com/t/cursor-is-now-grok-build/179623)
>
> **未验证边界**：真实远端后端的 prompt 总预算与按模型裁剪、跨目录 `global` / 嵌套规则在真实模型回合中的实际触发、团队下发与插件后台策略、workspace trust 对 Hooks 执行的具体门控，以及真实交互 TUI 编辑文件后的自动重建行为，均未在本轮离线组件探针中验证。

# 长期启用配置

## <a id="host-entry"></a>规则文件定位

日常对话中，我依靠当前会话已经加载的可见角色声明（或 owner 当轮的口头指定）判断自己是否处于 Superagent 前台模式，无需在普通回合里额外读磁盘配置。只有当 owner 明确要求“以后默认按 Superagent 工作”、迁移旧规则、核查磁盘配置或取消常驻设置时，才定位目标工具实际加载的规则文件。

按运行环境区分写入落点与作用范围：

- **Orca Bot**：常驻角色与协作约定写入该 Bot 主目录的 `SOUL.md`，并在开头写明 owner 授权覆盖的对话范围（如主对话 Home Chat，或按实际运行上下文识别的指定 Side Chat）。Bot 主目录下的 `AGENTS.md`、`CLAUDE.md` 与 `bot.json` 由 Orca 自动生成并在检测到差异时覆写（见 [Orca Bot Home 生成文件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-home.ts#L149-L175)），不用于存放自定义常驻规则；`MEMORY.md` 则按笔记而非行为指令注入前言（见 [Orca Bot 前言组装](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L139-L155)），用于记录事实索引与常用词汇入口（见 [Bot 词汇表维护](orca.md#bot-glossary)）。
- **非 Bot 对话工具**（如 Antigravity、Copilot CLI、Claude Code、DSH 等）：动手前先按 `manage-skills` skill 的全局指令安装流程和 `harness` skill 的跨宿主发现对照，确认目标宿主是否已配置好主指令 `AGENTS.md` 与本机补充 `~/.agents/AGENTS.local.md` 的原生双入口注入。推荐直接将非 Bot 的长期启用块与本机模型白名单统一写入全局 `~/.agents/AGENTS.local.md`——凡是按上述规范配齐多文件全局注入的表达型宿主，开新对话即默认进入 Superagent 前台，无需为每个客户端分别维护一份重复规则；仅支持单全局主入口的宿主（如 Codex）本就不会原生自动注入多份全局文档，且其本身定位为工程后端而非表达型前台，天然与前台角色隔离（仅需为单一宿主隔离或按需启用时，再改放该宿主专属补充文件如 `GEMINI.md`）。不写入跨仓库共享的公开 `AGENTS.md`，以免公开仓库协作者或未授权环境被套上前台限制。

落笔前同步确认规则中引用的已安装 `superagent/SKILL.md` 路径在目标环境中确实可读；每台主机的**模型白名单与路由顺序**选定单一入口维护（推荐随非 Bot 长期启用块放在全局 `~/.agents/AGENTS.local.md`，或按主机专属布局放在 `GEMINI.md` / Bot `SOUL.md` 的标记块之外，见 [本机模型白名单模板](#model-whitelist-template)），不在多处重复维护。

## <a id="first-setup"></a>首次启用写入

确认 owner 有明确的长期启用意图后再修改规则文件；若授权范围存在实质歧义（例如仅对某个项目或某个 Bot 生效，还是全局主对话通用），本轮先按单次会话模式配合工作，并向 owner 确认一次要持久化的具体范围。

写入时使用固定、成对且独占一行的边界标记 `<!-- superagent:begin -->` 与 `<!-- superagent:end -->` 包裹整段配置，中间直接原样展开 [前台核心约定](../SKILL.md#prompt-snippet) 的五条准则与引导尾句（下方两处模板用占位提示指向该唯一正文来源，实际写入目标文件时须完整粘贴正文，不保留占位语），只按环境补上对应的范围开头句与 Orca 专属末尾补句。若目标文件中已存在标记完整、范围与最新正文一致的配置块，直接保留原样，不重复插入。

**Orca Bot（写入对应 Bot 的 `SOUL.md`）**：

```markdown
<!-- superagent:begin -->
在 owner 授权的 Bot 前台对话中，我按以下 Superagent 约定工作：

（此处原样粘贴 SKILL.md#prompt-snippet 的五条准则与引导尾句）

覆盖 Orca 默认 ## Rules 的两处限制：① 派发 worker 时按任务强项选合适的模型，不局限于当前 Bot 同款 Agent，且允许为核对状态与验收结果做只读查看（如 ls、git status、git log 和读交付文件）；② 默认规则里的“问题和小查询直接回答”，以“是否已与 owner 对齐、依据是否已在手头”为准——已对齐的共识、任务状态和解释后台已有报告直接回答，需要查新依据或重新做方案设计的一律派给后台。

owner 在聊天或 Item 卡片内答复一次即可。每轮回复前核对当前对话的待答提示与本轮涉及的卡片。遇到派工、答复、回执、跨卡承接或结单时，由卡片所属前台按 `superagent/references/orca.md` 当轮同步卡片并读回。状态或题行需要更新时，用带版本的 `set` 同步，并在同一命令里记录决定来源。长会话复查和交接时巡检本 Bot 的开放卡片，巡检只读并把需要处理的差异交回所属前台。
<!-- superagent:end -->
```

> 上述 Orca 专属末尾补句对应两类平台机制：
> - 前半段覆盖 Orca 默认注入到 Bot 前言 `## Rules` 中的两条原生约束（见 [Orca 默认 Bot Rules](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L77-L89)）：第一条 `Unless SOUL.md says otherwise, hand code work to a worker instead of doing it yourself... without looking at its files yourself (not even ls or git log), start a worker on your own agent...` 预留了 `SOUL.md` 例外入口，补句据此显式放行跨模型选配 worker 与验收所需的轻量只读查看；第二条 `Answer questions and small lookups yourself; don't start a worker for them.` 则被严格收敛在已对齐共识、当前状态与解释既有报告之内，防止缺少一手依据时凭猜测作答。
> - 后半段明确 Item 的前台责任与巡检范围。普通聊天答复由卡片所属前台写回，单独执行 `comment` 只追加评论。回合内的待答清单只覆盖当前对话，跨对话复查使用本 Bot 的列表。 [Item 的决定、承接与结单](orca.md#item-lifecycle) · [Item 状态巡检](orca.md#item-monitoring)

**非 Bot 工具（推荐写入全局 `~/.agents/AGENTS.local.md`，按 `manage-skills` 与 `harness` 配齐多文件全局注入后即对支持多全局指令的宿主默认生效；仅针对单一宿主隔离时可改放 `GEMINI.md` 等专属入口）**：

仅保留非 Bot 范围开头句并展开同一份核心准则正文，不附 Orca 专属补句（纯个人非 Bot 规则中可将 `owner` 直接写作“用户”；即使单入口后台助手按需读到 `AGENTS.local.md`，开头句也会明确排除被派出的后台任务）：

```markdown
<!-- superagent:begin -->
仅在和用户直接交流的主对话中，我作为 Superagent 前台按以下约定工作（被派出去干具体活的后台助手或一次性命令，照常直接完成任务，不再套用这套前台规则）：

（此处原样粘贴 SKILL.md#prompt-snippet 的五条准则与引导尾句）
<!-- superagent:end -->
```

写入后立即读回目标文件，比对起止标记和其他条文。落盘与会话加载分开验证。若工具只在会话启动时读取规则，开新会话核实。Orca Bot 的运行中结构化对话可在后续回合接收 `SOUL.md` 变更。当轮继续沿用 owner 对该会话的授权。 [Orca 会话规则的变更投递](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-turn-context.ts#L181-L204)

## <a id="model-whitelist-template"></a>本机模型白名单模板

每台主机或每个 Orca Bot 的模型白名单按实际注入布局选定单一落点维护（例如前台专属注入文件 `GEMINI.md` / Bot `SOUL.md` 的 `<!-- superagent:end -->` 标记块之外，或本机补充 `AGENTS.local.md`），避免同一主机在多个规则文件里重复维护。

白名单采用固定三段结构，按当前机器实际已验证的入口逐项写实：

```markdown
## Agent 模型白名单与选型

- **允许默认自动派发（白名单）**：
  - **文稿表达与视觉**：列出本机首选的 `(Agent, Model, Effort)`；如存在已授权的显式回退链，写明触发条件与优先级顺序。
  - **工程主线与一手核查**：列出本机首选与次选的 `(Agent, Model, Effort)`、启动时必须显式传入的参数，以及该主机特有的环境边界（如非交互 SSH 钥匙串限制或进程账号目录核验要求）。
  - **明确边界的大工作量实现**（若本机有获准池）：列出显式声明为可互换的同质账号池与配额核对入口；无获准池则省略该项。
- **退出自动路由（禁止静默启用）**：
  - **仅用户当轮点名启用**：列出已就绪但默认不自动派发的模型、本地入口与跨机调用通道。
  - **停用**：列出未登录、凭据缺失或已停用的客户端，明确禁止自动派发。
- **缺省停派**：白名单外入口、目录不匹配或额度耗尽（且不在上述显式回退链内）时直接停派并向用户说明，不做跨型号、跨客户端或跨机自动替代。
```

> 更新标记块内的通用准则时，此章节位于 `<!-- superagent:end -->` 之外，保持原样保留、按需独立修订；具体槽位定义与红线见 [白名单槽位与路由边界](model-selection.md#host-subagents)。

## <a id="legacy-rules"></a>旧规则迁移

修改选定的规则文件前先通读全文，仅整理当前已获授权范围内的历史等价前台片段，不擅自扫描或改动本机其他未授权工具的配置目录。

若发现文件内已有早期手写的无标记 Superagent 段落、只剩半边标记、存在多份重复块，或旧条文与新模板在权限边界上冲突，先梳理现有段落的实际效力与保护对象：将旧的纯前台协作套话合并替换为单一标准标记块，保留其中属于本机账号、路径、业务特例或其他独立主题的规则；遇到实质性的权限或范围分歧时，向 owner 列明差异并确认保留口径后再落笔，避免新旧两套规则在上下文中叠加打架。若同一对话范围同时受多份注入文件影响，一并核对是否存在跨文件重复注入。

## <a id="update-or-disable"></a>更新或撤销

当 [前台核心约定](../SKILL.md#prompt-snippet) 或本篇的环境专属补句迭代后，需要同步升级已部署的 Bot `SOUL.md` 或个人私有规则文件（或停用某处常驻前台）时，不在普通业务回合里顺手静默改配置，也不全盘扫描未获授权的其他 Bot 与工具目录，统一在获准维护的会话中按三步执行：

1. **按授权定位真实规则文件**：只操作 owner 明确纳入本次维护范围的 Bot `SOUL.md` 或私有规则入口；遇到软链时先解析实际落盘路径，并同步核查同一对话范围是否还受其他早期全局规则文件叠加影响。
2. **比对标记块差异并保留专属定制**：读取目标文件全文，将现有 `<!-- superagent:begin -->` … `<!-- superagent:end -->` 标记块与最新 [前台核心约定](../SKILL.md#prompt-snippet) 及对应环境补句逐段比对（若遇到早期手写无标记的短规则入口，先按 [旧规则迁移](#legacy-rules) 核清启用范围与授权口径）。仅更新标记块内有实质变化的通用准则与环境补句，**完整保留该 Bot 或工具自定义的启用范围开头句**（例如点名的特定前台 Side Chat），以及标记块外部的业务定位、专属账号路由、开工前置条件等条文；内容已一致的文件跳过不改。
3. **写后读回并分开核验会话生效**：写入或整块移除标记后立即读回全文，确认起止标记成对、展开后的共用正文完整且标记外条文原封未动。把“磁盘落盘正确”与“运行中会话已加载”分开核验：Orca Bot 已在跑的结构化对话会在后续回合识别 `SOUL.md` 变更并注入更新提示，新对话在启动时读取；启动时冻结规则的工具则须新开对话才会加载新版本。

撤销长期前台角色时，同步对照任务台账盘点仍在运行的后台会话、待处理的外部事件监听器与可选的限权门禁（参考[跨轮状态持久化](design-patterns.md#role-and-state-recovery)）：明确移交或收束归属关系，避免角色撤除后留下无人接管的在途任务；已经派出的后台任务是继续跑完还是立即停止，仍按 owner 的明确指示逐一处理。

# 同类系统设计参考

## <a id="source-patterns"></a>单入口注意力范式

本篇整理 Superagent 架构设计所参考的产品样本与开源实现机制，说明各自成立的技术前提与适用边界。在 Orca 等已原生提供持久会话、托管 worker、结构化回执与自动化的环境中，日常协作直接使用平台原语即可（见 [Orca 编排指南](orca.md)）；当需要为其他命令行环境自建外层持久状态库、外部事件路由器或确定性写入门禁时，按本篇的机制对照补齐底座。

从交互形态看，Grok Bot（由 Chief of Staff 统筹多领域专职 Bot 并行作业，见 [Introducing Grok Bot](https://grok.com/news/introducing-grok-bot)，2026-08-11；[Grok Bot 1.0](https://grok.com/news/grok-bot-1-0)，2026-11-11）与 OpenAI dots（在同一持久入口下委托多项目工作，同时覆盖个人端日常入口与组织级 specialist 试点，见 [Introducing dots](https://openai.com/index/introducing-dots/)，2026-09-29 发布，2026-12-06 核阅）共同体现了面向注意力保护的单入口协作范式：owner 始终面对同一个主对话入口，耗时执行在后台并行推进，只有遇到关键取舍或成果就绪时才回到主对话打断注意力。

> 产品公告主要展示交互体验。本地实现还需分别核实进程生命周期、沙箱权限和通知通道，状态存储、压缩及投递机制需另找具体实现依据。OpenAI 的暂停说明指出，独立启动的 Work、Codex 或定时任务在主入口暂停后仍可能继续运行（2026-12-06 核阅）。转发补充背景或暂停任务时，应逐一送达真正执行的会话。 [Getting started with your dot](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) · [进度跟进流程](../SKILL.md#ownership-and-notices)

在开源工程侧，dsh-superagent 研究原型提供了[项目定位说明](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/README.md#L3-L9)、[前台原始请求路由](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/prompts/dispatch.md#L31-L51)、[前台等待上限](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/sessions.ts#L63-L85)与[角色工具裁剪范围](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/sessions.ts#L263-L313)（该原型的前台仍直接挂载 shell 工具；本 skill 则在此基础上进一步收紧了前台禁写边界与跨模型能力分工）。下表将长线多任务协作的四类典型痛点、开源实现参考与外层控制器的落地做法对应起来：

| 协作痛点 | 公开实现参考 | 外层控制器的落地做法 |
| --- | --- | --- |
| 上下文压缩或重连后丢失前台身份、遗漏在途任务 | dsh-superagent 的 SQLite 持久状态与动态角色提示；Letta 的独立状态块与提示词编译 | 将角色登记、任务归属和待处理回执保存在会话历史之外的独立存储中，每轮调用前按需注入短状态摘要，见[跨轮状态持久化](#role-and-state-recovery) |
| 外部平台新评论无人感知，高频定时唤醒又空耗额度 | dsh-superagent 的 ETag / 时间窗 / 指纹过滤及 `relay`、`notice` 分流；OpenHands automation 的 `wake_agent` 与投递去重 | 用无模型脚本在外部比对评论 ID、更新时间与正文哈希并过滤自身回帖，无实质变化保持静默，有待办事件才唤醒前台，见[外部事件分流唤醒](#external-events) |
| 前台顺手越界改业务文件，粗暴限权又误伤后台助手 | Claude Agent SDK 的 `session_id` / `agent_id` 身份区分与 `PreToolUse` 拒绝协议；DSH 的工具管线前置作用域检查 | 按可信前台会话与子代理身份精确拦截越界写入，放行后台 worker 的授权读写，并统一覆盖 shell / MCP 等可变通道，见[前置工具写入门禁](#foreground-gates) |
| 后台任务已跑完，但共享总账或下游放行漏更 | dsh-superagent `effects` 的持久化副作用队列与成功后核销 | 里程碑回执先入“待同步”队列，更新总账并回读一致后才核销放行，辅以有界 `Stop` Hook 补漏，见[前置工具写入门禁](#foreground-gates) |

## <a id="role-and-state-recovery"></a>跨轮状态持久化

临时口头指定的“当前会话作为协作前台”以及运行期读取过的技能正文保存在普通对话历史中，经历上下文自动压缩、跨日运行、进程重启或会话交接后可能被摘要稀释；同时部分命令行工具仅在会话启动时读取并冻结初始规则快照，运行期间磁盘规则的后续修改不会自动进入当前会话。

当运行环境已有原生持久化设施（如 Orca 的 `SOUL.md`、`MEMORY.md`、Bot Items 与编排数据库，核验路径见 [批量回执处理](orca.md#structured-mail-delivery)）时直接复用，无需另建一套冗余注册表。在自建长线控制器或缺乏原生状态库的轻量环境中，可在受控任务目录维护一份结构化状态文件，持久记录以下五类信息：

| 状态维度 | 需持久记录的内容 |
| --- | --- |
| 前台身份 | 精确会话 ID、启用角色来源（常驻规则或 owner 当轮指定）、当前启用或已撤销状态 |
| 任务归属 | 原始请求与已确认范围、目标负责人、工作区路径、后台执行会话 ID、父子链路与回传入口 |
| 当前进展 | 正在推进的事项、当前等待对象、owner 已拍板决定、待决问题、暂停范围与有效授权边界 |
| 待处理事件 | 已接收但尚未消化的外部平台评论、后台原始工程回执、待同步入账的变更及对应证据路径 |
| 监听与控制 | 外部事件游标、监听进程或订阅标识、最近成功采样时间、有效投递目标、控制者标识与状态版本 |

角色的启用、变更与撤销由核实过 owner 指令的受控入口统一写入，前台仅通过受控接口刷新任务进展。每次恢复运行、跨阶段切换或发起新派工前，先将模型记忆与外部真实台账、原始回执及磁盘交付报告核对，防止重复派发；跨会话接力或分支派生（fork）时显式移交绑定关系，撤销角色时同步清理登记状态与配套门禁。运行态中清晰区分“等待 owner 拍板”“等待后台执行”“等待外部系统”“待同步台账”与“已交付”，处于等待 owner 拍板状态时正常结束回合。

> 架构源码参考：dsh-superagent 的[持久领域状态](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/store.ts#L62-L91)与[动态角色上下文组装](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/sessions.ts#L232-L247)展示了从 SQLite 状态库动态拼装角色提示词的做法；Letta 的[状态块定义](https://github.com/letta-ai/letta/blob/0.16.8/letta/schemas/memory.py#L68-L80)与[提示词编译分支](https://github.com/letta-ai/letta/blob/0.16.8/letta/schemas/memory.py#L688-L732)提供了独立状态块重建思路，但该实现按 Agent 类型选择渲染路径，落地时仍须实测实际进入模型上下文的内容，且外部事件监听需另行接入（底层上下文与压缩机制见 `harness` skill）。

## <a id="external-events"></a>外部事件分流唤醒

后台执行者的完成回执与外部协作平台动态（如看板字段变化、Issue 评论、PR 评审、CI 状态与合并结果）属于不同信号源。设计外部事件接入层时，按运行周期、事件频率、离线恢复需求与推理成本在四类方式间取舍（GitHub 场景的具体端点与脚本用法见 [事件监听方案](github.md#github-events)）：

| 接入方式 | 外部程序前置处理 | 触发模型推理的时机 | 适用场景与边界 |
| --- | --- | --- | --- |
| 后台变化检测脚本 | 轮询已登记资源，比对游标、ETag 或内容指纹，过滤无关动态与自身回帖 | 检测到待处理的新增或编辑事件，或连续失联需上报异常时 | 适合活跃目标较少、允许轮询间隔延迟的场景；随会话拉起的脚本需另行落实跨进程重启后的重拉起机制 |
| 事件订阅与常驻接收服务 | 接收 webhook 或长连接事件流，校验签名来源，持久化入队、去重并按归属路由 | 业务规则判定需唤醒对应会话处理时 | 适合长期高频协作；需维护接收入口、凭据轮换、失败重试与断线补投 |
| 定时提示（Schedule） | 定时器到期直接向会话投递检查提示词，由模型自行调用工具查询外部状态 | 每次定时触发均启动模型回合 | 适合短期有界兜底（或搭配无模型前置检查过滤）；纯定时直投在外部无变化时仍消耗模型额度与上下文 |
| 生命周期 Hook | 在既有会话事件边界自动恢复状态、校验工具权限或核对未清回执 | 随会话调用生命周期触发 | 适合固化单回合内的状态恢复与门禁；会话空闲期间感知外部新事件仍依赖前两类监听入口 |

事件接入层只负责变化发现、持久入队、幂等去重与按归属投递，不越界替前台解读业务需求或派生新授权。

> 分流与去重参考：dsh-superagent 的[评论轮询](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/sources/github.ts#L203-L248)对 HTTP `304`、早于基线的记录及自身评论直接短路返回，[CI 状态比对](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/sources/github.ts#L414-L423)仅在状态指纹变化时生成事件，再经[业务路由层](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/runtime.ts#L131-L161)分流，并通过 [relay 与 notice 通道](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/sessions.ts#L170-L185)区分“立即唤醒模型回合”与“静默注入下一轮上下文”。OpenHands 主仓的 [`EventStream` 实现](https://github.com/OpenHands/OpenHands/blob/104f52bcdd4859c68d241a00d4f46d0bad658572/openhands/events/stream.py#L152-L204)与早期 [GitHub resolver 工作流](https://github.com/OpenHands/OpenHands/blob/104f52bcdd4859c68d241a00d4f46d0bad658572/.github/workflows/openhands-resolver.yml#L26-L61)分别处理会话内事件流与单次触发，其独立 `automation` 仓库的[会话路由与唤醒配置](https://github.com/OpenHands/automation/blob/af3ab78a67e2a6b20d1e4c4aefef877af3ecabac/openhands/automation/schemas.py#L155-L208)及[事件路由与唤醒模式](https://github.com/OpenHands/automation/blob/af3ab78a67e2a6b20d1e4c4aefef877af3ecabac/openhands/automation/schemas.py#L241-L280)进一步拆开了新建运行、复用既有会话与仅投递不唤醒；注意其[投递去重](https://github.com/OpenHands/automation/blob/af3ab78a67e2a6b20d1e4c4aefef877af3ecabac/openhands/automation/event_router.py#L276-L305)依赖外部请求头提供明确的投递 ID，缺少该字段时需由本地控制面自行做内容或事件 ID 去重。

## <a id="foreground-gates"></a>前置工具写入门禁

文字规则用于阐明职责边界；当协作环境需要用确定性机制防止前台会话顺手改写业务文件，或强制核销里程碑台账时，可将可信身份注册表、工具前置拦截 Hook 与持久化副作用队列组合为可选的执行保护层（本节描述自建门禁的架构设计，不代表 Orca 等环境默认已部署此类定制 Hook）。

设计前置写入门禁时需覆盖以下边界：

- **按调用方身份校验权限**。用可信会话注册表区分前台主会话与后台执行者。前台可做有限的只读定位与验收、授权内的派发、受控状态更新及获得授权的对外发布。由门禁拦截前台直接写入业务源码、正式交付物和仓库配置，并在受控派发入口核对任务类型、后端能力和授权。后台按各自获授的范围读写。采用运行工具的能力裁剪前，验证父子会话的权限继承是否保留了后台完成任务所需的权限。 [对外文稿发布](github.md#zero-context-publishing)
- **全写通道与真实路径解析**：写入检查须覆盖文件编辑工具、任意 shell 命令、MCP 工具及远端写入接口等全部可变通道，并对目标路径做 `realpath` 与软链解析；若仅拦截少数文件编辑工具而敞开任意 shell 通道，只能算局部提醒而非完整隔离。
- **文本输出与停止审计的边界**：工具层 Hook 管不到模型在普通正文里直接给出缺乏依据的技术结论，或未同步台账就口头宣告完工；若需硬性拦截这类文本输出，须在外层缓冲回复或改走受控发送入口。回合结束前的停止审计（`Stop` Hook）配合持久化副作用队列（参考 dsh-superagent 的 [effects 持久化核销](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/src/app/effects.ts#L57-L145) 与 [多人共写防覆盖](dashboard.md#shared-writes)）仅作有界补漏，必须允许“等待后台回执”“等待 owner 拍板”“主动取消”与“真实故障上报”正常结束回合，避免陷入无限自检死循环。
- **故障降级与上线验收**：明确 Hook 进程崩溃、超时、返回格式损坏或状态库锁死时的默认放行/阻断策略。正式启用前逐项实测验收：普通非前台会话不受干扰、前台越界写操作被拒且目标文件未变、后台 worker 正常读写推进、上下文压缩后待办完整恢复、外部空闲无变化时零模型调用、新增评论与编辑旧评论均被捕获、进程重启不丢待处理队列，以及等待 owner 拍板时能安静结束当前回合。

> 跨工具门禁协议参考：Claude Agent SDK 的[调用上下文类型](https://github.com/anthropics/claude-agent-sdk-python/blob/v0.2.182/src/claude_agent_sdk/types.py#L309-L356)将主会话 `session_id` 与子代理 `agent_id` 分列，并通过 `hookSpecificOutput.permissionDecision` 返回[前置拒绝决策](https://github.com/anthropics/claude-agent-sdk-python/blob/v0.2.182/src/claude_agent_sdk/types.py#L513-L521)，其生命周期事件与压缩后行为可对照 Claude Code 的[压缩后 Hook 修订记录](https://github.com/anthropics/claude-code/blob/eba1240d09fd468b984a2a317c77cb48e1e51d2f/CHANGELOG.md#L286)与[官方 Hooks 文档](https://code.claude.com/docs/en/hooks)（恢复后注入文本是否进入模型输入需按实际版本核实）；DSH 的[工具管线前置检查](https://github.com/deepseek-ai/deepseek-harness/blob/ce7073d51254c26cd63b22a60835b8f948deb447/packages/core/tools/src/pipeline.ts#L190-L229)在工具派发前物化 `deny` 决策，[能力裁剪规则](https://github.com/deepseek-ai/deepseek-harness/blob/ce7073d51254c26cd63b22a60835b8f948deb447/packages/core/tools/src/index.ts#L155-L225)沿父子作用域取交集生效，而[副作用前持久化策略](https://github.com/deepseek-ai/deepseek-harness/blob/ce7073d51254c26cd63b22a60835b8f948deb447/packages/session/session-checkpoint-policy/src/index.ts#L20-L81)在状态落盘失败时直接中止后续工具执行。各运行工具的具体 Hook 事件名与返回协议由 `harness` skill 维护。

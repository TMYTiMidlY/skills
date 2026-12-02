# Orca 编排

用 `orchestration` skill 管理 Orca Run、worker、消息和门禁。用 `orca-cli` skill 管理工作区、终端和自动化。两项均由 Orca CLI 安装和更新。选定会话使用的 Orca CLI 后，用 `skills get orchestration` 和 `skills get orca-cli` 读取该版本的指南，按需加载它们指定的参考。 [Orca 技能安装与更新](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L53-L81)

## <a id="backend-selection"></a>后端选择与台账

按 `orca-cli` 解析本会话的 CLI，用 `status --json` 和 `worktree show` 确认 Orca 与目标工作区就绪。在非 Orca 环境中，新任务可交给 [SDK 编排](sdk-orchestration.md)。存量任务保持同一个控制者。登记执行宿主、工作区、账号、会话和已取得的 Run、Task、Dispatch、终端句柄及回执。遇到断线先恢复原控制者，跨后端前核对原写者、租约和未确认请求。

## <a id="dispatch-and-resume"></a>账号、权限与派发

1. 在已有 Run 中用 `orchestration worker-start` 交付授权范围、工作区和完成标准。需要新目标或任务图时，按 `orchestration` 的协调者流程使用 `run-create`。检查 `--json` 回执的阶段和任务状态，再按原生唤醒与收件流程继续。
2. 指定 Codex 账号时，读 `harness` skill 的 Orca 账号派发说明。用宿主已有的账号解析器和包装器，如 `codex-home-resolve <alias>` 与绝对包装器路径。需要专用终端时以 `terminal create --command` 启动，在执行宿主核对实际 Codex 进程的 `CODEX_HOME` 与工作目录，核对 `/status` 的线程和授权权限，再用 `worker-start --terminal`。v1.4.283 的单次启动没有 `--account`，指定账号由进程级包装器固定。
3. 有活跃写者时在原线程推进，按 `orchestration send` 的地址语义选择收件方。需要保持账号和已核对的活跃终端时使用精确终端地址。按 Dispatch 发送可能重新打开会话或启动后续 Task，应核对回执。恢复已释放的旧线程时，先确认原写者与写锁、goal 和队列，再以同一账号带明确的授权权限恢复，验证线程 ID 和有效权限后派发。历史 `read-only` 可能随线程续跑继承。
4. Bot 派工选工作区与层级时遵循 `harness` skill 的 Orca 工作区约定：需要本地改代码、开分支或开 PR 时用 `--worktree new-child --repo <项目>`（大仓错峰建树）；只读研究、审阅、报告落盘或远端编译等零改仓短工指向已有项目工作树（`--worktree id:<repoId>::<path>` 或 `path:<abs>`），挂入粗粒度波次 Item 并配 `--task-title`；仅真正需要多轮独立跟进的子协调流才用 `--chat new`；不要在 Bot Home 中对短工使用 `--worktree current`，以免污染 Side Chat 列表。

按 `orchestration` 的观察与消息规则使用 `worker-show`、`worker-read`、`inbox` 和 `check --peek`。消费式 `check` 由收件会话执行。人工决策使用 `gate-create`、`gate-list`、`gate-resolve`，仓库测试和产物验收由执行任务的人完成。

### <a id="codex-sandbox"></a>Codex 沙盒与回传

省略覆盖项时，Codex CLI 读取该进程实际使用的 `CODEX_HOME/config.toml` 和适用的配置层，Orca 的终端启动参数可覆盖配置。原生 Codex Chat 按 Ask、Auto 或 Full Access 显式传入沙盒和审批设置；Own settings 模式让新线程读取配置，恢复线程可继承已保存的权限。派发前在目标会话核对有效权限。 [终端权限参数](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/permissions/tui-agent-permissions.ts#L6-L24) · [Chat 权限映射](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/permissions/codex-permission-policy.ts#L21-L47) · [Own settings 模式](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/launch/codex-structured-launch-resolution.ts#L220-L228)

v1.4.283 的 `worker-start` 不提供单次派发的沙盒参数。需要自定义 CLI 权限时，可先用 `terminal create --command` 启动并核对实际进程，再以 `worker-start --terminal` 挂接已被 Orca 识别的会话，后续指令按正常编排消息发送。 [派发参数](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-worker-specs.ts#L5-L54)

| 沙盒探针 | 工作目录写入 | 工作区之外的报告目录写入 | Orca 本地 Unix socket | TCP 回环 |
| --- | --- | --- | --- | --- |
| `read-only`（`:read-only`） | `EROFS` | `EROFS` | `runtime_access_denied`（`EPERM`） | `EPERM` |
| `workspace-write`（`:workspace`） | 成功 | `EROFS` | `runtime_access_denied`（`EPERM`） | `EPERM` |

> 在 Linux 上用 Codex CLI 0.172.0 的 `codex sandbox` 内置权限配置与 Orca 1.4.283 实测，使用隔离的 Codex 配置根、匿名文件写入、临时回环监听器及只读的 `orca status --environment local --json`。外层对照的写入和连接均成功。同一 Unix socket 也用于 `orchestration send --type worker_done`，因此连接限制同样作用于这类回传。实测覆盖连接与沙盒策略，未试发结算消息。 [本地 RPC 传输](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/connection/transport.ts#L50-L74) · [完成消息调用](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/orchestration/messages/message-send-handler.ts#L137-L154)

由于默认 `read-only` 与 `workspace-write` 沙盒均会阻断 Orca 本地 Unix socket（即使单独放开报告目录写权限也不例外），强行给需要直接调用 `orca` CLI 回传或落盘报告的受监督 worker 叠加这类沙盒容易引发回传受阻等隐性风险，**常规 Orca 编排不推荐额外套用这类沙盒**。只读任务优先通过明确的任务边界约束、独立工作树或验收检查管控；若在特殊隔离场景确需启用沙盒，应先预检 `orca status --environment local --json` 确认通信可达，或改由外层控制器代管回传。 [Orca 权限拒绝诊断](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/connection/runtime-access-denied.ts#L4-L28)

## <a id="concurrent-receipts"></a>并发回执的投递与汇总

### <a id="structured-mail-delivery"></a>结构化会话的逐条投递

Orca `v1.4.283` 虽然能够从邮箱一次查出多封邮件，但自动投递时仍会逐封放入结构化会话队列，释放积压时同样逐条交接；该版本没有将积压回执自动合并为一轮的开关。 [邮件入队](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/mailbox/structured-pointer/structured-mailbox-pointer-delivery.ts#L219-L252) · [队列选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-journal/journal-domain-submission-consume.ts#L95-L133)

- **`queue` 模式。** 以该版本的 Antigravity ACP 为例，由于未启用活动轮的 `steer`，其 `steeringMode` 为 `queue`；自动交接必须等待当前 `session/prompt` 结束，随后每封邮件单独开启一轮，其余邮件依次排队等待。 [ACP 扩展启用条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/start/acp-structured-handshake.ts#L301-L310) · [ACP 模式判定](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/acp-structured-session-adapter.ts#L272-L286) · [会话投递条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-queued-wiring.ts#L72-L87)
- **`inject` 模式。** Codex App Server、Claude SDK 和 Pi RPC 支持将邮件逐条注入活动轮，因此同一轮可能收到多封邮件；但当会话空闲时，首封邮件就会触发新一轮，且释放积压时同样没有自动合批窗口。 [Codex 轮次选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/turns/codex-structured-turn-start.ts#L26-L55) · [Claude 输入派发](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/structured/dispatch/claude-structured-dispatch.ts#L177-L206) · [Pi RPC 输入模式](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/rpc-turns.ts#L69-L77)

长轮次会让等待中的回执持续积压，逐封开启新轮也会增加协调开销；同时，长上下文里反复出现相同格式的回执，还可能增加模型复读或仿写回执的风险。因此，**验收应以真实的编排账、关联 Bot Item 和磁盘上的交付报告为准**，模型正文里的回执复述不能作为结算证据：核对时从 `orchestration inbox` 查看原始回执，用 `task-list` 和 `worker-show` 核对 Task 与 Dispatch 的状态，有关联 Item 时用 `bot item show` 核验，再打开交付报告核实产物。见[长会话角色与状态恢复](collaboration.md#role-and-state-recovery)。

### <a id="wave-coordinator"></a>波次负责人

当大量同类子任务原本都会直接向同一主协调者或主 Bot 回报，且上层只需验收波次总结果时，可为这组子任务指定一名**波次负责人（Wave Coordinator）**。主协调者将整波作为一项受监督任务派发，由波次负责人持有子 Run，并登记子任务清单、收口条件、截止时间和报告索引；派发前须核对实际配置允许的嵌套深度，以及执行账号的准入与容量。见[账号、权限与派发](#dispatch-and-resume)和[任务归属与结果回传](collaboration.md#ownership-and-notices)。

派发时应约定哪些阻塞、审批、失败和超时情况需要即时上报，并明确接收方。需要人工决策时可用 `gate-create` 挂起相应任务，但 Gate 只管理决策阻塞，回执仍按原有路径投递；发生超时时应先查看 Dispatch 的实际状态，仍在途的任务继续记为未结。 [Orca 决策门禁](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-gate-specs.ts#L4-L19)

波次负责人应逐项核验子任务的真实 `worker_done`、编排账和报告；若有子任务无法发回回执、经由编排恢复流程结算，则按实际状态列为例外。待全部子任务收口后，波次负责人使用自己的 Task 和 Dispatch 向上层发送**一封波次总 `worker_done`**，列明结果、例外和报告索引。各子任务的正式回执仍在子 Run 内逐项结算，采用波次组织只是减少流入主会话的常规完成回执。 [Run 与任务协调](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orchestration/references/coordinator-loop.md#L3-L21) · [`worker_done` 结算规则](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L69-L73)

### <a id="active-turn-check"></a>活跃轮次内批量领取回执

当协调者已经处于工作轮次中，例如正在收口波次或盘点阶段进展时，可由拥有 Run 的协调者执行 `orca orchestration check --format --json`；若同时拥有多个 Run，则用 `--run <run_id>` 指定要盘点的 Run。消费式 `check` 一次最多按 FIFO 领取 50 封未读积压邮件，并在返回时将其标为已处理，从而把整批工具结果留在当前轮次内集中核对；不过实际取到多少封，仍取决于当时的积压情况和自动投递进度。 [CLI 读取语义](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L80-L113) · [领取上限](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/messages/mailbox-routing-page.ts#L1-L4)

对于已经进入会话队列的邮件，`check-mail-reconciliation.ts` 会负责后续协调：若邮件已由 `check` 消费且等待卡尚未交接，系统会撤下可安全撤销的卡片，避免后续为同一封邮件再次唤醒；至于已经交接的项目，则会沿原确认路径结算，而领取前就已经启动的轮次仍会按原路径继续运行。 [撤卡与交接对账](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/messaging/check-mail-reconciliation.ts#L89-L204)

需要注意的是，该命令不提供“等凑满 N 封再醒”的选项：`--wait` 只要命中条件就会返回，消费式读取中的 `--types` 也只用于限定 `--wait` 的唤醒条件，返回的依然是整批 FIFO 邮件。外围监控和只读巡检应统一使用 `--peek`（也可搭配 `--wait`），严禁代协调者消费邮件或用 `--ack` 确认；而在收件会话空闲时，直接沿用 Orca 的原生唤醒即可，无需另起轮询。 [等待、筛选与消费规则](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L105-L113)

### <a id="receipt-notifications"></a>进度记录与终态回执

常规进度用 `task-update --note` 记录，较长材料写入任务交付目录；`--note` 只记录活动 Dispatch 的进展，既不改变任务状态，也不会唤醒协调者。相应地，会唤醒收件人的 `orchestration send` 应留给真正需要处理的消息，避免用 `send --type status` 逐阶段汇报。 [被动进度标记](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L170-L191)

正式监督任务仍以 `worker_done` 结算：每个 worker 仅在当前 Dispatch 真正结算时发送一次，写清完成了什么、关键结果和剩余事项，有落盘交付时附上实际报告路径。已经闭环归档的事项不要重复补发；若发送结果不明，则按[请求对账与资源清理](#reconciliation-and-cleanup)恢复原请求。 [完成消息语义](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L61-L74)

## <a id="reconciliation-and-cleanup"></a>请求对账与资源清理

调用结果不明时，按 `orchestration` 的恢复参考用 `request-show` 和原请求 ID 对账；按回执指示用 `--retry-request` 重放。终端创建无回执时，按已登记的工作区和专用标签查找并核对身份。迁移前留下的适配器台账仍可用于查询原 Run、Dispatch、终端和请求。

取消用 `worker-stop`，结算后按原生回执用 `worker-release`。v1.4.283 将自行创建再挂接的终端视为外部资源。只有核对原句柄、宿主、工作区、终端世代与所有权，并确认无人要求保留时，才用 `terminal close --terminal <handle>` 关闭本任务创建的专用终端。回查进程、Dispatch 和旧线程的写锁。活性或归属不明时先对账。

外部事件和定时任务先核对 `orca-cli` 的 `automations` 参考。需要自定义 GitHub 轮询时，按 [Orca 托管的监听器](github-watch.md#orca-watch) 运行既有监听脚本。

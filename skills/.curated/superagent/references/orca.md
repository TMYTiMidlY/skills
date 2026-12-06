# Orca 编排指南

## <a id="dispatch-and-resume"></a>任务派发准备

<a id="backend-selection"></a>Orca 环境下的编排与资源操作分别由两项随官方 CLI 安装和更新的技能承载：`orchestration` 负责管理 Run、受监督 worker、编排邮箱与决策门禁，`orca-cli` 负责管理工作树、终端与自动化任务（见 [Orca 技能安装与更新](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L53-L81)）。动手前先按 `orca-cli` 解析当前会话对应的 Orca 可执行文件，调用 `skills get orchestration` 与 `skills get orca-cli` 读取版本匹配的指南（按门槛提示加载子参考），并用 `status --json` 与 `worktree show` 确认本地运行时和目标工作区就绪。

在 Orca 环境中，我将所有后台任务统一派给 Orca 管理的独立 worker，**不在前台对话中调用运行工具自带的内置子代理**。部分内置子代理会占用前台对话的排队通道，新消息进入时也可能打断它们。Orca 独立 worker 有可定位的会话、派发句柄与跨轮回执，自主选择实现步骤与内部协作方式，按任务授权和自身规则完成交付。非 Orca 环境需要直接调度独立 Codex 时，见 [SDK 编程调度](codex-sessions.md#sdk)。存量任务优先沿用原控制者。

在已有 Run 中通过 `orchestration worker-start` 下发任务说明、工作区与交付边界；需要新建独立目标或任务依赖图时按协调者指南调用 `run-create`，核对 `--json` 返回的启动阶段与 Task 状态。需要请 owner 拍板时可用 `gate-create`、`gate-list` 与 `gate-resolve` 管理决策门禁，仓库测试与产物核验仍由任务负责人完成。每次派发在台账中记清执行机器、工作区路径、执行账号、原生会话 ID、Run / Task / Dispatch 标识、终端句柄、资源所有权、原始回执与下一次复查时点；在 Bot 对话中关联 Item 派工、跟进拍板与结单时，同步遵守 [Item 的决定、承接与结单](#item-lifecycle)。

### <a id="workspace-selection"></a>工作区选择规则

在 Orca（尤其是常驻 Bot）中派发任务时，按改动性质与跟进周期选择工作区与会话形态（底层规则见 `harness` skill 的 Orca 运行时说明）：

- **新建独立改仓、开分支或提 PR 任务**：使用 `--worktree new-child --repo <project>` 创建隔离的子工作树；面对大型仓库的多路派工时错峰建树，避免环境初始化与构建索引峰值叠加。
- **既有分支、PR 或在途工作树上的续办**：先排查该工作树上是否已有活跃 worker 在推进，有则直接向原负责人发信追单；确无活跃写者时再复用该明确目标工作树（`--worktree <selector>`，省略 `--repo`）。
- **只读调研、代码审阅、报告落盘或远端编译等零改仓短工**：指向已有的目标项目工作树（`--worktree id:<repoId>::<path>` 或 `path:<abs>`），挂入粗粒度波次 Item 并配齐 `--task-title`；在 Bot Home 主对话中不为短工传 `--worktree current`，避免在界面中堆出多余的 Side Chat。
- **跨轮独立子协调流**。确需另开 Bot 对话做多轮协调时，用 `orchestration send --to bot:<bot> --chat new --type handoff` 指定新对话。这个选项用于 Bot 间发信，普通 worker 仍通过 `worker-start` 在目标工作区内启动。

### <a id="codex-sandbox"></a>账号权限核验

派发 Codex 任务前，先对照本机受管规则核实获准账号与实时配额余量（只读采样可调用 [账号额度查询](codex-sessions.md#limits-command)）。Orca CLI `1.4.288` 的 `worker-start` 没有单次 `--account` 或沙盒覆盖参数，挂接已有终端的 `--terminal` 也与 `--model`、`--effort` 互斥。需要固定账号或自定义 CLI 启动参数时，使用本机已授权的账号入口或包装器，通过 `terminal create --command` 拉起专用终端。核实进程实际的 `CODEX_HOME`、工作目录及 `/status` 中的线程与权限后，再用 `worker-start --terminal` 挂接。 [Orca v1.4.283 派发参数定义](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-worker-specs.ts#L5-L54)

留意终端 CLI 与原生结构化 Chat 的权限注入差异：省略覆盖项时，终端内的 Codex CLI 读取该进程实际 `CODEX_HOME/config.toml` 及配置层（Orca 终端启动参数可覆盖）；原生结构化 Codex Chat 按界面选定的 Ask、Auto 或 Full Access 显式下发沙盒与审批参数，Own settings 模式让新线程读取配置文件，而恢复旧线程可能继承历史保存的权限（例如曾以 `read-only` 运行的线程续跑时仍保持只读）。派发前在目标会话核实有效权限，模型、档位与权限均以有效运行回执为准（见 [终端权限参数](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/permissions/tui-agent-permissions.ts#L6-L24) · [Chat 权限映射](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/agent-launch/permissions/codex-permission-policy.ts#L21-L47) · [Own settings 模式](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/launch/codex-structured-launch-resolution.ts#L220-L228)）。

| 沙盒探针档位 | 工作目录写入 | 工作区外报告目录写入 | Orca 本地 Unix socket | 本地 TCP 回环 |
| --- | --- | --- | --- | --- |
| `read-only`（`:read-only`） | `EROFS` | `EROFS` | `runtime_access_denied`（`EPERM`） | `EPERM` |
| `workspace-write`（`:workspace`） | 成功 | `EROFS` | `runtime_access_denied`（`EPERM`） | `EPERM` |

> 历史实测条件：Linux 环境下使用 Codex CLI `0.172.0` 内置 `codex sandbox` 配置与 Orca `1.4.283` 实测（采用隔离配置根、匿名文件写入、临时回环监听器及只读 `orca status --environment local --json`；外层对照写入与连接均成功）。由于 `orchestration send --type worker_done` 同样经由该本地 Unix socket 通信，连接阻断会直接影响正式回传（该次探针覆盖连接与沙盒策略，未试发结算消息；见 [本地 RPC 传输](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/connection/transport.ts#L50-L74) · [完成消息调用](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/orchestration/messages/message-send-handler.ts#L137-L154)）。

在上述 Linux 配置中，两档沙盒均阻断 Orca 本地 Unix socket，单独放开报告目录写权限只能恢复落盘。常规 Orca 编排优先用明确的任务范围、独立工作树及验收划定授权。任务要求强制隔离时保留所需沙盒，先以 `orca status --environment local --json` 校验回传通道，或由获准的外层控制器代管结果回传。 [Orca 权限拒绝诊断](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/runtime/connection/runtime-access-denied.ts#L4-L28)

## <a id="progress-and-timeouts"></a>进度巡检机制

### <a id="progress-evidence"></a>真实进展判读

受监督 worker 的日常进度统一用 `task-update --note` 被动记录（不改变任务状态，也不会唤醒协调者，见 [被动进度标记](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L170-L191)），较长的中间材料写入任务目录。注意监督终端 worker 发送普通消息与 Bot 之间发送 `status` 消息的唤醒行为因发送者和目标类型而异，遵循当前版本编排指南，把会唤醒主对话的 `orchestration send` 留给真正需要处理的提问、阻塞升级或终态回执。

只读巡检先按显式 Run 批量查看 `task-list --run <run_id>` 与 `worker-list --run <run_id>`（按 `nextCursor` 翻完分页，见 [显式 Run 观察分支](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/runs/run-scope.ts#L146-L155)），查邮箱统一用只读 `inbox` 或 `check --peek`；筛出少量异常项后，再按具体 Dispatch 调用 `worker-show` 与 `worker-read`。结构化 Chat 读取 `transcript` 投影；终端 PTY 在需要排查确认框或输入框残留未提交的 `draft` 文本时补读 `terminal read --screen`。`worker-read` 的游标绑定实际读取源，遇到 `source_changed` 时重取基线，并留意返回中的缺失或截断标记。

判读活性时严格区分三类时间戳：`dispatch.progressUpdatedAt`（进度备注更新时间）、`lastHeartbeatAt`（心跳时间）与 `projection.evidence.lastObservedAt`（运行时观测时间）——进程显示 `live`、屏幕计时器跳动或循环重试报错都不代表业务有实质推进，必须对照工具返回、新产物、日志增量或外部作业核实进展。`worker-start --timeout-ms` 仅约束启动就绪等待（见 [启动时间预算](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/orchestration/orchestration-timing-budgets.ts#L6-L26)），开轮后不会按设定时长发任务到期提醒；虽然 Orca 能识别崩溃退出、回合结束漏交回执（`Worker stopped without reporting`，见 [回合停止上报](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/workers/turn-stops/worker-turn-stop-report.ts#L169-L195)）或等待人工输入，但长工具静默挂起与反复重试仍需按阶段预算定期复查（不设脱离任务特征的固定时长或重试次数硬阈值）：

| 逾期巡检观测组合 | 判读与处置动作 |
| --- | --- |
| 任务已结算，进程或终端仍处于保留态 | 读取 `worker_done` 验收产物并撤掉未触发的复查提醒；保留终端属正常资源状态 |
| `start_unknown`、`turn_start_unobserved` 或收到 `start-unconfirmed` | 查投递回执与实际开轮证据，PTY 补看屏幕区分输入框待回车、确认弹窗与已运行；已受理排队则继续等待，位置不明先保留现场 |
| `working` 且长构建、测试或证明器已实际启动 | 查看日志或产物增量与子进程负载，在合理阶段耗时内顺延下一次复查时点 |
| 反复报同一 API 错误，或处于 `modelWait: waiting` | 区分临时拥塞与窗口限流；有明确额度重置时刻则设在恢复点之后复查，累计重试超出阶段预算再上报主对话 |
| 已产出最终回复或终端回到可输入状态，任务仍 `dispatched` | 核对交付产物与回执拒收记录；确认已做完但漏报回执时，提醒原 worker 补发其自身的 `worker_done` |
| 进程确定退出、结构化 Chat 空闲待重启或运行时失联 | 优先恢复原会话；重试或改派前先恢复运行时连通性并确认原写者已停或安全隔离，防止两个写者同时落盘 |

### <a id="timeout-review"></a>专职超时复查

同一 Bot 默认预先建好并固定复用一条选定 Codex `GPT-6.2-Sol / xhigh` 的专职监控 Side Chat，负责到点核查后台进展：

1. **派后挂接一次性提醒**。派发后用 `orca bot chats` 核对目标 Side Chat ID，再核验对话的实际模型和档位。将执行机器、Run ID、待核查 Dispatch、预期证据、复查时间与原 Home Chat 的地址写进 `--prompt`。创建后登记返回的提醒 ID。

   ```bash
   orca automations create --name '<review-name>' --prompt '<what-to-check>' \
     --bot '<bot>' --once --by '<ISO-8601-with-timezone>' \
     --runs-in 'chat:<side-chat-id>' --results-to none
   ```

   已有对话沿用自身模型配置，`--agent`、`--model`、`--effort` 不能同时用于这个目标，关闭的 Side Chat 会拒绝运行。固定对话暂不可用或确需隔离上下文时，可在授权范围内使用 `--runs-in new --agent codex --model gpt-6.2-sol --effort xhigh`。一次性提醒省略目标时沿用发起对话或 Bot 主对话，需新建时要显式指定。 [已有对话和模型参数互斥](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/automations/automation-bot-create.ts#L141-L159)
2. **只读复查与异常上报**。到点后，按 Run 查任务，再按 Dispatch 查活动与输出。同一 Orca 实例的非协调者只读权限已在 `1.4.288` 核实，跨配对机器须另核访问与转发规则。任务已正常结算或仍在健康推进时，按 Orca 的静默规则结束。停滞、待审批、异常中断或持续无法读回时，用需要原 Home Chat 处理的消息类型发信，并附最后一次有效进展、证据与待决问题。指向该 Bot 时显式选择原 `--chat <id>`。监控只读邮箱与关联 Item 并报出差异，邮件消费、正式结算、卡片状态改写、门禁批准和停派仍由有授权的原所属前台处理（见 [Item 的决定、承接与结单](#item-lifecycle) 与 [Item 状态巡检](#item-monitoring)）。只有已获明确授权且核实 Dispatch 仍活跃时，监控才向原 worker 送达一次普通提醒，避免对已结算的 Dispatch 意外开启后续任务。 [Orca 静默与 Bot 消息约定](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L74-L82)
3. **正常回执撤提醒与并发对账**：原 worker 在期限前交回正式回执后，主对话调用 `automations remove <id>` 撤掉尚未触发的提醒；若撤除动作与到点触发恰好相撞，以重新读回的任务真实终态为准，按 `(执行机器, Run, Dispatch, 异常观测起点)` 去重，一次复查后是否续设下一轮提醒由主对话按最新进展决定。

> 定时前置检查与长周期值守边界：若为定时自动化配置 `--precheck`，只有退出码 `0` 才会启动模型回合，非零、报错或超时均记为跳过——跳过不会消耗 `--once` 的单次运行名额（后续调度仍可能再次检查，故已结算任务的提醒仍须显式移除），且手动 `automations run` 与事件触发会绕过 `precheck`。前置检查脚本必须把“已结算无需唤醒”“发现异常需唤醒”与“CLI 读取失联”明确区分开，防止真失联被非零退出静默吞掉；需要跨应用离线或机器重启的长期低频巡检时，可另交由获准的无模型外层服务托管。

## <a id="receipt-settlement"></a>回执结算收尾

### <a id="concurrent-receipts"></a>批量回执处理

<a id="structured-mail-delivery"></a>**结构化会话的逐封投递与证据核验**。在 Orca `v1.4.283` 中，编排邮箱虽支持一次查出多封邮件，自动投递时仍逐封放入结构化会话队列，释放积压时也没有自动合并为一轮的开关（见 [邮件入队](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/mailbox/structured-pointer/structured-mailbox-pointer-delivery.ts#L219-L252) · [队列选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-journal/journal-domain-submission-consume.ts#L95-L133)）：

- **`queue` 模式**（如该版未开启活动轮 `steer` 的 Antigravity ACP，见 [ACP 扩展启用条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/start/acp-structured-handshake.ts#L301-L310) · [ACP 模式判定](https://github.com/stablyai/orca/blob/v1.4.283/src/main/acp/session/acp-structured-session-adapter.ts#L272-L286) · [会话投递条件](https://github.com/stablyai/orca/blob/v1.4.283/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-queued-wiring.ts#L72-L87)）：自动交接须等当前回合结束，随后每封邮件单独开启一轮，其余邮件依次排队。
- **`inject` 模式**（如支持向可接收活动轮插入邮件的 Codex App Server、Claude SDK 与 Pi RPC，见 [Codex 轮次选择](https://github.com/stablyai/orca/blob/v1.4.283/src/main/codex/structured/turns/codex-structured-turn-start.ts#L26-L55) · [Claude 输入派发](https://github.com/stablyai/orca/blob/v1.4.283/src/main/claude/structured/dispatch/claude-structured-dispatch.ts#L177-L206) · [Pi RPC 输入模式](https://github.com/stablyai/orca/blob/v1.4.283/src/main/pi/rpc/rpc-turns.ts#L69-L77)）：活动轮期间可能连续注入多封邮件，但会话空闲时首封到达的邮件仍会立即拉起新一轮（实际投递行为随运行版本与配置核实）。

长回合等待与大量同构回执逐封开轮既增加协调开销，也容易诱发模型在长上下文中复读或仿写回执。因此正式验收一律以 `orchestration inbox` 原始回执、`task-list` / `worker-show` 真实编排状态、关联 `bot item show` 记录与磁盘交付文件为准，绝不拿模型正文里的复述当结算凭证（通用验收要求见 [交付验收](../SKILL.md#delivery)）。

<a id="wave-coordinator"></a>**波次负责人（Wave Coordinator）**。当大批量同类子任务原本都会直接向主对话汇报、而我只需验收整波汇总结果时，可将整波作为一项受监督任务派给一名波次负责人（派前核实允许的嵌套深度与账号容量，见 [任务派发准备](#dispatch-and-resume) 与 [进度跟进流程](../SKILL.md#ownership-and-notices)）。波次负责人持有子 Run，维护子任务清单、收口标准、截止时点与报告索引，并按事先约定即时上报阻塞、审批、失败或超时例外（需人工拍板时用 `gate-create` 挂起决策，回执仍走原路径，见 [Orca 决策门禁](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration-gate-specs.ts#L4-L19)）。各子任务仍在子 Run 内逐项完成真实结算（含经恢复流程结算的例外说明），全部收口后由波次负责人用其自身的 Task 与 Dispatch 向上层发送**一封汇总 `worker_done`**（见 [Run 与任务协调](https://github.com/stablyai/orca/blob/v1.4.283/skill-guides/orchestration/references/coordinator-loop.md#L3-L21) · [`worker_done` 结算规则](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L69-L73)）。

<a id="active-turn-check"></a>**活跃轮次内批量领取回执**。当拥有 Run 的协调者正处于工作轮次（如盘点阶段进展或收口波次）时，可主动执行 `orca orchestration check --format --json`（同时持有多个 Run 时用 `--run <run_id>` 指定），按 FIFO 一次最多领取 50 封未读积压邮件留在当前轮集中核对（`v1.4.283` 读取上限见 [CLI 读取语义](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L80-L113) · [领取上限](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/orchestration/db/messages/mailbox-routing-page.ts#L1-L4)）。已入队但尚未交接的等待卡会被自动撤下以避免重复唤醒，已交接或已启动的轮次则沿原路径收束（见 [撤卡与交接对账](https://github.com/stablyai/orca/blob/v1.4.283/src/main/runtime/rpc/methods/orchestration/messaging/check-mail-reconciliation.ts#L89-L204)）。该命令不支持“等凑满 N 封再唤醒”，`--types` 在消费模式下也只限定 `--wait` 的唤醒条件；外围巡检一律只用 `--peek`，严禁代协调者消费或 `--ack`，会话空闲时直接等待原生唤醒（见 [等待、筛选与消费规则](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L105-L113)）。

<a id="receipt-notifications"></a>**正式终态回执**。每个受监督 worker 仅在当前活跃 Dispatch 真正完成结算时发送一次 `worker_done`，写清完成事项、核心发现、剩余缺口与真实报告路径，已归档事项不再补发；若发送结果因网络或重启不明，转入下方恢复流程核对（见 [完成消息语义](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/orchestration.ts#L61-L74)）。

### <a id="reconciliation-and-cleanup"></a>在途任务恢复

原写者仍活跃时沿原会话推进，按 `orchestration send` 地址语义选定收件方：需要保持指定账号与已核验活跃终端的粘性时使用精确终端地址；按 Dispatch 发送可能重新打开已结束会话或启动后续新 Task，发后须核对回执。恢复已释放的旧线程前，先查清原写者、线程写锁、未结 goal 与滞留队列，再以同一账号和明确的授权权限恢复，读回验证线程 ID 与生效权限后再派工。

当派发或发信结果不明时，按编排恢复指南用 `request-show` 和原请求 ID 对账，根据回执指示用 `--retry-request` 重放。终端创建无回执时，按已登记的工作区和专用标签核查身份。迁移前遗留的适配器台账可用来追溯原 Run、Dispatch、终端和请求。

取消任务用 `worker-stop`。正式结算后按原生回执检查自动释放计划和保留要求，需要主动释放受管资源时用 `worker-release --dispatch <id>`。先手动创建再挂接的专用终端在 `v1.4.283` 被视为外部资源。仅当确认是本任务拥有的终端，且原句柄、执行机器、工作区与终端世代一致、无人要求保留时，才调用 `terminal close --terminal <handle>`。关后回查进程、Dispatch 状态与线程写锁。GitHub 事件的接入和续跑见 [Orca 托管监听](github.md#orca-watch)。

## <a id="item-lifecycle"></a>Item 的决定、承接与结单

在 Orca Bot 中，Item 卡片是 owner 查看已承诺事项、待拍板决定与交付结果的实时台账；保持卡片状态与真实进展一致是前台跟进和交付验收的重要职责。一项交付目标对应一张主卡，同一目标内的多路并行 worker 与失败重试沿用原卡；当多个事实同时成立时，统一按**下一步轮到谁行动**维护六个状态：

### <a id="item-statuses"></a>卡片状态分工

| 状态 | 下一步轮到谁行动及准入准出要求 |
| --- | --- |
| `Planned` | 目标已明确但尚未开工，或经 owner 同意暂缓推进（写清恢复条件） |
| `In progress` | 有真正在跑的后台 worker（含自派的独立审稿或验证 worker），或我正在汇总回执做集成验收；空闲保留终端、过期的预计时间，或已复用去跑后续其他任务的旧 worker，都不能长期占着运行态 |
| `Waiting` | 内部工作已收束，只剩外部事件（CI、部署、第三方回复、额度恢复），并用 `--note` 写清等待对象与真实的自动唤醒来源；触发、到期或取消等待后先查外部实况再定下一步 |
| `Needs you` | 当前需要 owner 决定、确认或查看，或已问出的问题仍未获答复且与该事项相关。同卡上不依赖该答复的已获批工作可继续推进 |
| `Done` | 对照原卡 `doneMeans` 逐项核实磁盘产物、合入状态与约定同步门禁后才关单；尊重 owner 手动关单的决定，迟到的旧回执核对原 Task / Dispatch 后按需补记，不自动重开 |
| `Canceled` | 承诺被撤销、被新方案明确取代或合并履行时，先核实相关后台停点，再写清原因与去向后取消；owner 亲自取消的卡受平台硬保护，不重开或覆盖人工操作 |

> 界面中的 `Closed` 汇总 `Done` 与 `Canceled`，`Snoozed` 和 `Stale` 则按提醒时间、空闲时长与关联 worker 派生显示。Orca `1.4.288` 会在关联卡片上记录一次性等待的结束事件 `wait_ended`，卡片状态由前台在核对实际结果后更新。卡片的 worker 链接中，`ref` 指向最初关联的 Dispatch，`latest` 可能在同一 worker 接新任务后显示 `working`，即使原卡 `version` 未变。巡检和验收时须核对原 Dispatch 实况。 [状态与派生视图定义](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-items.ts#L6-L28) · [Snoozed 与 Stale 判定](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bots/bot-items.ts#L311-L357) · [关联 worker 自动迁移](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-writes.ts#L110-L155) · [等待结束事件](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-writes.ts#L202-L214) · [worker 链接投影](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-link-join.ts#L188-L209)

### <a id="item-questions"></a>待批问题处理

- **挂卡与提问**。需要 owner 决定、确认或查看时，在关联 Item 上挂 `Needs you`。在聊天中已经问出、仍未答复且仍相关的问题也应挂卡。已有题行的沿用原卡，独立且值得跟踪的决定可单独建卡。只把当前仍需要 owner 处理的事项列入待答，遵守 owner 暂缓提醒的安排。用 `--comment` 交代背景，每项可独立表态的决定用一条 `--ask`，有明确选项时加 `--option`。仅请 owner 查看时可以挂 `Needs you` 并注明查看内容。owner 约定稍后统一查看时，在卡上记清入口与后续复查条件。 [Bot Item 默认规则](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-preamble.ts#L55-L67) · [通用挂卡提示](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-unanswered-question-note.ts#L14-L18)
- **一处作答，当轮更新并读回**。owner 在聊天或卡片的任一入口答复一次即可。收到答复后，所属前台在回复前先用 `bot item show <id> --json` 核对当前状态、版本、事件与待答题行，分辨明确同意、部分同意、否决、延期与进度追问。执行授权以明确答复为准。若聊天里已答而卡片仍需迁状态，用 `bot item set <id> --expected-version <version> --status <status> --comment '<决定来源与内容>'` 同时记录和迁移，随后用 `bot item show <id> --json` 读回核对状态和题行。独立的 `bot item comment` 只追加评论，仍待迁的卡会留在原状态。 [Bot 评论写入](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-writes.ts#L26-L55) · [条件更新事务](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-edits.ts#L79-L105) · [评论与状态事件](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-edits.ts#L129-L174)
  - 继续执行设为 `in-progress`。尚待开始或同意延期设为 `planned`，并写清恢复条件。满足原卡 `doneMeans` 才设为 `done`。撤销事项按取消规则注明原因与去向。
  - 若聊天只答了一部分，卡片仍在 `Needs you` 且需要更新题行，用最新版本提交 `--status needs-you`，在 `--comment` 记录已拍板部分，并用 `--ask` 写出仍相关的未答项。新题组会替换旧题组。若 owner 在卡片内作答后已触发自动迁移，先读回，再按实际状态和剩余题行补齐缺项。 [题组替换](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-preamble.ts#L62-L65)

> 在 Orca `1.4.288` 中，卡片内首次部分作答可能已将卡迁回 `In progress`，其余题行仍可开放。若剩余问题随后在聊天中答完，CLI 暂无逐条登记为卡内答复的参数，对已处于 `In progress` 的卡再次执行 `set --status in-progress --comment ...` 也只会产生评论事件。此时记录决定来源并读回，停止追问，旧题行随下一次实际状态变化收口。平台也会拒绝 Bot 直接把 `Needs you` 设为 `Waiting`。 [卡内答复与状态迁移](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-owner.ts#L68-L135) · [题组结束条件](https://github.com/stablyai/orca/blob/v1.4.288/src/shared/bots/bot-item-question-answers.ts#L47-L56) · [状态与等待限制](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-items-edits.ts#L94-L139)

### <a id="item-handoff"></a>跨卡承接顺序

只有后续工作具备独立的验收目标（如原卡完成核查汇报后，另起一轮代码或文稿修订），或原卡结单后 owner 新增了范围，才另开承接卡。先在承接卡写明来源与完成条件，同一轮回原卡写清去向及剩余事项，用 `[卡片标题](item:编号)` 互指并读回两张卡。在新卡维护承接范围，原卡只留仍需 owner 回应的题行，并按原卡自身的验收条件决定何时结单。

### <a id="item-ownership"></a>单前台维护规则

在 Orca `1.4.288` 中，跨 Bot 的常规修改与结单会被平台以 `not_owner` 拦截，而同一 Bot 下的 Home Chat 与普通 Side Chat 对本 Bot 的卡片拥有同等写权限，`item.chat` 用于标记卡片归属对话并路由卡内邮件（底层权限与三类事件路由见 `harness` skill 的 Orca 运行时说明）。为防止缺少原对话上下文的前台把卡片改乱，约定**同一张卡只由其 `item.chat` 所属前台负责改状态与维护题行**：

- **跨对话转交与只读巡检**。专职巡检 Side Chat 只读核对并把差异报回所属前台。若 owner 在同 Bot 的另一条对话里拍板，或关联消息落到了其他对话，收信对话当轮把原话、卡号、事件或 Dispatch 标识和待处理事项转交给所属前台。需要唤醒对方时，用 `orca orchestration send --to 'bot:<bot>' --item <n> --type handoff --subject '<事项>' --body '<待处理内容>'`，或以 `--chat <chat-id>` 替换 `--item <n>` 来指定已核实的对话。原对话关闭、按卡投递回退到 Home Chat 时，由 Home Chat 核对卡片历史、owner 授权及关联 Run / Dispatch 的回执去向后单独接手。 [按卡路由的 Bot 邮件](https://github.com/stablyai/orca/blob/v1.4.288/skill-guides/orca-cli/references/bots.md#L60-L65) · [宿主写入身份校验](https://github.com/stablyai/orca/blob/v1.4.288/src/main/runtime/rpc/methods/bots-items-caller.ts#L57-L90)
- **带版本条件写入与写后读回**：状态迁移、更新题行与有并发风险的结单，先跑 `bot item show <id> --json` 取最新 `version`，统一优先走单卡事务校验的 `bot item set --expected-version <v>`（快捷命令 `done`、`cancel` 与独立 `comment`、`link` 均无 `--expected-version` 参数），写完立刻再跑 `bot item show` 读回核对状态、最新事件和剩余题行：

  ```bash
  orca bot item show "$item_id" --json
  orca bot item set "$item_id" --expected-version "$version" --status in-progress --comment 'owner 在对话确认的具体决定，以及据此推进的范围' --json
  orca bot item show "$item_id" --json
  ```

  其中 `item_id` 是卡号或 UID，`version` 取自第一条命令。验收完成时，用当次读到的版本执行 `set --status done --note ...` 并再次读回。

  遇到 `item_changed` 版本冲突时，先重读卡片合并 owner 的最新操作再重新判断；遇到超时或写入结果不明时，先读回原卡（新建卡则查 `bot item list`）确认是否已生效，避免重复评论或重放副作用（见 [Item CLI 参数契约](https://github.com/stablyai/orca/blob/v1.4.283/src/cli/specs/bot-items.ts#L42-L127) · [终态与取消保护](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-tables.ts#L149-L175) · [版本校验实现](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-items-edits.ts#L193-L203) · [卡片邮件回退](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-mail-chat.ts#L14-L47)）。

### <a id="item-monitoring"></a>Item 状态巡检

Orca 的回合待答清单只列当前对话关联的卡片，清单未变时会省略重复提示。本 Bot 的跨对话待答事项可从卡片列表查看。 [会话内待答清单](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-unanswered-question-note.ts#L68-L97) · [Bot 列表范围与分页](https://github.com/stablyai/orca/blob/v1.4.288/src/main/runtime/rpc/methods/bots-items.ts#L22-L60)

1. **回复前核对本轮涉及的卡片**。每轮回复 owner 前，对照本轮收到的 `Needs you` 提示、最新答复和本轮推进或转交的事项。已知卡号时用 `orca bot item show <id> --json`。恢复长会话、卡号不明或怀疑漏同步时，由所属前台用 `orca bot item list --here --status needs-you --json` 补查当前对话。处理本轮涉及的卡片并读回后再回复。
2. **在复查与交接时点巡检本 Bot 的开放卡片**。到达约定复查点、跨日复工或多条 Side Chat 交接时，运行 `orca bot item list --bot '<bot>' --status needs-you --json`，用返回的 `nextCursor` 作为 `--cursor` 翻页。兼查推进态与等待态时，省略 `--status` 以读取全部开放状态。从有状态疑点的卡片读回 `item.chat`、题行、活动和 `snoozedUntil`，有相关 worker 时核对原 Dispatch 的实际进展。重点查已答仍待答、转交后原卡未同步、后台已停但仍显示推进中，以及需要所属前台跟进的长期待答。已延期或暂缓提醒的卡按约定时点跟进。
3. **将需要处理的差异交回所属前台**。跨对话巡检只读核对，沿用已有复查节点和已获授权的提醒。发现需要处理的差异时，按[单前台维护规则](#item-ownership)转交卡号、相关事件、后台实况和待核事项。由所属前台对照最新上下文完成条件更新与读回。

> 上述交接适用于具备编排发信权限的前台和专职监控 Side Chat。Orca 原生只读 Look-around 使用自己的 Suggestions 流程，引导 owner 回到原对话处理。 [原生 Look-around](https://github.com/stablyai/orca/blob/v1.4.288/src/main/bots/bot-look-around-prompt.ts#L34-L64)

## <a id="bot-glossary"></a>Bot 词汇表维护

owner 已经对齐确认、跨对话还会反复用到的简称、代称与易混协作对象（例如某个日常简称究竟指向哪座仓库、哪个 Bot 还是哪棵工作树），统一记录在 Bot Home 的 `memory/glossary.md` 中，并在 `MEMORY.md` 靠前位置保留一行简明索引指向该文件。

Orca 启动新的普通 Home Chat 或 Side Chat 时，前言只装入 `MEMORY.md` 的前 200 行（见 [记忆索引行数上限](https://github.com/stablyai/orca/blob/v1.4.283/src/shared/bot-memory-lines.ts#L7-L8)），`memory/glossary.md` 正文不会随启动自动展开，遇到可能有歧义的叫法时按需打开读取；已在跑的对话在后续回合前仅会收到 `memory/` 直属主题文件的文件名或简短差异提示，编辑词表本身不会即时唤醒其他空闲会话（见 [会话回合记忆检查](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-turn-context.ts#L158-L170)）。每条词条用一两句写清常用叫法与所指对象，同名词跨项目含义不同时补上项目范围；各仓库自身的业务概念定义仍归目标仓库的 `GLOSSARY.md` 维护（领域建模规则见 `domain-modeling` skill），不在 Bot 词表里重抄项目文档，也不写入一次性进度或临时措辞。向独立 worker 派工时，若任务依赖其中的特定指代，直接在派工背景里附上本次所需的词义解释或可读文档路径。

同一 Bot 下具备文件写权限的普通 Home Chat 与 Side Chat 均可就地维护 `memory/glossary.md`（只读的 Look-around 会话不可直接改文件，也不为记词额外新建维护进程或突破该 Bot 原有的文件写权限约束）。更新与日常整理时遵循三项操作细节（基于 Orca `1.4.288` 运行包与 `v1.4.283` 源码核查）：

1. **写前重读、局部更新、写后读回**：哪个普通对话与 owner 对齐了新叫法，就在动笔前先读磁盘最新 `memory/glossary.md`，只增改相关词条；文件工具支持条件写入时开启版本校验，遇到并发冲突重读合并后再落盘，写完读回确认。
2. **区分索引移除与主题编辑**。删除或替换 `MEMORY.md` 已登记的事实，使用平台的记忆编辑入口，或先运行 `orca bot memory forget --fact "<原事实文字>"` 再写入替换内容。直接删改旧事实可能被 Orca 在轮末补回。 `memory/glossary.md` 是主题文件，获准后可以就地修订。 [轮末记忆补回逻辑](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-memory-record.ts#L219-L241)
3. **留意平台 Tidy-up 自动追加**：Orca 默认开启的夜间或手动 Tidy-up 整理（在 Bot 空闲等条件满足时由平台校验落盘）允许将 `glossary` 选为合法主题名，把旧 `MEMORY.md` 中看似相关的条目追加到词表末尾（见 [Tidy-up 主题追加逻辑](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-memory-tidy-up-draft.ts#L270-L284)）；每次修订词表时顺手检查末尾并合并、清理重复条目即可。

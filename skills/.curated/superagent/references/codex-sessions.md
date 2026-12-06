# 独立 Codex 会话

本篇用于非 Orca 环境，或原本就由独立 Codex 会话承接的存量任务（已在 Orca 监督下的任务统一走 [Orca 编排指南](orca.md)）：新建或恢复编程驱动的外部 worker 走 [SDK 编程调度](#sdk)，观察或获准接手存量终端 CLI / TUI / `exec` 会话走 [终端旁路监控](#cli-monitoring)，派工前只读采样配额走 [账号额度查询](#limits-command)。底层 JSON-RPC 方法、rollout 事件结构、写锁机制与版本差异由 `harness` skill 维护。

## <a id="session-ownership"></a>会话归属核验

接手、恢复或跨控制面交接任何独立 Codex 会话前，先查清目标会话的 `thread_id`、实际生效的 `CODEX_HOME`、工作目录、Git 分支、托管 daemon、当前活动回合以及派生的工具子进程，并将其关联登记回 [进度跟进流程](../SKILL.md#ownership-and-notices)。历史核查一律保持只读；发起实质推进前确认目标已获授权、无未解除的人工暂停指令，且同一时刻只有一名活跃控制者操作该线程。

`tmux` 等终端复用器只承载外层界面，排查时须将界面进程、后台 daemon 与长时工具子进程分开核实：终端关闭后 daemon 仍可能在后台继续跑轮次，也可能虽已空闲却仍占着线程写锁。共享 daemon 上可能同时托管着其他无关会话，执行终止、归档或强制释放写锁前必须核清影响范围；只读查看历史时不要直接打开旧 TUI，以免触发恢复历史 goal 的默认提示。涉及跨账号接管恢复时，先按 `harness` skill 检查共享存储软链、子代理树、未结 goal、滞留队列与实际执行账号。

<a id="worker-setup"></a>**工作区准备与环境注入**。参照 [目标原话转达](../SKILL.md#goals-and-workspaces) 与 [并行调度边界](../SKILL.md#parallel-dispatch) 向每个外部线程交付完整的闭环目标：同一工作树内的无冲突子问题交由 Codex 主线程配合原生 `multi_agent_v2` 自行并发；多条分支或存在磁盘写入冲突的目标由外层分配独立持久工作树与非临时（持久化）线程。跨轮任务固定记录目标、账号、工作树与 `thread_id` 的对应关系；控制器重启后先核对持久化的线程、回合与门禁状态，确认旧写者及未完成副作用已收束后再恢复或重派。

为子进程注入干净的工具环境：环境变量按“父进程环境 → 账号配置 → worker 配置”依次叠加（配置值为 `null` 时剔除对应变量），账号隔离只切换 `CODEX_HOME` 而不改动系统 `HOME`，确保 Git、SSH、构建缓存与回收站路径保持正常。仅对模型服务或代码托管域名按需配置出站代理，让本地服务与构建产物缓存保持直连，并在启动后核实子进程实际继承的环境变量。

> 配置直连白名单时，将 `no_proxy` 与 `NO_PROXY` 设为相同的值，例如 `localhost,127.0.0.1,::1,<cache-domain>`。不同客户端对大小写的识别顺序可能不同，用实际下载命令验证旁路生效。代理排障见 `network` skill。

<a id="permission-defaults"></a>**权限缺省值与有效配置核对**。线程实际获得的沙箱与审批模式由账号/项目 `config.toml`、线程启动参数与单轮调用参数逐级叠加决定。希望自然继承底层 `config.toml` 时，未配置项必须保持省略（`None`）；若由调度器显式指定，则在创建线程、恢复线程和发起单轮时使用同一套映射逻辑（配套脚本 `--sandbox` 支持 `read-only`、`workspace-write`、`danger-full-access`，`--approval-policy` 的 `never` 与 `auto-review` 分别映射 SDK 的 `deny_all` 与 `auto_review`；其中 `auto_review` 同时下发 `approvalPolicy=on-request` 与 `approvalsReviewer=auto_review`，行为不同于等待人工交互确认的原始 `on-request`，高权限沙箱与免审模式仅在 owner 明确授权的目录与任务范围内启用）。

恢复旧线程时同步核查持久化的历史权限：曾以 `read-only` 完成的线程在省略沙箱参数续跑时可能继续保持只读；需要调整权限、模型或推理档位时，在授权范围内显式传入目标配置，并在新建或恢复后的下一轮次读回核实实际生效的模型、推理档位、`cwd`、沙箱与审批模式。安全隔离依靠内核沙箱与外部系统权限落实，工作树划分与提示词约束仅用于任务组织。

> 历史排障记录（2026-11-13）：多个账号的全局 `config.toml` 虽已设为 `danger-full-access`，但早期分片调度器用 `spec.get("sandbox", "workspace-write")` 为未配置分片填入了伪默认值，并在创建、恢复与单轮调用中显式下发，导致全局配置被静默覆盖降权（基于当时调度器与 Python SDK `0.167.1` 源码静态核查）。

## <a id="sdk"></a>SDK 编程调度

非 Orca 环境直接发起和管理外部 Codex worker，或续跑原本由 SDK 控制的存量任务时，通过 SDK / `app-server` 编程驱动。

### <a id="dispatcher"></a>调度脚本入口

在当前 skill 根目录下使用 `uv` 运行 [scripts/codex_dispatch.py](../scripts/codex_dispatch.py)。脚本头部的 PEP 723 内联元数据声明了 `requires-python = ">=3.12"` 与 `openai-codex>=0.170.0` 依赖（运行期 [scripts/codex_fleet/sdk.py](../scripts/codex_fleet/sdk.py) 还会校验底层 Codex CLI 版本不低于 `0.167.0`，并通过 `config/read` 核实 `multi_agent_v2`、并发槽位及两条固定角色说明确已生效）。已安装的 skill 目录全程保持只读，运行状态库、事件日志与执行回执一律写入外部指定的持久路径——避开目标 Git 仓库内部（以免混入未跟踪状态文件）和单命令或重启即清空的临时目录，单次会话任务放当前会话的受控任务目录，跨会话长线分片放工作树池同级的独立状态目录。

| 模块路径 | 核心职责 |
| --- | --- |
| [scripts/codex_dispatch.py](../scripts/codex_dispatch.py) | 顶层 CLI 入口，提供单目标执行（`run`）、额度查询（`limits`）、持久分片控制（`fleet`）与离线自测 |
| [scripts/codex_fleet/sdk.py](../scripts/codex_fleet/sdk.py) · [events.py](../scripts/codex_fleet/events.py) | 环境与权限继承、版本与运行态配置核验、主流与旁路通知并发消费、子线程收束补查、轮间延迟引导 |
| [scripts/codex_fleet/guard.py](../scripts/codex_fleet/guard.py) · [state.py](../scripts/codex_fleet/state.py) · [policy.py](../scripts/codex_fleet/policy.py) | 进程组守卫、SQLite WAL 原子租约与双层 runtime fence、容量退避阶梯及策略文件原子热更新 |
| [scripts/codex_fleet/worker.py](../scripts/codex_fleet/worker.py) · [plugins/](../scripts/codex_fleet/plugins/__init__.py) | 单分片持久循环、跨账号切换与崩溃恢复、源码直编插件加载及[顺序任务门禁插件](../scripts/codex_fleet/plugins/manual.py) |
| [scripts/templates/fleet.example.json](../scripts/templates/fleet.example.json) · [tests/mock_app_server.py](../scripts/tests/mock_app_server.py) · [tests/test_codex_fleet.py](../scripts/tests/test_codex_fleet.py) | 通用分片配置模板、本地协议模拟器与无需真实凭据或网络的离线契约测试套件 |

<a id="single-goal"></a>**单目标执行与续跑（`run`）**。日常派发单个闭环目标直接调用 `run` 子命令，无需初始化 Fleet 目录。目标 `--cwd` 须预先存在，原始请求通过互斥的 `--prompt` 或 UTF-8 编码 `--prompt-file` 传入：

```bash
uv run scripts/codex_dispatch.py run \
  --cwd '<workspace-root>/task-a' --prompt-file '<task-dir>/request.txt' \
  --codex-home '<codex-home>' --model '<model>' --effort '<effort>' \
  --receipt-json '<task-dir>/receipt.json' --events-jsonl '<task-dir>/events.jsonl'

uv run scripts/codex_dispatch.py run \
  --cwd '<workspace-root>/task-a' --resume-thread '<thread-id>' \
  --codex-home '<codex-home>' --model '<model>' --effort '<effort>' \
  --prompt '继续原目标并核对验证结果'
```

对照本机规则确认获准账号后通过 `--codex-home` 选择入口（省略时沿用当前环境 `CODEX_HOME`）。模型按“显式 `--model` 或分片配置 → 所选 Codex 生效配置的 `model` → 请求省略 `model` 交底层默认”依次决定；推理档位按“显式 `--effort` → 生效配置的 `model_reasoning_effort` → 脚本缺省 `xhigh`”决定（命令行接受 `max` 与 `ultra`，实际可用档位取决于模型与提供商，选型与回执核对见 [派发后模型核验](model-selection.md#model-verification)）。默认内部子代理并发数为 `2`（不含主线程，传 `0` 则仅用主线程），单次 RPC 默认超时 120 秒（不截断模型回合本身的运行耗时），可按需传入 `--subagents`、`--codex-bin`、`--developer-instructions` 与 `--rpc-timeout`。

命令在标准输出打印结构化 JSON 摘要（含 `thread_id`、`turn_id`、`actual_model`、`status`、`final_message`、`elapsed_s`、前后额度快照与 `reconciled_children`），传入 `--receipt-json` 时同步原子落盘；`actual_model` 取自 `thread/start` 或 `thread/resume` 响应，缺失时为 `null`（Fleet 分片结果同样包含该字段）；额度采样异常仅记入额度字段，不判任务失败。主轮完成后等待已知子线程收束并消费主线程自动唤醒的后续回合，对漏报结束事件的子线程用 `thread/read` 补查（无活跃线程时 `child_drain_timeout` 默认 120 秒，活跃时 `child_active_timeout` 与上限 `max_child_drain_timeout` 默认 3600 秒，可在 Fleet 配置中覆盖）。回合完成退出 `0`，执行失败退出 `1`，参数或控制面校验错误退出 `2`。

> 执行边界：`status` 返回 `completed` 仅代表模型回合及已知子线程收束，业务目标是否达成仍须结合产物与门禁核实；`--events-jsonl` 以追加方式记录含提示词与工具输出的事件流，须保存在受控路径；`run` 本身为单次同步命令，前台异步派发需结合当前环境可用的后台任务与完成通知机制调用。

<a id="legacy-import-and-tests"></a>**历史检查点导入与离线自测**。迁移旧版调度状态时，`import-v1` 对旧检查点源文件保持只读，校验通过后写入目标 Fleet 状态库（保留账号、`thread_id`、`turn_index`、完成标记与扩展字段，并将运行 `status` 统一记为 `imported`；若源记录缺少账号归属、目标分片已存在检查点或文件锁正被占用，直接拒绝导入以防回滚覆盖）：

```bash
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' \
  import-v1 '<legacy-state.json>' --worker task-a

PYTHONDONTWRITEBYTECODE=1 uv run scripts/codex_dispatch.py --self-test
```

导入前须确认旧控制进程已彻底停止且当前 `tasks` 列表与原 `turn_index` 对齐。`--self-test` 在临时目录中配合本地协议模拟器运行全套离线契约测试，覆盖权限继承、环境变量增删、旁路事件流、租约抢占、崩溃恢复与门禁收割。

### <a id="fleet-command"></a>分片并发控制

多工作树并行或长周期无人值守任务使用 `fleet` 子命令组，通过 `--fleet-dir` 指定位于 skill 安装目录之外的状态目录。先运行 `init` 生成默认策略与空配置，对照[配置模板](../scripts/templates/fleet.example.json)填入真实工作区白名单、账号目录与分片任务后再启动：

```bash
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' init
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' start task-a
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' status
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' set-policy max_parallel_workers 2
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' set-policy max_subagents_per_worker 0
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' pause task-a
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' resume task-a
uv run scripts/codex_dispatch.py fleet --fleet-dir '<fleet-dir>' drain task-a
```

`start` 以独立会话在后台拉起分片进程并将日志写入 `<fleet-dir>/logs/`，返回新 PID 后可用只读 `status` 查看运行态；需要前台直跑或交外部服务管理器托管时改用 `run-worker task-a`（可加 `--max-turns N` 限制轮数）。`pause` 让分片在当前回合与外部门禁收束后挂起等待，`drain`（及 `SIGTERM` / `SIGINT`）在同一安全边界干净退出；`resume` 用于解除挂起标志，已退出的进程需重新 `start`。

任务驱动插件实现 `prepare(context) -> str | None` 与 `complete(context, result) -> bool`：每轮边界直接从 `.py` 源码重新编译加载以避开陈旧 `.pyc` 缓存，同步插件函数自动放入线程池执行以免阻塞租约心跳；默认的[顺序门禁插件](../scripts/codex_fleet/plugins/manual.py)按 `turn_index` 顺序派发 `tasks`，支持字符串参数数组形式的 `gate_command`（禁止 shell 拼接）与 `gate_timeout`（默认 600 秒），失败或超时时停在当前索引保留待核标记。插件与门禁直接在当前机器权限下运行，仅可加载受信任代码；热重载只覆盖入口插件源文件，若改动底层辅助模块或切换分片 `cwd` 须先 `drain` 再重启，主动脱离会话组（`setsid`）的常驻服务由插件自管生命周期。

<a id="accounts-and-resources"></a>**账号租约、进程围栏与水位切号**。状态目录维护 `fleet.json`、`policy.json`、`state.db` 及分片锁、工作区锁、并发槽位锁与两层运行时围栏。文件锁只协调同一 `--fleet-dir` 下的进程。接入别的状态目录曾管理的工作区时，先确认旧进程已经退出。完整保护面向使用本地文件系统的单台 Linux 机器，非 Linux 环境的进程守卫会降级，投产前须实测。

`state.db` 用 SQLite WAL 与 `BEGIN IMMEDIATE` 原子发放随机 token 租约，独立守护线程维持心跳。Linux 上以 `boot_id + /proc/<pid>/stat starttime` 识别进程世代。租约过期后仍须通过文件锁与两层围栏校验。守卫确认 `app-server` 进程组收割完成才释放槽位与工作区围栏，涵盖原 worker 被 `SIGKILL` 的情形。插件主动脱离进程组的服务按前述约定自管。

策略文件 `policy.json` 在排他锁内校验完整配置，随后依次写同目录临时文件、文件 `fsync`、`os.replace` 原子替换和父目录 `fsync`。遇到非法人工修改时保留上一份有效快照，在下一轮安全边界暂停并记录错误。默认 `account_order` 为 `["default"]`，因而没有后继账号可切换。配置水位切换规则后，轮次边界读取 `account/rateLimits/read`，达到阈值或遇到配额耗尽时单向切往后继账号，先持久化新账号并清空旧 `thread_id`，再开启新线程。

> 跨账号续跑实测背景：若多个 `CODEX_HOME` 通过软链共享同一 `sessions/` 与 `thread-writer-locks/` 目录，待原 `app-server` 退出释放写锁后，单次任务也可通过 `run --resume-thread` 在备用账号上无损续跑长上下文（2026-11-12/13 在 Linux、Python SDK `0.167.1`、CLI `0.167.0`/`0.167.1` 下历史实测跨账号恢复耗时约 40–65 秒，故 RPC 超时宜保持 120 秒；写锁核查顺序见 `harness` skill）。

<a id="capacity-backpressure"></a>**重连聚合与容量阶梯退避**。由于 Python SDK 主轮 `TurnHandle.stream()` 不覆盖子代理轮次通知，配套运行时在底层路由器分发前做非消费旁路监听，将带 `willRetry=true` 或 `Reconnecting... k/n` 的 `error` 事件关联到具体 `(thread_id, turn_id)`，同一回合内的多次连续重连幂等聚合成一次过载信号、仅下调一级并发容量。已在跑租约继续执行至安全边界，后续新租约按捆绑阶梯发放：level `0` 取策略上限（默认 `(3, 2)`，分别对应外部并行 worker 数与单 worker 内部子代理数），过载后依次按 `(3, 1) → (2, 1) → (2, 0) → (1, 0)` 与策略上限取较小值收缩；流式重试触发的降档受 `max_level_on_stream_retry` 封顶并持续刷新过载时间，连续稳定满 `recovery_seconds` 后逐级回升，仅在持续受阻影响交付时汇总上报前台。

<a id="shard-and-integration-gates"></a>**分片门禁、集成收口与 `uncertain` 检查点**。多工作树并行开发将验证拆成两层：各分片独占文件子集与分支，轮内只跑验证局部改动的快速增量门禁并限制单分片编译线程，耗时的全量编译与整包回归放到集成工作区按模块依赖顺序统一执行（2026-11-12/13 历史负载记录：两独立账号各用独立状态库运行 `4 workers × 2 subagents` 并剥离分片内重型全量门禁后，8 个工作树并行期间过载计数为 `0`；具体并发度按目标仓库编译特征实测调整）。若复用早先的分片主线程承担最终合入收尾，须先把确定性合入提交落盘，并在新一轮提示词中显式赋予集成写面、解除早先轮次的文件限制，每次门禁证据绑定实际 `HEAD` 提交。

worker 在每轮调用前先落盘 `uncertain=true` 检查点，唯有主轮完成、子线程收束、`app-server` 干净退出且外部 `gate_command` 返回成功后，才递增 `turn_index` 并清除标记；崩溃重启遇到 `uncertain` 时交给插件提示执行者先核查工作树实况与外部副作用。收到取消或启动超时信号时，控制面先等待后台工作线程中正在运行的门禁子进程或进程创建动作收束，再收割 runtime 树并释放锁与租约，防止迟到派生的子进程逃逸。

### <a id="turn-boundaries-and-cache"></a>缓存前缀维护

当上一轮发生服务重连、需要提醒模型收缩新增子任务时，将调度提示按类别合并暂存，等到下一轮 `turn/start` 时追加在本轮输入末尾；不在流式重连中途调用 `steer()` 强行插话，避免打断底层退避循环或因远端回合状态切换引发竞态报错。

需要在轮间动态调整内部子代理并发上限时，待当前主轮与全部子线程收束后关闭旧 `app-server`，以新配置拉起实例并在同一账号下 `thread_resume` 原线程，再通过 `config/read` 核实新上限已生效；同时保持 `developer_instructions` 以及 `root_agent_usage_hint_text`、`subagent_usage_hint_text` 两条角色说明固定不变，把随轮次变化的动态提示一律放在本轮输入尾部，保住提示词缓存前缀。

> 历史抓包依据：2026-11-12/13 在 Linux、Python SDK `0.167.1`、CLI `0.167.0`/`0.167.1` 下经 localhost 抓包核实，所测版本 runtime 使用 `OnceLock` 在单实例内首次初始化并发容量，且未显式覆盖角色说明时会把当前槽位数拼进 developer 消息（默认槽位 `2 → 3` 会改写前缀）；固定两条角色说明后跨槽位前缀字节保持一致，同账号同负载恢复长历史线程的缓存命中率曾保持在 99.5% 以上（仅作历史版本观测，底层源码定位见 `harness` skill）。

## <a id="cli-monitoring"></a>终端旁路监控

面对并非由 Orca 或 SDK 控制面拉起的存量独立 Codex CLI、TUI 或 `exec` 长会话，先从磁盘 rollout、后台服务与工具子进程做只读旁路观察，再在获准范围内通过队列投递或无头恢复推进（磁盘旁路看到的仅是已落盘切面，控制确定性低于原生 Orca 或 SDK 连接）。

### <a id="silence-and-progress"></a>静默停滞判读

综合 rollout 最新事件、文件最后写入时间、在跑长时工具（如整包编译、形式化证明器、长测试套件）的 CPU / I/O 以及工作树新产物判断会话是否健康推进：近期持续有落盘输出且无报错时保持观察；静默时长超出该类任务合理区间时，先检查子进程与工具输出，确认真已停滞后再介入恢复。长工具执行期间 rollout 完全静默属于正常现象，而 `task_complete` 事件也仅代表单轮结束而非整个业务目标完工。

> 历史盯盘观测：Codex `0.15x`–`0.162` 的多日长任务曾采用“5 分钟内有写入不打扰、超过 10 分钟无写入先查长时子进程”的经验窗口，实际阈值随构建与验证耗时调整；早期现场还曾偶遇高频重复执行完全一致的轮询命令触发无进展拦截（原因未在开源代码中证实），稳妥做法是保持合理的后台休眠间隔并依据真实的增量状态判读进展。

遇到异常中断时，结合 `token_count` 中的限流遥测与报错文本区分窗口配额耗尽、模型服务端拥塞、网络抖动与凭据失效。确认触发窗口限流后按 `resets_at` 时刻退避；`codex queue` 仅负责缓存待投递输入，到点自动唤醒仍须依靠获准运行的后台监控或下一次明确恢复动作。

<a id="delegation-deadlock"></a>**委派互等死锁恢复**。若单轮正常结束（出现 `task_complete`）但整体目标仍未交付，核查主线程结语、子代理状态与待验产物——常见卡点是父线程发完任务等着子代理“复核”、子代理又停下来等父线程“确认”，互相礼让形成假待命死锁。当单纯发送“继续”无法打破互等、且原始目标与授权边界已经明确时，直接向持有完整上下文的主负责人投递边界清楚的收拢指令：点明剩余缺口、要求当前主线程不再向下层转派而亲自收拢既有改动、列明哪些门禁验证或提交动作已在既有授权范围内，以及完成后需回传的证据（该指令仅用于解开已获授权范围内的委派死锁，绝不凭空推导出新的提交、推送或发布授权）。

### <a id="delivery-and-resume"></a>队列投递恢复

投递推进指令前先核实原后台服务是否仍持有该会话：原写者存活且可接收输入时，优先使用 `codex queue` 非抢占排队；会话已卸载或原控制进程已失效时，在理清线程写锁与残留子进程后改用获准的 `codex exec resume` 无头恢复，或交由 SDK `thread_resume` 接管。每次投递后回查队列记录与 rollout 新增轮次，将“入队成功”与“实际进入模型开跑”分开记录。

> 投递与恢复细节：`codex queue` 写入成功仍依赖存活写者消费才能触发新轮次；`codex exec resume` 则可能将此前滞留的队列消息连同新提示词一并送入，或在旧写锁未释放时直接报错退出（底层状态码见 `harness` skill）。

无人值守巡检保持后台低频运行，每轮围绕新增事件、新提交或限流重置时间收集增量证据，只向主对话汇报实质性进展、真实阻塞或需 owner 拍板的事项。异常恢复后查实会话已经继续推进，并按原约定跟到可验收的交付状态。等待 GitHub Actions 终态时，把源会话、仓库、运行 ID、尝试次数与受测 SHA 记入台账，交由监听器值守，批次到达后核对并恢复原线程。 [监听脚本用法](github.md#github-watch) · [游标断点续跑](github.md#host-recovery)

## <a id="limits-command"></a>账号额度查询

`limits` 子命令仅握手建立协议连接并调用只读 `account/rateLimits/read`，不发起任何模型推理回合。不带参数时查询当前默认环境；传入多个 `--account` 可一次对比多账号实时剩余窗口（支持 `--codex-bin` 与 `--rpc-timeout`）：

```bash
uv run scripts/codex_dispatch.py limits
uv run scripts/codex_dispatch.py limits \
  --account 'primary=<codex-home-primary>' --account 'secondary=<codex-home-secondary>'
```

标准输出返回 `accounts` 字典，保留各账号的完整额度快照；单个账号查询失败时将错误信息写入该账号条目而不阻断其余账号，任一账号失败时进程退出码为 `1`。查询结果仅保存在受控本地路径中，对外脱敏展示须遵守 [面板载体分工](github.md#resource-display) 的授权边界。

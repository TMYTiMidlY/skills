# Orca 编排

使用 [orca_dispatch.py](../scripts/orca_dispatch.py) 管理单任务。Orca 持有 Run、Task、Dispatch、邮箱与终端，适配器维护每个任务的本地台账。前台拿到派发回执后可以结束回合，后续用同一个台账查看或推进。Orca v1.4.283 的命令和回执为当前适配基线，连到其他版本时先核对本机 CLI 手册及输出。

## <a id="backend-selection"></a>后端选择与台账

- `SUPERAGENT_BACKEND=auto` 为默认值。用 `ORCA_CLI_COMMAND` 指向的可执行文件检查 `status --json` 和目标工作区。只读探测不具备条件时，新任务可转入 SDK，并记录原因。
- `SUPERAGENT_BACKEND=orca` 强制使用 Orca。没有宿主注入的命令时，可通过 `SUPERAGENT_ORCA_CLI` 指定绝对可执行路径。`SUPERAGENT_BACKEND=sdk` 强制使用 [SDK 编排](sdk-orchestration.md)。
- 用 `detect --cwd <workspace>` 查看选择。`--ledger <path>` 指向每个任务独有的持久文件，放在已存在且可写的任务目录。台账一旦登记后端、账号和工作区，后续调用沿用原控制者。Orca 断连时用 `status` 查看本地停点，恢复同一宿主和 Run 后再继续。跨后端交接前确认原写者、租约和投递均已处理。
- `start` 和 `resume` 在 SDK 模式沿用原单目标 dispatcher，等待其持久回执。`status`、`read` 可读回结果。并发、长期监督与停止仍通过原 fleet 控制器管理。

## <a id="dispatch-and-resume"></a>账号、权限与派发

在已获准的 Orca 会话中用原生 `run-create` 登记目标，或沿用已核对的现有 Run。首次派发向适配器提供该 Run ID。需要显式选择调用者时，在子命令前传 `--from <own-handle>`。Orca 环境应保留本会话的注入身份。

```bash
uv run scripts/orca_dispatch.py --ledger "$ledger" start \
  --cwd "$workspace" --run "$run_id" --account "$alias" --prompt-file "$brief" \
  --sandbox "$sandbox" --approval-policy "$approval"
```

当前流程在本机 Linux 执行宿主核对进程。入口映射默认取 `~/.config/codex-entrypoints/accounts.toml`，可用 `--registry`、`--wrapper-dir` 和 `--codex-bin` 指向部署配置。适配器验证 OAuth 受管目录与账号标记，第三方入口各用独立 `CODEX_HOME`。使用绝对包装器命令启动专用 Orca PTY，核对实际 Codex 进程的目录、家目录和 `/status`。权限和线程相符后才挂接 `worker-start --terminal`。当前版本没有单次 `--account`，派发过程不切换宿主全局选择。

按任务授权显式传权限。适配器识别 `danger-full-access/never`、只读及标准 `workspace-write/on-request` 状态卡。无法证明有效权限时停止派发。需要固定模型时传 `--model`，指定推理档位用 `--effort`。启动后读回实际模型与任务所需策略。

- 活跃 worker 用同一台账执行 `send --subject <topic> --body-file <file>`。适配器向已核验的终端发普通 Orca 邮件。相同调用者重复提交相同主题和正文会读回已存回执。需要有意发送相同内容时指定新的 `--message-key`。业务进展以收件或处理回执为准。
- 已释放的旧线程用 `resume` 加 `--thread <uuid> --resume-checked`。先确认原写者退出、写锁已释放，并核对旧 goal 与队列，再明确本轮权限。旧线程可能继承先前的 `read-only`，因此核对恢复后 `/status` 的线程 ID 和权限再投递。带有未确认派发的旧线程先对账。
- 使用 `status` 核对 Task、Dispatch、liveness 和 activity，使用 `read --source auto --cursor <cursor>` 读取有界输出。旁路观察用原生 `inbox` 或 `check --peek`，消费邮箱由收件会话执行。决策门禁用 `gate-list` 和 `gate-resolve --gate <id> --resolution <text>`，仓库测试和产物验收仍由任务实际执行。

## <a id="reconciliation-and-cleanup"></a>请求对账与资源清理

编排变更先落盘请求 ID 和输入指纹，再执行 CLI。超时后查询 `request-show`。得到 `pending` 或 `completed` 时，以同一调用者、相同命令和 `--retry-request` 恢复。收到 `absent`，或 `terminal create` 丢失无幂等保障的回执时，保留台账并检查原 Run、终端标题和进程。证实原操作或残留资源已处理后才重新派发。`status` 会显示待处理请求或候选终端标题。保留原台账作为对账依据。

业务成功后先读取完成回执，再执行 `release`。取消执行 `stop`。Orca 会把通过包装器挂接的 PTY 当作外部终端。遇到外部终端拒绝停止或结算后保留时，适配器核对原句柄、工作区、宿主和终端世代，再精确关闭自己创建的 PTY，并验证进程和 Dispatch 已退出。未知活性、世代不符和非本任务终端保留为待核项。工作区和 Run 历史用于追溯，禁止对共享运行时执行全局重置来收尾。

长时间等候外部事件时按 [GitHub 监听器的 Orca 托管](github-watch.md#orca-watch) 安排独立 PTY。Orca `automations` 可以做分钟级或小时级复核。

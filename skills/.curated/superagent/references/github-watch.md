# GitHub 事件监听与跨宿主值守

## <a id="github-watch"></a>GitHub 监听器

使用已获得相应读取权限的 `gh`，在 skill 根目录下通过 `uv` 运行 [scripts/github_watch.py](../scripts/github_watch.py)。脚本也可由 Python 3.10 及以上直接运行。所有 GitHub 请求均为读取，运行状态留在可重启后访问、仅控制者可读写的任务目录中。

用 JSON 配置 `state_file` 和 `repos`。仓库可写作 `owner/repo` 字符串，或写成含 `repo` 的对象。配置中的相对状态路径以配置文件所在目录为准，命令行覆盖的路径以当前目录为准。

| 配置项 | 监听范围 |
|---|---|
| 每仓 `numbers` | 固定 Issue／PR 编号。各状态均跟踪状态变化和普通会话评论 |
| 每仓 `discover` | `kinds` 可选 `issue`、`pull_request`，缺省关闭。按 `states` 选择 `open`、`closed`、`merged`，默认 `open`。入选或离开范围时均检查状态变化，`comments` 默认为 `true` |
| 每仓 `checks` | 明确跟踪的 PR 编号，也纳入固定单据。报告当前 PR HEAD 上完成的 Check Run 与终态 commit status |
| 每仓 `run_ids` | 明确跟踪的 Actions run ID。首次看到终态即报告，重跑按 attempt 区分。等单次 CI 时可只设置这项 |
| `project_id`、`project_field` | Project V2 GraphQL 节点 ID 和单选字段名，字段默认 `Status`。分页检查已配置仓库的单据，持有面板读取权限时启用 |
| `ignore_comment_ids`、`ignore_authors`、`ignore_comment_contains` | 评论 ID、作者和正文子串过滤。共用人类账号时优先用已登记的自身评论 ID |

`--repos` 用一个 JSON 数组替换整组仓库规则。其余顶层配置均可用同名连字符选项覆盖，过滤项可重复传入。默认每 30 秒巡检，单条 `gh` 请求 25 秒超时，连续最多尝试 4 次。网络抖动、服务错误和限流按指数退避，遵守 GitHub 的等待指示。任何必需分页失败时保留上一次完整游标。修改监听目标或过滤范围时使用另一份状态文件。 [GitHub API 限流规则](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)

```bash
uv run scripts/github_watch.py --config watch.json --init-state
uv run scripts/github_watch.py --config watch.json --once --dry-run
uv run scripts/github_watch.py --config watch.json --watch
uv run scripts/github_watch.py --config watch.json --ack '<batch_id>'
```

- `--init-state` 静默建立 baseline，拒绝覆盖现有游标。明确登记的 Actions run 即使已完成，仍会在下一次巡检产生终态事件。`--once` 巡检一次，空结果返回 `{"events":[]}`。`--once --dry-run` 查看结果并保持游标原样。
- `--watch` 无变化时静默续守。检测到增量后，原子保存游标和待确认批次，输出单行 JSON 并退出 `0`。错误写到 stderr 并返回非零。以 `batch_id` 为收件去重键，控制器持久入队后用 `--ack` 确认。若在确认前重启，脚本重放同一批次 ID。业务任务完成后再核销处理记录。
- 标准输出的事件只含公开仓库的 URL、仓库、编号、作者、更新时间、事件类型和由程序生成的短摘要。项目字段还须来自公开面板。私有事件也能触发真增量唤醒，可能只返回批次 ID 和空事件数组。获准的接收方可在受限状态文件的 `pending.entries` 中查看必要元数据。评论正文只用于比对和过滤，状态文件保存指纹。
- 轮询覆盖 GitHub 当时仍可读取的状态和评论版本。两次采样之间覆盖掉的中间编辑、往返状态和已删除记录，须依赖支持相应事件的 webhook 或审计源。普通评论来自 Issue／PR 会话评论，代码行评审和 Review 有独立端点。 [GitHub Issue 评论 API](https://docs.github.com/en/rest/issues/comments)

## <a id="host-recovery"></a>跨宿主值守与续跑

1. **登记等候对象。** 记录宿主、账号、原生会话 ID（Codex 为 `thread_id`）、工作区、分支、授权、监听配置与回传入口。等候 CI 时记录仓库、PR、受测 SHA、`run_id` 和尝试次数。让无模型监听器在后台等待，前台回合正常结束。
2. **实测唤醒通道。** Antigravity 可用异步后台任务的完成通知接收真正增量，并用有界 `schedule` 做到期兜底复核。每次 `schedule` 触发都会启动模型回合，后台运行和 `IsDaemon` 的存活范围要按实际构建验证。Copilot CLI、Claude Code 和 Codex 如有已验证的后台完成通知，使用该通道。需要跨退出或重启时，以获准的外部控制器托管监听和持久队列，并把唤醒路由到原会话。没有可用的自动唤醒时保留待处理批次，在原会话下次恢复时读回。
3. **先查实况，再恢复原会话。** 断线或服务重启后，读取任务台账、监听进程归属、待确认批次、会话的最新持久事件、实际服务、活动回合及工具子进程。对照工作区 HEAD、未提交改动和已发生的远端副作用。旧写者仍活跃时交回原写者处理，确认空闲或释放写锁后才热续跑。Antigravity 由原会话入口重新打开已登记会话，核实后台任务和定时器是否仍在。Copilot CLI 用本地会话 ID `copilot --resume=<id>`，Claude Code 用 `claude --resume <id>`，Codex 见[队列投递与无头恢复](cli-monitoring.md#delivery-and-resume)。原会话记录无法访问时，保留停点并按交接授权处理。
4. **读回并续挂。** 收到批次后回查原评论、面板字段或 Actions 运行。对 CI 核对 `run_id`、attempt、结论和当前 PR HEAD，再决定后续动作。用相同批次 ID 对账，确认消息实际进入原会话、预期动作有回执后核销。继续使用原游标挂下一轮监听，服务重启同样从原游标追回可见变化。

宿主的版本、恢复入口和日志位置以本机实况及 `harness` skill 为准。验收时分别核对无变化时的静默、真实事件唤醒、旧写者退出和原会话收到重放批次。 [Antigravity Schedule](https://antigravity.google/docs/commands/schedule) · [Claude Code CLI](https://code.claude.com/docs/en/cli-reference)

## <a id="orca-watch"></a>Orca 托管的监听器

在专用 Orca PTY 内运行 [orca_watch.py](../scripts/orca_watch.py)，指定观察配置、独立的持久 outbox 和准确的前台邮箱。非 Orca 环境继续直接使用原监听器，由获准的常规后台机制托管。

```bash
uv run scripts/orca_watch.py --config "$watch_config" --outbox "$outbox" --to "$foreground"
```

原监听器保持 30 秒巡检和限流退避。适配器无变化时静默，有增量时先持久登记批次 ID 和 Orca 请求 ID，向指定前台发送批次编号。落盘邮件回执后才确认 GitHub 批次。重启时沿用 outbox，已确认投递的批次只补 ack。未确认投递遇到运行时或发送身份改变时保留原批次对账。前台从原事件和关联状态核实实际进展，再核销业务任务。用 `--once` 执行一次完整巡检，存在增量时会正常投递。

停止时结束监听进程并核对其子进程已退出，再关闭所登记的 PTY。每小时需要模型进行复核时可用 Orca `automations`，以 precheck 过滤无变化。手动 `automations run` 会跳过 precheck。保留原 GitHub 游标和 outbox 供恢复。

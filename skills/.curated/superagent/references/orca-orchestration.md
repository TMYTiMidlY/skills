# Orca 编排

用 `orchestration` skill 管理 Orca Run、worker、消息和门禁。用 `orca-cli` skill 管理工作区、终端和自动化。两项均由 Orca CLI 安装和更新。选定会话使用的 Orca CLI 后，用 `skills get orchestration` 和 `skills get orca-cli` 读取该版本的指南，按需加载它们指定的参考。 [Orca 技能安装与更新](https://github.com/stablyai/orca/blob/v1.4.283/docs/site/content/docs/cli/skills.mdx#L53-L81)

## <a id="backend-selection"></a>后端选择与台账

按 `orca-cli` 解析本会话的 CLI，用 `status --json` 和 `worktree show` 确认 Orca 与目标工作区就绪。在非 Orca 环境中，新任务可交给 [SDK 编排](sdk-orchestration.md)。存量任务保持同一个控制者。登记执行宿主、工作区、账号、会话和已取得的 Run、Task、Dispatch、终端句柄及回执。遇到断线先恢复原控制者，跨后端前核对原写者、租约和未确认请求。

## <a id="dispatch-and-resume"></a>账号、权限与派发

1. 在已有 Run 中用 `orchestration worker-start` 交付授权范围、工作区和完成标准。需要新目标或任务图时，按 `orchestration` 的协调者流程使用 `run-create`。检查 `--json` 回执的阶段和任务状态，再按原生唤醒与收件流程继续。
2. 指定 Codex 账号时，读 `harness` skill 的 Orca 账号派发说明。用宿主已有的账号解析器和包装器，如 `codex-home-resolve <alias>` 与绝对包装器路径。需要专用终端时以 `terminal create --command` 启动，在执行宿主核对实际 Codex 进程的 `CODEX_HOME` 与工作目录，核对 `/status` 的线程和授权权限，再用 `worker-start --terminal`。v1.4.283 的单次启动没有 `--account`，指定账号由进程级包装器固定。
3. 有活跃写者时在原线程推进，按 `orchestration send` 的地址语义选择收件方。需要保持账号和已核对的活跃终端时使用精确终端地址。按 Dispatch 发送可能重新打开会话或启动后续 Task，应核对回执。恢复已释放的旧线程时，先确认原写者与写锁、goal 和队列，再以同一账号带明确的授权权限恢复，验证线程 ID 和有效权限后派发。历史 `read-only` 可能随线程续跑继承。

按 `orchestration` 的观察与消息规则使用 `worker-show`、`worker-read`、`inbox` 和 `check --peek`。消费式 `check` 由收件会话执行。人工决策使用 `gate-create`、`gate-list`、`gate-resolve`，仓库测试和产物验收由执行任务的人完成。

## <a id="reconciliation-and-cleanup"></a>请求对账与资源清理

调用结果不明时，按 `orchestration` 的恢复参考用 `request-show` 和原请求 ID 对账；按回执指示用 `--retry-request` 重放。终端创建无回执时，按已登记的工作区和专用标签查找并核对身份。迁移前留下的适配器台账仍可用于查询原 Run、Dispatch、终端和请求。

取消用 `worker-stop`，结算后按原生回执用 `worker-release`。v1.4.283 将自行创建再挂接的终端视为外部资源。只有核对原句柄、宿主、工作区、终端世代与所有权，并确认无人要求保留时，才用 `terminal close --terminal <handle>` 关闭本任务创建的专用终端。回查进程、Dispatch 和旧线程的写锁。活性或归属不明时先对账。

外部事件和定时任务先核对 `orca-cli` 的 `automations` 参考。需要自定义 GitHub 轮询时，按 [Orca 托管的监听器](github-watch.md#orca-watch) 运行既有监听脚本。

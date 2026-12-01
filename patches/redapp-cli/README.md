# redapp-cli 补丁

基线为 `redskillhub-upload@1.0.6` 发行包中的 `package/skills/redapp-cli/`。锁定下载地址、SHA-256 与 npm SRI 见 [发行包清单](../../package-skills.json)。

| 补丁 | 本地适配 | 验收 |
| --- | --- | --- |
| `0001-add-managed-entrypoint.patch` | 新增 Python 与 Node 入口、授权和回执处理，以及离线测试夹具 | 运行 `redapp_safe` 单元测试，覆盖凭据写回预检、刷新、扫码等待和预览回执 |
| `0002-document-managed-workflows.patch` | 在 `SKILL.md` 和操作、会话、工作流参考中接入受管入口，说明送审门禁与中断恢复 | 核对命令、结果字段、`planHash` 确认步骤和恢复条件 |

从仓库根目录运行 `uv run python -B -m unittest discover -s skills/redapp-cli/scripts/tests -v`。同步 npm 候选版本时，还需核对受管入口依赖的包内模块及导出、CLI 帮助和本地 dry-run 的计划格式。用 [发行包同步流程](../../.agents/skills/graft-skill/SKILL.md#package-releases) 重放补丁并对比 [成品](../../skills/redapp-cli/SKILL.md)。

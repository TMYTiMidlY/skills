---
name: redapp-cli
description: 使用 redapp 调试、查询、上传、真机预览或送审小红书小工具。通过受管入口处理登录、凭据写回与跨回合授权。
---

# 小红书小工具 CLI

## 动态版本门禁

`redapp` 由 npm 包 `redskillhub-upload` 提供。通过创服下发的可信口令使用本 Skill 时，执行任何 `redapp` 命令前，必须先从本 Skill 目录运行版本门禁：

```bash
# Beta 测试口令
node "<SKILL_DIR>/scripts/ensure-cli.mjs" --env beta --npm-policy beta-first

# 默认口令
node "<SKILL_DIR>/scripts/ensure-cli.mjs"
```

读取 `CLI_VERSION_JSON`。仅在 `status=current|installed|updated` 且包含 `version`、`tag` 和 `env` 时继续，沿用所核验的 npm 入口。

`--env` 选择后端和凭据目录。`--npm-policy` 和 `--npm-tag` 选择 npm 包版本。使用当前进程专用的 npm prefix/cache，详细条件见[安装与排错](references/operations.md)。

## 先确定入口、环境和来源

- 包名是 `redskillhub-upload`，同一个 npm 包提供 `redapp` 和 `redskillhub-upload` 两个命令。
- 只有用户明确要求开发或验证当前仓库源码时，才使用 `node "<REPO>/cli/redapp/index.mjs"`，下文 `redapp` 可以整体替换为此入口。创服口令或 npm Beta/正式包验收必须使用版本门禁选出的全局命令，不得回退本地源码并把结果归因于已发布包。
- 首次使用、切换入口或升级后，按 [安装与排错](references/operations.md#验证命令协议) 验证实际入口、版本、命令和计划协议；仅存在 `redapp` 命令不足以证明兼容。不要假定 npm 已发布当前源码。
- 业务操作全程沿用版本门禁返回的环境。Beta 在封装的 `start` 后、子命令前传 `--env beta`。
- 查询、预览、送审和编辑需要 `--source`；它是后端登记的三方来源，不是客户端类型。此项目已确认的联调来源为 `thirdAgent`；不要沿用错误的 `web` 或把文档示例 `cowork` 当成通用配置。其他接入方使用其实际分配值。
- 当前仓库 beta 默认网关为 `https://edith-qinweiheng.sl.beta.xiaohongshu.com`，prod 为 `https://edith.xiaohongshu.com`。版本或部署可能改变默认值，诊断时核对 CLI 配置与 dry-run 的 `plan.apiBase`。`--api-base` 优先于 `SKILLHUB_UPLOAD_API_BASE`，后者优先于默认值；只使用用户或后端确认的地址。
- `upload` 不接受 `--source`；其上传授权内部使用的 `source=web` 与小工具三方来源不是同一个参数，不要改写它来规避校验。

## 本地开发调试

本地调试按 [dev 使用流程](references/dev.md) 执行 `redapp dev --dir "./dist" --agent`。模拟器需要 Node.js 20+，首次运行安装随 CLI 锁定的模拟器版本。保留进程并交付返回的本地 URL。送审前另做真机扫码。

## <a id="managed-auth"></a>受管登录与业务命令

查询和预览也可能隐式续期。统一用 [redapp_safe.py](scripts/redapp_safe.py) 管理会读取或更新登录的命令。它自动加 `--agent`，在调用方、托管服务以及刷新或换取凭据前检查实际写回位置。凭据文件是单文件挂载点、目录不可写或原子替换失败时，中止该请求。禁止只读绑定凭据文件或复制真实凭据绕过检查。

```bash
uv run "<SKILL_DIR>/scripts/redapp_safe.py" start login
uv run "<SKILL_DIR>/scripts/redapp_safe.py" status "<TASK_ID>"
```

发起命令退出后由 `systemd --user` 继续轮询。确认服务存活后，按[授权交接](references/operations.md#authorization-handoff)同时私下交付 `userCode`、`authorizeH5Url`、可打开的 `qrCodePath` 附件和绝对期限 `expiresAt`。后续仅查询原任务的 `RESULT_JSON` 与凭据落盘结果。

## 按任务选命令

| 用户意图 | 命令 | 结果要点 |
| --- | --- | --- |
| 查询类目及权限、列表、状态和历史 | `config`、`list`、`status`、`history` | 用分配的 `--source`。状态和历史用已核实的 `--app-id` |
| 上传 ZIP 或图片 | `upload` | 保留 `fileId` 和 ZIP 的 `md5` |
| 真机预览 | `preview` | 确认执行时用 `--qr-out` 同时取得二维码和链接 |
| 送审与编辑 | `submit`、`edit` | 送审前确认本次真机预览通过。编辑传 `appId` 和实际改动字段 |

用户要上传、预览、送审或编辑时，读取 [从文件到预览和送审](references/workflows.md)，使用其中的 JSON 字段与两阶段命令。不要使用旧版的 `app list`、`preview create`、`--plan`、`--protocol-ack`；当前入口不支持这些语法。

## 少交互的上传引导

- 用户说“帮我上传小工具”时，直接承担文件检查、参数组装和命令执行，按 [上传引导](references/workflows.md#上传引导) 推进，不把 CLI 教程或长问卷交回给用户。
- 填写前读取 [字段限制与提示](references/form-limits.md)，在收集资料时就说明名称/简介各最多 14 个字符、图标和封面的格式/大小/比例；收到内容立即计数和检查，不能依赖 CLI dry-run 代替这些校验。只提示当前目标涉及的字段。
- 先利用当前对话、项目资料和已有操作记录补全信息；只集中询问无法确定且阻塞当前目标的内容。已知的环境、来源、素材路径和已有授权不重复询问。
- 在任何远端上传之前完成对应任务的预检；完整小工具流程先验证 config/source，已有小工具再查询状态与历史。明确只上传文件时使用文件上传预检，不额外要求业务来源。
- 每个阶段用一句话说明进展，步骤内部自动完成。只在扫码、必要信息缺失或未授权的下一步需要用户参与；不要逐条命令请求确认。
- 多步操作按 [操作记录与恢复](references/session.md) 保存进度；用户说“继续”时先核对记录和远端状态，避免重复上传、预览或送审。

## 送审前必须扫码预览

新建送审和已有小工具的新版本都必须先为本次待提交内容生成预览二维码，让用户扫码体验，并取得用户明确的“预览通过”反馈后才能执行 submit 的 confirm。先前的送审授权、二维码生成成功、用户仅说“已扫码”或等待超时都不能替代预览通过。该要求由 Skill 流程执行，CLI/API 本身没有此门禁。

具体流程见[真机预览](references/workflows.md#phone-preview)，包含预览码时效和电脑端发稿的实测边界。

## 写入执行约定

1. 确认当前任务已授权的对象、环境和动作；预览不隐含送审授权，测试不隐含修改用户已有作品。
2. 准备真实素材和参数，执行 `--dry-run`。读取 `RESULT_JSON.plan`，核对账号、网关、来源、对象和输入；向用户说明具体效果。
3. 已有清楚授权时（submit 还必须完成本次内容的扫码预览并获用户确认通过）直接用该计划的 `planHash` 执行相同命令并换成 `--confirm "<PLAN_HASH>"`。授权尚不明确时，先把这份具体计划给用户确认，不要重复索取已有授权。
4. 输入、文件内容、账号、环境或网关发生变化，重新 dry-run。计划不是幂等键；不要自动循环重试写入。
5. `OUTCOME_UNKNOWN` 时先查询远端结果。查询也失败或无法判断是否创建成功时停止重试，明确报告未知状态及需要核对的对象。

`submitted` 只表示接收送审，不表示审核通过或发布成功。无删除、下架、下载源码等命令，不要虚构能力或用其他账号、Cookie、伪造 userId 绕过接口限制。

## 报告验证范围

区分本地参数/打包检查、模拟测试与真实接口联调。当前环境的历史阻塞和判断方法见 [安装与排错](references/operations.md#接口错误与复测)，历史结果不能代替本次实测。报告命令、环境、成功数据或原始业务错误，并注明尚未验证的环节。

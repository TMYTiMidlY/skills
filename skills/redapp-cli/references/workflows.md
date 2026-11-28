# 从文件到预览和送审

本页命令通过[受管入口](operations.md#managed-cli)执行。在当前 shell 中定义以下函数，使用已确认的环境与三方来源。`thirdAgent` 是联调示例。尖括号参数用实际值替换。

```bash
REDAPP_SAFE="<SKILL_DIR>/scripts/redapp_safe.py"
REDAPP_ENV=prod
redapp_managed() { uv run "$REDAPP_SAFE" start --env "$REDAPP_ENV" "$@"; }
```

每步读取 `RESULT_JSON` 再继续。任务仍在运行时，用 `uv run "$REDAPP_SAFE" status "<TASK_ID>"` 取回结果。遇到登录提示按[授权交接](operations.md#authorization-handoff)处理。

## 上传引导

按阶段由 Agent 执行，用户不需要逐条输入下面的命令。

1. **确认目标并接着做。** 从上下文区分仅上传文件、生成预览、新建送审、已有小工具更新。“上传小工具”本身不等于送审；先检查和准备已授权的上传，只有目标仍不清楚时集中询问一次。用户已说“上传并送审”时不再问是否送审，但仍必须在提交前取得本次内容的扫码预览通过反馈。
2. **先找现有资料。** 检查用户给出的文件、当前项目说明、构建产物和本项目的操作记录；从中提取名称、简介、版本和图片。多个项目或同名小工具无法唯一匹配时让用户选定，不猜 appId。只读查询无需单独逐项确认。
3. **一次收集当前目标的缺项。** 先按 [填写限制](form-limits.md) 把对应要求带进问题中，名称/简介显示 n/14，图片给出格式、大小和比例；对现有资料自动检查，只请用户修正缺失或不合格项。 环境/来源先用用户已有选择。仅上传只需文件；仅预览只需代码包，不索要类目、图标、封面。送审才需要名称、简介、图标、封面、版本、类目和权限。能从项目确定的值直接写入草稿，必要时给出建议供一次核对；不要求用户填写 fileId、MD5、类目 code 或 planHash，这些由 Agent 获取。
4. **自动补足机械步骤。** 有明确构建说明时检查脚本并构建静态产物、正确打 ZIP、检查大小和结构；只有源码时不直接压整个仓库。名称/简介可基于项目起草，按 config 返回的选项选择唯一明确的类目；不确定的类目与缺失图片一起问。权限根据真实功能填写，不因省事全选。缺图时先找现有素材；无素材则请用户提供，或在用户同意生成时制作，不默默使用测试图送审。
5. **完成预检后按授权范围串联执行。** 登录 → config/source 检查 → 文件检查和 dry-run → 上传所需素材 → 准备送审草稿 → 生成并展示预览二维码 → 用户扫码确认预览通过 → 送审。dry-run/confirm 两阶段由 Agent 内部完成，已获授权无需每张图片再询问。所有 submit 都必须经过扫码预览，包括用户直接要求送审的情况；仅上传文件仍按原目标交付。
6. **在真正需要用户时集中交接。** 登录扫码与小工具预览扫码是两个不同步骤，不可互相替代。展示预览二维码时一并给出送审摘要，请用户体验后回复“预览通过，可以送审”；有问题则先修复并重新预览。用户有继续送审的意向、但具体对象或动作尚未获授权时，先完成已授权的上传，准备 submit.json 与 dry-run，给出名称、简介、环境、目标、新版本、类目/权限和素材摘要，再询问是否送审。不要让用户仅确认抽象操作或手工复制哈希。等待期间可继续独立的本地检查，不能把等待当作授权。
7. **按实际完成度交付。** 上传完成给文件回执；预览完成给手机链接/二维码；送审完成给 appId、版本和审核状态。说明阻塞的阶段及可继续的入口，不说“已经发布”。每个成功或未知结果及时保存操作记录。

例如用户已指定 beta、thirdAgent、当前项目并要求送审，且资料齐全：说明“我会检查素材和配置，上传后生成预览二维码，等你扫码确认通过再送审”，自动执行到预览交接；用户明确确认本次预览通过后继续送审，不再重复问同一送审授权。若只说“上传这个 ZIP”，上传成功即交付回执，不顺带创建预览或送审。

## 1. 上传前预检

首次使用先完成 [命令协议检查](operations.md#验证命令协议)，并读取/建立 [操作记录](session.md)。完整小工具流程在远端上传前执行：

```bash
redapp_managed config --source thirdAgent
```

该请求会复用登录或触发扫码；成功后确认当前账号，从本次 config 保存类目和权限选项。source、网关或鉴权失败时先处理错误，不继续上传素材。config 成功只证明该接口可访问，不证明 preview/submit 一定可用。

更新已有小工具时先用用户提供或 list 唯一匹配的 appId 查询 status/history，确认目标和未使用的版本号；结果不明确时暂停对该对象写入。新建不必为预检强制查询他人列表。明确只上传文件时 upload 没有 source，跳过 config，改为检查同环境登录、文件与计划。

## 2. 准备静态代码包和图片

准备根目录直接包含 `index.html` 的 ZIP；不要再套一层目录。CLI 不提供构建命令。需要构建或压缩时依据项目自身说明操作，不把含源码、凭证和 node_modules 的整个仓库直接压入 ZIP。

- 单文件非空、不超过 10 MiB。
- ZIP 解压总大小不超过 30 MiB；拒绝损坏包、路径越界、重复路径和符号链接。
- 发布用图标使用 JPG/JPEG/PNG、≤5 MiB、1:1；封面使用 JPG/JPEG/PNG、≤10 MiB、3:4。按 [字段限制](form-limits.md) 检查实际尺寸和格式；CLI 不会自动裁剪。
- 送审需要 ZIP、图标、封面；仅预览时 ZIP 必填。

## 3. 上传所需素材

先确保同环境登录再 dry-run，便于将计划绑定到当前账号；前面的 config 已完成登录时不重复调用 login。只上传当前目标所需素材，已成功且可复用的素材按操作记录恢复：

```bash
redapp_managed login
redapp_managed upload --file "./app.zip" --type pkg --dry-run
redapp_managed upload --file "./app.zip" --type pkg --confirm "<ZIP_PLAN_HASH>"
redapp_managed upload --file "./icon.png" --type image --dry-run
redapp_managed upload --file "./icon.png" --type image --confirm "<ICON_PLAN_HASH>"
redapp_managed upload --file "./cover.png" --type image --dry-run
redapp_managed upload --file "./cover.png" --type image --confirm "<COVER_PLAN_HASH>"
```

每个确认值取自它前一步输出的 `plan.planHash`。每次上传成功后记录 `RESULT_JSON.data.fileId`；ZIP 还要记录 `data.md5`。fileId 不是完整 CDN URL；不要把本地文件路径或 sha256 填入 fileId/md5 字段。

## <a id="phone-preview"></a>4. 送审前强制手机预览

所有新建和新版本送审必须完成本节。先准备本次 submit 草稿（字段见下一节），用其中相同的 pkgFileId、md5、appName、version、iconFileId 创建预览；账号、环境、网关和 source 也必须一致。预览只需代码包时仍可独立使用，不要求补齐送审资料。


创建 `preview.json`，用上传回执填入 fileId 和 32 位 MD5：

```json
{
  "pkgFileId": "<ZIP_FILE_ID>",
  "md5": "<ZIP_MD5>",
  "appName": "我的小工具",
  "iconFileId": "<ICON_FILE_ID>",
  "version": "1.0.0"
}
```

只有 `pkgFileId`、`md5` 必填；`appName`、`version`、`iconFileId` 可选。

```bash
redapp_managed preview --source thirdAgent --file "./preview.json" --dry-run
redapp_managed preview --source thirdAgent --file "./preview.json" --confirm "<PREVIEW_PLAN_HASH>" --qr-out "./preview-qr.png"
```

送审流程必须生成并交付可扫描的二维码：成功后展示 `data.qrCodePath`，同时提供 `data.previewUrl`。`--qr-out` 不能覆盖已有文件，复测时用新文件名。若返回 `qrError` 且已有 previewUrl，只补做二维码展示，不为本地文件错误重复创建远端预览。接口成功不等于已在手机验证。明确请用户扫码检查页面加载和主要交互，并回复“预览通过，可以送审”；收到仅“已扫码”、模糊反馈或无回复时保持等待，不执行 submit confirm。用户反馈问题时先修复，再为修改后的内容重新生成二维码并等待确认。

无法生成二维码时先用已有 previewUrl 在本地补生成，不重复创建远端预览；无法让用户访问二维码文件时说明阻塞，不能仅发链接就跳过扫码要求。收到明确通过反馈后，按 [操作记录](session.md) 记录本次内容和确认依据。确认后代码包、送审输入、账号、环境、网关、来源或目标变化，原确认失效，必须重新预览。

> 2026-11-28 使用 `redskillhub-upload` 1.0.6 和 prod `thirdAgent` 验证同一已上传包。约 23 小时前生成的 `_develop` 码扫码时报「获取信息失败，请检查网络后重试」，重新生成的码经使用者确认可扫。完整 `third/preview_code` 响应为 177 字节，`data` 只有 `appId` 和 `xhsdiscover://` 形式的 `previewUrl`。其余是状态字段。公开文档和本次响应均未给出固定 TTL，也未提供同一实例的官方 HTTPS 浏览器预览地址。遇到旧码报错时，复用已核实的上传素材，通过新计划生成一次新码再真机比对。 [官方小工具文档](https://miniapp-sandbox.xiaohongshu.com/minitool/doc#s1-1)

电脑端看布局与模拟交互可用 `redapp dev`。电脑端发图文优先在创服发布页粘贴标题和正文，按顺序上传原图。真机小工具的 `postNote` 由 App 容器唤起发布页，公开图片范围为 1–18 张。 [创服图文发布页](https://creator.xiaohongshu.com/publish/publish) · [官方 postNote 契约](https://miniapp-sandbox.xiaohongshu.com/minitool/doc#s3-3)

## 5. 准备送审

使用上传前预检得到的 config，选择一个类目 code，权限只填实际需要的 code。跨会话恢复或环境/来源变更时先重新查询配置。由 Agent 保存为 `submit.json`：

```json
{
  "appName": "我的小工具",
  "slogan": "一句话说明用途",
  "iconFileId": "<ICON_FILE_ID>",
  "coverFileId": "<COVER_FILE_ID>",
  "version": "1.0.0",
  "pkgFileId": "<ZIP_FILE_ID>",
  "md5": "<ZIP_MD5>",
  "categories": ["<CATEGORY_CODE>"],
  "authorizations": []
}
```

字段约束（先按 [填写限制](form-limits.md) 完成前置检查）：

- `appName` 和 `slogan` 均为非空白字符串，按 JavaScript `.length` 计数各不超过 14；CLI dry-run 不会拦截超长文案。

- 新建时省略 `appId`；送审已有小工具的新版本时加上真实 `appId`，使用未使用过的三段版本号，例如 `1.0.1`。
- `categories` 必须且只能有一个 code；`authorizations` 可为空数组。
- `version` 必须是三段整数，不带 beta 后缀，例如 `1.0.0`。npm 包的版本号与小工具版本号互不相关。
- `source` 用命令行传递，不放入 JSON。CLI 拒绝未声明字段，包括 `userId`。

```bash
redapp_managed submit --source thirdAgent --file "./submit.json" --dry-run
redapp_managed submit --source thirdAgent --file "./submit.json" --confirm "<SUBMIT_PLAN_HASH>"
```

执行上面的 submit confirm 前，核对扫码预览记录已通过且绑定的内容与当前 submit JSON、代码包及上下文一致；未通过时只允许准备 JSON 和 dry-run，不能实际送审。确认阶段 CLI 会重新获取配置校验类目和权限。只有 `RESULT_JSON.status` 为 `submitted` 才能报告送审已接收；保存返回的 appId，再查询状态：

```bash
redapp_managed status --source thirdAgent --app-id "<APP_ID>"
redapp_managed history --source thirdAgent --app-id "<APP_ID>"
```

`status` 展示状态：0 未发布、1 审核中、2 已发布、3 未通过、4 已下架。
历史 `auditStatus`：-1 历史版本、0 未知、1 审核中、2 审核通过、3 审核驳回、4 创作者撤回。不要把历史版本或审核通过直接翻译成已发布。

## 6. 修改基础信息

只提供目标 `appId` 和实际要改的字段：`appName`、`slogan`、`iconFileId`、`coverFileId` 至少一项。未修改字段省略，后端沿用当前生效值；只改名无需询问简介或重新上传图片。传入值必须非空白，不能用 null/空串清除字段。名称、简介各最多 14 个字符，收到用户输入立即计数；超限提供精简建议，不能静默截断。

查询返回的 `description` 对应 `slogan`；`iconUrl/coverUrl` 不能当作 fileId。仅更换图片时才检查图片并使用上传回执的 fileId。

只改名的 `edit.json`：

```json
{
  "appId": "REPLACE_WITH_EXISTING_APP_ID",
  "appName": "今日运势预测"
}
```

替换真实 appId，先 dry-run：

```bash
redapp_managed edit --source thirdAgent --file "./edit.json" --dry-run
```

核对计划并取得用户授权后，用同一文件和真实 planHash 执行：

```bash
redapp_managed edit --source thirdAgent --file "./edit.json" --confirm "REPLACE_WITH_DRY_RUN_PLAN_HASH"
```

编辑仍进入审核流程，之后用 status 核对。局部编辑依赖后端 validateBaseInfo 修复上线；若旧服务仍拒绝缺省字段，报告部署差异，不能猜测 fileId 或自动重试。更换代码包走 submit 新版本。

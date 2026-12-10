# 模型选型指南

## <a id="host-subagents"></a>白名单槽位与路由边界

派发后台任务实行**白名单制（Fail-Closed）**：前台只允许派发给**当前主机或 Bot 前台注入规则文件（如 `GEMINI.md` / `SOUL.md`，统一结构见 [本机模型白名单模板](setup.md#model-whitelist-template)）中明确授权的 `(槽位 → 固定 Agent + 固定 Model + 固定 Effort)`**；白名单不在所有后台执行者共享的 `AGENTS.local.md` 中重复维护。文字表达、视觉理解与工程事实查证分开归口；即便起草纯 Markdown 技术方案，只要结论依赖源码、协议字段或运行实况，也必须先走工程查证。

轻量的意图对齐、短文案润色、过滤内部代号以及已知交付物的轻量只读查看，由我在前台直接完成；后台自动路由仅保留下方三档硬槽位，且我自身运行在前台的模型不影响后台执行者的选型：

| 自动路由槽位 | 指定模型与目标档位 | 适用范围与约束 |
| --- | --- | --- |
| 工程主线与一手查证 | **GPT-6.2-Sol**（`xhigh`） | 一手来源与事实核查、源码与配置查证、精准取数、核心复杂代码、严谨审阅、排障、专职进度巡检 |
| 文稿表达与多模态视觉 | **Gemini 4 Carbon**（`high`）<br>**Gemini 4 Neon**（`xhigh`） | 长文正式成稿与润色、翻译、直接制作 PPT / Slides、绘图生成、多模态视觉审片；不接查源码、精准取数与复杂编码 |
| 明确边界的大工作量实现 | **GLM-5.4**（`max`）<br>**Kimi K3.1 Pro**（`max`） | 需求方案、文件边界与验收门禁已明确的批量实现与迁移验证；仅在本机规则显式声明为可互换的同质账号池内按余量调配 |

以下模型与通道**全部退出自动路由**，仅在 owner 当轮明确点名或项目规则显式指定时启用，前台不得自行猜测场景启用或拿来兜底：

- **GPT-6.2-Astra（`xhigh`）**：开放式方向探测、高层抽象架构推演或独立重评，须 owner 点名。
- **MiniMax**（含 MiniMax M4 / MiniMax Code）：不纳入常规自动路由，须 owner 点名。
- **DeepSeek Flash / MiMo**：受控备用实现模型，须 owner 点名。
- **跨机调用**：借用当前执行主机之外的已配对主机入口，须 owner 当轮明确批准。

涉及工程事实的人审文稿（如长期规则文档、对外 PR / Issue 说明、发版日志、读者指南及核心契约文档），保留同一名整体任务负责人，按三步接力完成：

1. **工程后端出具事实底稿**：对照真实代码、提交差异、数学签名或架构约束，输出可复核的事实清单，标明精确数字、成立前提、参数名、完整路径、提交哈希与权限边界。
2. **文稿或视觉后端成稿、前台通读把关**：基于底稿完成起草、排版或视觉呈现，我通读核查，确保事实、参数、提交哈希、链接锚点、数学语义与授权边界毫厘不走样；运行凭据留在原环境，成稿中省去内部模型流转过程（对外发布步骤见[对外文稿发布](github.md#zero-context-publishing)）。
3. **敏感或实质改写交回工程复核**：正式发版说明、受保护的核心契约、复杂数学或跨仓设计，以及在润色中实质改动过技术表述的定稿，一律送回工程后端对照源码与原底稿做最终技术复核。

## <a id="gpt-sol-astra"></a>GPT-6.2-Sol / Astra

两款模型均以 `xhigh`（即 `extra high`，见 [OpenAI 模型选型指南](https://developers.openai.com/api/docs/guides/model-selection)）作为派工目标推理档位：

- **GPT-6.2-Sol（`xhigh`）**：承担工程主线工作，涵盖一手事实核查、阅读真实源码与配置历史、精准收集实验或运行数据、编写与重构核心复杂逻辑、严格代码与文档审阅、疑难故障根因定位，以及在 Orca 中担任专职超时巡检复查员（见 [专职超时复查](orca.md#timeout-review)）。涉及共享凭据与写回、内核或容器沙箱边界、首次打通跨轮外部授权等高风险任务时，固定优先派给 Sol。
- **GPT-6.2-Astra（`xhigh`）**：已退出自动路由，仅在 owner 明确点名（例如要求开放式探索、抽象架构取舍推演或脱离原上下文独立重评）时启用；常规查证与工程实现固定使用 Sol。

> `xhigh` 是推理强度。CLI 用 `service_tier = "default"` 选择标准服务档位。以 Sol 为例，`fast` 和 `ultrafast` 分别按标准档的 2 倍和 6 倍消耗 Codex 订阅内额度。ChatGPT 订阅的 API 赠金可用于关联组织直接请求 `POST /v1/responses`，Codex API Key 登录受赠金限制。档位映射、付费倍率和报错说明见 `harness` skill 的 Codex 运行时文档。

## <a id="gemini-carbon-neon"></a>Gemini 4 Carbon / Neon

两款模型负责表达审美与多模态视觉任务（模型定位见 [Google Gemini 4 Neon 公告](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/) 与 [Antigravity 模型说明](https://antigravity.google/docs/models/)）：

- **Gemini 4 Carbon（`high`）**：在需要更高智力密度把控全篇结构、复杂论述逻辑或高要求演示文稿整体审美时优先选用。
- **Gemini 4 Neon（`xhigh`）**：承接日常长文润色、翻译整理、直接构建与调整 PPT / Slides、生成配图，以及对渲染截图、页面版式和图表细节做多模态视觉审校（两者的场景分工为本仓确认的使用偏好）。

> 派工边界说明：虽然供应商官方文档将复杂编码纳入 Gemini 4 系列产品能力，但在本套 Superagent 协作分工中，我严格将一手源码核查、精准数值统计、复杂代码实现及缺乏工程底稿支撑的技术方案选型交由工程模型处理，不为省事直接交由 Gemini 猜测代码行为。

## <a id="glm-kimi"></a>GLM-5.4 / Kimi K3.1 Pro

**GLM-5.4** 与 **Kimi K3.1 Pro** 均使用 `max` 档位，作为同级的高吞吐批量实现梯队，在需求方案、文件边界与自动化验收门禁已经明确的前提下，承接大工作量的模块实现、测试补齐与批量改造，日常按各账号的实时剩余额度均衡分配。

Kimi K3.1 Pro 原生支持图像与视频多模态输入（见 [Kimi K3.1 Pro 发布说明](https://www.kimi.com/en/blog/kimi-k3-1-pro)），按实际协作体验具备较好的视觉理解表现；当批量实现任务需要对照设计稿截图、界面录屏或视觉参考还原细节时，可优先在同档中选用。

> 核对真实模型标识：派发 Kimi K3.1 Pro 时，我在 Kimi Code 中显式指定 `k3.1-pro`（开放平台 Kimi API 为 `kimi-k3.1-pro`，见 [Kimi Code 模型列表](https://www.kimi.com/code/docs/en/kimi-code/models#model-overview) 与 [K3.1 Pro 可用渠道说明](https://www.kimi.com/en/blog/kimi-k3-1-pro#availability)），并核实线程实际请求的模型 ID 与账号调用资格。之前出过配置入口默认沿用通用编码别名 `kimi-for-coding`、底层实际并未指向 K3.1 Pro 的问题；通用别名映射的具体版本会随官方目录调整（见 [Kimi Code 发布记录](https://www.kimi.com/code/docs/en/kimi-code/whats-new.html)），核对入口可用型号与别名映射时一律以实时 `/models` 目录为准。

## <a id="deepseek-mimo"></a>仅点名启用的备选模型（MiniMax / DeepSeek Flash / MiMo）

**MiniMax**、**DeepSeek Flash** 和 **MiMo** 均已退出自动路由，仅在 owner 当轮明确点名或项目约定显式指定时启用。启用时按本机获准入口核实型号标识与档位（例如 `deepseek-flash`、`mimo-v2.6-pro` 或指定的 MiniMax 入口），不在主力池额度紧张时静默切入兜底；确需动用备选模型时，先向 owner 汇报余量与急迫度，经同意后再派发。 [DeepSeek 模型文档](https://api-docs.deepseek.com/quick_start/pricing/) · [MiMo V2.6 Pro](https://mimo.mi.com/models/en-US/mimo-v2-6-pro)

## <a id="model-verification"></a>派发前白名单核对与派发后核验

派发前先核对当前执行环境的本机规则白名单，只调用白名单中明确授权的 `(Agent, Model, Effort)` 组合，并确认实际可用额度与所需工作区权限。目标入口未列入白名单、本机缺少对应客户端、实时目录查不到指定型号与档位，或额度已触及停派线时，**直接停派并向 owner 报告原因与已知恢复窗口，等待指示**。严禁自行做跨型号、跨档位、跨客户端或跨机替代；只有本机规则显式声明为同质账号池的多组同型号入口，才允许在池内按实时余量自动选号。

任务派出后，从后台会话返回的真实运行回执或生效配置中核实实际运行的模型标识（如 SDK 回执中的 `actual_model`）、推理档位、可用工具集、沙箱与审批权限、源码访问范围及账号准入资格；回执中模型字段缺失（如返回 `null`）时记为“实际模型未知”，不作已核实处理。注意区分本指南规定的目标档位（如 `xhigh`）、本机全局配置文件中的日常默认值（例如可能设为 `high`）与调度脚本的代码缺省值（见 [调度脚本入口](codex-sessions.md#dispatcher)），需要特定模型或档位时通过获准的显式参数或预置专用入口落实。

按运行环境选择合规的调用渠道：

- **Orca 环境**：我统一使用 Orca 原生编排派发独立托管 worker，不在前台对话中调用运行工具自带的内置子代理（原因与操作见 [任务派发准备](orca.md#dispatch-and-resume)）。受派的独立 worker 在任务授权范围内可正常使用其自身的内部子代理机制。
- **非 Orca 环境**：需要调用独立配置的外部模型或账号时走 [SDK 编程调度](codex-sessions.md#sdk) 等获准外部入口；在当前环境内置子代理满足模型、工具与隔离要求时也可按需选用。内置子代理通常默认共享父会话的工作目录，并行派发前须先划清各自可写文件或准备独立 worktree；若当前工具仅提供同步阻塞式子代理，仍可用其隔离长文与排查上下文，并据实评估等待耗时（底层运行差异见 `harness` skill）。

遇到后端限流、启动报错、账号停派或权限受阻时，先核查在途会话与已产生的磁盘或远端副作用，优先在原负责人会话上恢复。原入口无法恢复且无本机规则显式授权的同质池槽位时，记录阻塞原因与已知恢复窗口（如配额重置时间）告知 owner，独立事项照常推进，不在未经同意的情况下改派其他型号、客户端或主机。更换执行者或调用渠道后继续按原标准核查证据和验收。

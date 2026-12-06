# GitHub 协作指南

## <a id="shared-issue-panel"></a>Projects 面板细则

在 GitHub 上协同推进多任务或多仓库开发时，遵循 [外部看板协同](dashboard.md#dashboard-decoupling) 的解耦原则与多人防覆盖契约，结合 GitHub Projects v2 与真实 Issue / PR 的产品特性组织信息。

### <a id="panel-surfaces"></a>面板载体分工

优先以 **GitHub Projects v2 面板**作为结构化工作项与流转状态的单一事实源，按职责拆分四类信息载体，避免在单张 Issue 正文里手工维护易滞后的长表格：

| 信息载体 | 承载内容与维护边界 |
| --- | --- |
| **结构化字段与保存视图** | 将未明确暂缓的开放 Issue 与 PR（含准备中的活跃草稿 PR）统一纳入面板；保留少量核心视图（如跨仓总表视图与按状态分列的看板视图），优先利用内置分组（`Group by`）、侧栏切片（`Slice by`）、过滤查询与父子单（`Sub-issues`）组织层次（见 [Customizing views in your project](https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project)）。直接复用原生的仓库、标题、负责人、标签与合并状态元数据；需多人讨论与持续追踪的任务使用真实 Issue，不用无评论区的纯草稿条目 |
| **面板 `README` 与短说明** | 仅存放长期稳定的面板定位、视图导览、字段定义与协作要求，不堆放随轮次刷新的动态基线或逐单明细。需要外部可审计的修改历史时，可在受控仓库维护本地 Git 镜像，按 [多人共写防覆盖](dashboard.md#shared-writes) 每次先拉取线上最新文本合入网页端人工改动并单独提交留档，再编辑推送 |
| **`Status Updates`（阶段快照）** | 按关键里程碑单向追加进展快照，正文首行写明带项目约定时区的状态截止时点（如 `截至 YYYY-MM-DD HH:mm UTC+8`），汇总本批变更链接、核心基线、待决事项与下一步安排。勘误时追加新快照并链接原记录。 [Sharing project updates](https://docs.github.com/en/issues/planning-and-tracking-with-projects/sharing-project-updates) · [`ProjectV2StatusUpdate` 对象](https://docs.github.com/en/graphql/reference/projects#object-projectv2statusupdate) |
| **真实 Issue / PR 与薄讨论单** | 承接双向交流：单任务的需求澄清、执行回执与代码行评审留在对应真实 Issue 评论或 PR 评审线程（面板侧栏点开即可直接读写原单据时间线）；需要跨单统筹范围、排期与发布决策时，配一张不塞任务大表、仅保留阶段摘要与全局讨论的薄讨论单，与面板双向互链 |

> 可见性与回退边界：公开 `Status Updates` 仅提供单向状态发布，双向讨论统一落在真实 Issue / PR 或薄讨论单上；保存视图的过滤条件只改变展示范围，不构成访问权限隔离（见 [Managing access to your projects](https://docs.github.com/en/issues/planning-and-tracking-with-projects/managing-your-project/managing-access-to-your-projects)）。无多视图面板或过渡期的单主控 Issue 回退做法见 [平台接入指引](dashboard.md#platform-integration)。

<a id="resource-display"></a>**执行资源与周期额度的按载体展示规则**。仅当 owner 或项目规则针对**具体目标载体及受众范围**明确允许展示执行资源与配额状态时，才按约定采样时点与脱敏规则局部刷新对应区域（原某张旧 Issue 的展示许可不自动横向扩大至整个协作面板、`README` 或 `Status Updates`）：列明账号标识、采样时点、窗口剩余量与重置时点，整数计点窗口保留原单位，采样失败如实标为“未知”，人工保留的重置储备券不计入可用额度；严禁写入凭据、密钥片段、本机私有路径或内部机器与网络拓扑，日常余额波动也不触发阶段快照广播。

### <a id="status-and-ready-gate"></a>状态流转规则

面板默认复用精简状态列，直接通过原单据评论区交办任务并由执行侧同步面板字段，省去人工反复切列的负担：

| 状态 | 含义与流转条件 |
| --- | --- |
| `Todo` | 已登记入板但尚未正式启动的待办项（含准备中的草稿 PR）；新入板条目默认归入此列 |
| `In Progress` | 已在原单据或阶段薄讨论单评论区明确交办并由执行侧实际承接推进，或处于待审修订中的活跃事项；推进期间若遇前置阻塞或方案待拍板，保留 `In Progress` 并在原单据评论区说明原因或附加决策标签（如 `needs:decision`） |
| `Delay` | 项目自定义的挂起状态。发现条目进入 `Delay` 时按 [多人共写防覆盖](dashboard.md#shared-writes) 立即停止后台自动改写；隔离 worktree 中已有实质进度且当前授权覆盖提交、推送与草稿 PR 时，交接到协作仓的远端 `Draft` PR 并在授权内于原单据记下停点，授权不足则原地保留工作树并登记停点。条目回到 `In Progress` 时先核对操作者与伴随评论，确认明确交还执行权后才恢复推进 |
| `Done` | 原 Issue 或 PR 关闭、或 PR 合并后单向归入完结。结合原单据最终状态区分成果合入、取消与未合并关闭 |

采用评论驱动流转时，owner 在具体 Issue / PR 或薄讨论单评论区交代任务，执行侧实际承接后才同步将对应面板条目置为 `In Progress` 并维护关联批次字段。单据进入 `Done` 只表示当前生命周期结束；代码合并、对外发布与批次切换仍须各自核验授权。

#### <a id="built-in-workflows"></a>GitHub Projects 自动化

GitHub Projects v2 的内置自动化在项目页右上角 **Workflows** 菜单中管理：

- **单向完结与双向同步核查**：项目初始化后默认启用 `Item closed` 与 `Pull request merged` 两条工作流，在单据关闭或 PR 合并时把面板 Status 设为 `Done`（见 [Using the built-in automations](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations)）。要落实“仅由真实单据关闭或合并单向结算面板”并防止阶段薄讨论单被顺手关掉，除保持反向 `Auto-close issue` 关闭外，还须核对项目是否开启了新的 `Issue status sync`——启用该同步后，修改 Issue 状态可能改写面板 Status，移动面板卡片也可能反向关闭或重开原 Issue，且关闭映射可能落入 `Not planned`（见 [Syncing statuses with projects](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses#syncing-statuses-with-projects)）。
- **`Auto-add to project` 与多仓补板**：选定仓库和过滤器后，只有此后新建或更新且命中过滤器的单据才会自动入板，启用前已存在的存量单据需另行核查补齐；GitHub 按账户计划限制条数，GitHub Free 最多配置 1 条且单条只能绑定一个仓库过滤器（见 [Adding items automatically](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/adding-items-automatically)）。多仓面板将这一条放在主开发仓，其余仓库由只读监听发现新单据后，交由获准写入的控制端补入面板（本技能自带的监听脚本仅执行只读查询，不直接改写面板）。
- **公开 GraphQL 与界面设置边界**。截至 2026-12-06，公开变更接口只提供删除工作流，创建、修改及启停内置工作流在界面处理。`ProjectV2.workflows` 可读取工作流。视图更新的 `configuration` 只接受 `visibleFieldIds`，Roadmap 的日期字段在网页视图设置中绑定。这与 2026-11-21 对公开 schema 的核查一致。 [删除工作流](https://docs.github.com/en/graphql/reference/projects#mutation-deleteprojectv2workflow) · [视图更新输入](https://docs.github.com/en/graphql/reference/projects#input-object-updateprojectv2viewinput) · [视图配置输入](https://docs.github.com/en/graphql/reference/projects#input-object-projectv2viewconfigurationinput) · [Roadmap 日期字段](https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/customizing-the-roadmap-layout)

> 仅在团队明确启用无人值守的 `Ready` 闸门时，才按状态变化触发派工。触发前核验实际操作者、是否由自动化触发、目标面板、当前任务正文的范围及有效授权。`ProjectV2ItemStatusChangedEvent` 提供可空的 `actor`、`wasAutomated` 与 `project`，本技能自带轮询脚本只观察字段值变化，须另接事件源或回核原始授权记录。初始化存量、从视图筛选继承的值均无触发效力，任务被撤回或正文实质改写时，旧授权失效。 [状态变化事件](https://docs.github.com/en/graphql/reference/projects#object-projectv2itemstatuschangedevent) · [视图筛选继承](https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/filtering-projects)

### <a id="decision-sync-and-closure"></a>外部决策同步

owner 在主对话拍板的范围调整、技术路线与排期决定，剥离本机私有路径、内部机器与网络拓扑、凭据及内部模型流转细节后，及时脱敏同步至任务授权记录、面板状态字段、`Status Updates` 阶段快照或薄讨论单中，让未参与本地对话的外部协作者仅凭线上记录即可掌握最新安排与依据。

往 GitHub 发面板 `README` 介绍、`Status Updates` 阶段快照、正式对外说明或长文，以及所有由文稿后台起草的内容时，后台只能存本地草稿，先交回我审一遍，再按下方 [对外文稿发布](#zero-context-publishing) 的三步流程发出。但假如 owner 已经明确授权某个工程后台盯一张 PR、Issue 或薄讨论单并直接处理日常回复，遇到协作者顺口问起具体的代码或技术问题（比如“这行判断为什么这样写？”）、核对局部细节或给在途 PR 收尾时，这个工程后台查实代码和门禁结果后就可以直接在底下回帖解答或收尾，并顺手同步对应的面板状态，不用连这种常规技术问答都先存草稿交回我审。回帖时用自然简洁的同事口吻直奔具体问题，不带内部脚本代号或机械套话；一旦碰到跨阶段改范围、重大架构取舍、对外发布，或任何超出当前授权边界的提议，仍一律带回主对话请 owner 拍板。

如果这轮由 Orca Bot 的 GitHub 会话触发，回复沿用该会话指定的回帖渠道，核对 Orca 会不会自动转发最终答复，再选择一次投递。 [Orca Bot 外部线程回复规则](https://github.com/stablyai/orca/blob/v1.4.283/src/main/bots/bot-preamble.ts#L62-L67)

## <a id="zero-context-publishing"></a>对外文稿发布

发往协作面板（`README`、`Status Updates`）、讨论单或任意 Issue / PR 的正式对外文稿，必须按**零会话上下文**起草，确保从未读过本地对话的协作者从头看起，也能一次读懂背景、前因后果、每张 PR 在解决什么问题、门禁验证到哪一步以及当前待定事项。去掉主对话临时使用的简称或流水账，涉及仓库、面板视图、Issue、PR、提交与 CI 记录时统一使用说明业务含义的完整 HTTPS Markdown 链接（CI 链接标明所属 PR / 分支与检查项，提交链接先写改动作用再附短 SHA，不堆裸运行号或裸短哈希）。

同时涉及多张 PR 或多项改动时，按协作者的行动预期排定主次：

- **需协作者确认或配合的事项排在最前**：写清与对方直接相关的改动、请对方确认的具体问题，以及后续合入或衔接安排。
- **同步备查事项归在后面**：将外围配套、基础设施或独立支线单独归组，明确注明不阻塞对方当前工作、无需专门费心审阅。

对外文稿按 [能力维度对照](model-selection.md#host-subagents) 由工程后端提供事实底稿、文稿后端起草润色，并严格执行三步审发闭环：

1. **后台只落盘草稿**：文稿后端只将草稿写入本地受控文件，严禁直接调用外部命令改写远端面板或单据。
2. **前台通读把关**：我逐项核对草稿的零上下文可读性、事实与状态截止时点准确性、语义化链接、主次分层及脱敏边界；定稿前若有实质技术改写，按规范送回工程复核并重新通读。
3. **获准发布与回读销账**：确认对外写入授权有效后，按 [多人共写防覆盖](dashboard.md#shared-writes) 核对远端最新内容与起草基线一致，再调用外部命令或受控同步器发布，随后读回线上字段、正文或评论确认一致并核销待同步记录。

## <a id="github-events"></a>事件监听方案

接入 GitHub 外部动态时，按任务目标逐类明确需跟踪的资源端点（面板字段变化、Issue / PR 会话评论、PR Review 与代码行批注、Check Runs / commit status / Actions 运行终态、关闭与合并状态），不凭主 Issue 的单一更新时间推断关联讨论与 CI 均已就绪（各类接入形态的成本对照见 [外部事件分流唤醒](design-patterns.md#external-events)）。

### <a id="github-watch"></a>监听脚本用法

使用已获相应读取权限的 `gh` CLI，在当前 skill 根目录下通过 `uv` 运行 [scripts/github_watch.py](../scripts/github_watch.py)（兼容 Python `>= 3.10`，离线契约测试见 [scripts/tests/test_github_watch.py](../scripts/tests/test_github_watch.py)）。脚本发出的所有 GitHub 请求均为只读查询，运行状态文件保存在重启后仍可访问、仅授权控制者可读写的外部任务目录中。

通过 JSON 配置文件声明 `state_file` 与 `repos`（仓库项可写为 `owner/repo` 字符串或含 `repo` 的对象；配置内的相对状态路径以配置文件所在目录为基准，命令行覆盖路径以当前工作目录为基准）：

| 配置项 | 监听范围与行为 |
| --- | --- |
| 每仓 `numbers` | 固定跟踪的 Issue / PR 编号，覆盖各状态下的单据状态变化与普通会话评论 |
| 每仓 `discover` | `kinds` 可选 `issue`、`pull_request`（缺省关闭）；`states` 可选 `open`、`closed`、`merged`（默认 `open`），单据进入或离开范围均检查状态变化；`comments` 默认为 `true` |
| 每仓 `checks` | 明确跟踪的 PR 编号（自动纳入固定单据），报告当前 PR `HEAD` 上已完成的 Check Run 与终态 commit status |
| 每仓 `run_ids` | 明确跟踪的 Actions `run_id`，首次见到终态即报告，重跑按 `attempt` 区分；仅等单次 CI 时可只配此项 |
| `project_id`、`project_field` | Project v2 GraphQL 节点 ID 与单选字段名（默认 `Status`），持有面板读取权限时分页检查已配置仓库的单据字段变化 |
| `ignore_comment_ids`、`ignore_authors`、`ignore_comment_contains` | 按评论 ID、作者名或正文子串过滤；共用人类账号时优先登记自身已发评论的 ID 防回声 |

命令行 `--repos` 会用一个 JSON 数组整体替换仓库规则，其余顶层配置均可用同名连字符选项覆盖，过滤项可重复传入。默认每 30 秒巡检一轮，单条 `gh` 请求超时 25 秒、最多尝试 4 次（含首次）。暂时性网络错误、服务错误与限流按指数退避，并遵守 GitHub 的等待提示。脚本按评论 ID、更新时间及正文指纹识别新帖和旧帖编辑，默认回看最近完整采样点之前的 120 秒。任一必需分页读取失败时保留上一次完整游标，调整监听目标或过滤范围时另换新状态文件。 [GitHub API 限流规则](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)

```bash
uv run scripts/github_watch.py --config watch.json --init-state
uv run scripts/github_watch.py --config watch.json --once --dry-run
uv run scripts/github_watch.py --config watch.json --watch
uv run scripts/github_watch.py --config watch.json --ack '<batch_id>'
```

- **基线与单次巡检**。 `--init-state` 静默建立初始游标，遇到已初始化的游标或监听范围不匹配时拒绝继续。显式列入 `run_ids` 且已处于终态的运行仍会在下一轮巡检产出一次终态事件。`--once` 巡检一轮，无事件返回 `{"events":[]}`。加 `--dry-run` 只看结果，游标不变。已有待确认批次会优先重放。
- **静默值守与批次确认**：`--watch` 在无变化时静默休眠，检出增量后原子保存新游标与待确认批次，向标准输出打印单行 JSON 并退出 `0`（异常写 stderr 并返回非零）。控制面以 `batch_id` 去重，将事件持久入队后再执行 `--ack`；确认前重启会原样重放同一 `batch_id`。
- **脱敏输出与轮询覆盖边界**。标准输出只含公开事件的 URL、仓库名、编号、作者、更新时间、事件类型及短摘要，面板字段事件还要求面板公开。仅有私有增量时可能只输出 `batch_id` 与空 `events` 数组，获授权的控制端可从受限状态文件的 `pending.entries` 读取必要元数据。评论正文在本地用于比对和过滤，状态文件保存指纹。两个采样点之间往返的状态、被覆盖的中间编辑、已删除评论、面板移出，以及 PR Review 和代码行内批注，须另接覆盖相应变化的事件源或审计源。 [GitHub Issue 评论 API](https://docs.github.com/en/rest/issues/comments)

### <a id="host-recovery"></a>游标断点续跑

跨轮次等候评论、面板变化或长时 CI 时，严格分离**脚本采集落盘**、**控制面持久收件（`--ack`）**与**原会话业务处理核销**三层状态，按四步闭环：

1. **登记等候对象**：记录当前运行工具、账号、原生会话 ID（如 Codex `thread_id`）、工作区路径、分支、有效授权、监听配置与回传入口；等候 CI 时一并记下仓库、PR、受测 `HEAD` SHA、`run_id` 与 `attempt`。后台挂起无模型监听器后正常结束当前回合。
2. **选用已验证的唤醒通道**：具备可靠异步后台完成通知的环境直接用完成通知接回真实增量；Antigravity 环境可搭配有界 `/schedule` 做到期兜底（每次定时触发均启动模型回合，后台任务与 `IsDaemon` 的存活边界须按具体构建实测，见 [Antigravity Schedule 文档](https://antigravity.google/docs/commands/schedule/)）；需要跨终端退出或进程重启时交由获准的常驻控制器托管，缺乏自动唤醒时保留待确认批次，待原会话下次恢复时读回。
3. **先查实况再恢复原会话**：断线或重启后，先读取任务台账、监听进程归属、待确认批次、最新持久事件、活动回合与工具子进程，并核对工作区 `HEAD`、未提交改动及远端已产生的副作用。原写者仍活跃时交回原写者处理，确认释放写锁后才恢复原会话：Antigravity 从原入口重开已登记会话并核实后台任务，Claude Code 使用 `claude --resume <id>`（见 [Claude Code CLI 参考](https://code.claude.com/docs/en/cli-reference#cli-flags)），GitHub Copilot CLI 使用 `copilot --resume=<id>`（见 [Copilot 会话恢复文档](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/chronicle)），独立 Codex 按 [队列投递恢复](codex-sessions.md#delivery-and-resume) 执行（底层恢复细节由 `harness` skill 维护）；原会话记录不可达时保留停点并按交接授权处理。
4. **读回线上事实并续挂**：收到唤醒批次后，回到线上读取原评论、面板字段或核实 CI 的 `run_id`、`attempt`、结论与当前 PR `HEAD` 是否一致；确认事件已送入原会话且预期动作验收无误后核销业务待办，继续沿原游标挂起下一轮监听（投产前分别验证无变化静默、真实事件唤醒、旧写者退出与重启批次重放）。

<a id="orca-watch"></a>**Orca 托管监听与自动化衔接**。在 Orca 环境中，先按 `orca-cli` 的自动化指南检查 `automations`（如 GitHub 连接器事件或 `watch-pr`）是否已满足监听需求；需要自定义多仓或细粒度轮询时，在专用 Orca 终端内运行：

```bash
uv run scripts/github_watch.py --config "$watch_config" --watch
```

监听器检出增量保存批次并退出后，由持有该监听任务的协调者通过原生 `orchestration send` 向目标邮箱发送 `batch_id` 并登记邮件回执，确认送达后再用同一配置执行 `--ack` 并按需续挂；暂无需打断或无法送达时保留待确认批次，重启后先对账原请求与邮箱（已确认送达的批次只补 `--ack`）。停止监听时，先核实 `github_watch.py` 及其派生的 `gh` 子进程已完全退出，再关闭登记的专用终端。若使用 `automations` 定时触发配合 `precheck` 做周期巡检，留意手动执行 `automations run` 会跳过 `precheck`（单次任务的到期巡检分工见 [专职超时复查](orca.md#timeout-review)）。

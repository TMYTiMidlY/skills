# 存储后端：介质、阵列与网络链路

[存储层次](layers.md)最底下那一层——数据最终落在什么介质上、经过哪种阵列、是不是还要跨一段网络。这一层拉开的差距是**三个数量级**，远超上面任何一层：同一套 fio 参数下，本地 SSD 镜像的 fsync 比千兆 iSCSI LUN 快 1600 倍，比本地 HDD 阵列快 83 倍。

本篇分两段：[本地介质与阵列](#media)讲盘是什么、RAID 卡做了什么、缓存什么时候会骗你；[网络块存储](#network)讲一条千兆 iSCSI 链路在其中占多少，以及怎么把网络与磁盘的贡献拆开。

全篇数字出自同一次实测，环境定义见 [benchmark.md](benchmark.md#testbed)。

## <a id="media"></a>本地介质与阵列

### <a id="identify-media"></a>介质与阵列状态的识别

在测之前得先知道手上是什么盘，这一步比想象中容易搞错。

Linux 有个 `rotational` 标志（`lsblk` 里的 `ROTA` 列），1 表示机械盘、0 表示固态盘。但**盘接在硬 RAID 卡后面时这个值不可信**：RAID 卡把物理介质挡住了，内核只看到一个虚拟磁盘，一律标成 rotational。

`<多盘服务器>` 上两个阵列都报 `ROTA=1`，看起来全是机械盘，问 RAID 卡才知道其中一个是**两片企业级 SATA SSD 做的镜像**：

```bash
# LSI / Broadcom / AVAGO 系列 RAID 卡（storcli 需 root）
storcli64 /c0/vall show          # 虚拟盘：RAID 级别、缓存策略
storcli64 /c0/eall/sall show     # 物理盘：Med 列才是真的介质类型（SSD / HDD）
```

`storcli` 顺带会告诉你两件对数据库很关键的事：

- **写缓存策略**（WriteBack / WriteThrough）
- **缓存保护模块的健康状况**（CacheVault / BBU）

实测中 HDD 阵列配置的是 WriteBack，但**保护模块已损坏**，于是控制器自动降级成 WriteThrough——没有掉电保护就不敢开回写。结果是随机写和 fsync 慢得像裸盘。这种降级不会有任何报警，只能主动去查。

> 一个别人常踩的坑：保护模块坏了，有人会强行把策略改回 WriteBack 来「恢复性能」。**别这么干**——那等于拿掉电时的数据完整性换速度，对数据库是致命的。

### <a id="raid-write-penalty"></a>校验型 RAID 的写惩罚

`<NAS>` 上读写速度差得很多：

| | 读 | 写 | 比值 |
|---|---|---|---|
| 顺序 | 106 MB/s | **34 MB/s** | 3.1× |
| 随机（QD=32） | 1,462 IOPS | **646 IOPS** | 2.3× |

校验型阵列的写惩罚可解释一部分读写差异。即使链路是全双工千兆，仍需核对[两侧接口和协议栈](#link-ceiling)及阵列计数，才能归因。

带校验的 RAID（RAID5 / RAID6，以及各家 NAS 的混合 RAID 变体）每写一小块数据，实际要做四件事：读旧数据、读旧校验、算新校验、写回两份。所以随机写天然比读慢好几倍。不带校验的 RAID10 没有这个问题，代价是容量减半。

`<多盘服务器>` 的 8 盘 RAID50 是同一类结构（条带套 RAID5），叠加上一节那个降级成 WriteThrough 的缓存，就是它 fsync 慢到 7.4 ms 的来源。

### <a id="write-cache-breakdown"></a>写缓存打穿与 checkpoint 停滞

按[写缓存对 fsync 读数的干扰](benchmark.md#write-cache-bias)那节的两种测法，在 `<NAS>` 上同样跑「8K 写 + fsync」，结果差 **64 倍**：

| 测法 | 单次 fsync |
|---|---|
| 小量**顺序**写（总共 2.4 MB） | **2.22 ms** |
| 8 GB 范围内**随机**写 | **143 ms** |

**这解释了一次真实事故**：这个库的容器被强制移除后触发崩溃恢复，WAL redo 阶段约 56 秒正常跑完，随后进入 `checkpoint starting: end-of-recovery immediate wait`，二十多分钟看起来像死机。它最终自己跑完了，日志给出精确耗时：

```
checkpoint complete: wrote 1514626 buffers (24.1%); ...
write=675.878 s, sync=727.911 s, total=1406.334 s;
sync files=79, longest=565.499 s, average=9.186 s
```

150 万个脏页远超缓存容量，于是每一笔都在等盘：**单个文件的 fsync 最长 565 秒**，整个 checkpoint **1406 秒**。

事故里更值钱的是诊断层面的教训——**当时判定为「卡死」，这个判断是错的**：

- checkpointer 进程长期处于 `Ds`（不可中断磁盘睡眠）、CPU 恒 0%，`docker stats` 的 BlockIO 字节计数器连续 21 分钟分毫不变。**这组证据无法区分「真卡死」和「单次操作巨慢但仍在推进」**——在任何有限长的观测窗口里，两者表现完全一样。
- 观察窗口必须和怀疑的**单次操作耗时量级**匹配。怀疑卡在一次 fsync，而这套存储单次 fsync 可以要 9 分钟，那 21 分钟的窗口在统计上根本不够长。
- 所以**别去二次强杀正在 fsync 的 PostgreSQL**——只会让它再崩一次，进入同样的恢复循环。要实锤，去看逐次更新的底层计数（如 `/proc/<pid>/io` 的 `rchar` / `wchar`），或者干脆等日志吐出精确耗时。

> 完整排查过程与当时的错误推理记录见 `mess` skill 的 NAS / iSCSI 已知坑章节。

也就是说，2.22 ms 那个数字如果被当成选型依据，会低估真实提交延迟整整两个数量级。

### <a id="media-benchmark"></a>后端横向实测

同一套 fio 参数（8K 块）下三套存储的对比：

| 指标 | 企业级 SATA SSD<br>（2 片 RAID1） | 大容量 HDD 阵列<br>（8 片 RAID50） | `<NAS>` iSCSI<br>（千兆网） |
|---|---|---|---|
| **fsync 延迟** | **0.089 ms** | 7.4 ms | **143 ms**（随机写下） |
| 同步提交吞吐 | 3,550 /s | 109 /s | ~7 /s |
| 随机写 IOPS | 39,448 | 1,446 | 646 |
| 随机读 IOPS | 89,285 | —（缓存污染） | 1,462 |
| 顺序读 | 572 MB/s | **1,214 MB/s** | 106 MB/s |
| 顺序写 | — | — | 34 MB/s |

用 fsync 延迟这一列排序，差距是压倒性的：SSD 比 `<NAS>` 快 **1600 倍**，比 HDD 阵列快 **83 倍**。对照[容器那一章](layers.md#container-measured)的结论——换介质带来的是三个数量级，换部署方式带来的是测不出来。

两个反直觉的点：

- **HDD 阵列的顺序读（1,214 MB/s）是 SSD（572 MB/s）的两倍多**——八盘并发的带宽优势。但这个数对数据库没用，正是[数据库敏感的 I/O 指标](benchmark.md#io-metrics)那节要防的误判。
- **`<NAS>` 的随机读 IOPS（1,462）比本地 HDD 阵列（1,446）还略高**——盘数和缓存配置的差异，网络存储不必然更差。

真正拉开差距的始终是 fsync 那一行。

### <a id="tiering-rule"></a>固态与机械混用时的分层判据

有快盘也有大盘时，按**负载形状**而不是按"重要程度"分：

- **必须上固态**：一切 fsync 密集或随机小 I/O 的东西——事务日志 / WAL、各类索引、元数据、排序与哈希溢出的临时文件。这些正是[后端横向实测](#media-benchmark)里差 83～1600 倍的那一列。
- **可以下机械**：只读的、靠大块顺序扫描的冷数据。HDD 阵列的顺序读反而是 SSD 的两倍多，这类负载放机械盘不吃亏。
- **别把临时文件放机械盘**：大排序 / 哈希溢出写的是随机块，把最痛的负载送去最慢的地方。

判据本身与具体数据库无关；PostgreSQL 用 tablespace 落实这套分层的语法与两种部署下的成本对照，见 `software` skill 的 PostgreSQL 存储工程章节。

## <a id="network"></a>网络块存储：千兆 iSCSI

`<NAS>` 的数难看，多少要归网络？这一段把网络的贡献单独摘出来。

### <a id="link-composition"></a>链路的完整构成

`<NAS>` 不是直连宿主的块设备，中间隔了好几层，量出来的每个数都含这一整串的开销：

```
NAS 后端阵列 → iSCSI Target/LUN → 千兆以太网 → Windows iSCSI Initiator
  → wsl --mount --bare → WSL2 里的 /dev/sdX（整盘 ext4、无分区表）→ 容器数据卷
```

历史 fio 测量从 WSL2 的块设备或其文件系统发起。空洞读的 0.95 ms 包含客户端虚拟块设备、
iSCSI 协议栈、网络及存储端处理。用它作为[同一链路上的快速路径对照](#bottleneck-attribution)。

链路长还带来一类与性能无关、却容易被当成性能问题的故障：中间任何一层的地址或设备名变了，块设备直接从 WSL 里消失，看起来像"存储挂了"。这类排查（NAS 换 IP 后 iSCSI 登录死锁、端口探测出现假阳性、Windows 持久化目标钉死旧地址）见 `mess` skill 的 NAS / iSCSI 已知坑章节。

### <a id="link-ceiling"></a>链路的理论上限与延迟构成

千兆以太网的标称速率为 125 MB/s。计入以太网、IP、TCP 和 iSCSI 封装后，这条链路的有效数据
吞吐上限估计在 112 MB/s 左右。用接口吞吐和实际协议配置复核，特别注意 MTU、方向性拥塞及主机
协议栈开销。全双工支持双向同时传输，实测读写差异仍需分别检查网络路径和[阵列写入开销](#raid-write-penalty)。

### <a id="hole-read"></a>精简置备空洞读法

精简置备 LUN 的未分配区可能由后端快速返回零。用阵列或 LUN 的分配映射确认两个区间，并用后端
I/O 和缓存计数核对实际路径。逻辑偏移超过已用容量无法确认该区间未分配。已分配区也可能命中缓存。

仅在明确获准读取的 LUN 上测试。先核对块设备、总容量、扇区对齐、两段偏移和范围，保证每次读取都
留在已核实的区间内。将设备填入 `DEVICE`，分别把区间起点填入 `ALLOCATED_OFFSET` 和
`UNALLOCATED_OFFSET`，把两个区间共同可用的长度填入 `RANGE_SIZE`。

```bash
test -b "${DEVICE:?请先确认获准读取的 LUN}" || exit 1
: "${ALLOCATED_OFFSET:?请先核对已分配区偏移}" "${UNALLOCATED_OFFSET:?请先核对未分配区偏移}"
: "${RANGE_SIZE:?请先核对共同测试范围}"
fio --name=allocated --filename="$DEVICE" --rw=randread --bs=4k \
    --readonly --allow_file_create=0 --iodepth=1 --direct=1 \
    --offset="$ALLOCATED_OFFSET" --size="$RANGE_SIZE" --runtime=15 --time_based || exit 1
fio --name=unallocated --filename="$DEVICE" --rw=randread --bs=4k \
    --readonly --allow_file_create=0 --iodepth=1 --direct=1 \
    --offset="$UNALLOCATED_OFFSET" --size="$RANGE_SIZE" --runtime=15 --time_based
```

### <a id="bottleneck-attribution"></a>分离结果与瓶颈归属

`<NAS>` 上的结果（LUN 名义 3 TB、实用 435 GB）：

| 指标 | 已分配区 | 未分配区 |
|---|---|---|
| 4 KiB 随机读单次延迟 | 24.46 ms | 0.95 ms |
| 4 KiB 随机读 QD=32 的 IOPS | 1,462 | 21,994 |
| 顺序读 | 106.1 MB/s | 112.5 MB/s |

约 23.5 ms 是两种读路径的端到端差值，其中可能包括介质访问、排队和后端处理。快速路径的 IOPS
不能用于估计存储端 CPU 余量。顺序读更接近[链路估算上限](#link-ceiling)，链路带宽是可优先
验证的假设。复测同时记录链路利用率、后端 I/O、两端 CPU、缓存状态和实际队列深度。

### <a id="qd-sweep"></a>队列深度扫描下的顺序读

同一套 `<NAS>` 存储，只改队列深度，顺序读的结果是：

| 队列深度 | 顺序读速度 |
|---|---|
| QD=1 | 78 MB/s |
| QD=8 | 105 MB/s |
| QD=32 | 106 MB/s |

从 QD=1 到 QD=8，fio 顺序读提高了约 35%，到 QD=32 提高了约 36%。早期 `dd` 测得 76 MB/s，
接近这次 fio 的 QD=1 读数。两者的实际设备队列深度需要各自核对。

QD=8 后吞吐接近平台期，读数也接近[估算的千兆链路上限](#link-ceiling)，因此链路带宽是优先验证的假设。要确认瓶颈，复测时同时记录链路利用率、fio 实际队列深度分布、设备吞吐和延迟、CPU 与限速设置。见[队列深度的语义与瓶颈判读](benchmark.md#queue-depth)。

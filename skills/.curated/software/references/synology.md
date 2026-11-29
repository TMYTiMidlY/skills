# 群晖 NAS（DSM / QuickConnect / WireGuard）

面向群晖 DSM 7.x 的网络访问排障、QuickConnect 与 DSM Web API 自动化、无第三方内核模块的用户态 WireGuard 容器接入，以及隧道打通后的 SSH 与文件客户端接入。

> 本文实测记录取自 `DS923+`（`linux/amd64`）、`DSM 7.2.2-72806`、`Container Manager 24.0.2-1543`；涉及具体版本、行为差异或未直接证实的推断均在对应段落注明。具体部署的域名、IP、账号、共享目录与密钥由各环境私密保管，正文统一使用占位符。

## <a id="access-boundaries"></a>接入协议边界与访问路径选型

### <a id="lan-vs-acl"></a>LAN 地址变更与跨网段策略阻断的分层排查

旧 SMB 挂载失效时，先区分「旧挂载尚未触发或地址过期」与「跨网段路由或 ACL 阻断」，避免在底层的 TCP 建连未通前反复排查 SMB 凭据或目录权限：

1. **只读核查现有挂载与自动挂载单元**：通过 `findmnt --kernel --raw --noheadings -o TARGET,FSTYPE`、`systemctl status` 与 `/etc/fstab` 检查挂载状态（CIFS 与 `x-systemd.automount` 配置见 [挂载与文件共享](mount.md)）。当挂载点在内核中仅显示 `autofs`、`.automount` 为 `active (waiting)` 且 `.mount` 为 `inactive (dead)` 时，表示按需挂载尚未建立；排查阶段直接读元数据而不对挂载目录执行 `ls`/`stat`，可避免触发阻塞。
2. **核实 NAS 当前真实 LAN 地址与掩码**：从 DSM「控制面板 → 信息中心 → 网络」或通过 QuickConnect 只读 API（见 [接口发现、只读盘点与会话传递](#api-discovery-auth)）确认 NAS 当前的 `<NAS_LAN_IP>`、子网掩码与默认网关，判断旧配置地址是否已漂移。
3. **验证选路与有界 TCP 探测**：在客户端执行 `ip -4 route get <NAS_LAN_IP>` 核对实际出接口，并对目标服务端口执行有界探测（如 `nc -nvz -w 4 <NAS_LAN_IP> 445`，以及 DSM HTTPS `5001`、WebDAV HTTPS `5006`）。

如果针对真实 `<NAS_LAN_IP>` 的 TCP 探测在客户端网段内多台主机（含 Linux/WSL 与宿主机）均稳定超时（`timed out: Operation now in progress`），说明故障范围超出单机或 WSL NAT，属于上游路由缺失、回程不通或跨 VLAN/防火墙 ACL 阻断。此时先从 NAS 同网段主机确认端口监听与共享状态，再决定是协调网络策略放行，还是从 NAS 侧主动接入私有组网。

### <a id="quickconnect-scope"></a>QuickConnect 协议范围与路径选型

QuickConnect 按优先级尝试局域网直连、公网打洞与区域中继回退，见 [群晖 QuickConnect 白皮书](https://global.synologydownload.com/download/Document/Software/WhitePaper/Os/DSM/All/enu/Synology_QuickConnect_White_Paper_enu.pdf)。其协议边界明确限定于 DSM 网页、File Station 及 Synology 官方应用，不能作为标准 SMB、WebDAV 或 SFTP 客户端端点，详见 [QuickConnect 支持服务清单](https://kb.synology.com/en-global/DSM/tutorial/Which_services_support_QuickConnect) 与 [群晖 WebDAV 连接排障](https://kb.synology.com/en-global/DSM/tutorial/How_to_fix_WebDAV_connection_issues)。

| 访问路径 | 是否需要改动 NAS / 网络配置 | 适用协议与客户端 | 带宽、权限与适用场景 |
| --- | --- | --- | --- |
| QuickConnect 网页与 File Station API | 无需改动 | DSM 网页、File Station Web API（HTTPS） | 适合免改动只读盘点、确认共享路径与少量文件拉取；走区域中继时带宽受限，且受 2FA 与会话过期约束 |
| Synology Drive 桌面单向同步 | 需已安装 Drive Server 且将目标共享设为团队文件夹 | 官方 Drive Client（支持 QuickConnect ID），见 [Drive 桌面同步说明](https://kb.synology.com/en-global/DSM/tutorial/How_to_sync_files_between_Synology_NAS_and_your_computer_using_Drive_desktop) | 适合允许本地保留副本、需离线读文件的桌面环境；受同步延迟、客户端在线状态与中继带宽影响 |
| 内网直连 SMB / 私网 HTTPS WebDAV / SFTP | 需恢复内网路由与端口放行 | `rclone`、CIFS、`ssh`/`sftp`（端口见 [群晖服务端口说明](https://kb.synology.com/en-global/DSM/tutorial/What_network_ports_are_used_by_Synology_services)） | 路径最短、大文件与高频目录操作最稳；宜分配最小权限专用账号 |
| NAS 主动接入现有 WireGuard（容器用户态） | 需在 DSM 启动容器并在中心节点登记对端 | 标准 SMB（`445`）、SSH（`22`）、DSM（`5000`/`5001`）等 | 跨网段 ACL 无法调整且已有 WireGuard 组网时的长期方案；见 [DSM 容器化用户态 WireGuard 接入](#wireguard-container)，中心节点配置与防火墙转用 `network` skill |
| Tailscale 官方 SPK | 需在套件中心安装并加入 tailnet | Tailscale 私网可达的 SMB / SSH / WebDAV | 适合无自建 WireGuard 中心节点或 NAS 侧固定 UDP 握手不稳的场景，见 [Tailscale 群晖集成](https://tailscale.com/docs/integrations/synology) |

## <a id="dsm-web-api"></a>QuickConnect 与 DSM Web API 自动化

### <a id="api-discovery-auth"></a>接口发现、只读盘点与会话传递

在尚未打通内网或私有组网时，可通过 QuickConnect HTTPS 入口完成免配置的只读盘点与文件操作，标准调用链路如下：

1. **动态发现接口**：向 `/webapi/entry.cgi` 发送 `SYNO.API.Info`（`version=1`、`method=query`），按需查询目标 API 的实际 `path`、`minVersion`、`maxVersion` 与 `requestFormat`（`JSON` 或普通表单）。
2. **登录获取会话**：调用 `SYNO.API.Auth`（`method=login`、`session=FileStation`、`format=sid`、`enable_syno_token=yes`，开启 2FA 时传入 `otp_code` 或设备令牌）。凭据与已保存的会话文件均置于权限 `0600` 的私有文件并在受控客户端进程内读取，严禁把密码、`sid` 或 `synotoken` 写入 URL 查询串、命令行参数或日志。
3. **只读盘点与下载**：
   - 系统与网络信息：`SYNO.DSM.Info` / `SYNO.Core.System`（机型、DSM 版本）、`SYNO.Core.Network.Interface` / `SYNO.Core.Network.Router.Gateway.List`（实时 LAN IP、掩码、网关）、`SYNO.Core.Package` `list`（已安装套件与状态）。
   - 共享与文件：`SYNO.FileStation.List`（`list_share` 枚举可见共享，`list` 列出子目录，文件路径均为以 `/<共享目录>` 开头的 File Station 虚拟路径）及 `SYNO.FileStation.Download` 拉取样本文件。

经 QuickConnect 入口调用需要认证的 DSM 7.2 API 时，统一通过 HTTP 请求头传递会话，参数放在 `application/x-www-form-urlencoded` POST 请求体中（上传文件用 `SYNO.FileStation.Upload` 的 multipart POST，且按官方要求把文件字段放在表单最后，详见 [Synology File Station API Guide](https://global.synologydownload.com/download/Document/Software/DeveloperGuide/Package/FileStation/All/enu/Synology_File_Station_API_Guide.pdf)）：

```http
POST /webapi/entry.cgi HTTP/1.1
Host: <quickconnect-id>.<region>.quickconnect.cn
Content-Type: application/x-www-form-urlencoded
Cookie: id=<sid>
X-SYNO-TOKEN: <synotoken>

api=SYNO.FileStation.List&version=2&method=list_share&offset=0&limit=100
```

> 在 `DS923+`、`DSM 7.2.2-72806` 经 QuickConnect 区域中继的实测中，把 `_sid` 与 `SynoToken` 放进 POST 表单体会使 `sysinfo`、`list_share` 与目录搜索全部返回 DSM 错误码 `119`（`Session not found`），固定连接到同一中继 IP 复测结果相同；改为同时通过 `Cookie: id=<sid>` 与 `X-SYNO-TOKEN: <synotoken>` 请求头传递后，同一份本地会话在全部只读接口上直接通过，无需放宽 DSM 的 IP 检查或 CSRF 保护（实测为两请求头联合传递，未拆分测试单个请求头是否各自足够）。官方对 Cookie / `synotoken` 及 `X-SYNO-TOKEN` 的说明见 [DSM Login Web API Guide](https://kb.synology.com/en-global/DG/DSM_Login_Web_API_Guide/3)（完整 PDF 见 [DSM Login Web API Guide PDF](https://global.download.synology.com/download/Document/Software/DeveloperGuide/Os/DSM/All/enu/DSM_Login_Web_API_Guide_enu.pdf)）与 [DSM Developer Guide](https://global.download.synology.com/download/Document/Software/DeveloperGuide/Firmware/DSM/6.0/enu/DSM_Developer_Guide_6_0.pdf)。

### <a id="relay-dns-resolution"></a>中继域名解析与连接固定

需要区分 DNS 与中继连通性时，先通过 DoH 解析 QuickConnect 区域中继域名（形如 `<quickconnect-id>.<region>.quickconnect.cn`）的真实 `A` 记录，再把连接固定到该 IP，同时保留原域名用于 TLS SNI、`Host` 头与证书校验：

```bash
curl -s "https://223.5.5.5/resolve?name=<quickconnect-host>&type=A"
curl --noproxy '*' --resolve "<quickconnect-host>:443:<relay-ip>" \
  -X POST "https://<quickconnect-host>/webapi/entry.cgi" \
  -d 'api=SYNO.API.Info&version=1&method=query&query=SYNO.API.Auth,SYNO.FileStation.List'
```

> 实测中 AliDNS DoH 查询 QuickConnect 区域中继域名偶发单次 `SERVFAIL` 或空应答，且初次访问中继入口可能收到 HTTPS 重定向。自动化脚本应在 DoH 失败时有限重试或允许显式传入已验证的 `<relay-ip>`，同时禁用自动跨源跳转，避免把认证请求头转发到非预期主机。

### <a id="filestation-extract"></a>File Station 服务端解压与中文编码

需要在 NAS 端直接解压归档（避免经中继下载再回传）时，调用 `SYNO.FileStation.Extract`（v2+，`method=start`），路径均使用以 `/<共享目录>` 开头的 File Station 虚拟路径。解压 Windows 生成、未带 UTF-8 标志位的中文 ZIP/RAR 归档时，显式传入 `codepage="chs"` 指定简体中文（GBK/GB2312）解码，避免 DSM 按默认编码把中文文件名解成乱码：

```text
api=SYNO.FileStation.Extract
version=2
method=start
file_path="/<共享目录>/archive.zip"
dest_folder_path="/<共享目录>/extracted"
overwrite=false
keep_dir=true
codepage="chs"
```

`start` 为非阻塞异步调用，返回 `taskid` 后用 `method=status` 轮询进度，必要时用 `method=stop` 取消，参数定义见 [Synology File Station API Guide](https://global.synologydownload.com/download/Document/Software/DeveloperGuide/Package/FileStation/All/enu/Synology_File_Station_API_Guide.pdf)（本机端 Python 恢复旧 ZIP 文件名编码的方法见同 skill 的 [科大云盘 ZIP 解压](ustc-pan.md#macos-zip)）。

### <a id="task-scheduler-api"></a>Task Scheduler API 行为与日志落盘

通过 DSM API 配合已有计划任务执行宿主机级初始化或部署操作时，遵循以下接口版本与日志约定（界面配置见 [DSM 任务计划说明](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_taskscheduler?version=7)）：

- **枚举与查看任务**：使用 `SYNO.Core.TaskScheduler` 的 **`version=3` `method=list`** 获取任务清单，用 **`version=4` `method=get`** 读取指定任务的脚本正文与执行属主。
- **触发既有 `root` 任务**：在确认任务 ID、属主为 `root` 且脚本内容符合预期后，调用 `SYNO.Core.TaskScheduler` 的 **`version=2` `method=run`**，传入 `tasks=[{"id":<task_id>,"real_owner":"root"}]`。
- **新建 `root` 任务的前置动作**：通过 DSM 网页「控制面板 → 任务计划」创建或授权复用既有 `root` 任务，并按提示完成管理员密码确认，不依赖无人值守 API 直接新建 `root` 任务。
- **脚本主动落盘日志**：DSM 默认不开启任务输出保存，自动化任务脚本应在定位项目目录后主动将 stdout/stderr 重定向到带时间戳的日志文件（通过同目录 `mktemp` 创建并原子 `mv -f` 覆盖 `deploy.log`），便于经 File Station 只读回取排障，同时确保日志过滤掉任何可能包含密钥的原始输出。

> 在 `DS923+`、`DSM 7.2.2-72806` 上实测：
> 1. `SYNO.Core.TaskScheduler` 虽在发现接口中公布 `1–4` 版，但 `list` 传 `version=4` 返回 DSM 错误码 `103`（方法不可用），降为 `version=3` 后正常返回。
> 2. `SYNO.Core.TaskScheduler.Root` v4 `create` 返回 HTTP `200` 与 DSM 错误码 `152`，报错对象未附带说明文字。同一会话可正常列举任务与容器、且该 DSM 公布了 `SYNO.Core.User.PasswordConfirm` 接口，因此**推测** `152` 源于会话缺少密码二次确认令牌（`SynoConfirmPWToken`），但该对应关系未从报错体直接证实，属经验推断。
> 3. `SYNO.Core.EventScheduler` v1 `config_get` 显示默认未开启任务输出保存，`SYNO.Core.TaskScheduler` v1 `get_history_status_list` 返回空列表；因此未自行落盘日志时，API 无法回溯失败步骤与退出码。

## <a id="wireguard-container"></a>DSM 容器化用户态 WireGuard 接入

DSM 7.2 默认不内置内核 `wireguard.ko` 模块，官方套件中心也无 Synology 原生 WireGuard SPK。第三方内核 SPK 强依赖机型对应的 Synology Package Arch（如 `r1000`、`geminilake` 等）与特定内核 ABI，DSM 升级后可能无法加载。在已安装 Container Manager 的群晖上，采用极简用户态 `wireguard-go` 容器配合宿主机 `/dev/net/tun` 即可让 NAS 主动接入现有 WireGuard 组网，且不改动 DSM 内核；容器停止时，前台 `wireguard-go` 进程退出并自动释放非持久化 TUN 网卡与对应组网路由，见 [wireguard-go 说明](https://git.zx2c4.com/wireguard-go/about/) 与 [Linux TUN/TAP 文档](https://docs.kernel.org/networking/tuntap.html)。

> 网络模式取舍：当已核实 NAS 全部 LAN/VLAN 路由与 `<WG_SUBNET>` 无重叠、且中心节点已配置转发白名单 ACL 时，使用 `network_mode: host` 可让 NAS 直接在宿主机命名空间获得 `<NAS_WG_IP>/32`，原生暴露 SMB、SSH 与 DSM 服务并保留客户端真实源地址；若 LAN 网段与组网子网存在重叠（或仅需暴露单一 TCP 端口），改用独立 Docker `bridge` 网络并在容器内以 `socat` 单端口转发至 DSM LAN 地址，避免触碰宿主机路由表。

### <a id="wg-image-compose"></a>用户态镜像、最小权限 Compose 与启动守卫

构建仅包含运行所需工具的极简镜像（基础镜像按 digest 锁定；若 NAS 所在网络拉取镜像源不稳定，可在独立构建机按 NAS 架构构建并导出 tar 包，校验 SHA-256 后经 [Container Manager 映像管理](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_image?version=7) 导入）：

```dockerfile
FROM docker.io/library/alpine:3.24@sha256:<pinned-digest>

RUN apk add --no-cache bash iproute2 wireguard-go wireguard-tools-wg \
    && mkdir -p /var/run/wireguard /etc/wireguard

COPY start.sh /usr/local/bin/nas-wireguard
ENTRYPOINT ["/bin/bash", "/usr/local/bin/nas-wireguard"]
```

```bash
docker build --platform linux/amd64 --provenance=false --sbom=false \
  -t local/synology-wg-host:1 ./image
docker image save --output synology-wg-host-amd64.tar local/synology-wg-host:1
```

以最小权限编写 `compose.yaml`（`network_mode: host` 行为见 [Docker host 网络驱动](https://docs.docker.com/engine/network/drivers/host/)，项目操作见 [Container Manager 项目管理](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project?version=7)）：

```yaml
services:
  nas-wireguard:
    image: local/synology-wg-host:1
    pull_policy: never
    platform: linux/amd64
    network_mode: host
    init: true
    # 首次端到端验通并确认冷启动 TUN 时序后，再改为 unless-stopped
    restart: "no"
    stop_grace_period: 15s
    cap_drop: [ALL]
    cap_add: [NET_ADMIN]
    security_opt: ["no-new-privileges:true"]
    read_only: true
    devices: ["/dev/net/tun:/dev/net/tun:rw"]
    tmpfs:
      - /var/run/wireguard:rw,nosuid,nodev,noexec,mode=0700
    volumes:
      - type: bind
        source: /usr/local/etc/<project>/wg0.conf
        target: /etc/wireguard/wg0.conf
        read_only: true
        bind:
          create_host_path: false
    environment:
      NAS_WG_IP: "<NAS_WG_IP>"
```

WireGuard 配置文件 `wg0.conf` 采用供 `wg setconf` 直接读取的精简格式（不含 `Address`/`DNS`/`PostUp` 等 `wg-quick` 扩展指令），置于构建上下文之外并确保中心端公网地址与端口已验证：

```ini
[Interface]
PrivateKey = <NAS_PRIVATE_KEY>

[Peer]
PublicKey = <HUB_WG_PUBLIC_KEY>
Endpoint = <HUB_PUBLIC_IP>:<UDP_PORT>
AllowedIPs = <WG_SUBNET>
PersistentKeepalive = 25
```

容器入口脚本 `start.sh` 应内置防自锁守卫，通过全部校验后再添加地址与路由：

- **TUN 设备号小写比对**：确认 `/dev/net/tun` 为可读写的字符设备，并将 `stat -Lc '%t:%T' /dev/net/tun` 转小写后与 `a:c8`（十进制 `10:200`）比对，避免不同 `stat` 实现输出大写十六进制导致误判失败。
- **全表路由重叠检查**：同时检查 `ip -o -4 route show table all match <WG_SUBNET>`（忽略 `default` 路由）与 `ip -o -4 route show table all root <WG_SUBNET>`；一旦发现宿主机已有覆盖或被覆盖的路由，立即中止启动，防止最长前缀匹配劫持原有管理网段。
- **配置边界校验与日志脱敏**：前台启动 `LOG_LEVEL=error wireguard-go -f <iface>` 并在等待控制 socket `/var/run/wireguard/<iface>.sock` 就绪后调用 `wg setconf <iface> /etc/wireguard/wg0.conf 2>/dev/null`（抑制原始错误输出并用固定文案报错，防止畸形配置把私钥片段回显到容器日志）；再检查 `wg show <iface> allowed-ips` 仅含单个对端 `<WG_SUBNET>`、`wg show <iface> endpoints` 为公网 `<HUB_PUBLIC_IP>:<UDP_PORT>` 而非隧道内地址。
- **显式收敛路由与退出清理**：仅执行 `ip -4 address add <NAS_WG_IP>/32 dev <iface>`、`ip link set dev <iface> mtu 1420 up` 与 `ip -4 route add <WG_SUBNET> dev <iface>`，不修改默认网关与 `/etc/resolv.conf`；捕获 `TERM`/`INT`/`EXIT` 信号优雅终止 `wireguard-go`，确保网卡与路由随容器退出自动回收。

### <a id="dsm-root-task-deploy"></a>通过 DSM root 计划任务完成无残留部署

私钥文件不应长期停留在 File Station 可见的共享目录（如 `/docker/<project>/`）中。借助一次 `root` 计划任务脚本，可在启动容器的同时完成宿主机 TUN 检查与私钥迁出：

1. **上传制品与暂存配置**：经 DSM 网页或 File Station API 将离线镜像 tar、`compose.yaml`、部署脚本及暂存的 `wireguard/wg0.conf` 上传到 `/docker/<project>/`，逐项回验远端字节数。
2. **执行 `root` 部署脚本**：通过 DSM 任务计划（网页手动运行或按 [Task Scheduler API 行为与日志落盘](#task-scheduler-api) 触发既有 `root` 任务）执行部署脚本，按顺序完成以下动作：
   - **补齐 Docker CLI 路径**：显式导出 `PATH=/usr/local/bin:/var/packages/ContainerManager/target/usr/bin:/sbin:/usr/sbin:/bin:/usr/bin`（在 `DS923+`、`DSM 7.2.2-72806`、`Container Manager 24.0.2-1543` 上实测，DSM 计划任务的默认 `PATH` 不含 Container Manager 的 `docker` 路径）。
   - **定位唯一项目目录并落盘日志**：遍历 `/volume*/docker/<project>` 确认唯一非软链目录，用 `mktemp` + `mv -f` 创建带时间戳的 `deploy.log` 并重定向 stdout/stderr。
   - **确认 TUN 就绪**：检查 `/sys/class/misc/tun/dev` 是否为 `10:200`（缺失时依次尝试 `modprobe tun` 与 `insmod /lib/modules/tun.ko`），若 `/dev/net/tun` 不存在则执行 `mknod /dev/net/tun c 10 200`，再以小写比对 `stat -c '%t:%T'` 为 `a:c8`。
   - **迁移私钥至非共享私有目录并清空暂存**：创建 `root:root`、`0700` 的 `/usr/local/etc/<project>`，加目录锁防并发；将 `/docker/<project>/wireguard/wg0.conf` 移至 `.wg0.conf.pending`，设为 `root:root`、`0600` 后原子改名为 `wg0.conf`，再 `rmdir` 删除已空的暂存目录，确认共享目录下不再保留任何私钥副本。
   - **校验镜像并启动容器**：核对镜像 tar 的 SHA-256 后执行 `docker load` 与 `docker compose -f <proj>/compose.yaml -p <project> up -d`，等待数秒后按固定安全文案白名单检查容器日志中的接口就绪标记，并核验 `docker inspect` 状态为 `true`（running）。
3. **重启持久化配置**：在 DSM「控制面板 → 任务计划」配置一条**开机触发、`root` 执行**的 TUN 初始化脚本，或在 DSM 7.2 `pkg-rclocal.service` 自动扫描的 `/usr/local/etc/rc.d/` 下放置幂等的 `0755` 启动脚本（实现 `start|stop`：加载 `tun` 模块、缺失时 `mknod /dev/net/tun c 10 200`，并在目标容器未运行时兜底 `docker start`）。完成端到端网络验收后，将 `compose.yaml` 中的 `restart: "no"` 改为 `restart: unless-stopped`；若当前正经由该 WireGuard 隧道通过 SSH 操作 NAS，可配合 `docker update --restart unless-stopped <容器名>` 就地更新运行中容器的重启策略，避免重建容器导致隧道与 SSH 中断。

### <a id="hub-acl-collaboration"></a>中心节点热加载与转发白名单 ACL

公网中心节点的 WireGuard 安装、对端配置维护、`systemctl reload wg-quick@wg0` 无中断重载以及系统防火墙管理转用 `network` skill。与群晖 `host` 模式容器对接时，遵循以下安全与验收顺序：

1. **先挂白名单 ACL，再启用 NAS Peer**：由于 `host` 模式会让 NAS 宿主机上监听通配地址的 SMB、SSH、DSM 与容器服务全部暴露在 `<NAS_WG_IP>` 上，务必在中心节点先把转发白名单 ACL 落地生效，再把 NAS 对端加入 `/etc/wireguard/wg0.conf` 并执行 `systemctl reload wg-quick@wg0`（`ExecReload` 调用 `wg syncconf` 在线同步配置而不重启 `wg0` 接口，见 [WireGuard `wg-quick@.service`（v1.0.20210914）](https://git.zx2c4.com/wireguard-tools/tree/src/systemd/wg-quick@.service?h=v1.0.20210914) 与 [wg(8) 手册](https://man7.org/linux/man-pages/man8/wg.8.html)）。回滚时顺序相反：先从运行态撤销 NAS Peer，确认其消失后再撤下 ACL。若需在 NAS 本机叠加限权，另行核对 [DSM 防火墙规则顺序](https://kb.synology.com/en-global/DSM/tutorial/How_do_I_configure_firewall_in_DSM)。
2. **核对实际活跃的防火墙后端**：写规则前先确认中心节点生效的是 `iptables-legacy`、`iptables-nft` 还是原生 `nftables`。在默认 `iptables` 指向 `nf_tables` 但内核活跃 `filter` 表位于 `iptables-legacy` 的主机上，应将规则写入实际生效的后端。
3. **最小转发子链与原子幂等加载**：在 `FORWARD` 链为目的或源为 `<NAS_WG_IP>/32` 的流量跳转至专用子链，仅放行 `RELATED,ESTABLISHED` 回包与白名单 `<CLIENT_WG_IP>/32` 经 `wg0 → wg0` 发往 `<NAS_WG_IP>/32` 的 `NEW` 连接，其余来源及 NAS 向组网主动发起的新连接统一 `DROP`：

```text
*filter
:WG_NAS_ACL - [0:0]
-F WG_NAS_ACL
-A WG_NAS_ACL -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A WG_NAS_ACL -s <CLIENT_WG_IP>/32 -d <NAS_WG_IP>/32 -i wg0 -o wg0 -m conntrack --ctstate NEW -j ACCEPT
-A WG_NAS_ACL -j DROP
COMMIT
```

通过 `iptables-legacy-restore --noflush`（或对应活跃后端的 `iptables-restore --noflush`，见 [iptables-restore(8) 手册](https://manpages.debian.org/trixie/iptables/iptables-restore.8.en.html)）原子加载子链，幂等维护 `FORWARD` 跳转，并将该脚本挂入 `wg0.conf` 的 `PreUp` 与 `PostDown` 钩子以保证接口启停一致。

4. **分层端到端验收**：启动 NAS 容器后，先在中心节点执行 `wg show wg0 latest-handshakes` 与 `wg show wg0 transfer` 区分「未握手（查公网 Endpoint、UDP 放行与密钥匹配）」与「已握手但端口不通（查中心转发、ACL 计数、NAS 服务监听与 DSM 防火墙）」，再从白名单客户端核对 `ip -4 route get <NAS_WG_IP>` 指向 `wg0`、ICMP 连通以及 `445/tcp`、`22/tcp` 建连，并用非白名单来源验证拦截生效。

## <a id="ssh-and-clients"></a>群晖 SSH、sudo 与文件客户端接入

### <a id="dsm-ssh-sudo"></a>DSM 管理员 SSH 与 sudo 接入

隧道连通后，`<NAS_WG_IP>` 可直接承载 SMB（`445/tcp`）、SSH（`22/tcp`）、DSM（`5000`/`5001`）以及宿主机发布的容器端口。在 DSM「控制面板 → 终端机和 SNMP」启用 SSH 后，管理员账号 `<NAS_USER>` 可直接登录并在需要宿主机级检查时使用 `sudo`。

- 优先为 `<NAS_USER>` 配置 SSH 公钥认证与 `~/.ssh/config` 别名（密钥管理、主机指纹校验与复用配置见 [SSH](ssh.md)）。推送公钥后将家目录及 `.ssh` 权限收紧为 `chmod 755 ~ && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys`，确保满足 OpenSSH `StrictModes` 校验。

> 在 `DS923+`、`DSM 7.2.2-72806` 上实测，`ssh-copy-id` 写入公钥成功后首次公钥登录仍可能返回 `Permission denied (publickey,password)`，原因在于群晖用户家目录默认带有组/全局写权限而触发 `sshd` 的 `StrictModes` 拒绝；执行上述权限收紧命令后公钥认证立即生效。

- 跨机自动化需要非交互 `sudo` 时，通过受控凭据注入机制传递密码，不将密码写入脚本、命令参数或终端历史。

### <a id="linux-file-clients"></a>Linux 客户端文件访问（rclone 与目录挂载）

1. **优先使用 `rclone` SMB 后端（无需内核挂载）**：在 DSM 为自动化客户端创建最小权限只读账号，在 `rclone` 中配置 `type = smb` 指向 `<NAS_WG_IP>`（路径从顶层共享目录开始，见 [rclone SMB 文档](https://rclone.org/smb/)）。验收与脚本调用加上有界超时，避免网络波动时长时间挂起：

```bash
timeout 20s rclone lsf '<remote>:<共享目录>' \
  --max-depth 1 --contimeout 5s --timeout 10s --retries 1 --low-level-retries 1
```

2. **需要本地目录路径时再部署挂载**：若下游工具要求常规文件路径，按 [挂载与文件共享](mount.md) 配置只读 CIFS（`mount.cifs` 配合 `noauto,x-systemd.automount`）或 `rclone mount --read-only`（见 [rclone mount 文档](https://rclone.org/commands/rclone_mount/)），并验证断线时任务能按超时失败退出。

> 在多用户主机上配置 CIFS 挂载时留意 `noperm` 选项：它会跳过客户端本地 POSIX 权限检查，使可访问挂载点的其他本地用户借用同一挂载会话，启用前须核对本机用户隔离边界；确需回写时再单独授予受限目录的写权限。

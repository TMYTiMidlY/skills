# 远端存储的接入方式

把远端目录挂成本地路径会增加一层网络协议。分别测量数据吞吐和元数据延迟，缓存、批处理与协议实现会改变实际往返次数。延迟量级见 [存储路径的延迟量级](layers.md#latency-ladder)。选择接入方式时，同时核对权限要求和代表性负载。

WSL / Linux 下常用的三条路：

| 接入方式 | 需要 root | 元数据表现 | 适用 |
|---|---|---|---|
| WSL `drvfs` / 9p（挂 `/mnt/c`、UNC、映射盘符） | 否，WSL 自带 | 最差，创建一个空文件 ~10 ms | 顺手访问 Windows 侧文件；不适合把仓库放上去 |
| 内核 CIFS（`mount.cifs`） | **是** | 中，创建一个空文件 ~3 ms | 有 root 时的首选 |
| rclone SMB FUSE（用户态） | 否 | 最差一档，冷 `stat` 单个文件 4–5 s | 装不了 `cifs-utils` 的受限环境 |

三者的实测口径与测法见 [benchmark.md](benchmark.md#smallfile-bench)。

## <a id="drvfs-9p"></a>drvfs / 9p 的小文件表现

现象：WSL 中把 Windows/UNC 共享挂到 `/mnt/...` 后，读写大文件尚可，但创建、遍历、删除海量小文件极慢，`rm -rf`、`du`、`find` 长时间无输出。

先确认挂载类型：

```bash
findmnt -T "${MOUNT_POINT:?请先设置实际挂载点}" -o TARGET,SOURCE,FSTYPE,OPTIONS
df -Th -- "$MOUNT_POINT"
stat -f -c 'type=%T block_size=%s' -- "$MOUNT_POINT"
```

如果看到 `FSTYPE=9p`、`aname=drvfs;path=UNC\...` 或 `path=T:`，这是 WSL 的 `drvfs/9p` 路径。它对小文件元数据操作通常很慢。把 `\\server\share` 先映射成 Windows 盘符再挂为 `T:` 可能略有改善，但底层仍是 `9p`，不会有质变。

## <a id="cifs"></a>内核 CIFS 的挂载与凭据

在 WSL 内直接用 Linux CIFS 挂 SMB，绕开 9p：

```bash
sudo apt-get update
sudo apt-get install -y cifs-utils smbclient
sudo mkdir -p /etc/samba/credentials
sudo chmod 700 /etc/samba/credentials
```

凭据文件示例，注意不要把真实密码写进聊天、日志或 repo：

```ini
username=<smb-user>
password=<smb-password>
domain=<domain>
```

将 `SMB_CREDENTIALS` 设为已确认的凭据文件路径，将 `SMB_HOST` 设为 SMB 主机名：

```bash
sudo chmod 600 -- "${SMB_CREDENTIALS:?请先设置凭据文件路径}"
```

先用 `smbclient` 验证认证和 share 名：

```bash
sudo smbclient -L "//${SMB_HOST:?请先设置 SMB 主机名}" \
  -A "${SMB_CREDENTIALS:?请先设置凭据文件路径}" -m SMB3
```

能列出目标共享后，确认 `SMB_SHARE`、`SMB_DOMAIN` 及本地 `MOUNT_POINT`。示例把文件归给当前用户和主组：

```bash
sudo mkdir -p -- "${MOUNT_POINT:?请先设置实际挂载点}" || exit 1
sudo mount.cifs "//${SMB_HOST:?}/${SMB_SHARE:?}" "$MOUNT_POINT" \
  -o "credentials=${SMB_CREDENTIALS:?},uid=$(id -u),gid=$(id -g),iocharset=utf8,vers=3.1.1,noperm,sec=ntlmssp,domain=${SMB_DOMAIN:?}"
```

持久化 `/etc/fstab` 示例（将 `<UID>`、`<GID>` 替换为实际用户 ID，可通过 `id -u`、`id -g` 查看）：

```fstab
//<smb-host>/<share> <mount-point> cifs credentials=/etc/samba/credentials/<remote>,uid=<UID>,gid=<GID>,iocharset=utf8,vers=3.1.1,noperm,sec=ntlmssp,domain=<domain>,noauto,x-systemd.automount 0 0
```

`noauto,x-systemd.automount` 可以避免开机时网络或凭据暂不可用导致启动卡住；访问 `<mount-point>` 时再自动挂载。

## <a id="cifs-errors"></a>CIFS 挂载失败的常见报错

- `No route to host` 或 `Unable to determine destination address`：WSL/Linux 侧解析不到 Windows 可访问的 NetBIOS/局域网名字。用 Windows 侧 `ping -4 server` 或 `Resolve-DnsName server` 拿 IP，然后在 Linux CIFS 中使用 IP（想用 `//hostname/` 代替 IP、以及它在 WSL 下为什么扛不住 IP 漂移，见下方专节）。
- `Host is down`：IP 或路由不是 SMB 服务实际可用路径，或 445 端口不可达。可用 `timeout 3 bash -lc '</dev/tcp/IP/445'` 粗测端口。若同时伴随 `Server abruptly closed the connection`，多半是服务器 IP 漂移，见 [下一节](#ip-drift)。
- `SessSetup = -13`：SMB 认证阶段被拒。检查用户名、密码、`domain=`、`sec=`、SMB 版本；也可以用 `smbclient -L` 验证凭据。
- `smbclient` 能列出 share，但 `mount -t cifs` 失败：安装 `cifs-utils` 后使用 `mount.cifs` 再试；`mount.cifs` 会走更完整的 helper 逻辑。
- Windows 已经能访问 `\\server\share` 不等于 Linux CIFS 一定能复用 Windows 会话；Linux CIFS 需要自己的凭据文件。
- 切换正式挂载前先查占用者：`sudo fuser -vm <mount-point>`。如有残留 `rm`、`cp`、`du`、`find`，先停掉再 `umount`。

## <a id="ip-drift"></a>服务器 IP 漂移：识别与修复

企业内网 SMB 服务器走 DHCP 时会周期性换 IP（实测某台约一月一次）。fstab 里写 `//<ip>/<share>` 的挂载会在漂移后整体失效，**且报错具有误导性**。

**症状**：`ls <mount-point>` 报 `No such device`——不是目录没了，而是 `x-systemd.automount` 触发挂载失败后 autofs 的返回。真正的错误要去 mount 单元里看：

```bash
systemctl status <mnt-point-escaped>.mount --no-pager -l   # 如 /mnt/home → mnt-home.mount
```

典型输出是 `mount error: Server abruptly closed the connection` + `mount error(112): Host is down`。第一行**具有欺骗性**：它建议你 `vers=1.0` 重试，但真实原因是那个 IP 上现在是**另一台设备**，接受 TCP 连接后立刻 EOF。

**判别（关键）**：光测 445 通不通会误判——旧 IP 上的中间设备照样会接受连接。要用**关闭端口的行为**做区分：

| 探测 | IP 漂移（旧 IP 被别的设备占） | IP 正确 |
|---|---|---|
| 445 建连后首次 `recv` | 立刻返回 `b''`（EOF） | 超时无数据（等你发协商包）|
| 随便一个关闭端口 | 超时被吞 | `Connection refused`（RST，说明直达真机）|
| `smbclient -L //<ip> -N` | `Server abruptly closed` | `NT_STATUS_LOGON_FAILURE`（栈正常，只差凭据）|

**拿新 IP**：Linux 侧解析不了 NetBIOS/mDNS 名字（原因见下一节），必须去宿主 Windows 解析：

```bash
PWSH="/mnt/c/Program Files/PowerShell/7/pwsh.exe"
[ -x "$PWSH" ] || PWSH="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
"$PWSH" -NoLogo -NoProfile -NonInteractive -Command '[System.Net.Dns]::GetHostAddresses("<smb-host>").IPAddressToString'
```

**修复脚本**（先 dry-run 看 diff，确认无误再 `APPLY=1` 执行；会自动带上同一服务器的**所有** fstab 条目——漂移是整机的，别只修你正在用的那一个）：

```bash
#!/usr/bin/env bash
set -euo pipefail
OLD_IP="<old-ip>"; NEW_IP="<new-ip>"
NEW=$(mktemp); sed "s#//${OLD_IP}/#//${NEW_IP}/#g" /etc/fstab > "$NEW"
diff -u /etc/fstab "$NEW" || true
[ "${APPLY:-0}" = 1 ] || { echo "dry-run；确认后 APPLY=1 重跑"; exit 0; }

sudo cp -a /etc/fstab "/etc/fstab.bak.smb-ip-$(date +%Y%m%d-%H%M%S)"
sudo install -m 644 -o root -g root "$NEW" /etc/fstab
sudo systemctl daemon-reload
# 挂载单元此前已 failed，不 reset-failed 的话 automount 不会再触发
UNITS=$(grep -oP '^//'"${NEW_IP}"'/\S+\s+\K\S+' /etc/fstab | xargs -r -n1 systemd-escape -p --suffix=mount)
AUTOS=$(printf '%s\n' $UNITS | sed 's/\.mount$/.automount/')
sudo systemctl reset-failed $UNITS
sudo systemctl restart $AUTOS

# automount 是惰性的：重启后回到"等待触发"态，不访问就不会挂。
# 必须主动 ls 一下把它踢起来，否则下面的 findmnt 必然是空的。
for u in $UNITS; do ls "$(systemd-escape -u -p "${u%.mount}")" >/dev/null || true; done
findmnt -t cifs -o TARGET,SOURCE,FSTYPE
```

三个容易漏的点：`reset-failed`（失败态不清，automount 不再触发）、`daemon-reload`（fstab 改了但 generator 没重跑）、以及 `.automount` 才是要 restart 的单元（`.mount` 由它触发）。

还有一个只有实跑才会暴露的坑：**`x-systemd.automount` 是惰性挂载，重启 `.automount` 单元后文件系统会被卸载并回到"等待触发"状态**。此时 `systemctl is-active <...>.mount` 显示 `inactive`、`findmnt -t cifs` 一行都没有——这**不是失败**，只是还没人访问过。脚本里必须显式 `ls <mount-point>` 把它踢起来再验证；顺带一提 `findmnt` 无匹配时返回 1，`set -e` 下会让脚本莫名其妙地非零退出。

**这属于"接受漂移、每次改一处"的路线。** 想不改配置就自愈的备选及其代价，见下一节末尾的对比表——结论是 WSL2 NAT 下基本都不划算。

## <a id="hostname"></a>WSL2 NAT 下用 hostname 挂 CIFS

把 fstab 的 `//<ip>/<share>` 换成 `//<smb-host>/<share>` 看着能免疫服务器 IP 漂移，但在 **WSL2 默认 NAT 网络**下有个反直觉结论：**Windows 能解析这个名字 ≠ Linux 能**，而 CIFS 是 Linux 侧发起、用的是 Linux 自己的解析器。

**现象**：Windows 走 mDNS（多播 DNS，RFC 6762，`.local` 域）解析主机名——这也是资源管理器里输 `\\<smb-host>` 能通的原因；同一台机上的 Linux 却解析不了：

```powershell
# Windows（pwsh 7，cmdlet 输出 UTF-8）
[System.Net.Dns]::GetHostAddresses("<smb-host>")   # → <ip>（与 Explorer 一致）
Resolve-DnsName -Name <smb-host>                 # → Name=<smb-host>.local Type=A（.local 即 mDNS）
```
```bash
# Linux 走 glibc getaddrinfo（mount.cifs 同一条路），不用 getent/dig：
python3 -c 'import socket; print(socket.getaddrinfo("<smb-host>",445))'
# → gaierror: [Errno -3] Temporary failure in name resolution
```

直接把 fstab 改成 `//<smb-host>/...` 会因解析失败而挂不上——WSL 的 DNS 通道不把 Windows 的 mDNS 结果透传给 Linux。

**但 WSL 的 DNS 中继会读 Windows 的 hosts 文件**（实测）：Linux 能解析出只写在 `C:\Windows\System32\drivers\etc\hosts`、而 Linux `/etc/hosts` 里并没有的名字——例如 Docker Desktop 写的 `host.docker.internal`、Sangfor aTrust 写的 `localhost.sangfor.com.cn`。所以在 **Windows hosts** 加一行，Windows 与 Linux 就都能解析这个名字——比写 Linux `/etc/hosts` 好，后者会被 WSL `generateHosts=true` 每次启动重建、抹掉手写行（除非在 `/etc/wsl.conf` 里 `[network]` 段设 `generateHosts=false` 自己接管维护）：

```
# C:\Windows\System32\drivers\etc\hosts（需管理员/UAC；从 WSL 弹 UAC 的 pwsh 手法见 `software` skill 的 Windows / WSL 宿主侧速记）
<ip>  <smb-host>
```
```bash
# 加完在 Linux 侧验证解析已通，再改 fstab、重挂：
python3 -c 'import socket; print(socket.getaddrinfo("<smb-host>",445)[0][4][0])'  # 应打印该 IP
```

**关键代价：这并不能扛 IP 漂移，只是把硬编码 IP 从 fstab 挪到 hosts。** 服务器 IP 再变时，Windows 靠 mDNS 照样连（且 hosts 里的旧条目优先级更高、反而会挡住 mDNS 的新结果，得记得一起改），而 Linux 挂载会断到有人手改那一行为止。相比 `//ip/` 直写 fstab，唯一好处是把"要改的地方"从 fstab 两行收敛到 hosts 一行、且走 UAC 不用 sudo。

想让 Linux 真正跟随漂移（不动任何配置），只有更重、且在 WSL 下多半不划算的路子：

| 方案 | 漂移自愈 | 代价 / 风险 |
|---|---|---|
| `//ip/` 直写 fstab | 否 | 漂移要改 fstab（需 sudo） |
| `//hostname/` + Windows hosts 一行 | 否 | 漂移改 hosts 一行（UAC，无需 sudo）；两边通用 |
| Linux 装 avahi + `libnss-mdns` 自己做 mDNS | 理论可 | WSL2 NAT 下 mDNS 多播多半出不了虚拟交换机、到不了物理 LAN（未实测）；需 root |
| WSL 改 `networkingMode=mirrored` | 可 | 影响**全部** WSL 网络（代理 / portproxy / Docker 都受影响），要整机重启 WSL，风险大 |
| 定时脚本：调 Windows 解析出真 IP 回写 Linux `/etc/hosts` | 可 | 多一个常驻活件、需 `generateHosts=false` 接管 hosts；脆 |

**结论**：在 WSL2 NAT 环境里，"用 hostname 挂 CIFS 来免疫 IP 漂移"基本是伪需求——mDNS 出不了 NAT、hosts 又是硬编码。要么接受"漂移时改一处"（推荐 Windows hosts 一行，两边通用），要么上 mirrored 网络这种大改动。

## <a id="rclone"></a>rclone SMB FUSE：无 sudo 场景的接入

适用：本机没有 root 权限、装不了 `cifs-utils`、`mount.cifs` 用不了，但 `/dev/fuse` 可读写、有 pixi/conda-forge 可用、systemd user 已启用。典型环境是 WSL2 普通用户、受限开发容器。

为什么是 rclone：调研过其它 userspace FUSE SMB 方案——smbnetfs 已死 (2018 起未维护，且没有 conda-forge 包)、gvfs 在 headless WSL 无 D-Bus session 跑不起来、sshfs 经过跳板机会多一跳 RTT 损耗。**rclone smb 后端（CloudSoda/go-smb2）是 2024-2025 唯一活跃的、可纯 userspace 安装的、支持 SMB 3.1.1 + NTLMSSP domain auth 的 FUSE 方案。**

### 安装 + 配置

rclone 是单文件 Go 二进制，pixi 装最干净：

```bash
pixi global install rclone   # → ~/.pixi/bin/rclone（实际位置在 ~/.pixi/envs/rclone/bin/）
```

> 不用 pixi 时（如 `apt install rclone` 在 `/usr/bin/rclone`、官方一键脚本在 `/usr/local/bin/rclone`），需要把后文 systemd 模板里所有 `%h/.pixi/bin/rclone` 改成实际绝对路径。**`ExecStart=` 第一项不展开 `$VAR`**（见后文坑），所以不能用 `Environment=` 注入，只能写绝对路径或 `%h` 这种 specifier。

remote 配置文件 `~/.config/rclone/rclone.conf`：按 [rclone smb 后端文档](https://rclone.org/smb/) 配，最少需要 `host` / `user` / `domain` / `pass` 四项。下文统一把这个 remote 叫 `<remote>`，实际命名自取。**`pass` 不要手写明文**，用下面的密码填法之一。

密码填法（rclone ≥1.39 `config password/update` 都是非交互的 key/value 模式，没有内置交互提示，**容易踩坑**）；菜单式 `rclone config` 走官方文档，下面只列两种 stdin 套路：

```bash
# A. 一行 stdin（最快但密码会短暂出现在 argv 里）：
read -rs PW && rclone config password <remote> pass "$PW" && unset PW

# B. 严格 stdin，密码永不进 argv：
stty -echo; read -r PW; stty echo; echo
obs="$(printf '%s' "$PW" | rclone obscure -)"
unset PW
rclone config update <remote> pass "$obs" --no-obscure
unset obs
```

### 连通性预探（不依赖 smbclient）

环境没 smbclient 也能验证 SMB 层是否打通——用 rclone 故意配错密码，看错误类型：

```bash
# 注意 env 变量名规则：RCLONE_CONFIG_<REMOTE-大写>_PASS，下面以 remote 名 "team" 为例
RCLONE_CONFIG_TEAM_PASS="$(rclone obscure 'wrong-probe')" \
  rclone lsd team: --timeout=8s --contimeout=5s --low-level-retries=1 --retries=1
```

- 报 `The attempted logon is invalid`（`STATUS_LOGON_FAILURE`） → ✅ TCP+SMB negotiate+NTLMSSP 全通，只差密码
- 报 `STATUS_NO_SUCH_DOMAIN` / `NO_LOGON_SERVERS` → ❌ `domain=` 不对
- 报 `connection refused` / `i/o timeout` / `no route to host` → ❌ 网络层就断了

### systemd user service（基于 rclone wiki 模板）

来源：<https://github.com/rclone/rclone/wiki/Systemd-rclone-mount>（ncw 维护，社区共识模板）。原模板有一堆 `--cache-*` / `--max-read-ahead` / `--drive-use-trash` / `--bwlimit` 老旗子是旧 cache backend 时代的产物（pre-VFS，~v1.50 前），rclone ≥1.52 已弃用，必须删掉。落 `~/.config/systemd/user/rclone@.service`：

```ini
[Unit]
Description=rclone mount of remote %i
Documentation=https://rclone.org/commands/rclone_mount/

[Service]
Type=notify

Environment=REMOTE_NAME=%i
Environment=REMOTE_PATH=/
Environment=MOUNT_DIR=%h/%i
Environment=RCLONE_CONF=%h/.config/rclone/rclone.conf

EnvironmentFile=-%h/.config/rclone/%i.env

ExecStartPre=/usr/bin/test -x %h/.pixi/bin/rclone
ExecStartPre=/usr/bin/test -d ${MOUNT_DIR}
ExecStartPre=/usr/bin/test -w ${MOUNT_DIR}
ExecStartPre=/usr/bin/test -r ${RCLONE_CONF}

ExecStart=%h/.pixi/bin/rclone mount \
    --config=${RCLONE_CONF} \
    ${REMOTE_NAME}:${REMOTE_PATH} ${MOUNT_DIR}

ExecStop=/usr/bin/fusermount3 -uz ${MOUNT_DIR}

Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

每个 remote/挂载点的差异化用 `~/.config/rclone/<remote>.env` 覆盖：

```ini
# ~/.config/rclone/<remote>.env
REMOTE_PATH=/<share>/<sub-path>      # rclone.conf 里 [<remote>] 上层 share 内的子路径
MOUNT_DIR=<absolute-local-mount>     # 例如 /mnt/<remote> 或 $HOME/mounts/<remote>
```

之后，将 `MOUNT_DIR` 和 `REMOTE_NAME` 设为对应的本地挂载目录和服务实例名：

```bash
mkdir -p -- "${MOUNT_DIR:?请先设置实际挂载目录}" || exit 1
systemctl --user daemon-reload
systemctl --user enable --now "rclone@${REMOTE_NAME:?请先设置服务实例名}"
systemctl --user status "rclone@$REMOTE_NAME"
findmnt --target "$MOUNT_DIR"
# 改 env 后可用 systemctl --user restart "rclone@$REMOTE_NAME"
```

### <a id="rclone-troubleshoot"></a>rclone 服务的排障

按“症状 → 根因 → 修法”列同类条目，每个独立成段。反复重启时先看 `systemctl --user status rclone@<remote>` 的 restart counter 一路涨即是；**重启间隔能区分根因**——`Type=notify` 90s 超时那种约 ~100s 一轮（连不上 server），`ExecStartPre` 立刻失败那种约 `RestartSec`(10s) 一轮（前置检查没过）。

> 与 rclone 无关的通用 systemd 坑（`ExecStart` 第一项不展开 `$VAR` 会报 `203/EXEC`、`After=network-online.target` 在 user unit 里无效、无 sudo 开不了 `enable-linger` 所以 WSL 一关服务就停）见 `software` skill 的 Service / systemd 章节。

#### ExecStop 报找不到 `fusermount`

**Ubuntu 22.04 / 24.04 默认是 fuse3**，`ExecStop` 要用 `fusermount3 -uz` 而不是 `fusermount -u`，否则卸载命令找不到。

#### 反复重启、间隔 ~100s：SMB server 地址漂移（`host =` 写了 IP literal）

**`rclone.conf` 的 `host =` 字段写 NetBIOS/DNS hostname，不要写 IP literal。** 现场 SMB server 经常被运维迁机器、换网段、改 DHCP 池——一旦 IP 漂移，写 IP literal 的 rclone 直接连不上，service 进入“`Type=notify` 90s 超时 → `Restart=always` 每 ~100s 重试”的循环。同 share 上跑内核 `mount.cifs` 的机器通常写的是 `//<smb-host>/<share>`，因为 hostname 路径只需要本机 `/etc/hosts` 改一行就跟得上。

**hostname 解析的权威来源是“已经 work 的那台机器”。** 多机部署同一 share 时，新机器直接抄那台 work 机的 `/etc/hosts` 里关于这个 SMB host 的映射（形如 `<ip>  <smb-host>`），别去自己探/猜/写错的别名。本机能 ping 通 hostname + 445 端口 reachable 后，`rclone.conf` 的 `host =` 改成 hostname，重启 service 即可。

```bash
# 1. 抄已 work 机的 hosts 条目（在该机上 grep）
ssh <work-host> "getent hosts <smb-server-hostname>"
# 2. 本机加 sudo（需要 root）
echo "<ip>  <hostname>" | sudo tee -a /etc/hosts
# 3. 把 rclone.conf 的 host = <ip> 改成 host = <hostname>
# 4. systemctl --user restart rclone@<remote>
```

#### 反复重启、间隔 ~10s（RestartSec）：`MOUNT_DIR` 目录不存在

`MOUNT_DIR` 目录不存在 → `ExecStartPre=test -d ${MOUNT_DIR}` 立即失败、每 `RestartSec`(10s) 重试一次（比地址漂移那种 ~100s 快得多，用间隔即可区分）。常见于 fresh clone 后被 gitignore 的挂载子目录（如 `raw/`）没重建，`mkdir -p <absolute-local-mount>` 即自愈。

### <a id="rclone-perf"></a>rclone 挂载的性能特征

直连 SMB、RTT ~1ms 的典型表现（不要拿去比内核 CIFS，rclone 没 SMB compound，每个目录列举都是一次独立 RTT）：

| 操作 | 实测耗时 | 备注 |
|---|---|---|
| 单层 `ls` (110-377 子目录, cold) | 6.5-12s | 与目录条目数线性相关 |
| 同一目录 5 分钟内重 `ls` (warm) | <10ms | `--dir-cache-time` 默认 5min 命中 |
| 单 `ls -la <file>` (cold stat) | 4-5s | 单 stat 偏慢 |
| `cat` 222 MB 顺序读 | 8s ≈ 28 MB/s | 千兆内网约 1/4 |
| 深层 `find . -type f`（7 万文件树） | **>10 分钟未完成，必须放弃** | rclone SMB 后端无 SMB compound |

**核心结论：rclone SMB FUSE 适合“浅层 ls + 顺序读单大文件 + 简单写”，不适合 `find` / `du -sh` / `rg --no-ignore` / `git status` / 在挂载点上跑 IDE 索引等深层 metadata 操作。** 这类操作要么在挂载点外做（本地 cache 一份），要么换内核 `mount.cifs`（要 root）。

### VFS cache 模式与磁盘占用

默认 `--vfs-cache-mode off`：**本地磁盘占用 ≈ 0**，所有读/写都流式过 SMB。少数场景会因此失败：

- 以 `O_RDWR` 打开已存在文件并随机写中间一段（vim 直接编辑挂载点里的文件、SQLite 数据库、git rebase、`fallocate`）
- `O_APPEND` 追加大文件
- 报错形如 `Input/output error` / `Function not implemented` 时考虑切到 `writes`

切 `writes`/`full` 时在 env 文件加：

```ini
RCLONE_VFS_CACHE_MODE=writes
RCLONE_VFS_CACHE_MAX_SIZE=2G   # 上限可控
RCLONE_VFS_CACHE_MAX_AGE=1h
```

并在 service 的 `ExecStart` 里把对应 `--vfs-cache-mode` / `--vfs-cache-max-size` / `--vfs-cache-max-age` / `--cache-dir=%h/.cache/rclone/%i` 也加上。缓存落在 `~/.cache/rclone/<remote>/`，不会无界长大。

### 备选：SSHFS 跳板

如果直连 SMB 不通但有 SSH 到一台已经内核 `mount.cifs` 挂上同一 share 的机器，可以 `sshfs <hop>:<remote-mount> <local-mount>` 间接挂上。代价是每个 FUSE 操作多一跳 SSH RTT，对 metadata 密集操作更慢；优势是热路径文件会命中跳板机的内核 dentry/page cache，**读密集且热数据场景反而可能比 rclone 直连快**。sshfs 在 conda-forge 上只有 Python fsspec 版本（非 FUSE 二进制），原生 FUSE 二进制要自己 `apt download sshfs && dpkg -x` 解包到 `~/.local/bin`。

## <a id="mount-discipline"></a>挂载点上的通用纪律

下面两条对 FUSE 和内核挂载（CIFS / NFS / NTFS 等）**都成立**，不限于 rclone。

### <a id="walk-stall"></a>walk 类工具进挂载点会卡死

承接 [rclone 挂载的性能特征](#rclone-perf) 里“深层 `find` >10 分钟未完成”那一行——任何在仓库根/家目录跑全量 walk 的工具（`find`、`fd`、`rg --no-ignore`、`git status` 当 mount 在仓库子目录内、IDE 索引、`du -sh`、备份工具）都会一头扎进挂载点，因为 rclone SMB 后端无 SMB compound、metadata 走每目录一次 RTT，几万条目就是几十分钟级别，并且其它工具会同时被这条 stuck 进程拖住（FUSE 串行 + dir-cache miss 雪崩）。

对策：**在 walk 命令上明确 `-prune` 排除挂载点 / FUSE 路径**（下文 `<mount-dir>` 替换为实际挂载子目录名）：

```bash
# find 模板
find ~ \
    \( -path '*/<mount-dir>' -o -path '*/.cache/rclone/*' -o -path '*/node_modules' -o -fstype fuse \) -prune \
    -o -name '<pat>' -print

# rg 模板（rg 不识别 fstype，靠 ignore-file 或 --glob '!path')
rg --glob '!**/<mount-dir>/**' --glob '!**/.cache/rclone/**' '<pat>'

# du 模板（du 不识别 fstype，要手动 --exclude）
du -sh --exclude=<mount-dir> --exclude=.cache/rclone .
```

ripgrep 默认遵守 `.gitignore` / `.rgignore`——当挂载子目录已经在仓库 ignore 文件里时（推荐做法），普通 `rg` / `git status` 不会扎进去；**只有 `rg --no-ignore` / `rg -uu` / `grep -r` 才需要手动加 `--glob '!path'`**。

仓库级保险：在仓库根 `.gitignore` / `.rgignore` / `.fdignore` / IDE 的 file-watch 排除里把 mount 子目录加进去（即使 mount 目录是仓库内的子目录，git 不会自己识别 FUSE）。

### <a id="mount-trash"></a>挂载点里的删除：trash-put 而不是 rm -rf

挂载目录里删文件（尤其 `rm -rf` 删目录）改用 `trash-put`：trash-cli 在该挂载卷顶层建 `.Trash-<UID>/`，文件留在同一 filesystem、可 `trash-restore` 恢复，而不是被搬到 `~/.local/share/Trash`、跨 filesystem 触发完整数据拷贝。这条对 FUSE 和内核挂载（CIFS / NFS / NTFS 等）都成立；卷内 `.Trash-<UID>/` 占该挂载卷自身的空间、不占本地盘。

为什么落到卷内 `.Trash-<UID>/`（候选目录顺序、同卷强制、sticky 检查的源码依据），以及 trash-cli 与 `gio trash` 的通用语义（两者互通、`trash-rm` 匹配规则、坏 `.trashinfo` 的正确处置）——这些 trash-cli 细节见 `software` skill 的 Linux 回收站章节。

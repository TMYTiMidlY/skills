# macOS 小问题集锦

专门收纳 macOS 桌面日常使用中遇到的小问题及解决办法：推荐应用、应用无法打开的权限修复、外置存储隐藏文件的阻止与清理等。

## 推荐应用

### VMware Fusion

macOS 虚拟机软件，支持在 Intel / Apple Silicon Mac 上运行 Windows、Linux 等系统。已对所有用户免费（包括商业用途），从 [VMware 官网](https://www.vmware.com/products/desktop-hypervisor/workstation-and-fusion) 下载。

### Mounty + macFUSE

在 macOS 上读写 NTFS 格式的外置硬盘/U盘。

- [Mounty](https://mounty.app/)：菜单栏小工具，自动检测 NTFS 卷并以读写模式重新挂载
- macOS Ventura 起系统移除了内置 NTFS 读写支持，Mounty 2 改为基于第三方驱动，需安装三个组件：

```bash
brew install --cask macfuse
brew install gromgit/fuse/ntfs-3g-mac
brew install --cask mounty
```

首次启动需要在「系统设置 → 隐私与安全性」中信任 macFUSE（签名者 Benjamin Fleischer）和 ntfs-3g 驱动，可能需要重启

## 应用无法打开（权限 / Gatekeeper）

从网上下载的应用可能无法运行（无执行权限或被 Gatekeeper 隔离），修复：

```bash
chmod +x /Applications/<App>.app/Contents/MacOS/<Binary>
sudo xattr -d com.apple.quarantine /Applications/<App>.app
```

- `chmod +x`：添加执行权限
- `xattr -d com.apple.quarantine`：移除 Gatekeeper 隔离标记

## <a id="remote-login-full-disk-access"></a>远程登录与完全磁盘访问

SSH 登录成功后，若枚举下载、文稿、桌面、照片图库、云盘目录或废纸篓返回 `Operation not permitted`，先确认是否需要通过远程登录访问这些受保护路径。macOS 的远程登录面板提供独立的完全磁盘访问开关。建议以已核准的私网和公钥接入，并核实 SSH 的实际可达范围。Windows、Linux 和其他 Mac 上的标准 SSH 客户端均可沿用。 [Apple 远程登录](https://support.apple.com/guide/mac-help/allow-a-remote-computer-to-access-your-mac-mchlp1066/mac)

1. 在 Mac 本机打开 **系统设置 → 通用 → 共享 → 远程登录 ⓘ**。将「允许访问」设为「仅这些用户」，保留维护所需的账户，再启用 **Allow full disk access for remote users**。该开关扩展受准许远程登录的账户访问受保护文件的能力，按维护时段使用。
2. 从受信客户端用新连接验收。在已有受信主机指纹、可用公钥和 SSH 别名的条件下，执行只读的容量检查。判断目录是否可读时同时检查退出状态和错误，即使 `du` 输出部分大小，后代目录也可能仍被拒绝。

   ```bash
   ssh -T -o BatchMode=yes -o ControlMaster=no -o ControlPath=none \
     -o StrictHostKeyChecking=yes -o UpdateHostKeys=no mac-ssh-alias \
     'du -xsk "$HOME/Downloads" "$HOME/Documents" "$HOME/Desktop" "$HOME/.Trash"'
   ```

3. 维护结束后退出本次 SSH/SFTP 会话，在同一面板关闭完全磁盘访问。可保留远程登录和账户允许名单。用新会话复测一处原受限目录和一处普通工作目录。使用远程执行工具时，也用其实际连接路径复测。

在 macOS 26.2 的 Apple Silicon 上实测，打开后新的 SSH 与远程执行连接均能枚举此前返回 `EPERM` 的个人目录。Unix 属主、文件模式和 ACL 仍继续生效，由 root 拥有且不可写的日志目录仍需按管理员授权处理。云盘只盘点本地占用时用分配空间，避免将占位文件的逻辑大小当成已下载容量。 [Apple 完全磁盘访问](https://support.apple.com/en-us/149699)

> Apple Silicon 的 macOS 26 及以上版本支持重启后经 SSH 解锁 FileVault，前提是远程登录已启用且启动阶段网络可用。若维护依赖登录后才启动的 VPN，预启动阶段是否可达需要独立验收。 [Apple FileVault SSH 解锁](https://support.apple.com/en-sa/guide/security/sec8447f5049/1/web/1)

## 外置存储上的 macOS 隐藏文件

macOS 会在插入的 USB/SD 卡/外置硬盘上自动生成多个隐藏文件和目录：

| 文件/目录 | 用途 |
|-----------|------|
| `.DS_Store` | Finder 文件夹元数据（图标位置、排序方式等） |
| `.Spotlight-V100` | Spotlight 搜索索引数据库 |
| `.Trashes` | 废纸篓（未清空就弹出的已删除文件会留在这里，隐形占用空间） |
| `.fseventsd` | 文件系统事件日志（弹出后一般为空，影响不大） |

### 阻止生成

在外置存储**根目录**创建以下占位文件，阻止 macOS 写入（插入 Mac 之前做）：

```bash
touch /Volumes/<disk>/.metadata_never_index       # 阻止 Spotlight 索引
touch /Volumes/<disk>/.Trashes                     # 阻止废纸篓（用文件占位，阻止系统创建同名目录）
mkdir -p /Volumes/<disk>/.fseventsd && touch /Volumes/<disk>/.fseventsd/no_log  # 阻止文件事件日志
```

> `.DS_Store` 无法通过占位方式阻止，只能事后清理或在网络存储上禁用。

### 阻止在网络存储上生成 DS_Store

```bash
defaults write com.apple.desktopservices DSDontWriteNetworkStores -bool TRUE
```

需登出再登入生效。恢复则将 `TRUE` 改为 `FALSE`。

### 批量清理

```bash
find . -type f \( -name ".DS_Store" -o -name "._.DS_Store" \) -delete -print 2>&1 | grep -v "Permission denied"
```

参考：
- [Apple 官方：调整 SMB 浏览行为](https://support.apple.com/en-us/102064)
- [.Trashes, .fseventsd, and .Spotlight-V100 详解](http://blog.hostilefork.com/trashes-fseventsd-and-spotlight-v100/)

## <a id="external-4k-hdmi-30hz"></a>外接 4K 显示器锁 30Hz 排查

Apple Silicon Mac 经 HDMI 外接 4K 显示器停留在 30Hz、系统设置里没有 4K 或 HiDPI 60Hz 选项时，先做只读信号核对，区分限制来自主机还是显示链路（接口版本、显示器 OSD 或线材），再动手改硬件或切系统模式。以下字段核对于 macOS 26.2（Apple Silicon 机身 HDMI 端口）。

### 分层定位：主机链路与显示器 EDID

1. 用 `system_profiler SPDisplaysDataType` 查看当前渲染像素、UI 缩放分辨率（`UI Looks like`）与实际刷新率。
2. 用 `ioreg` 检查 `Port-HDMI`、`IOMobileFramebuffer` 与其 `DisplayPort` 子节点，确认主机侧是否直连（`PortTypeDescription = HDMI`、`BuiltIn = Yes`、`ConnectionActive = Yes`），同时读取驱动标记 `HasHDMILegacyEDID` 以及节点内的原始 256 字节 EDID。
3. 将原始 EDID 交给 `edid-decode` 解析，对照下表判断当前握手停留在 HDMI 1.4 还是已进入 HDMI 2.0：

| 观察项 | HDMI 1.4 受限（最高 4K@30Hz） | HDMI 2.0 就绪（支持 4K/HiDPI @ 60Hz） |
| --- | --- | --- |
| 驱动 `HasHDMILegacyEDID` | `Yes` | `false` |
| EDID HDMI 数据块 | 仅传统 HDMI VSDB（OUI `00-0C-03`） | 同时存在传统 VSDB 与 HDMI Forum VSDB（OUI `C4-5D-D8`，声明 SCDC 与 `600 MHz` 最大 TMDS 字符率） |
| 首选时序 / 最大像素时钟 | `3840×2160 @ 30Hz`（`297 MHz` 档） | `3840×2160 @ 60Hz`（`594 MHz`） |
| 4K CTA VIC | 仅 `93` / `94` / `95`（24 / 25 / 30Hz） | 新增 `97`（4K@60Hz） |

> Apple Silicon 机身 HDMI 在 `ioreg` 中表现为 `Upstream = DP, Downstream = HDMI`，子节点报告的 HBR3（8.1 Gbps × 4 lanes）是主机内部协议转换链路，不能直接代表外部 HDMI 线材的协商速率。另可查看传统 HDMI VSDB 中的 CEC 物理地址（如 `1.0.0.0`），辅助确认当前插在显示器的哪一个 HDMI 口。

当 EDID 仅声明 HDMI 1.4 能力时，瓶颈在物理输入或显示器握手侧，macOS 软件设置无法凭空解锁 4K/HiDPI 60Hz。

### 物理链路排查顺序

1. **换插显示器另一个 HDMI 口**：部分 4K 显示器机身同时配 HDMI 1.4 与 HDMI 2.0 接口，优先确认接口丝印并改插 HDMI 2.0 口。
2. **检查显示器 OSD 中的 HDMI 版本**：在显示器实体按键菜单（常见于「设置 / 输入 / 其他」）中将 HDMI 版本从 1.4 切到 2.0，使显示器重新通告包含 HDMI Forum VSDB 的 EDID。
3. **更换高规格线材或改走 DP**：确认 HDMI 线支持 HDMI 2.0（18 Gbps）及以上规格；若仍受限，改用 USB-C（雷雳）转 DisplayPort 线直连显示器的 DP 口。

### 解锁后的模式核验与手动切换

1. **核验系统是否已暴露 60Hz HiDPI 模式**：调用 CoreGraphics 的 [Quartz Display Services](https://developer.apple.com/documentation/coregraphics/quartz-display-services)（`CGGetOnlineDisplayList` 与 `CGDisplayCopyAllDisplayModes`，开启选项 `kCGDisplayShowDuplicateLowResolutionModes`），可直接区分同一逻辑分辨率的 HiDPI（2× 渲染）与 1× 模式，确认 60Hz 已列出且 `CGDisplayModeIsUsableForDesktopGUI` 为真。
2. **手动切换刷新率**：链路切回 HDMI 2.0 后，macOS 会延续上次选中的 30Hz 模式，需要手动打开 **系统设置 → 显示器 → 选中该显示器**，保持原 HiDPI 缩放分辨率（若列表出现同名项，保留 HiDPI 项、避开标为「低分辨率」的 1× 项），将 **刷新率** 下拉框改为 **60 赫兹**，观察画面稳定无闪屏即生效 [Apple「显示器」设置](https://support.apple.com/zh-cn/guide/mac-help/mh40768/mac)。

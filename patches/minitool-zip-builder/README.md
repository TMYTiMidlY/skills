# minitool-zip-builder 补丁

基线为小红书 CDN 的 `minitool-zip-builder-1.11.1.skill`，包内目录为 `minitool-zip-builder/`。锁定下载地址与 SHA-256 见 [发行包清单](../../package-skills.json)。

| 补丁 | 本地适配 | 验收 |
| --- | --- | --- |
| `0001-document-offline-delivery.patch` | 调整 `SKILL.md` 的离线 ZIP 交付流程，接入 `redapp-cli` 受管预览，说明浏览器、模拟器和真机各自覆盖的验证 | Node 和 Python 审计均应接受包含根 `index.html` 的最小 ZIP，且拒绝超过 10 MiB 的 ZIP |
| `0002-clarify-post-note-contract.patch` | 为 `references/js-api.md` 增加 `postNote` 稳定锚点、图片数量和客户端发稿条件 | 对照官方 `postNote` 契约复核图片数量与客户端门槛 |

要检查创服当前版本，从 Builder Hub 小工具上传页第一步的改写口令提取公开 `.skill` 下载链接，在仓库根目录运行 `uv run .agents/skills/graft-skill/scripts/check-package-skills.py --check --skill minitool-zip-builder --release-url '<公开下载链接>'`。使用 [发行包同步流程](../../.agents/skills/graft-skill/SKILL.md#package-releases) 重放补丁并对比 [成品](../../skills/minitool-zip-builder/SKILL.md)。

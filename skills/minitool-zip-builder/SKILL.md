---
name: minitool-zip-builder
description: 构建、检查并打包小红书离线 H5 小工具。按容器规范核对能力、兼容性与 ZIP 产物。
metadata:
  version: "1.11.1"
---

# 小工具 ZIP 构建指南

小工具由受控容器加载离线 ZIP。根目录包含 `index.html`，资源随包交付，页面不能直接联网。容器能力以[小红书在线文档](https://miniapp-sandbox.xiaohongshu.com/minitool/doc)的公开契约为准。

## 工作流程

1. 核对[随包 API 基线](references/js-api.md)与[在线规范](https://miniapp-sandbox.xiaohongshu.com/minitool/doc)。向用户简要说明新增公开能力与影响本次实现的变更。在线规范不可达时，按随包基线保守实施并标明待核验范围。
2. 先设计[静态首屏](references/offline-h5-performance/startup.md)，再按[ZIP 规范](references/zip-artifact-spec.md)编写或迁移页面。优先使用满足当前客户端条件的公开容器能力，其余功能按端能力和兼容性参考设计。复杂页面拆分启动阶段，控制包体、加载和 GPU 开销。
3. 按[性能预算](references/performance-budget.md)选择 Node、Python 或人工审计。修复错误后核对静态首屏、离线资源、禁用能力、兼容性与主要交互，生成可上传的 ZIP。
4. 用同一产物在创服模拟器、Android 与 iOS 真机验收。普通浏览器用于检查布局与本地交互。获准执行登录、上传或真机预览时，使用 `redapp-cli` 的受管入口。构建 ZIP 可独立交付，随包注明实际覆盖与待验环境。

## 参考

| 文档 | 何时读 |
| --- | --- |
| [js-api.md](references/js-api.md) | 随包 API 基线，含 `postNote` 图片范围与 App 容器交互 |
| [zip-artifact-spec.md](references/zip-artifact-spec.md) | 写 HTML / 打包时：目录结构、`index.html` 模板、路径与资源引用规则、打包自检 |
| [device-capabilities.md](references/device-capabilities.md) | 处理端能力时：哪些 Web 能力可用 / 不可用及替代写法、如何实现常见交互（手势、拍照、选图等） |
| [js-compatibility.md](references/js-compatibility.md) | 写 JS / 选择构建产物时：Android 8.1 出场 Chrome / WebView 61 最低基线、Web API 检测与局部降级 |
| [css-compatibility.md](references/css-compatibility.md) | 写 CSS / 选择构建产物时：Chrome 61 基线、能力检测、现代 CSS 增强与局部回退 |
| [cross-platform-h5.md](references/cross-platform-h5.md) | 适配多端时：触摸、滚动、安全区、PC 模拟器与真机差异 |
| [performance-budget.md](references/performance-budget.md) | 开发和交付前：包体、静态数据、Base64、媒体、长列表与 WebGL 资源控制和降级 |
| [离线 H5 性能优化](references/offline-h5-performance/README.md) | 首屏、资源、构建、性能观测和图形优化 |
| [fullscreen-experience.md](references/fullscreen-experience.md) | 小工具面向全屏笔记时，主动向作者推荐适合该工具的首屏内容和操作布局，供作者按需采用 |

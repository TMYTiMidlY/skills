# Stringers 本地适配

基线为 [komako-workshop/stringers 00db918](https://github.com/komako-workshop/stringers/tree/00db918e6065574dca19ae48a9d73e42f53c8655/skills/stringers)。将上游根目录的 MIT 许可证随技能保留。

`0001-local-workflow.patch` 收窄入口描述，将浏览器操作统一交给 Orca。商店截图脚本只处理现成的 PNG，检查尺寸、转换为 RGB 并生成预览。示例改用任务工作目录和 uv，保留已有缓存与项目设计文件。联网查询只发送必要的公开数据。

更新时在上游技能目录按 series 顺序以 `patch -p1 --fuzz=0` 重放。检查本地链接和脚本语法，用测试项目运行提审预检，并验证 PNG 的正常处理、错误尺寸拒绝和比较图生成。

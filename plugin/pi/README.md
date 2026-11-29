# Pi 插件（预留）

待办：确认 Pi 的插件 hook（消息进入前 / 轮次结束），按 `plugin/opencode/index.ts` 的同一契约实现：

1. `POST /gate` 注入规则/事项/文档
2. 轮次结束审计是否 `remember`
3. 不复制密钥，从 Pi 配置或环境变量读取

在未实现前，本目录只占位，不参与任何加载。

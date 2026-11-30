# 宿主插件（plugin/）

zhishu-memory 的宿主适配层。所有代码放在这里，跟着 `dsh-zhishu-memory` 仓库走，方便跟踪、review 和提交。

```text
plugin/
  opencode/     OpenCode V2 插件（已接入）
  pi/           Pi 扩展（已接入，含请示呈报与写回提醒）
```

## 共同契约

每个宿主插件都只做三件事：

1. 用户消息进入模型前，调用 `POST http://127.0.0.1:41012/gate`
2. 把返回的 `context`（规则/红线 → 事项导航 → 文档）注入本轮上下文
3. 轮次结束检查是否有 `remember`，没有就提醒补写

密钥不写进插件：运行时从各宿主自己的配置读取，或读环境变量。

## 接入方式

### OpenCode

`~/.config/opencode/opencode.jsonc`：

```jsonc
"plugins": ["D:/code/dsh-zhishu-memory/plugin/opencode"]
```

插件依赖在 `plugin/opencode/package.json`，`node_modules` 已忽略。

### Pi

扩展源码在 `plugin/pi/index.ts`，安装命令写挂载壳到 `~/.pi/agent/extensions/zhishu-memory-gate/`：

```bat
node D:\code\dsh-zhishu-memory\plugin\pi\install.mjs
node D:\code\dsh-zhishu-memory\plugin\pi\check.mjs
```

Pi 的 hook 口径（已确认，文档 `docs/extensions.md`）：

- OpenCode：`session.hook("context")`
- Pi：`pi.on("before_agent_start")` 注入、`pi.on("agent_end")` 收尾检查、`pi.on("session_start")` 起报

细节、凭据口径、超时与「小模型自拍板」护栏见 `plugin/pi/README.md`。

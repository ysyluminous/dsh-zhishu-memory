# 上下文压缩规格 v1（三档预设 + 自定义）

默认触发阶梯：**40% / 50% / 60%**（比早先 60/75/85 提前，便于"边跑边整理"）。

## 一、三档预设

| 参数 | 轻量 | 中等（默认） | 极度 |
|---|---|---|---|
| 触发阶梯（低/中/高） | 40 / 55 / 70 | **40 / 50 / 60** | 40 / 45 / 50 |
| 40% 时动作 | 去重 + 丢过程（规则） | 去重 + 丢过程（规则） | 去重 + 丢过程 + 丢工具结果 |
| 50% 时动作 | 模型结构化压缩 | 模型结构化压缩 | 模型结构化压缩 + 归档 L3 |
| 60% 时动作 | 结构化压缩 + 提醒 | 强制结构化压缩 | 强制压缩 + 只留 L0/L1 |
| 尾部原文 tail_ratio | 0.15 | 0.08 | 0.04 |
| L0 字数上限 | 200 | 160 | 120 |
| L1 条数 / 每条 | 60 / 60 字 | 40 / 50 字 | 20 / 40 字 |
| L2 指针上限 | 50 | 30 | 15 |
| 工具结果 | 留头尾 | 只留结论行 | 全丢 |
| 预计压缩比 | ~30% | ~10% | ~3% |

## 二、自定义

每个参数可单独改；改动写入 `~/.dsh/zhishu-memory/settings.json`：
```json
{
  "compaction": {
    "preset": "mid",
    "ladder": [40, 50, 60],
    "tailRatio": 0.08,
    "l0Chars": 160,
    "l1Max": 40, "l1Chars": 50,
    "l2Max": 30,
    "toolResult": "conclusion-only",
    "mode": "llm"
  }
}
```
`preset` 三选一（`light` / `mid` / `extreme`）或 `custom`；选 preset 会覆盖上面全部参数，选 custom 后手改哪项就只改哪项。

## 三、入口（两处，同一份配置）

1. **胶囊**（右下角）：三个档位按钮 + 「自定义」展开。
2. **设置页**：同字段，带数值输入与「恢复默认」。

两处读写同一 `settings.json`，改完立即生效（下一个 pre-step 读到新值），不需要重启。

## 四、每轮可见状态（配合阶梯）

`agent/pre-step` 注入一行，≤20 字，仅在变化 ≥3% 或跨阶梯时重复：
```
ctx 42% | 阈 40/50/60 | 已过轻整理
```
模型据此决定"要不要现在整理"，而不是等面板刷新。

## 五、验收

1. 面板与注入行数字一致（同一 `contextPressure` 源）。
2. 40% 触发时输出"轻整理"，会话条目数下降但 L0/L1 完整。
3. 50% 触发时产出带 `[seq]` 的结构化摘要，可回表。
4. 60% 强制压缩后百分比明显下降，且胶囊留下 before/after 记录。
5. 改档位后下一轮生效，无需重启。

## 六、面板数据源（v2）

- 百分比与 Tokens 读内置 `contextPressure` 投影（`projectedTokens` 优先，其次
  `pressureTokens`，除以 `contextWindow`），与内置 composer 右侧的 usage 圆环同源；
  客户端本地订阅，不再轮询 41034 的 `/ctx`。
- 41034 只保留 `POST /compact?session=<id>`：Host 用
  `ctx.sessionController.resolveAgent(sessionId)` 取回 Agent（必要时恢复），再调
  `ctx.compaction.compactNow`，返回压缩前后百分比。前后值也读同一投影 wire view
  （`projectedTokens` 优先），所以压缩后能立刻反映 surface 缩减。
- 最近压缩记录由客户端在每次 `POST /compact` 成功后本地累积（最多 20 条，刷新页面后清空）；
  Host 仍把每次压缩写入 `~/.dsh/zhishu-memory/ctx-panel.jsonl` 供事后排查。
- 阈值阶梯固定为 40/50/60；`settings.json` 里的自定义阶梯仍由宿主压缩策略读取，面板不重复渲染宿主配置。
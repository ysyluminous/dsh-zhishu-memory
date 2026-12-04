# 公开预设包：导入与再导出

> 卡 t-20261204-2534a4。目标：换一台机器 / 换一个人，也能拿到**同一套公开预设与提示词模板**。

## 1. 包里有什么

`presets/public-<date>.json`，结构：

```json
{
  "kind": "zhishu-public-presets",
  "version": 1,
  "exported_at": "YYYY-MM-DD",
  "source_tables": ["mem.preset_registry", "mem.prompt_template"],
  "presets": [{ "key": "preset:...", "kind": "doc", "ref": "...", "group": "...", "enabled": true, "note": "..." }],
  "prompt_templates": [{ "key": "...", "version": 1, "title": "...", "template": "...", "output_schema": {}, "model": "...", "temperature": 0.2, "enabled": true }]
}
```

只含**名称 / 描述 / 正文 / 激活条件**。**不含**任何密钥、DSN、口令、本机路径——导出脚本会用禁用正则整包扫一遍，命中即拒绝导出。

## 2. 导入（三步）

```bash
# 1) 起服务（见 README「快速开始」）
docker compose -f docker/compose.yml up -d

# 2) 准备 MEM_DSN（指向你的 mem 库）
export MEM_DSN=postgresql://postgres:<密码>@127.0.0.1:41023/mem?sslmode=disable

# 3) 先干跑看清单，再正式导入
python scripts/import_public_presets.py presets/public-20261204.json --dry-run
python scripts/import_public_presets.py presets/public-20261204.json
```

- **幂等**：`preset_registry` 按 `key` upsert，`prompt_template` 按 `(key, version)` upsert；重复导入不产生副本。
- **只叠加不删除**：导入不会删掉你本地已有的任何预设/模板。
- 导入前同样跑禁用正则，命中即拒绝。

## 3. 自己再导出

```bash
export MEM_DSN=postgresql://...
python scripts/export_public_presets.py            # 默认输出 presets/public-<今天>.json
python scripts/export_public_presets.py --include-disabled   # 连未启用的也带上
```

脚本会**先把将导出的每一条打印出来**（key + 类型）供你人工过目，再写文件。

## 4. 常见问题

| 问题 | 说明 |
|---|---|
| 提示 `请先设置 MEM_DSN` | 仓库不内置任何连接串，必须自己提供 |
| 导出被拒（命中禁用模式） | 某条预设正文里带了 key/DSN/本机路径，先清理该条目再导出 |
| 导入后预设没出现 | 检查 `enabled`——默认只导出/导入 `enabled=true` 的条目 |

## 5. 相关

- 最佳实践与踩坑：[best-practices-and-pitfalls.md](best-practices-and-pitfalls.md)
- AI 接入：[agents-onboarding.md](agents-onboarding.md)

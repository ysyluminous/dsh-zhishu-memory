# 素材说明

- 文件：`cleanup_candidates.csv`
- 来源：本机 PG16（容器 `zhishu-mem-pg`，库 `mem`）表 `mem.self_iter_candidate`，`job_id='cleanup_report'`
- 内容：605 条「垃圾会话候选」（只读扫描产出，未删改任何数据）
- 字段：序号 / 对象（conv:<id>）/ 命中规则 / 明细（source、title、messages、snippet_len、updated）/ 建议分档
- 数字写法：整数原样，时间戳为 UTC ISO（带 `+00:00`）
- 用途：交人工审阅，决定是否删除；分档口径见「建议分档」列

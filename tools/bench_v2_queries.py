# -*- coding: utf-8 -*-
"""bench v2 检索基准集（t-20261201-c897de）——20 条真实 query 金标准。

query 取自 mem.gate_log 真实检索请求（非现编）；
expected = 期望命中的 doc path（金标准）。
"""
BENCH_V2_QUERIES = [
    {"id": "Q01", "query": "数据飞轮 召回率 检查", "expected": "cloud/owner/20261202-9de436bf.md"},
    {"id": "Q02", "query": "副总 盯执行 思路分散", "expected": "cloud/owner/20261202-0ea2fb7d.md"},
    {"id": "Q03", "query": "审计副总 复盘 监督", "expected": "cloud/owner/20261202-9796ccfe.md"},
    {"id": "Q04", "query": "知识库 MCP 接入 个人", "expected": "cloud/owner/20261201-5f1e93e2.md"},
    {"id": "Q05", "query": "任务卡 四件套 写回", "expected": "cloud/owner/20261202-43feaef7.md"},
    {"id": "Q06", "query": "角色前提 清场 重载 自检", "expected": "projects/role-opening-protocol-v1.md"},
    {"id": "Q07", "query": "冷热分层 back schema 归档", "expected": "cloud/owner/20261202-eccff23a.md"},
    {"id": "Q08", "query": "四象限 ROI 排序", "expected": "cloud/owner/roi-model-20261202.md"},
    {"id": "Q09", "query": "决策关联 三级模态框", "expected": "projects/decision-relation-view-plan.md"},
    {"id": "Q10", "query": "流程 夜间协同 流转", "expected": "flows/multi-ai-nightly.md"},
    {"id": "Q11", "query": "测试报告 人工复核 重建", "expected": "projects/test-review-process-v1.md"},
    {"id": "Q12", "query": "任务树 parent_card 分组", "expected": "projects/task-tree-spec-v1.md"},
    {"id": "Q13", "query": "角色分层 职能 post 工具", "expected": "projects/role-layering-spec-v1.md"},
    {"id": "Q14", "query": "考卷 错题 分因 merge", "expected": "cloud/owner/20261202-5e2451.md"},
    {"id": "Q15", "query": "架构 摄入 提炼 归档", "expected": "cloud/owner/architecture-map-v1.md"},
    {"id": "Q16", "query": "认领冲突 超时 改派", "expected": "cloud/owner/20261202-9434cd.md"},
    {"id": "Q17", "query": "交接包 handover 刷新", "expected": "handover/20261202-catpaw.md"},
    {"id": "Q18", "query": "领任务 话术 复制", "expected": "cloud/owner/20261202-4262c5.md"},
    {"id": "Q19", "query": "夜间批处理 Strata 监控", "expected": "cloud/owner/20261202-95ea9c.md"},
    {"id": "Q20", "query": "zhisu-web 决策页 401 降级", "expected": "cloud/owner/20261202-333158.md"},
]
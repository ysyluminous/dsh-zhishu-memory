# 自我做任务循环（zhishu-agent-loop）
# 作用：每 10 分钟一跳，采集新会话 → 跑 Agentic 管线 → 记台账。无人值守，不需要人盯。
# 台账：data/pipeline/agent_loop.jsonl + mem.collab_event(task_id=agent-loop)
# 停止：删除 HKCU:\...\Run 的 zhishu-agent-loop（或 taskkill 对应 powershell）
# 频率/预算：tools/agent_loop.py 读 app/pipeline_config.py（merge_window_sec / daily_token_budget）。
while ($true) {
  python D:\code\dsh-zhishu-memory\tools\agent_loop.py --once --limit 10 *>> D:\code\yunxiao\zhishu\data\pipeline\agent_loop_ps.log
  Start-Sleep -Seconds 600
}

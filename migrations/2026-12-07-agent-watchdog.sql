-- 智能体心跳 / 通讯 / 看门狗日志（2026-12-07 凌晨）
-- 目的：多个智能体（WorkBuddy / pi-a / pi-b）互相可见、互相拉起，避免长时间停机无人知。

CREATE TABLE IF NOT EXISTS mem.agent_heartbeat(
  agent_id text primary key,
  ts       timestamptz not null default now(),
  status   text not null default 'idle',
  detail   text not null default ''
);

CREATE TABLE IF NOT EXISTS mem.agent_msg(
  id         bigserial primary key,
  from_agent text not null,
  to_agent   text not null default '',
  msg        text not null default '',
  at         timestamptz not null default now()
);
CREATE INDEX IF NOT EXISTS agent_msg_at ON mem.agent_msg(id);

CREATE TABLE IF NOT EXISTS mem.watchdog_log(
  id   bigserial primary key,
  at   timestamptz not null default now(),
  level text not null default 'info',
  msg  text not null default ''
);

-- 智能体任务队列（pi 智能体从这里领活干）
CREATE TABLE IF NOT EXISTS mem.agent_task(
  id         text primary key,
  agent_id   text not null default '',     -- 指定执行者；空=任意
  kind       text not null,
  title      text not null default '',
  body       text not null default '',
  state      text not null default 'pending',  -- pending/running/done/failed
  result     text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
CREATE INDEX IF NOT EXISTS agent_task_state ON mem.agent_task(state, id);

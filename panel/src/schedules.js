// 「计划列表」静态清单（t-20261202-7c9cb2）
//
// 数据源现状：库内**没有** automation/schedule/cron 结构化表（已核 information_schema 全表），
// mem 里与「定时/周期」相关的只有：
//   - app/nightly_runner.py（连夜执行器，每 10 分钟一跳）
//   - mem.flow:flow:multi-ai-nightly（多 AI 流转）
//   - mem.collab_task t-20261202-1d298a（周期审计 nightly job，执行层）
// 因此本页**先做展示层**：本文件是唯一维护入口，改动只需编辑此数组。
// 执行层（真实上次运行/状态）待 t-20261202-1d298a 接入后，把 status/lastRun 换成接口字段即可，
// 页面结构无需改。**未接入前不编造运行状态**（status 一律标『静态登记』）。
export const SCHEDULE_SOURCE = {
  kind: 'static',
  note: '静态清单（panel/src/schedules.js）：库内暂无结构化 automation 表；执行层待 t-20261202-1d298a 接入。',
  updatedAt: '2026-12-03',
};

export const SCHEDULES = [
  {
    id: 'nightly-runner',
    name: '连夜自动执行器',
    description: '每 10 分钟一跳：体检红线 → 接盘已拍板请示 → 跑一条 AI 待办 → 每 3 跳拆一条思路 → 每日一次聊天原文冷热分层归档 → 凌晨复盘；早 7:15 收尾摘要、7:30 全量复盘。',
    owner: 'pi',
    cycle: '每 10 分钟（夜间窗口）',
    status: '静态登记',
    lastRun: '—',
    source: 'app/nightly_runner.py',
  },
  {
    id: 'nightly-audit',
    name: '周期审计 nightly job',
    description: '对账 doc Σkind / 队列 / gate 日活 / 近重复，出审计报告。执行层由 t-20261202-1d298a 承载。',
    owner: 'workbuddy',
    cycle: '每日',
    status: '静态登记（执行层待接入）',
    lastRun: '—',
    source: 'mem.collab_task:t-20261202-1d298a',
  },
  {
    id: 'flow-multi-ai-nightly',
    name: '多 AI 流转（nightly）',
    description: '思路→决策/待办/计划的循环流转，含看门狗故障回路；节点见 mem.flow flow:multi-ai-nightly。',
    owner: 'pi',
    cycle: '随连夜执行器',
    status: '静态登记',
    lastRun: '—',
    source: 'mem.flow:flow:multi-ai-nightly',
  },
  {
    id: 'daily-archive',
    name: '每日聊天原文冷热分层归档',
    description: '每日一次，把聊天原文按冷热分层归档（连夜执行器第 ⑤ 步）。',
    owner: 'pi',
    cycle: '每日',
    status: '静态登记',
    lastRun: '—',
    source: 'app/nightly_runner.py',
  },
];

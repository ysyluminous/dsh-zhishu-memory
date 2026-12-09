import { useEffect, useRef, useState } from 'react';

// 所有请求只在这里：页面组件不写裸 fetch，换接口只改这一处。
async function getJSON(url, init) {
  // 登录会话是 HttpOnly cookie（app/console_auth.py），同源请求必须显式带上。
  const r = await fetch(url, { headers: { Accept: 'application/json' }, credentials: 'include', ...init });
  let body = null;
  try { body = await r.json(); } catch { /* 非 JSON 交给下面按 HTTP 状态处理 */ }
  if (!r.ok || (body && body.ok === false)) {
    const err = new Error(body?.error || `HTTP ${r.status}`);
    // 401/503 要让 App 弹出登录界面（未配置登录时是 503），所以把状态码带出去。
    err.status = r.status;
    err.loginHint = body?.login || body?.hint || '';
    throw err;
  }
  return body;
}

async function postJSON(url, payload) {
  return getJSON(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      // 写端点靠登录会话 cookie（2026-11-29 用户定：登录了就代表有权限，不再单独要审核令牌）。
    },
    body: JSON.stringify(payload ?? {}),
  });
}

const qs = (obj) => {
  const p = new URLSearchParams();
  Object.entries(obj || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : '';
};

// 2026-11-29 用户定：面板写操作认登录会话，不再存/发审核令牌。
// 旧的 localStorage 令牌值留在这里一次性清掉，避免浏览器里残留一份没人管的口令。
try { localStorage.removeItem('zhishu.reviewToken'); } catch { /* 隐私模式清不掉就算了 */ }

export const api = {
  overview: () => getJSON('/console/api/overview'),
  convs: ({ q = '', limit = 20, offset = 0, group = 0, source = '' } = {}) =>
    getJSON(`/console/api/convs${qs({ q, limit, offset, group, source })}`),
  conv: (id) => getJSON(`/console/api/conv${qs({ id })}`),
  // 会话维护（2026-12-09）：采集妙手会话、逐条补 AI 摘要、欠账查询。
  convBacklog: () => getJSON('/console/api/conv/backlog'),
  convSync: (payload = {}) => postJSON('/console/api/conv/sync', payload),
  convSummarize: (payload = {}) => postJSON('/console/api/conv/summarize', payload),
  // 版本管理 B 档（2026-11-29）：默认只出最新一版，include_history=1 才把被接替的旧条放回来。
  docs: ({ q = '', kind = '', limit = 20, offset = 0, include_history = 0, aggregate = 0, path_prefix = '' } = {}) =>
    getJSON(`/console/api/docs${qs({ q, kind, limit, offset, include_history, aggregate, path_prefix })}`),
  doc: (path) => getJSON(`/console/api/doc${qs({ path })}`),
  docVersions: (path) => getJSON(`/console/api/doc/versions${qs({ path })}`),
  docDiff: (a, b) => getJSON(`/console/api/doc/diff${qs({ a, b })}`),
  quiz: ({ limit = 200, offset = 0 } = {}) => getJSON(`/console/api/quiz${qs({ limit, offset })}`),
  gate: ({ q = '', source = '', limit = 20, offset = 0 } = {}) =>
    getJSON(`/console/api/gate${qs({ q, source, limit, offset })}`),
  ctx: ({ limit = 20, offset = 0, conversation_id = '' } = {}) =>
    getJSON(`/console/api/ctx${qs({ limit, offset, conversation_id })}`),
  ctxDetail: (id) => getJSON(`/console/api/ctx/detail${qs({ id })}`),
  mcp: () => getJSON('/console/api/mcp'),
  // 回收站（t-20261202-a8ddbf）：候选扫描 / 软删 / 还原 / 彻底删除（二次确认 + 审计留痕）
  trashScan: ({ kind = 'all', keep_days = 7, limit = 500 } = {}) =>
    getJSON(`/console/api/trash/scan${qs({ kind, keep_days, limit })}`),
  trashSoft: (payload) => postJSON('/console/api/trash/soft', payload),
  trashRestore: (payload) => postJSON('/console/api/trash/restore', payload),
  trashHard: (payload) => postJSON('/console/api/trash/hard', payload),
  post: postJSON,
  // API Key 页面管理（2026-12-01 用户定：key 只能在页面生成，新 key 存明文供眼睛查看）。
  keys: () => getJSON('/console/api/keys'),
  keysCreate: (payload) => postJSON('/console/api/keys', payload),
  keysRevoke: (payload) => postJSON('/console/api/keys/revoke', payload),
  compat: () => getJSON('/console/api/compat'),
  compatPreview: (id) => getJSON(`/console/api/compat/preview${qs({ id })}`),
  compatApply: (id) => postJSON('/console/api/compat/apply', { id }),
  compatPrompt: () => getJSON('/console/api/compat/prompt'),
  compatSavePrompt: (text) => postJSON('/console/api/compat/prompt', { text }),
  // 通道端规则库（2026-11-30）：多规则增量管理 + 一键覆盖 + 复盘
  compatRules: () => getJSON('/console/api/compat/rules'),
  compatRuleCreate: (payload) => postJSON('/console/api/compat/rules', payload),
  compatRuleUpdate: (payload) => postJSON('/console/api/compat/rules/update', payload),
  compatRuleDelete: (payload) => postJSON('/console/api/compat/rules/delete', payload),
  compatApplyAll: (payload = {}) => postJSON('/console/api/compat/apply-all', payload),
  compatEffect: ({ days = 7 } = {}) => getJSON(`/console/api/compat/effect${qs({ days })}`),
  // 任务看板：读写都走登录会话 cookie（2026-11-29 起不再带审核令牌）。
  tasks: ({ q = '', col = '', batch = '', kind = '', recent_done_days = 0, limit = 500, offset = 0, quadrant = '', sort = 'order' } = {}) =>
    getJSON(`/console/api/tasks${qs({ q, col, batch, kind, recent_done_days, limit, offset, quadrant, sort })}`),
  taskCreate: (payload) => postJSON('/console/api/tasks', payload),
  taskMove: (payload) => postJSON('/console/api/tasks/move', payload),
  taskEvents: (id) => getJSON(`/console/api/tasks/events${qs({ id })}`),
  // 决策请示（2026-11-29 用户定：请示进「等你处理」，选 A/B/C/D 或写批注，确认即入库）。
  asks: ({ status = '', limit = 50, offset = 0 } = {}) =>
    getJSON(`/console/api/asks${qs({ status, limit, offset })}`),
  askDetail: ({ ask_key = '', id = '', card_id = '' } = {}) =>
    getJSON(`/console/api/asks/detail${qs({ ask_key, id, card_id })}`),
  askReply: (payload) => postJSON('/console/api/asks/reply', payload),
  askWindow: () => getJSON('/console/api/asks/window'),
  // 预设在线管理（2026-11-29 用户定：预设住 PG，面板在线看/在线改，init.sql 分发）。
  presets: ({ q = '', group = '', limit = 200, offset = 0 } = {}) =>
    getJSON(`/console/api/presets${qs({ q, group, limit, offset })}`),
  presetDetail: (ref) => getJSON(`/console/api/presets/detail${qs({ ref })}`),
  presetSave: (payload) => postJSON('/console/api/presets/save', payload),
  // 登录：会话是服务端签名 cookie，前端不存口令、不存 token，页面刷新靠 cookie 续用。
  authStatus: () => getJSON('/console/api/auth-status'),
  login: (user, password) => postJSON('/console/api/login', { user, password }),
  logout: () => postJSON('/console/api/logout', {}),
  // 多 AI 协作指挥台（2026-12-01）：画像/优先级 + 黑白名单 + 系统通知，全部在线维护。
  collabOverview: () => getJSON('/console/api/collab/overview'),
  collabRoster: () => getJSON('/console/api/collab/roster'),
  collabRosterSave: (payload) => postJSON('/console/api/collab/roster/save', payload),
  collabRosterDelete: (payload) => postJSON('/console/api/collab/roster/delete', payload),
  collabRosterReorder: (payload) => postJSON('/console/api/collab/roster/reorder', payload),
  collabRules: () => getJSON('/console/api/collab/rules'),
  collabRuleSave: (payload) => postJSON('/console/api/collab/rules/save', payload),
  collabRuleDelete: (payload) => postJSON('/console/api/collab/rules/delete', payload),
  collabRuleCheck: ({ ai = '', scope = 'action', target = '' } = {}) =>
    getJSON(`/console/api/collab/rules/check${qs({ ai, scope, target })}`),
  collabMessages: ({ unread, modal, limit = 50 } = {}) =>
    getJSON(`/console/api/collab/messages${qs({ unread: unread ? 1 : '', modal: modal ? 1 : '', limit })}`),
  collabMessageCreate: (payload) => postJSON('/console/api/collab/messages/create', payload),
  collabMessageRead: (payload) => postJSON('/console/api/collab/messages/read', payload),
  // 第二批：协作任务 / 事件流 / 派单 / 探针上报（脚本走 x-review-token）
  collabTasks: ({ state = '', limit = 100, sort = 'roi', quadrant = '', parent_card = '' } = {}) =>
    getJSON(`/console/api/collab/tasks${qs({ state, limit, sort, quadrant, parent_card })}`),
  collabTasksDetail: ({ limit = 100, state = '', sort = 'roi' } = {}) =>
    getJSON(`/console/api/collab/tasks-detail${qs({ limit, state, sort })}`),
  collabRunLog: ({ task_id = '' } = {}) =>
    getJSON(`/console/api/collab/run-log${qs({ task_id })}`),
  // 任务依赖视图（t-69d70a）：全量依赖图 / 单卡前置后续
  collabTaskDepsMap: () => getJSON('/console/api/collab/task-deps'),
  collabTaskDeps: ({ task_id = '' } = {}) =>
    getJSON(`/console/api/collab/task-deps${qs({ task_id })}`),
  collabPostsBoard: () => getJSON('/console/api/collab/posts-board'),
  collabTestReportGet: ({ task_id = '' } = {}) =>
    getJSON(`/console/api/collab/test-report/get${qs({ task_id })}`),
  collabTestReportSave: (payload) => postJSON('/console/api/collab/test-report/save', payload),
  collabTestReportReview: (payload) => postJSON('/console/api/collab/test-report/review', payload),
  collabAgentCoverage: () => getJSON('/console/api/collab/agent-coverage'),
  collabAgentCoverageFill: (payload) => postJSON('/console/api/collab/agent-coverage/fill', payload),
  // 每日规则覆盖巡检：最近台账（t-20261205-265c6a，只读）
  collabCoverageRecent: (limit = 7) => getJSON(`/console/api/collab/coverage-recent?limit=${limit}`),
  collabFlowsBoard: () => getJSON('/console/api/collab/flows-board'),
  collabFlowDetail: ({ flow_id = '' } = {}) =>
    getJSON(`/console/api/collab/flow-detail${qs({ flow_id })}`),
  collabFlowRuntime: ({ flow_id = '' } = {}) =>
    getJSON(`/console/api/collab/flow-runtime${qs({ flow_id })}`),
  collabFlowDuplicate: (payload) => postJSON('/console/api/collab/flow-duplicate', payload),
  collabFlowSaveEdit: (payload) => postJSON('/console/api/collab/flow-save-edit', payload),
  collabDecisionRelated: ({ path = '' } = {}) =>
    getJSON(`/console/api/collab/decision/related${qs({ path })}`),
  // 历史 AI 方案列表（t-20261202-29eace 面板「方案」页）
  collabPlans: ({ q = '', limit = 50 } = {}) =>
    getJSON(`/console/api/collab/plans${qs({ q, limit })}`),
  collabDecisionTimeline: ({ task_id = '' } = {}) =>
    getJSON(`/console/api/collab/decision/timeline${qs({ task_id })}`),
  // 跨实体摘要（t-20261202-029fb5 面板穿透）：task/doc/rule/idea/agent/ask/run
  entityBrief: ({ type = '', id = '' } = {}) =>
    getJSON(`/console/api/collab/entity${qs({ type, id })}`),
  collabHandoverRefresh: (payload) => postJSON('/console/api/collab/handover/refresh', payload),
  collabEvents: ({ task_id = '', limit = 80 } = {}) =>
    getJSON(`/console/api/collab/events${qs({ task_id, limit })}`),
  collabTaskCreate: (payload) => postJSON('/console/api/collab/task/create', payload),
  collabDispatch: (payload) => postJSON('/console/api/collab/task/dispatch', payload),
  collabClaim: (payload) => postJSON('/console/api/collab/task/claim', payload),
  collabHeartbeat: (payload) => postJSON('/console/api/collab/task/heartbeat', payload),
  collabFinish: (payload) => postJSON('/console/api/collab/task/finish', payload),
  collabHandoff: (payload) => postJSON('/console/api/collab/task/handoff', payload),
  collabSweep: () => postJSON('/console/api/collab/sweep', {}),
  collabProbeReport: (payload) => postJSON('/console/api/collab/probe/report', payload),
  // 组织体系：供应商 / 模型 / 岗位 / 任职切换（2026-12-01 用户拍板全部执行）
  orgVendors: () => getJSON('/console/api/org/vendors'),
  orgVendorSave: (p) => postJSON('/console/api/org/vendor/save', p),
  orgVendorDelete: (p) => postJSON('/console/api/org/vendor/delete', p),
  orgVendorSync: (p) => postJSON('/console/api/org/vendor/sync', p),
  orgVendorTest: (p) => postJSON('/console/api/org/vendor/test', p),
  // 智能体工作队列（A3）
  agentJobs: ({ state = '', limit = 100 } = {}) => getJSON(`/console/api/agent/jobs${qs({ state, limit })}`),
  agentJob: ({ id } = {}) => getJSON(`/console/api/agent/job${qs({ id })}`),
  agentStats: () => getJSON('/console/api/agent/stats'),
  agentJobRetry: (p) => postJSON('/console/api/agent/job/retry', p),
  agentJobSkip: (p) => postJSON('/console/api/agent/job/skip', p),
  agentJobTakeover: (p) => postJSON('/console/api/agent/job/takeover', p),
  agentCalls: ({ job_id = '', limit = 100 } = {}) => getJSON(`/console/api/agent/calls${qs({ job_id, limit })}`),
  agentCall: ({ id } = {}) => getJSON(`/console/api/agent/call${qs({ id })}`),
  agentCallStats: () => getJSON('/console/api/agent/callstats'),
  sysDeleteList: ({ state = '', bucket = '', obj_type = '', limit = 200 } = {}) =>
    getJSON(`/console/api/sysdelete/list${qs({ state, bucket, obj_type, limit })}`),
  sysDeleteDetail: ({ id } = {}) => getJSON(`/console/api/sysdelete/detail${qs({ id })}`),
  sysDeleteDecide: (p) => postJSON('/console/api/sysdelete/decide', p),
  sysDeleteRegister: (p) => postJSON('/console/api/sysdelete/register', p),
  rsiMetrics: ({ limit = 1 } = {}) => getJSON(`/console/api/rsi/metrics${qs({ limit })}`),
  rsiPlans: ({ state = '', limit = 100 } = {}) =>
    getJSON(`/console/api/rsi/plans${qs({ state, limit })}`),
  orgModels: ({ vendor_id = '' } = {}) => getJSON(`/console/api/org/models${qs({ vendor_id })}`),
  orgModelSave: (p) => postJSON('/console/api/org/model/save', p),
  orgModelDelete: (p) => postJSON('/console/api/org/model/delete', p),
  orgPosts: () => getJSON('/console/api/org/posts'),
  orgPostSave: (p) => postJSON('/console/api/org/post/save', p),
  orgPostDelete: (p) => postJSON('/console/api/org/post/delete', p),
  orgHolders: ({ post_id = '', limit = 50 } = {}) =>
    getJSON(`/console/api/org/holders${qs({ post_id, limit })}`),
  orgHolderSwitch: (p) => postJSON('/console/api/org/holder/switch', p),
  // 流水线（t-20261208-0dd36f）：两条流水线（摘要/向量）配置 + 进度 + 日志 + 单批触发/暂停
  getPipelines: () => getJSON('/console/api/pipeline'),
  getPipeline: (key) => getJSON(`/console/api/pipeline/${encodeURIComponent(key)}`),
  putPipeline: (key, payload) => getJSON(`/console/api/pipeline/${encodeURIComponent(key)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload ?? {}),
  }),
  getPipelineStats: (key) => getJSON(`/console/api/pipeline/${encodeURIComponent(key)}/stats`),
  getPipelineLogs: ({ key, tail = 200 } = {}) =>
    getJSON(`/console/api/pipeline/${encodeURIComponent(key)}/logs${qs({ tail })}`),
  runPipeline: (key, payload) => postJSON(`/console/api/pipeline/${encodeURIComponent(key)}/run`, payload ?? {}),
  pausePipeline: (key) => postJSON(`/console/api/pipeline/${encodeURIComponent(key)}/pause`, {}),
};

// 加载 / 错误 / 重试三态一处管好，避免每个页面重复写 useEffect。
export function useLoad(loader, deps = []) {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState({ data: null, loading: true, error: null });
  const inflight = useRef(false); // in-flight 锁：上次未返回不发下一次
  useEffect(() => {
    let alive = true;
    if (inflight.current) return; // 防竞态：上一次请求未返回不发新请求
    inflight.current = true;
    const isRefresh = tick > 0; // tick>0 = 定时刷新（保旧数据防闪烁）
    setState((prev) => (isRefresh
      ? { ...prev, loading: true }          // 刷新：保留旧数据，仅置 loading
      : { data: null, loading: true, error: null })); // deps 变化：全新加载
    Promise.resolve()
      .then(loader)
      .then(
        (data) => {
          if (!alive) return;
          inflight.current = false;
          setState({ data, loading: false, error: null });
        },
        (error) => {
          if (!alive) return;
          inflight.current = false;
          // 失败不清空现有数据（保留旧数据，仅置错误态）
          setState((prev) => ({ ...prev, loading: false, error }));
        },
      );
    return () => { alive = false; };
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

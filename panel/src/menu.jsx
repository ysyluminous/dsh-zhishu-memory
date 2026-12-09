// 面板导航结构（t-20261202-6a0d47）：大类 → 子项 两级。
// 只描述「菜单怎么分组/排序」，页面本体仍在 App.jsx 的 PAGES 里。
// 子项 `page` 指向真实页面 key（缺省=自身 key）；路由/hash 由 App.jsx 统一处理。
import {
  DashboardOutlined, ProjectOutlined, MessageOutlined, BranchesOutlined, FileTextOutlined,
  DeleteOutlined, SolutionOutlined, ScheduleOutlined, AppstoreOutlined, SafetyOutlined,
  ApiOutlined, LinkOutlined, RobotOutlined, TeamOutlined, IdcardOutlined, BankOutlined,
  ThunderboltOutlined, FolderOpenOutlined,
} from '@ant-design/icons';

// 页面元信息（图标按页面 key 取；子项可复用父页面的图标）
export const PAGE_META = {
  overview: { label: '概览', icon: <DashboardOutlined /> },
  tasks: { label: '任务看板', icon: <ProjectOutlined /> },
  'task-center': { label: '任务中心', icon: <ProjectOutlined /> },
  flows: { label: '流程', icon: <BranchesOutlined /> },
  schedule: { label: '计划列表', icon: <ScheduleOutlined /> },
  docs: { label: '记忆', icon: <FileTextOutlined /> },
  quiz: { label: '题库', icon: <FileTextOutlined /> },
  plans: { label: '方案', icon: <SolutionOutlined /> },
  presets: { label: '预设', icon: <AppstoreOutlined /> },
  itemsdocs: { label: '事项/文档', icon: <FolderOpenOutlined /> },
  gate: { label: '门控', icon: <SafetyOutlined /> },
  mcp: { label: 'MCP 服务', icon: <ApiOutlined /> },
  compat: { label: '兼容 AI', icon: <LinkOutlined /> },
  trash: { label: '回收站', icon: <DeleteOutlined /> },
  agents: { label: '智能体覆盖', icon: <RobotOutlined /> },
  collab: { label: '协作指挥台', icon: <TeamOutlined /> },
  posts: { label: '岗位', icon: <IdcardOutlined /> },
  org: { label: '组织与模型', icon: <BankOutlined /> },
  orch: { label: '智能体编排台', icon: <TeamOutlined /> },
  agentjobs: { label: '智能体队列', icon: <RobotOutlined /> },
  agentcalls: { label: '业务日志', icon: <RobotOutlined /> },
  sysdelete: { label: '预删除台账', icon: <SafetyOutlined /> },
  rsi: { label: 'RSI 飞轮', icon: <ThunderboltOutlined /> },
  convs: { label: '会话', icon: <MessageOutlined /> },
  ctx: { label: '上下文', icon: <BranchesOutlined /> },
  'skill-library': { label: '技能库', icon: <ThunderboltOutlined /> },
  pipeline: { label: '流水线', icon: <ThunderboltOutlined /> },
};

// 大类顺序即菜单顺序；子项顺序即组内顺序。
export const NAV_GROUPS = [
  { key: 'g-overview', label: '总览', icon: <DashboardOutlined />, children: [
    { key: 'overview', label: '概览' },
  ] },
  { key: 'g-tasks', label: '任务', icon: <ProjectOutlined />, children: [
    { key: 'tasks-me', label: '我的台', page: 'tasks' },
    { key: 'tasks-ai', label: 'AI 台', page: 'tasks' },
    { key: 'tasks-tree', label: '任务树', page: 'task-center' },
    { key: 'task-center', label: '任务中心' },
    { key: 'schedule', label: '计划列表' },
    { key: 'flows', label: '流程' },
  ] },
  { key: 'g-assets', label: '知识资产', icon: <FileTextOutlined />, children: [
    { key: 'docs-mem', label: '记忆', page: 'docs' },
    { key: 'quiz', label: '题库' },
    { key: 'plans', label: '方案' },
    { key: 'presets', label: '预设' },
    { key: 'itemsdocs', label: '事项/文档' },
    { key: 'pipeline', label: '流水线' },
  ] },
  { key: 'g-govern', label: '治理', icon: <SafetyOutlined />, children: [
    { key: 'gate', label: '门控' },
    { key: 'mcp', label: 'MCP 服务' },
    { key: 'compat', label: '兼容 AI' },
    { key: 'trash', label: '回收站' },
    { key: 'agentjobs', label: '智能体队列' },
    { key: 'agentcalls', label: '业务日志' },
    { key: 'sysdelete', label: '预删除台账' },
    { key: 'rsi', label: 'RSI 飞轮' },
  ] },
  { key: 'g-org', label: '组织协作', icon: <TeamOutlined />, children: [
    { key: 'agents', label: '智能体覆盖' },
    { key: 'collab', label: '协作指挥台' },
    { key: 'posts', label: '岗位' },
    { key: 'org', label: '组织与模型' },
    { key: 'orch', label: '智能体编排台' },
  ] },
  { key: 'g-ctx', label: '会话上下文', icon: <MessageOutlined />, children: [
    { key: 'convs', label: '会话' },
    { key: 'ctx', label: '上下文' },
  ] },
  { key: 'g-ability', label: '能力', icon: <ThunderboltOutlined />, children: [
    { key: 'skill-library', label: '技能库' },
  ] },
];

// 反查：页面 key → 该点亮的子项 key（后写覆盖先写，故 tasks-tree 让位给 task-center）
export const PAGE_TO_NAV = (() => {
  const m = {};
  for (const g of NAV_GROUPS) for (const c of g.children) m[c.page || c.key] = c.key;
  return m;
})();

// 子项 key → 所属大类 key
export const NAV_TO_GROUP = (() => {
  const m = {};
  for (const g of NAV_GROUPS) for (const c of g.children) m[c.key] = g.key;
  return m;
})();

// 组内子项 → 目标页面 key
export const NAV_TO_PAGE = (() => {
  const m = {};
  for (const g of NAV_GROUPS) for (const c of g.children) m[c.key] = c.page || c.key;
  return m;
})();

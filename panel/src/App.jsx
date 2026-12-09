import { useEffect, useMemo, useState } from 'react';
import { Layout, Menu, Tag, Space, Typography, Alert, Spin, Segmented, Modal, Button } from 'antd';
import {
  DashboardOutlined,
  MessageOutlined,
  FileTextOutlined,
  SafetyOutlined,
  ApiOutlined,
  BranchesOutlined,
  LinkOutlined,
  ProjectOutlined,
  AppstoreOutlined,
  RobotOutlined,
  TeamOutlined,
  IdcardOutlined,
  BankOutlined,
  ThunderboltOutlined,
  SolutionOutlined,
  ScheduleOutlined,
  DeleteOutlined,
  FolderOpenOutlined,
} from '@ant-design/icons';
import { useLoad, api } from './api';
import Overview from './pages/Overview';
import Tasks from './pages/Tasks';
import TaskCenter from './pages/TaskCenter';
import Convs from './pages/Convs';
import Docs from './pages/Docs';
import Gate from './pages/Gate';
import Mcp from './pages/Mcp';
import Ctx from './pages/Ctx';
import Compat from './pages/Compat';
import Agents from './pages/Agents';
import Collab from './pages/Collab';
import PostBoard from './pages/PostBoard';
import Flows from './pages/Flows';
import Schedule from './pages/Schedule';
import AgentOrch from './pages/AgentOrch';
import AgentJobs from './pages/AgentJobs';
import AgentCalls from './pages/AgentCalls';
import SysDelete from './pages/SysDelete';
import Rsi from './pages/Rsi';
import ItemsDocs from './pages/ItemsDocs';
import Org from './pages/Org';
import SkillLibrary from './pages/SkillLibrary';
import Pipeline from './pages/Pipeline';
import Presets from './pages/Presets';
import Trash from './pages/Trash';
import Plans from './pages/Plans';
import Quiz from './pages/Quiz';
import Login from './pages/Login';
import { NAV_GROUPS, PAGE_META, PAGE_TO_NAV, NAV_TO_GROUP, NAV_TO_PAGE } from './menu';
import { useTheme } from './theme';

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

// 页面本体（平铺）：路由/hash 与页面渲染都按 key 查这里；菜单分组见 menu.jsx。
const PAGES = [
  { key: 'overview', icon: <DashboardOutlined />, label: '概览', el: <Overview /> },
  { key: 'tasks', icon: <ProjectOutlined />, label: '任务看板', el: <Tasks /> },
  { key: 'task-center', icon: <ProjectOutlined />, label: '任务中心', el: <TaskCenter /> },
  { key: 'convs', icon: <MessageOutlined />, label: '会话', el: <Convs /> },
  { key: 'ctx', icon: <BranchesOutlined />, label: '上下文', el: <Ctx /> },
  { key: 'docs', icon: <FileTextOutlined />, label: '记忆', el: <Docs /> },
  { key: 'quiz', icon: <FileTextOutlined />, label: '题库', el: <Quiz /> },
  { key: 'trash', icon: <DeleteOutlined />, label: '回收站', el: <Trash /> },
  { key: 'plans', icon: <SolutionOutlined />, label: '方案', el: <Plans /> },
  { key: 'schedule', icon: <ScheduleOutlined />, label: '计划列表', el: <Schedule /> },
  { key: 'presets', icon: <AppstoreOutlined />, label: '预设', el: <Presets /> },
  { key: 'gate', icon: <SafetyOutlined />, label: '门控', el: <Gate /> },
  { key: 'mcp', icon: <ApiOutlined />, label: 'MCP 服务', el: <Mcp /> },
  { key: 'compat', icon: <LinkOutlined />, label: '兼容 AI', el: <Compat /> },
  { key: 'agents', icon: <RobotOutlined />, label: '智能体覆盖', el: <Agents /> },
  { key: 'collab', icon: <TeamOutlined />, label: '协作指挥台', el: <Collab /> },
  { key: 'posts', icon: <IdcardOutlined />, label: '岗位', el: <PostBoard /> },
  { key: 'flows', icon: <BranchesOutlined />, label: '流程', el: <Flows /> },
  { key: 'orch', icon: <TeamOutlined />, label: '智能体编排台', el: <AgentOrch /> },
  { key: 'itemsdocs', icon: <FolderOpenOutlined />, label: '事项/文档', el: <ItemsDocs /> },
  { key: 'org', icon: <BankOutlined />, label: '组织与模型', el: <Org /> },
  { key: 'agentjobs', icon: <RobotOutlined />, label: '智能体队列', el: <AgentJobs /> },
  { key: 'agentcalls', icon: <RobotOutlined />, label: '业务日志', el: <AgentCalls /> },
  { key: 'sysdelete', icon: <SafetyOutlined />, label: '预删除台账', el: <SysDelete /> },
  { key: 'rsi', icon: <ThunderboltOutlined />, label: 'RSI 飞轮', el: <Rsi /> },
  { key: 'skill-library', icon: <ThunderboltOutlined />, label: '技能库', el: <SkillLibrary /> },
  { key: 'pipeline', icon: <ThunderboltOutlined />, label: '流水线', el: <Pipeline /> },
];

// 导出给 #overview 架构大盘做「后端 route → 真实页面」归一化（t-20261202-9941f8）。
export const PAGE_KEYS = PAGES.map((p) => p.key);

// 支持 #overview / #compat / #tasks-me 这种 hash 路由：DSH 面板用 iframe 嵌这一页，
// 并且用 hash 指定要打开哪个页签（旧的 /console?embed=1#compat 就是这么用的）。
// 子页格式：#tasks-me / #tasks-ai（任务看板两个子页）。
// #tasks-tree 已收口到独立「任务中心」(#task-center)——用户访问的就是这个 hash，
// 若继续走看板的树 tab 会看不到领取按钮（t-20261203-fcc859）。
const readHash = () => {
  const raw = String(location.hash || '').replace(/^#\/?/, '');
  if (PAGE_KEYS.includes(raw)) return raw;
  if (raw === 'tasks-tree') return 'task-center';
  // 导航子项 key（tasks-me / docs-mem …）：合法则直接用，供菜单高亮
  if (raw in NAV_TO_PAGE) return raw;
  return 'overview';
};
const isEmbed = () => new URLSearchParams(location.search).get('embed') === '1';

export default function App() {
  const { dark, mode, setMode } = useTheme();
  const [page, setPage] = useState(readHash);
  const [embed] = useState(isEmbed);
  // 登录状态先查：未登录时只渲染登录页，连侧栏都不给（侧栏本身不含数据，少给一份可用界面）。
  const auth = useLoad(api.authStatus, []);
  const { data, error, reload, loading } = useLoad(api.overview);
  // 页面 key → 归并到 PAGES 里的页面（子项 tasks-me/docs-mem → 父页面）。
  const pageKeyOf = (key) => (NAV_TO_PAGE[key] || key);
  const current = useMemo(() => {
    const baseKey = pageKeyOf(page);
    return PAGES.find((p) => p.key === baseKey) || PAGES[0];
  }, [page]);

  // 展开态：localStorage 持久化；首次进入默认展开「当前页所在大类」，其余折叠。
  const [openKeys, setOpenKeys] = useState(() => {
    let stored = null;
    try { stored = JSON.parse(localStorage.getItem('zhishu.nav.open') || 'null'); } catch { /* 忽略 */ }
    if (Array.isArray(stored)) return stored.filter((k) => typeof k === 'string');
    const g = NAV_TO_GROUP[PAGE_TO_NAV[readHash()] || ''] || NAV_TO_GROUP[readHash()];
    return g ? [g] : [];
  });

  // 菜单：大类点击=折叠/展开（记 localStorage）；子项点击=跳转（t-20261202-6a0d47）。
  const onMenu = (key) => {
    if (key.startsWith('g-')) {
      setOpenKeys((cur) => {
        const next = cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key];
        try { localStorage.setItem('zhishu.nav.open', JSON.stringify(next)); } catch { /* 忽略 */ }
        return next;
      });
      return;
    }
    const target = NAV_TO_PAGE[key] || key;
    setPage(target);
    const g = NAV_TO_GROUP[key];
    if (g) setOpenKeys((cur) => {
      if (cur.includes(g)) return cur;
      const next = [...cur, g];
      try { localStorage.setItem('zhishu.nav.open', JSON.stringify(next)); } catch { /* 忽略 */ }
      return next;
    });
  };

  // 菜单项：大类 + 子项（图标按目标页面取）
  const menuItems = NAV_GROUPS.map((g) => ({
    key: g.key,
    icon: g.icon,
    label: g.label,
    children: g.children.map((c) => ({
      key: c.key,
      label: c.label,
      icon: (PAGE_META[c.page || c.key] || {}).icon,
    })),
  }));

  useEffect(() => {
    const onHash = () => setPage(readHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    // tasks-tree 收口到独立页，URL 归一为 #task-center（用户收藏的旧 hash 直接可用）。
    const want = page === 'task-center' && String(location.hash || '') === '#tasks-tree'
      ? '#task-center'
      : `#${page}`;
    if (location.hash !== want) history.replaceState(null, '', want);
  }, [page]);

  // 会话过期时任何页面请求都会 401：把登录状态重拉一次，让登录页弹出来。
  useEffect(() => {
    if (error && (error.status === 401 || error.status === 503)) auth.reload();
  }, [error]);

  const signedIn = Boolean(auth.data && (auth.data.signed_in || auth.data.by_token));
  const authReady = auth.data && signedIn;

  // 系统通知（2026-12-01 用户定）：登录后拉「未读且 modal」的消息，打开面板即弹模态框。
  const [notice, setNotice] = useState([]);
  useEffect(() => {
    if (!signedIn) return undefined;
    let alive = true;
    api.collabMessages({ unread: 1, modal: 1, limit: 5 })
      .then((r) => { if (alive && r && (r.messages || []).length) setNotice(r.messages); })
      .catch(() => { /* 拉不到不打扰登录 */ });
    return () => { alive = false; };
  }, [signedIn]);

  const ackNotices = async () => {
    try { await api.collabMessageRead({ all: true }); } catch { /* 已读失败不影响关闭 */ }
    setNotice([]);
    reload();
  };

  if (auth.loading) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: 'var(--ant-color-bg-layout)' }}>
        <Spin tip="正在核对登录状态" />
      </div>
    );
  }
  if (!authReady) {
    return (
      <Login
        status={auth.data}
        onDone={() => { auth.reload(); reload(); }}
      />
    );
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      {!embed && (
        <Header
          style={{
            display: 'flex', alignItems: 'center', gap: 12, paddingInline: 16,
            borderBottom: '1px solid var(--ant-color-border)',
          }}
        >
          <Text strong style={{ fontSize: 15 }}>智枢记忆</Text>
          {data?.env && <Tag color={data.env === 'prod' ? 'red' : 'orange'}>{data.env}</Tag>}
          {data?.db && <Tag>{data.db}</Tag>}
          <Space style={{ marginLeft: 'auto' }}>
            <Segmented
              size="small"
              value={mode}
              onChange={setMode}
              options={[{ label: '亮', value: 'light' }, { label: '暗', value: 'dark' }, { label: '系统', value: 'system' }]}
            />
            <a onClick={reload} style={{ fontSize: 13 }}>{loading ? '刷新中…' : '刷新'}</a>
            <a href="/console" style={{ fontSize: 13 }}>旧控制台</a>
            <a
              style={{ fontSize: 13 }}
              onClick={async () => { try { await api.logout(); } catch { /* 退出失败也回登录页 */ } auth.reload(); }}
            >
              退出{auth.data?.user ? `（${auth.data.user}）` : ''}
            </a>
          </Space>
        </Header>
      )}
      {error && (
        <Alert
          type="error" showIcon style={{ margin: 12 }}
          message="服务连不上"
          description={String(error.message || error)}
        />
      )}
      <Layout>
        {/* 左侧菜单常驻：右侧内容再长也不随滚动消失（t-20261202-4887ea）。
            sticky + 独立滚动区，窄屏仍是固定 150 宽、不溢出。 */}
        <Sider
          width={150}
          theme={dark ? 'dark' : 'light'}
          style={{
            borderRight: '1px solid var(--ant-color-border)',
            position: 'sticky', top: 0, alignSelf: 'flex-start',
            height: '100vh', overflowY: 'auto', zIndex: 10,
          }}
        >
          <Menu
            mode="inline"
            selectedKeys={[PAGE_TO_NAV[page] || page]}
            openKeys={openKeys}
            onClick={(e) => onMenu(e.key)}
            style={{ borderInlineEnd: 'none' }}
            items={menuItems}
          />
        </Sider>
        <Content style={{ padding: 16, minWidth: 0 }}>
          {data ? <div data-env={data.env}>{current.el}</div> : current.el}
        </Content>
      </Layout>

      <Modal open={notice.length > 0} title="系统通知" onCancel={ackNotices}
        footer={<Button onClick={ackNotices}>知道了</Button>}>
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          {notice.map((m) => (
            <Alert key={m.id}
              type={m.level === 'critical' ? 'error' : m.level === 'warn' ? 'warning' : 'info'}
              showIcon message={m.title} description={m.body || undefined} />
          ))}
        </Space>
      </Modal>
    </Layout>
  );
}

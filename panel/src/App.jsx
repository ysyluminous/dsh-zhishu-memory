import { useEffect, useMemo, useState } from 'react';
import { Layout, Menu, Tag, Space, Typography, Alert } from 'antd';
import {
  DashboardOutlined,
  MessageOutlined,
  FileTextOutlined,
  SafetyOutlined,
  ApiOutlined,
  BranchesOutlined,
  LinkOutlined,
} from '@ant-design/icons';
import { useLoad, api } from './api';
import Overview from './pages/Overview';
import Convs from './pages/Convs';
import Docs from './pages/Docs';
import Gate from './pages/Gate';
import Mcp from './pages/Mcp';
import Ctx from './pages/Ctx';
import Compat from './pages/Compat';

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

const PAGES = [
  { key: 'overview', icon: <DashboardOutlined />, label: '概览', el: <Overview /> },
  { key: 'convs', icon: <MessageOutlined />, label: '会话', el: <Convs /> },
  { key: 'ctx', icon: <BranchesOutlined />, label: '上下文', el: <Ctx /> },
  { key: 'docs', icon: <FileTextOutlined />, label: '记忆', el: <Docs /> },
  { key: 'gate', icon: <SafetyOutlined />, label: '门控', el: <Gate /> },
  { key: 'mcp', icon: <ApiOutlined />, label: 'MCP 服务', el: <Mcp /> },
  { key: 'compat', icon: <LinkOutlined />, label: '兼容 AI', el: <Compat /> },
];

const PAGE_KEYS = PAGES.map((p) => p.key);

// 支持 #overview / #compat 这种 hash 路由：DSH 面板用 iframe 嵌这一页，
// 并且用 hash 指定要打开哪个页签（旧的 /console?embed=1#compat 就是这么用的）。
const readHash = () => {
  const raw = String(location.hash || '').replace(/^#\/?/, '');
  return PAGE_KEYS.includes(raw) ? raw : 'overview';
};
const isEmbed = () => new URLSearchParams(location.search).get('embed') === '1';

export default function App() {
  const [page, setPage] = useState(readHash);
  const [embed] = useState(isEmbed);
  const { data, error, reload, loading } = useLoad(api.overview);
  const current = useMemo(() => PAGES.find((p) => p.key === page) || PAGES[0], [page]);

  useEffect(() => {
    const onHash = () => setPage(readHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const want = `#${page}`;
    if (location.hash !== want) history.replaceState(null, '', want);
  }, [page]);

  return (
    <Layout style={{ minHeight: '100vh' }}>
      {!embed && (
        <Header
          style={{
            display: 'flex', alignItems: 'center', gap: 12,
            background: '#fff', borderBottom: '1px solid #e3e6eb', paddingInline: 16,
          }}
        >
          <Text strong style={{ fontSize: 15 }}>智枢记忆</Text>
          {data?.env && <Tag color={data.env === 'prod' ? 'red' : 'orange'}>{data.env}</Tag>}
          {data?.db && <Tag>{data.db}</Tag>}
          <Space style={{ marginLeft: 'auto' }}>
            <a onClick={reload} style={{ fontSize: 13 }}>{loading ? '刷新中…' : '刷新'}</a>
            <a href="/console" style={{ fontSize: 13 }}>旧控制台</a>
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
        <Sider width={150} theme="light" style={{ borderRight: '1px solid #e3e6eb' }}>
          <Menu
            mode="inline"
            selectedKeys={[page]}
            onClick={(e) => setPage(e.key)}
            style={{ borderInlineEnd: 'none' }}
            items={PAGES.map(({ key, icon, label }) => ({ key, icon, label }))}
          />
        </Sider>
        <Content style={{ padding: 16, minWidth: 0 }}>
          {data ? <div data-env={data.env}>{current.el}</div> : current.el}
        </Content>
      </Layout>
    </Layout>
  );
}

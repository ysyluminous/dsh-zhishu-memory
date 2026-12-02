import { useEffect } from 'react';
import {
  Card, Col, Row, Statistic, Empty, Spin, Tag, Tooltip, Space, Typography, Alert,
} from 'antd';
import { useLoad, api } from '../api';
import { PAGE_KEYS } from '../App';

const { Text } = Typography;

// 核心计数（保留原有 8 项，补 quiz）：用户要求「保留核心计数与最近动静」。
const CARDS = [
  { key: 'convs', label: '会话总数' },
  { key: 'dsh_convs', label: 'DSH 会话' },
  { key: 'messages', label: '消息条数' },
  { key: 'docs', label: '记忆块' },
  { key: 'gates', label: '门控次数' },
  { key: 'ctx_traces', label: '上下文轨迹' },
  { key: 'ideas', label: '想法' },
  { key: 'todos', label: '待办' },
  { key: 'quiz', label: '考题库' },
];

// ── 架构大盘数据契约（t-20261202-a399d2）─────────────────────────────────
// architecture: [{ key, name, layer, count, status: on|partial|off, route, hint }]
// 接口未就绪时按同一契约 mock，保证页面可渲染；接口就绪后自动切真实数据。
const ARCH_MOCK = [
  { key: 'ingest', name: '摄入·聊天采集', layer: 1, count: 0, status: 'on', route: '/convs', hint: '契约 mock：接口未就绪' },
  { key: 'extract', name: '提炼·reflect', layer: 2, count: 0, status: 'partial', route: '/docs', hint: '契约 mock：30min 定时提炼未落地' },
  { key: 'store', name: '记忆存储', layer: 3, count: 0, status: 'on', route: '/docs', hint: '契约 mock：doc / doc_version / edge' },
  { key: 'vector', name: '向量化·bge-small', layer: 4, count: 0, status: 'off', route: '', hint: '契约 mock：无 vector 表/代码' },
  { key: 'recall', name: '检索·recall', layer: 5, count: 0, status: 'on', route: '/docs', hint: '契约 mock：search/related 已实现' },
  { key: 'quiz', name: '考卷·闭环', layer: 6, count: 0, status: 'partial', route: '/quiz', hint: '契约 mock：考卷日跑未落地' },
  { key: 'archive', name: '归档·14天冷存', layer: 7, count: 0, status: 'on', route: '', hint: '契约 mock：热/冷表原子搬迁' },
];

const LAYER_NAMES = {
  1: '摄入层', 2: '提炼层', 3: '存储层', 4: '向量化层', 5: '检索层', 6: '考卷层', 7: '归档层',
};

const STATUS_META = {
  on: { label: '已做', color: 'green' },
  partial: { label: '部分', color: 'orange' },
  off: { label: '未做', color: 'default' },
};

// 后端 route（"/convs"）→ 面板真实页面 key（"convs"）。无对应页面的置灰。
const ROUTE_ALIAS = { '/quiz': 'docs' }; // 题库挂在「记忆」页 tab（Docs.jsx L300）

// Overview 与 App 互有 import（循环依赖），PAGE_KEYS 必须在渲染期惰性读取，
// 不能在模块顶层求值，否则会触发 TDZ（Cannot access 'PAGE_KEYS' before initialization）。
let _pageKeySet;
const pageKeySet = () => {
  if (!_pageKeySet) _pageKeySet = new Set(PAGE_KEYS);
  return _pageKeySet;
};

const resolveRoute = (route) => {
  if (!route) return '';
  const raw = String(route).replace(/^\//, '').split('?')[0];
  if (pageKeySet().has(raw)) return raw;
  const alias = ROUTE_ALIAS[String(route).split('?')[0]];
  return alias || '';
};

const normStatus = (s) => (['on', 'partial', 'off'].includes(s) ? s : 'off');

// 已落地能力（应用/支撑层）：页面真实存在，点击直达。
const CAPABILITIES = [
  { key: 'tasks', label: '任务看板' },
  { key: 'collab', label: '协作指挥台' },
  { key: 'gate', label: '门控日志' },
  { key: 'mcp', label: 'MCP 服务' },
  { key: 'ctx', label: '上下文轨迹' },
  { key: 'presets', label: '预设' },
  { key: 'agents', label: '智能体覆盖' },
  { key: 'posts', label: '岗位' },
  { key: 'flows', label: '流程' },
  { key: 'org', label: '组织与模型' },
  { key: 'skill-library', label: '技能库' },
];

const go = (key) => {
  if (!key) return;
  window.location.hash = `#${key}`;
};

function ArchNode({ node }) {
  const st = normStatus(node.status);
  const meta = STATUS_META[st];
  const routeKey = st === 'off' ? '' : resolveRoute(node.route);
  const clickable = Boolean(routeKey);
  // 「未接入」：后端标记已做/部分，但面板没有对应页面可跳——与「未做」区分开。
  const unreachable = st !== 'off' && !clickable;
  const badge = unreachable ? { label: '未接入', color: 'default' } : meta;
  const cardOpacity = clickable ? 1 : unreachable ? 0.7 : 0.5;

  const body = (
    <div
      onClick={clickable ? () => go(routeKey) : undefined}
      style={{
        padding: '10px 12px',
        borderRadius: 8,
        border: '1px dashed var(--ant-color-border-secondary)',
        background: 'var(--ant-color-fill-quaternary)',
        opacity: cardOpacity,
        filter: clickable ? 'none' : 'grayscale(1)',
        cursor: clickable ? 'pointer' : 'not-allowed',
        height: '100%',
        transition: 'box-shadow .15s, border-color .15s',
      }}
      onMouseEnter={(e) => {
        if (!clickable) return;
        e.currentTarget.style.boxShadow = '0 2px 8px rgba(0,0,0,.12)';
        e.currentTarget.style.borderColor = 'var(--ant-color-primary)';
        e.currentTarget.style.borderStyle = 'solid';
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.boxShadow = 'none';
        e.currentTarget.style.borderColor = 'var(--ant-color-border-secondary)';
        e.currentTarget.style.borderStyle = 'dashed';
      }}
    >
      <Space align="center" size={6} wrap style={{ width: '100%', justifyContent: 'space-between' }}>
        <Text strong style={{ fontSize: 13 }}>{node.name || node.key}</Text>
        <Tag color={badge.color} style={{ marginInlineEnd: 0 }}>{badge.label}</Tag>
      </Space>
      <div style={{ marginTop: 6 }}>
        <Statistic
          value={node.count ?? 0}
          groupSeparator=","
          valueStyle={{ fontSize: 20, fontWeight: 600 }}
        />
      </div>
      <Tooltip title={node.hint || ''}>
        <Text
          type="secondary"
          style={{ fontSize: 12, display: 'block', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
        >
          {node.hint || '—'}
        </Text>
      </Tooltip>
      {clickable && (
        <div style={{ marginTop: 6, fontSize: 12, color: 'var(--ant-color-primary)' }}>
          前往 ›
        </div>
      )}
    </div>
  );
  return <Col xs={24} sm={12} md={8} lg={6}>{body}</Col>;
}

export default function Overview() {
  const { data, loading, error, reload } = useLoad(api.overview);

  // 实时计数：每 30s 自动重拉一次（用户要求「实时计数」）。
  useEffect(() => {
    const t = setInterval(() => { reload(); }, 30000);
    return () => clearInterval(t);
  }, [reload]);

  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;
  const d = data?.data || {};
  const rawArch = Array.isArray(data?.architecture) ? data.architecture : [];
  const usingMock = rawArch.length === 0;
  const arch = (usingMock ? ARCH_MOCK : rawArch).map((n) => ({
    ...n,
    status: normStatus(n.status),
  }));
  const layers = [...new Set(arch.map((n) => Number(n.layer) || 0))].sort((a, b) => a - b);

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Row gutter={[12, 12]}>
        {CARDS.map((c) => (
          <Col key={c.key} xs={12} sm={8} md={6}>
            <Card size="small">
              <Statistic title={c.label} value={d[c.key] ?? 0} groupSeparator="," />
            </Card>
          </Col>
        ))}
      </Row>

      <Card
        size="small"
        title={<Space>架构分层大盘</Space>}
        extra={usingMock
          ? <Tag color="gold">接口未就绪 · 契约 mock</Tag>
          : <Tag color="green">实时数据</Tag>}
      >
        {layers.map((layer, idx) => (
          <div key={layer}>
            {idx > 0 && (
              <div style={{ textAlign: 'center', color: 'var(--ant-color-text-tertiary)', lineHeight: '20px' }}>↓</div>
            )}
            <div style={{ marginBottom: 6 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                L{layer} · {LAYER_NAMES[layer] || '架构层'}
              </Text>
            </div>
            <Row gutter={[10, 10]}>
              {arch.filter((n) => (Number(n.layer) || 0) === layer).map((n) => (
                <ArchNode key={n.key} node={n} />
              ))}
            </Row>
          </div>
        ))}
      </Card>

      <Card size="small" title="已落地能力 · 点击直达">
        <Space wrap size={8}>
          {CAPABILITIES.map((c) => (
            <Tag
              key={c.key}
              color="blue"
              style={{ cursor: 'pointer', padding: '2px 10px' }}
              onClick={() => go(c.key)}
            >
              {c.label}
            </Tag>
          ))}
        </Space>
      </Card>

      <Card size="small" title="最近动静">
        <p style={{ margin: 0 }}>最后一条消息：{d.last_msg || '—'}</p>
        <p style={{ margin: '4px 0 0' }}>最后一次门控：{d.last_gate || '—'}</p>
      </Card>

      {usingMock && (
        <Alert
          type="warning" showIcon
          message="architecture 接口尚未返回，当前为契约 mock 数据"
          description="接口就绪后本页自动切换真实计数（t-20261202-a399d2）。"
        />
      )}
    </Space>
  );
}

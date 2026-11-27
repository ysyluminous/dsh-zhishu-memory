import { useState } from 'react';
import { Card, Col, Row, Statistic, Table, Tag, Space, Typography, Empty, Spin, Segmented } from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—');

const CLIENT_COLUMNS = [
  {
    title: '客户端', dataIndex: 'client', ellipsis: true,
    render: (v, r) => (
      <Space size={6}>
        <Text strong>{v || '未知'}</Text>
        {r.version ? <Tag>{r.version}</Tag> : null}
        {r.active ? <Tag color="green">在线</Tag> : null}
      </Space>
    ),
  },
  { title: '用户', dataIndex: 'user_name', width: 110, render: (v, r) => v || r.user || '—' },
  { title: 'Key', dataIndex: 'key_fp', width: 110, render: (v) => (v ? <Text code>{v}</Text> : '—') },
  { title: 'IP', dataIndex: 'ip', width: 130 },
  { title: '会话', dataIndex: 'sessions', width: 70 },
  { title: '调用', dataIndex: 'calls', width: 70 },
  {
    title: '失败', dataIndex: 'errors', width: 70,
    render: (v) => (v ? <Tag color="red">{v}</Tag> : <Text type="secondary">0</Text>),
  },
  { title: '最近工具', dataIndex: 'last_tool', width: 150, ellipsis: true },
  { title: '最后活跃', dataIndex: 'last', width: 170, render: fmtTime },
];

const EVENT_COLUMNS = [
  { title: '时间', dataIndex: 't', width: 170, render: fmtTime },
  {
    title: '类型', dataIndex: 'k', width: 90,
    render: (v) => <Tag>{v === 'tool' ? '调用' : v === 'session' ? '会话' : v === 'list' ? '列表' : v || '—'}</Tag>,
  },
  { title: '工具', dataIndex: 'tool', width: 180, ellipsis: true },
  {
    title: '结果', dataIndex: 'ok', width: 80,
    render: (v) => (v === false ? <Tag color="red">失败</Tag> : <Tag color="green">ok</Tag>),
  },
  { title: '耗时ms', dataIndex: 'ms', width: 90, render: (v) => (v ? v : '—') },
  { title: '用户', dataIndex: 'un', width: 110, render: (v, r) => v || r.u || '—' },
  { title: '客户端', dataIndex: 'cv', width: 140, ellipsis: true },
];

export default function Mcp() {
  const [tab, setTab] = useState('clients');
  const { data, loading, error } = useLoad(api.mcp);

  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;

  const s = data?.summary || {};
  const srv = data?.server || {};
  const scan = data?.scan || {};

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Row gutter={[12, 12]}>
        <Col xs={12} md={6}><Card size="small"><Statistic title="在线客户端" value={s.active ?? 0} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="今日调用" value={s.calls_24h ?? 0} /></Card></Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="今日失败"
              value={s.errors_24h ?? 0}
              valueStyle={(s.errors_24h ?? 0) > 0 ? { color: '#c0392b' } : undefined}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="暴露工具数" value={srv.tools ?? 0} /></Card></Col>
      </Row>

      <Card size="small" title="服务入口">
        <Row gutter={[12, 6]}>
          <Col span={12}><Text type="secondary">MCP 地址：</Text><Text code>{srv.endpoint || '—'}</Text></Col>
          <Col span={6}><Text type="secondary">传输：</Text>{srv.transport || '—'}</Col>
          <Col span={6}>
            <Text type="secondary">鉴权：</Text>
            {srv.require_key ? <Tag color="red">必须 x-api-key</Tag> : <Tag>本地免 key</Tag>}
          </Col>
          <Col span={12}><Text type="secondary">实例：</Text>{srv.env || '—'} · {srv.db || '—'}</Col>
          <Col span={12}>
            <Text type="secondary">审计：</Text>
            {scan.kept ?? '—'} 条留存
            {scan.path ? <Text type="secondary">（{scan.path}）</Text> : null}
          </Col>
        </Row>
      </Card>

      <Segmented
        value={tab}
        onChange={setTab}
        options={[
          { label: `客户端 ${(data?.clients || []).length}`, value: 'clients' },
          { label: `最近事件 ${(data?.events || []).length}`, value: 'events' },
        ]}
      />

      {tab === 'clients' ? (
        <Table
          size="small"
          rowKey={(r) => `${r.client}|${r.version}|${r.user}|${r.key_fp}|${r.ip}`}
          columns={CLIENT_COLUMNS}
          dataSource={data?.clients || []}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          scroll={{ x: 1100 }}
          rowClassName={(r) => (r.errors ? 'row-has-errors' : '')}
        />
      ) : (
        <Table
          size="small"
          rowKey={(r, i) => `${r.ms || ''}-${r.tool || ''}-${i}`}
          columns={EVENT_COLUMNS}
          dataSource={data?.events || []}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          scroll={{ x: 900 }}
        />
      )}

      <Text type="secondary" style={{ fontSize: 12 }}>
        这一页读的是本机审计 JSONL，不查数据库：库挂了也能看到「谁在调、调没调通」。
        生成时间 {data?.generated_at || '—'}
      </Text>
    </Space>
  );
}

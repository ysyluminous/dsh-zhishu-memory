import { useState } from 'react';
import {
  Alert, Button, Card, Col, Input, message, Modal, Popconfirm, Row, Space,
  Statistic, Table, Tag, Typography, Empty, Spin, Segmented,
} from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—');

// ── API Key 管理（2026-12-01 用户定：key 只能在页面生成，新 key 存明文可眼睛查看）──
function KeyManager() {
  const { data, loading, error, reload } = useLoad(api.keys);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [creating, setCreating] = useState(false);
  const [revealed, setRevealed] = useState({}); // hash -> true
  const [freshKey, setFreshKey] = useState(null); // 刚生成弹窗展示一次

  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;

  const rows = data?.rows || [];

  const create = async () => {
    if (!name.trim()) { message.warning('先填名称（给哪个智能体/设备用）'); return; }
    setCreating(true);
    try {
      const r = await api.keysCreate({ name, note });
      setFreshKey(r.row);
      setName(''); setNote('');
      message.success(`已生成：${r.row.fingerprint}`);
      reload();
    } catch (e) {
      message.error(`生成失败：${e.message || e}`);
    } finally {
      setCreating(false);
    }
  };

  const revoke = async (id) => {
    try {
      await api.keysRevoke({ id });
      message.success('已吊销');
      reload();
    } catch (e) {
      message.error(`吊销失败：${e.message || e}`);
    }
  };

  const copy = async (text) => {
    try { await navigator.clipboard.writeText(text); message.success('已复制'); }
    catch { message.warning('复制失败，请手动选择复制'); }
  };

  const columns = [
    { title: '名称', dataIndex: 'name', width: 180, render: (v) => <Text strong>{v || '—'}</Text> },
    { title: '备注', dataIndex: 'note', width: 220, ellipsis: true, render: (v) => v || <Text type="secondary">—</Text> },
    {
      title: '指纹', dataIndex: 'fingerprint', width: 120,
      render: (v) => <Text code>{v}</Text>,
    },
    {
      title: 'Key 明文', dataIndex: 'key_plain', width: 260,
      render: (v, r) => {
        if (!v) return <Text type="secondary">未存明文（老key，需全文请重新生成）</Text>;
        return (
          <Space size={4}>
            <Text code style={{ fontSize: 12 }}>
              {revealed[r.id] ? v : `${v.slice(0, 5)}${'•'.repeat(18)}`}
            </Text>
            <Button
              size="small" type="text"
              onClick={() => setRevealed((s) => ({ ...s, [r.id]: !s[r.id] }))}
            >
              {revealed[r.id] ? '隐藏' : '👁 查看'}
            </Button>
            {revealed[r.id] ? <Button size="small" type="text" onClick={() => copy(v)}>复制</Button> : null}
          </Space>
        );
      },
    },
    { title: '创建', dataIndex: 'created_at', width: 150, render: fmtTime },
    { title: '最近使用', dataIndex: 'last_used_at', width: 150, render: fmtTime },
    {
      title: '操作', width: 90,
      render: (_, r) => (
        <Popconfirm title={`吊销 ${r.name || r.fingerprint}？使用它的客户端会立即断`} onConfirm={() => revoke(r.id)}>
          <Button size="small" danger type="text">吊销</Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Alert
        type="warning" showIcon
        message="MCP 已强制鉴权：不带 x-api-key 的调用会直接报错（有日志有审计）。配置写法见 docs/agents-onboarding.md。"
      />
      <Card size="small" title="生成新 Key">
        <Space direction="vertical" style={{ width: '100%' }} size={8}>
          <Space wrap>
            <Input
              style={{ width: 260 }} placeholder="名称（必填，如：妙手AI / DSH桥）"
              value={name} maxLength={40} onChange={(e) => setName(e.target.value)}
              onPressEnter={create}
            />
            <Input
              style={{ width: 320 }} placeholder="备注（可选，用途/给的谁/日期）"
              value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
              onPressEnter={create}
            />
            <Button type="primary" loading={creating} onClick={create}>生成</Button>
          </Space>
          <Text type="secondary" style={{ fontSize: 12 }}>
            生成后明文立即入库（供上面眼睛按钮随时查看）；上限 20 把，不用的先吊销。
          </Text>
        </Space>
      </Card>
      <Table
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={rows}
        pagination={false}
        scroll={{ x: 1100 }}
      />
      <Modal
        open={!!freshKey} onCancel={() => setFreshKey(null)} footer={null} width={560}
        title={`新 Key 已生成：${freshKey?.fingerprint || ''}`}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={8}>
          <Text type="secondary">明文已入库，之后随时可在列表点「👁 查看」取回。</Text>
          <Text code copyable style={{ fontSize: 13, wordBreak: 'break-all' }}>{freshKey?.key || ''}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            客户端配置：headers 加 {"{"} "x-api-key": "上面这串" {"}"}，见 docs/agents-onboarding.md。
          </Text>
        </Space>
      </Modal>
    </Space>
  );
}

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
  const [tab, setTab] = useState('keys');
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
          { label: 'API Key 管理', value: 'keys' },
          { label: `客户端 ${(data?.clients || []).length}`, value: 'clients' },
          { label: `最近事件 ${(data?.events || []).length}`, value: 'events' },
        ]}
      />

      {tab === 'keys' ? <KeyManager /> : tab === 'clients' ? (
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

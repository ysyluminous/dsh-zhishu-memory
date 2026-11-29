import { useState } from 'react';
import { Alert, Table, Input, Drawer, Tag, Space, Typography, Select, Spin, Empty, Tabs, Switch } from 'antd';
import { useLoad, api } from '../api';
import Quiz from './Quiz';

const { Text } = Typography;

function DocsTable() {
  const [q, setQ] = useState('');
  const [kind, setKind] = useState('');
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  // 版本管理 B 档（2026-11-29）：默认只看最新一版，开关打开才把被接替的旧条放回来。
  const [history, setHistory] = useState(false);
  const limit = 20;

  const { data, loading, error } = useLoad(
    () => api.docs({ q, kind, limit, offset, include_history: history ? 1 : 0 }),
    [q, kind, offset, history],
  );
  const detail = useLoad(() => (open ? api.doc(open) : Promise.resolve(null)), [open]);

  const columns = [
    { title: '路径', dataIndex: 'path', ellipsis: true },
    { title: '类型', dataIndex: 'kind', width: 110, render: (v) => <Tag>{v || '—'}</Tag> },
    { title: '标题', dataIndex: 'title', ellipsis: true },
    {
      title: '版本',
      dataIndex: 'path',
      key: 'ver',
      width: 190,
      render: (_, r) => (
        <Space size={4} wrap>
          {r.is_current === false
            ? <Tag color="orange" title={`被 ${r.superseded_by} 接替`}>旧版</Tag>
            : <Tag color="green">当前版</Tag>}
          {r.versions > 1 ? <Tag title="同标题的文档数">同题 {r.versions}</Tag> : null}
          {r.review_on ? <Tag color="blue" title="到期复审">复审 {r.review_on}</Tag> : null}
        </Space>
      ),
    },
    { title: '字数', dataIndex: 'body_len', width: 90 },
    { title: '更新时间', dataIndex: 'updated_at', width: 190 },
  ];

  if (error) return <Empty description={String(error.message || error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="搜路径或标题"
          onSearch={(v) => { setOffset(0); setQ(v); }}
          style={{ width: 320 }}
        />
        <Select
          allowClear
          placeholder="类型"
          style={{ width: 160 }}
          value={kind || undefined}
          onChange={(v) => { setOffset(0); setKind(v || ''); }}
          options={(data?.kinds || []).map((k) => ({ value: k.kind, label: `${k.kind} (${k.n})` }))}
        />
        <span style={{ fontSize: 12 }}>包含历史版本</span>
        <Switch
          size="small"
          checked={history}
          onChange={(v) => { setOffset(0); setHistory(v); }}
        />
      </Space>
      {data?.hint ? <Text type="secondary" style={{ fontSize: 12 }}>{data.hint}</Text> : null}
      <Table
        size="small"
        rowKey="path"
        loading={loading}
        columns={columns}
        dataSource={data?.rows || []}
        onRow={(r) => ({ onClick: () => setOpen(r.path), style: { cursor: 'pointer' } })}
        pagination={{
          current: Math.floor(offset / limit) + 1,
          pageSize: limit,
          total: data?.total || 0,
          showSizeChanger: false,
          onChange: (p) => setOffset((p - 1) * limit),
        }}
      />
      <Drawer
        width={860}
        open={!!open}
        onClose={() => setOpen(null)}
        title={open || ''}
        destroyOnClose
      >
        {detail.loading && <Spin />}
        {detail.error && <Empty description={String(detail.error.message || detail.error)} />}
        {detail.data?.doc && (
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Text type="secondary">
              {detail.data.doc.kind} · {detail.data.body_len} 字 · {detail.data.doc.updated_at}
              {detail.data.truncated ? '（已截断）' : ''}
            </Text>
            <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{detail.data.body}</div>
          </Space>
        )}
      </Drawer>
    </Space>
  );
}

export default function Docs() {
  return (
    <Tabs
      defaultActiveKey="blocks"
      items={[
        { key: 'blocks', label: '记忆块', children: <DocsTable /> },
        { key: 'quiz', label: '题库', children: <Quiz /> },
      ]}
    />
  );
}

import { useState } from 'react';
import { Table, Input, Tag, Space, Empty, Tooltip } from 'antd';
import { useLoad, api } from '../api';

export default function Gate() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const { data, loading, error } = useLoad(() => api.gate({ q, limit, offset }), [q, offset]);

  const columns = [
    { title: '#', dataIndex: 'id', width: 80 },
    {
      title: '时间', dataIndex: 'created_at', width: 170,
      render: (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—'),
    },
    { title: '来源', dataIndex: 'source', width: 110, render: (v) => <Tag>{v || '—'}</Tag> },
    { title: 'bot', dataIndex: 'bot', width: 100, ellipsis: true },
    {
      title: '查询', dataIndex: 'q', ellipsis: true,
      render: (v) => <Tooltip title={v}><span>{v}</span></Tooltip>,
    },
    { title: '注入字数', dataIndex: 'injected_chars', width: 100 },
    { title: '耗时ms', dataIndex: 'latency_ms', width: 90 },
    {
      title: '结果', dataIndex: 'ok', width: 80,
      render: (v) => (v ? <Tag color="green">ok</Tag> : <Tag color="red">fail</Tag>),
    },
    { title: '错误', dataIndex: 'error', ellipsis: true },
  ];

  if (error) return <Empty description={String(error.message || error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="搜注入的查询词"
          onSearch={(v) => { setOffset(0); setQ(v); }}
          style={{ width: 320 }}
        />
        <Space size={6} wrap>
          {(data?.sources || []).map((s) => (
            <Tag key={s.source}>{s.source} · {s.n}</Tag>
          ))}
        </Space>
      </Space>
      <Table
        size="small"
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={data?.rows || []}
        scroll={{ x: 1100 }}
        pagination={{
          current: Math.floor(offset / limit) + 1,
          pageSize: limit,
          total: data?.total || 0,
          showSizeChanger: false,
          onChange: (p) => setOffset((p - 1) * limit),
        }}
      />
    </Space>
  );
}

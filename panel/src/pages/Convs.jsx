import { useState } from 'react';
import { Table, Input, Drawer, Tag, Space, Typography, Spin, Empty } from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

export default function Convs() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  const limit = 20;

  const { data, loading, error } = useLoad(() => api.convs({ q, limit, offset }), [q, offset]);
  const detail = useLoad(() => (open ? api.conv(open) : Promise.resolve(null)), [open]);

  const columns = [
    {
      title: '会话', dataIndex: 'title', ellipsis: true,
      render: (v, r) => <Text>{v || r.id}</Text>,
    },
    { title: '来源', dataIndex: 'source', width: 110, render: (v) => <Tag>{v}</Tag> },
    { title: '条数', dataIndex: 'message_count', width: 90 },
    { title: '模型', dataIndex: 'model', width: 150, ellipsis: true },
    { title: '更新时间', dataIndex: 'updated_at', width: 190 },
  ];

  if (error) return <Empty description={String(error.message || error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Input.Search
        allowClear
        placeholder="搜 id 或标题"
        onSearch={(v) => { setOffset(0); setQ(v); }}
        style={{ maxWidth: 360 }}
      />
      <Table
        size="small"
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={data?.rows || []}
        onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: 'pointer' } })}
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
        {detail.data && (
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Text type="secondary">
              {detail.data.returned} / {detail.data.total} 条
              {detail.data.truncated ? '（已截断）' : ''}
            </Text>
            {(detail.data.messages || []).map((m, i) => (
              <div key={i} style={{ borderLeft: `3px solid ${m.role === 'user' ? 'var(--ant-color-primary)' : 'var(--ant-color-border)'}`, paddingLeft: 8 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  #{m.seq} {m.role} / {m.kind} · {m.created_at || ''}
                </Text>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{m.text}</div>
              </div>
            ))}
          </Space>
        )}
      </Drawer>
    </Space>
  );
}

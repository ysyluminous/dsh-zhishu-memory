import { useState } from 'react';
import { Table, Tag, Typography, Space, Input, Switch, Empty } from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

export default function Quiz() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [onlyActive, setOnlyActive] = useState(false);
  const limit = 20;

  const { data, loading, error } = useLoad(() => api.quiz({ limit: 200, offset }), [offset]);

  if (error) return <Empty description={String(error.message || error)} />;

  const needle = q.trim().toLowerCase();
  const rows = (data?.rows || [])
    .filter((r) => (onlyActive ? r.active : true))
    .filter((r) => !needle
      || String(r.question || '').toLowerCase().includes(needle)
      || String(r.answer || '').toLowerCase().includes(needle)
      || String(r.qid || '').toLowerCase().includes(needle));

  const columns = [
    { title: '编号', dataIndex: 'qid', width: 80, render: (v) => <Text code>{v}</Text> },
    { title: '题库', dataIndex: 'pool', width: 100, render: (v) => <Tag>{v || '—'}</Tag> },
    { title: '题型', dataIndex: 'qtype', width: 90, render: (v) => <Tag>{v || '—'}</Tag> },
    { title: '难度', dataIndex: 'difficulty', width: 80, render: (v) => v || '—' },
    { title: '题目', dataIndex: 'question', ellipsis: true },
    {
      title: '状态', dataIndex: 'active', width: 80,
      render: (v) => (v ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
    },
    { title: '事实截至', dataIndex: 'fact_as_of', width: 120, render: (v) => v || '—' },
  ];

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="搜题号 / 题目 / 答案"
          onSearch={setQ}
          onChange={(e) => { if (!e.target.value) setQ(''); }}
          style={{ width: 320 }}
        />
        <Switch size="small" checked={onlyActive} onChange={setOnlyActive} />
        <Text type="secondary">只看启用</Text>
        <Text type="secondary" style={{ fontSize: 12 }}>共 {data?.total ?? 0} 题</Text>
      </Space>

      <Table
        size="small"
        rowKey="qid"
        loading={loading}
        columns={columns}
        dataSource={rows}
        scroll={{ x: 800 }}
        pagination={{ pageSize: limit, hideOnSinglePage: true }}
        expandable={{
          expandedRowRender: (r) => (
            <Space direction="vertical" style={{ width: '100%' }} size={6}>
              <div>
                <Text type="secondary">题目：</Text>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{r.question}</div>
              </div>
              <div>
                <Text type="secondary">答案：</Text>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{r.answer}</div>
              </div>
              {r.evidence ? (
                <div>
                  <Text type="secondary">依据：</Text>
                  <div style={{ whiteSpace: 'pre-wrap', fontSize: 12, opacity: .8 }}>{r.evidence}</div>
                </div>
              ) : null}
            </Space>
          ),
        }}
      />
    </Space>
  );
}

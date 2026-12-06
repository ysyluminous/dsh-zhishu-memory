import { useState } from 'react';
import {
  Alert, Button, Card, Empty, Popconfirm, Segmented, Space, Table, Tag, Typography, message,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Typography: T } = Typography;

const STATE_COLOR = {
  pending: 'gold', running: 'blue', review: 'orange', done: 'green', failed: 'red',
};
const FILTERS = [
  { label: '全部', value: '' },
  { label: '待处理', value: 'pending' },
  { label: '运行中', value: 'running' },
  { label: '待复核', value: 'review' },
  { label: '已完成', value: 'done' },
  { label: '失败', value: 'failed' },
];

// 智能体工作队列（A3）：四态 + 统计 + 重试/跳过/接管。
export default function AgentJobs() {
  const [filter, setFilter] = useState('');
  const [busy, setBusy] = useState('');
  const jobs = useLoad(() => api.agentJobs({ state: filter, limit: 200 }), [filter]);
  const stats = useLoad(() => api.agentStats(), []);

  const refresh = () => { jobs.reload(); stats.reload(); };

  async function act(action, id) {
    setBusy(id + action);
    try {
      const fn = action === 'retry' ? api.agentJobRetry
        : action === 'skip' ? api.agentJobSkip : api.agentJobTakeover;
      const r = await fn({ id });
      if (r?.ok === false) message.error(r.error || '操作失败');
      else message.success('已执行');
      refresh();
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(''); }
  }

  const bs = stats.data?.by_state || {};
  const today = stats.data?.today || {};

  const cols = [
    { title: '来源', render: (_, r) => <Text code style={{ fontSize: 11 }}>{r.source_type}:{r.source_id}</Text>, width: 200 },
    { title: '状态', dataIndex: 'state', width: 90,
      render: (v) => <Tag color={STATE_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '置信度', dataIndex: 'confidence', width: 80,
      render: (v) => (v == null ? '—' : Number(v).toFixed(2)) },
    { title: 'tokens', dataIndex: 'tokens', width: 80 },
    { title: '尝试', dataIndex: 'attempts', width: 60 },
    { title: '步骤', dataIndex: 'plan_steps', width: 60 },
    { title: '证据', dataIndex: 'evidence_count', width: 60 },
    { title: '失败码', dataIndex: 'fail_code', width: 120,
      render: (v) => v ? <Tag color="red">{v}</Tag> : '—' },
    { title: '更新时间', dataIndex: 'updated_at', width: 150,
      render: (v) => v ? new Date(v).toLocaleString('zh-CN') : '—' },
    {
      title: '操作', key: 'op', width: 200,
      render: (_, r) => (
        <Space size={4}>
          <Popconfirm title="重试该 job？" onConfirm={() => act('retry', r.id)}>
            <Button size="small" loading={busy === r.id + 'retry'}
              disabled={r.state === 'done' || r.state === 'running'}>重试</Button>
          </Popconfirm>
          <Popconfirm title="转人工接管？" onConfirm={() => act('takeover', r.id)}>
            <Button size="small" loading={busy === r.id + 'takeover'} disabled={r.state === 'done'}>接管</Button>
          </Popconfirm>
          <Popconfirm title="跳过该 job（标记失败）？" onConfirm={() => act('skip', r.id)}>
            <Button size="small" danger loading={busy === r.id + 'skip'} disabled={r.state === 'done'}>跳过</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert type="info" showIcon
        message="智能体工作队列：事件驱动管线（planner→executor→guard）的四态与运营动作"
        description={`状态口径 pending/running/review/done/failed；复核率=${(stats.data?.review_rate ?? 0)}；今日 fact=${today.fact ?? 0} / link=${today.link ?? 0} / obs=${today.obs_job ?? 0} / tokens=${today.tokens ?? 0}。`} />

      <Card size="small">
        <Space size={16} wrap>
          {FILTERS.map((f) => (
            <Tag key={f.value || 'all'} color={filter === f.value ? 'blue' : 'default'}
              style={{ cursor: 'pointer' }}
              onClick={() => setFilter(f.value)}>
              {f.label} {bs[f.value] ?? (f.value === '' ? stats.data?.total ?? 0 : 0)}
            </Tag>
          ))}
        </Space>
      </Card>

      <Card>
        {(jobs.data?.jobs || []).length === 0 ? <Empty description="该状态下暂无 job" />
          : (
            <Table size="small" rowKey="id" loading={jobs.loading}
              dataSource={jobs.data?.jobs || []} columns={cols}
              pagination={{ pageSize: 20 }} scroll={{ x: 1200 }} />
          )}
      </Card>
    </Space>
  );
}

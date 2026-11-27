import { Card, Col, Row, Statistic, Empty, Spin } from 'antd';
import { useLoad, api } from '../api';

const CARDS = [
  { key: 'convs', label: '会话总数' },
  { key: 'dsh_convs', label: 'DSH 会话' },
  { key: 'messages', label: '消息条数' },
  { key: 'docs', label: '记忆块' },
  { key: 'gates', label: '门控次数' },
  { key: 'ctx_traces', label: '上下文轨迹' },
  { key: 'ideas', label: '想法' },
  { key: 'todos', label: '待办' },
];

export default function Overview() {
  const { data, loading, error } = useLoad(api.overview);
  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;
  const d = data?.data || {};

  return (
    <Row gutter={[12, 12]}>
      {CARDS.map((c) => (
        <Col key={c.key} xs={12} sm={8} md={6}>
          <Card size="small">
            <Statistic title={c.label} value={d[c.key] ?? 0} groupSeparator="," />
          </Card>
        </Col>
      ))}
      <Col span={24}>
        <Card size="small" title="最近动静">
          <p style={{ margin: 0 }}>最后一条消息：{d.last_msg || '—'}</p>
          <p style={{ margin: '4px 0 0' }}>最后一次门控：{d.last_gate || '—'}</p>
        </Card>
      </Col>
    </Row>
  );
}

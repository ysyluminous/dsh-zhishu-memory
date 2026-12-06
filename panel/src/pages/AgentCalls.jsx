import { useState } from 'react';
import {
  Alert, Card, Empty, Popconfirm, Space, Table, Tag, Typography,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;

// 智能体业务日志（A3）：每次 LLM 调用的 prompt / response / token / 耗时 / 缓存。
// 用途：复盘与质量迭代——看到「什么时间、调了什么、模型说了什么、多快、省了多少缓存」。
export default function AgentCalls() {
  const [sel, setSel] = useState(null);   // 展开的 call id
  const calls = useLoad(() => api.agentCalls({ limit: 200 }), []);
  const stats = useLoad(() => api.agentCallStats(), []);

  const detail = useLoad(() => (sel ? api.agentCall({ id: sel }) : Promise.resolve(null)), [sel]);

  const s = stats.data || {};
  const cols = [
    { title: '时间', dataIndex: 'at', width: 160,
      render: (v) => <Text style={{ fontSize: 11 }}>{new Date(v).toLocaleString('zh-CN')}</Text> },
    { title: 'job', dataIndex: 'job_id', width: 150,
      render: (v) => (v ? <Text code style={{ fontSize: 10 }}>{v.slice(0, 12)}</Text> : '—') },
    { title: '阶段', dataIndex: 'phase', width: 80, render: (v) => <Tag>{v}</Tag> },
    { title: '模型', dataIndex: 'model', width: 190, ellipsis: true },
    { title: 'tokens 入/出', width: 110,
      render: (_, r) => <Text style={{ fontSize: 11 }}>{r.prompt_tokens ?? '—'}/{r.completion_tokens ?? '—'}</Text> },
    { title: '缓存', dataIndex: 'cached_tokens', width: 70,
      render: (v) => <Text style={{ fontSize: 11 }}>{v ?? 0}</Text> },
    { title: '耗时ms', dataIndex: 'latency_ms', width: 90,
      render: (v) => <Text style={{ fontSize: 11 }}>{v ?? '—'}</Text> },
    { title: 'ok', dataIndex: 'ok', width: 60,
      render: (v) => <Tag color={v ? 'green' : 'red'}>{v ? '✓' : '✗'}</Tag> },
    { title: 'prompt', dataIndex: 'prompt_head', ellipsis: true,
      render: (v) => <Text type="secondary" style={{ fontSize: 11 }}>{v}</Text> },
    { title: '', key: 'op', width: 80,
      render: (_, r) => (
        <Popconfirm title="展开完整 prompt/response？" onConfirm={() => setSel(r.id)}>
          <a>详情</a>
        </Popconfirm>
      ) },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert type="info" showIcon
        message="智能体业务日志：每次 LLM 调用的 prompt / response / token / 耗时 / 缓存"
        description={`累计 ${s.total ?? 0} 次调用，成功率 ${(s.ok_rate ?? 0) === 0 ? '—' : `${(s.ok_rate * 100).toFixed(1)}%`}，平均耗时 ${s.avg_latency_ms ?? '—'}ms，缓存命中 ${s.cached_tokens ?? 0} token。点「详情」展开原文。`} />

      <Card size="small">
        <Space size={16} wrap>
          <Text type="secondary">按模型：</Text>
          {(s.by_model || []).map((m) => (
            <Tag key={m.model}>{m.model} × {m.n}（{m.avg_ms}ms）</Tag>
          ))}
          {(!s.by_model || s.by_model.length === 0) ? <Text type="secondary">暂无</Text> : null}
        </Space>
      </Card>

      <Card>
        {(calls.data?.calls || []).length === 0 ? <Empty description="暂无调用记录" />
          : (
            <Table size="small" rowKey="id" loading={calls.loading}
              dataSource={calls.data?.calls || []} columns={cols}
              pagination={{ pageSize: 20 }} scroll={{ x: 1200 }} />
          )}
      </Card>

      {sel ? (
        <Card title={`调用详情 ${sel}`} extra={<a onClick={() => setSel(null)}>收起</a>}>
          {detail.loading ? <Text type="secondary">加载中…</Text> : (
            <Space direction="vertical" size={10} style={{ width: '100%' }}>
              {[
                ['模型', detail.data?.call?.model],
                ['端点', detail.data?.call?.base_url],
                ['耗时ms', detail.data?.call?.latency_ms],
                ['tokens 入/出/缓存/reasoning', `${detail.data?.call?.prompt_tokens}/${detail.data?.call?.completion_tokens}/${detail.data?.call?.cached_tokens}/${detail.data?.call?.reasoning_tokens}`],
                ['错误', detail.data?.call?.error || '—'],
              ].map(([k, v]) => (
                <div key={k}><Text type="secondary">{k}：</Text><Text>{v}</Text></div>
              ))}
              <div>
                <Text type="secondary">Prompt（原文）：</Text>
                <Paragraph style={{ whiteSpace: 'pre-wrap', background: '#fafafa', padding: 8, marginTop: 4 }}>
                  {detail.data?.call?.prompt}
                </Paragraph>
              </div>
              <div>
                <Text type="secondary">Response（原文）：</Text>
                <Paragraph style={{ whiteSpace: 'pre-wrap', background: '#f6ffed', padding: 8, marginTop: 4 }}>
                  {detail.data?.call?.response}
                </Paragraph>
              </div>
            </Space>
          )}
        </Card>
      ) : null}
    </Space>
  );
}

import { useState } from 'react';
import {
  Table, Tag, Space, Typography, Button, Card, Alert, Select, Descriptions,
} from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;
const STATUS = {
  auto: { color: 'cyan', label: '自动注入' },
  current: { color: 'green', label: '已是最新' },
  stale: { color: 'orange', label: '版本过期' },
  no_block: { color: 'blue', label: '可追加' },
  no_file: { color: 'default', label: '文件不存在' },
  unreadable: { color: 'red', label: '读不了' },
};

export default function CompatEffect() {
  const [days, setDays] = useState(7);
  const effect = useLoad(() => api.compatEffect({ days }), [days]);
  const d = effect.data;

  const toolCols = [
    { title: '工具', dataIndex: 'name', width: 180 },
    { title: '落地状态', dataIndex: 'status', width: 120,
      render: (v) => <Tag color={STATUS[v]?.color}>{STATUS[v]?.label || v}</Tag> },
    { title: '文件版本', dataIndex: 'block_version', width: 100,
      render: (v) => (v ? <Text code>v{v}</Text> : '—') },
  ];

  const srcCols = [
    { title: '来源（工具）', dataIndex: 'source', width: 180 },
    { title: '调用数', dataIndex: 'calls', width: 100, sorter: (a, b) => a.calls - b.calls },
    { title: '成功数', dataIndex: 'ok_calls', width: 100 },
    { title: '平均注入字符', dataIndex: 'avg_chars', width: 130 },
    { title: '最近调用', dataIndex: 'last_at', width: 160 },
  ];

  if (effect.error) return <Alert type="error" showIcon message={String(effect.error.message || effect.error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Card size="small" title="生效复盘"
        extra={<Space size={8}>
          <Text type="secondary" style={{ fontSize: 12 }}>统计窗口</Text>
          <Select size="small" value={days} onChange={setDays} style={{ width: 110 }}
            options={[1, 7, 30, 90].map((n) => ({ value: n, label: `近 ${n} 天` }))} />
          <Button size="small" onClick={effect.reload}>刷新</Button>
        </Space>}>
        <Alert type="info" showIcon
          message="左边看规则有没有写进各工具、是不是最新版；右边看这些来源最近有没有真的调用门控、成功率如何。"
          description="落地状态来自工具指令文件的扫描；调用统计来自 mem.gate_log。两者对得上才算规则既写好也生效。写好了但来源没调用，说明该工具没走 MCP 门控。" />
      </Card>

      <Card size="small" title="近窗口门控总量">
        <Descriptions size="small" column={3} items={[
          { key: 'c', label: '调用数', children: d?.totals?.calls ?? '—' },
          { key: 'ok', label: '成功数', children: d?.totals?.ok_calls ?? '—' },
          { key: 'avg', label: '平均注入字符', children: d?.totals?.avg_chars ?? '—' },
        ]} />
        {d?.db_error ? <Alert type="warning" showIcon message="日志库查询失败" description={d.db_error} /> : null}
      </Card>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <Card size="small" title={`规则落地（提示词 v${d?.prompt_version ?? '—'}）`} loading={effect.loading}>
          <Table size="small" rowKey="id" columns={toolCols} dataSource={d?.tools || []}
            pagination={false} />
        </Card>
        <Card size="small" title="门控调用来源" loading={effect.loading}>
          <Table size="small" rowKey="source" columns={srcCols} dataSource={d?.by_source || []}
            pagination={false} />
        </Card>
      </div>
    </Space>
  );
}

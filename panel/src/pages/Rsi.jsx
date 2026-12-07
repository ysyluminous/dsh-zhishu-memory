// RSI 飞轮：指标趋势 + pi 行动项（持续自我迭代的可观测面板）
import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Card, Empty, Progress, Space, Table, Tag, Typography, Button,
} from 'antd';
import { ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import * as api from '../api';

const { Text, Title } = Typography;

const STATE_COLOR = { pending: 'gold', running: 'blue', done: 'green', failed: 'red', kept: 'default' };

export default function Rsi() {
  const [metrics, setMetrics] = useState({});
  const [plans, setPlans] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const [m, p] = await Promise.all([
        api.rsiMetrics({ limit: 20 }),
        api.rsiPlans({ state: '', limit: 100 }),
      ]);
      setMetrics(m.metrics || {});
      setPlans(p.items || []);
    } catch (e) {
      // 静默：飞轮页不是关键路径
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const keys = Object.keys(metrics).sort();
  const main = ['extract_entity_cov', 'conv_zero_pct', 'graph_isolated_pct',
                'agentjob_backlog', 'sysdelete_pending', 'pi_tasks_ok_rate'];

  return (
    <div>
      <Title level={4} style={{ marginTop: 0 }}>
        <ThunderboltOutlined /> RSI 飞轮（检索 · 综合 · 改进）
        <Text type="secondary" style={{ fontSize: 13, fontWeight: 400, marginLeft: 8 }}>
          持续自我迭代：指标 → 行动项 → pi-a/pi-b 执行 → 结果回写
        </Text>
      </Title>

      <Alert type="info" showIcon style={{ marginBottom: 12 }}
        message="闭环怎么转"
        description="每 20 分钟评估一次飞轮指标（rsi_metric）→ 生成行动项（rsi_plan）→ 自动派成 pi 任务由 pi-a/pi-b 领取执行 → 结果回写。双后端（节点 192.168.31.43 / 本机 8090）故障时看门狗自动切换。" />

      <Card size="small" title="核心指标" style={{ marginBottom: 12 }}
        extra={<Button size="small" icon={<ReloadOutlined />} onClick={load} loading={busy}>刷新</Button>}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))', gap: 12 }}>
          {main.map((k) => {
            const arr = metrics[k] || [];
            const cur = arr.length ? arr[arr.length - 1].v : null;
            return (
              <div key={k} style={{ border: '1px solid var(--line,#eee)', borderRadius: 8, padding: 10 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>{k}</Text>
                <div style={{ fontSize: 22, fontWeight: 600 }}>
                  {cur === null ? '—' : (k.includes('pct') || k.includes('rate') || k.includes('cov')
                    ? `${cur}%` : cur)}
                </div>
                <Text type="secondary" style={{ fontSize: 11 }}>
                  样本 {arr.length} · 最新 {arr.length ? String(arr[arr.length - 1].at).slice(5, 16) : '-'}
                </Text>
              </div>
            );
          })}
        </div>
      </Card>

      <Card size="small" title={`行动项（${plans.length}）`}>
        <Table size="small" rowKey="id" dataSource={plans}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          locale={{ emptyText: <Empty description="暂无行动项（下一轮评估会生成）" /> }}
          columns={[
            { title: '优先级', dataIndex: 'priority', width: 70,
              render: (v) => <Tag color={v <= 1 ? 'red' : v === 2 ? 'gold' : 'default'}>P{v}</Tag> },
            { title: '标题', dataIndex: 'title' },
            { title: '状态', dataIndex: 'state', width: 90,
              render: (v) => <Tag color={STATE_COLOR[v]}>{v}</Tag> },
            { title: '理由', dataIndex: 'rationale', ellipsis: true },
            { title: '领取', dataIndex: 'claimed_by', width: 130 },
            { title: '更新', dataIndex: 'updated_at', width: 120,
              render: (v) => v ? String(v).slice(5, 16).replace('T', ' ') : '' },
          ]} />
      </Card>

      <Card size="small" title={`全部指标（${keys.length}）`} style={{ marginTop: 12 }}>
        <Space direction="vertical" style={{ width: '100%' }}>
          {keys.map((k) => {
            const arr = metrics[k] || [];
            const cur = arr.length ? arr[arr.length - 1].v : null;
            return (
              <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <Text style={{ width: 220, fontSize: 12 }}>{k}</Text>
                <Progress percent={Math.min(100, Math.abs(cur || 0))} size="small"
                  style={{ flex: 1, marginBottom: 0 }}
                  format={() => <Text style={{ fontSize: 12 }}>{cur === null ? '—' : cur}</Text>} />
              </div>
            );
          })}
        </Space>
      </Card>
    </div>
  );
}

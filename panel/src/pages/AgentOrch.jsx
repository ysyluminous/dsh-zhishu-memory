import { useState } from 'react';
import {
  Alert, Button, Card, Modal, Space, Table, Tag, Typography, message,
} from 'antd';
import { api, useLoad } from '../api';

const { Text } = Typography;

export default function AgentOrch() {
  const coverage = useLoad(api.collabAgentCoverage, []);
  const recent = useLoad(() => api.collabCoverageRecent(7), []);
  const [fillModal, setFillModal] = useState(null);   // {agent, dryRun}
  const [fillResult, setFillResult] = useState(null);

  const doFill = async (agent, dryRun) => {
    try {
      const r = await api.collabAgentCoverageFill({ agent_id: agent.id, dry_run: dryRun });
      setFillResult(r);
      if (!dryRun && r.filled > 0) {
        message.success(`已补齐 ${r.filled} 条规则，复验变绿`);
        coverage.reload();
      }
    } catch (e) {
      message.error(`补齐失败：${e.message || e}`);
    }
  };

  const cols = [
    { title: '智能体', key: 'name', width: 160,
      render: (_, r) => (
        <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
          <Text strong style={{ fontSize: 13 }}>{r.name}</Text>
          <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text>
          <Tag style={{ fontSize: 10 }}>{r.role}</Tag>
        </Space>) },
    { title: '全局规则', dataIndex: 'global_count', width: 90,
      render: (v) => <Tag>{v}</Tag> },
    { title: '已覆盖', dataIndex: 'covered_count', width: 80,
      render: (v, r) => <Tag color={v === r.global_count ? 'green' : 'orange'}>{v}</Tag> },
    { title: '缺口', dataIndex: 'missing_count', width: 70,
      render: (v, r) => v === 0
        ? <Tag color="green">无</Tag>
        : <Tag color="red">{v}</Tag> },
    { title: '状态', dataIndex: 'status', width: 80,
      render: (v) => <Tag color={v === 'green' ? 'green' : 'red'}>
        {v === 'green' ? '绿' : '红'}</Tag> },
    { title: '操作', key: 'act', width: 200,
      render: (_, r) => r.missing_count > 0 ? (
        <Space size={4}>
          <Button size="small" onClick={() => { setFillModal({ agent: r, dryRun: true }); }}>
            预览补齐
          </Button>
          <Button size="small" type="primary" onClick={() => { setFillModal({ agent: r, dryRun: false }); }}>
            一键补齐
          </Button>
        </Space>
      ) : <Text type="secondary" style={{ fontSize: 11 }}>已全覆盖</Text> },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon style={{ marginBottom: 0 }}
        message="智能体编排台：全局规则 vs 各 AI 覆盖比对（红=有缺口，绿=全覆盖）"
        description="一键增量补齐：预览（dry-run）→ 确认写入 → 复验变绿。不覆盖 AI 侧特有规则，只补全局缺项。" />
      {coverage.error && <Alert type="error" showIcon
        message={`覆盖读取失败：${String(coverage.error.message || coverage.error)}`} />}
      <Card size="small" title={`智能体规则覆盖（全局 ${coverage.data?.global_count ?? '—'} 条）`}>
        <Table size="small" rowKey="id" loading={coverage.loading}
          columns={cols} dataSource={coverage.data?.agents || []}
          pagination={false} scroll={{ x: 800 }} />
      </Card>

      {/* 最近巡检（t-20261205-265c6a）：只读台账摘要，差异只记录不补写 */}
      <Card size="small" title="最近巡检（每日 09:05 · 只记录不补写）"
        extra={<Text type="secondary" style={{ fontSize: 11 }}>
          一致 X/Y · 差异只记 skip_once · 连续 3 次升 notice
        </Text>}>
        {recent.error && <Alert type="warning" showIcon style={{ marginBottom: 8 }}
          message={`巡检台账读取失败：${String(recent.error.message || recent.error)}`}
          description="巡检脚本仍会独立运行并落 mem.doc；失败不静默，详见 logs/coverage-daily.log。" />}
        <Table size="small" rowKey="path" loading={recent.loading} pagination={false}
          dataSource={recent.data?.items || []}
          columns={[
            { title: '日期', dataIndex: 'date', width: 100 },
            { title: '结论', dataIndex: 'consistent', width: 84,
              render: (v) => <Tag color={v ? 'green' : 'orange'}>{v ? '一致' : '有差异'}</Tag> },
            { title: '差异项', dataIndex: 'diffs', width: 80,
              render: (v) => <Tag color={v > 0 ? 'red' : 'default'}>{v}</Tag> },
            { title: 'notice', dataIndex: 'notices',
              render: (v) => (v && v.length)
                ? <Space size={4} wrap>{v.map((n, i) =>
                    <Tag key={i} color="red">{n.agent} · {n.rule} · 连续{n.streak}</Tag>)}</Space>
                : <Text type="secondary">无</Text> },
            { title: '台账', dataIndex: 'path',
              render: (v, r) => <a href={`/console/api/doc?path=${encodeURIComponent(v)}`}
                target="_blank" rel="noreferrer">{v}</a> },
          ]}
          locale={{ emptyText: '暂无巡检台账（每日 09:05 自动生成）' }} />
      </Card>

      {/* 补齐 Modal（dry-run 预览 / 确认写入） */}
      <Modal open={!!fillModal} onCancel={() => { setFillModal(null); setFillResult(null); }}
        title={`补齐规则：${fillModal?.agent?.name || ''}`} width={680}
        footer={fillResult && !fillResult.dry_run ? [
          <Button key="close" type="primary" onClick={() => { setFillModal(null); setFillResult(null); }}>完成</Button>,
        ] : [
          <Button key="dry" onClick={() => fillModal && doFill(fillModal.agent, true)}>预览（dry-run）</Button>,
          <Button key="apply" type="primary" onClick={() => fillModal && doFill(fillModal.agent, false)}>
            确认写入
          </Button>,
          <Button key="cancel" onClick={() => { setFillModal(null); setFillResult(null); }}>取消</Button>,
        ]}>
        {fillModal && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Alert type={fillModal.agent.missing_count === 0 ? 'success' : 'warning'} showIcon
              message={fillModal.agent.missing_count === 0 ? '已全覆盖，无需补齐' : `缺口 ${fillModal.agent.missing_count} 条`}
              description={fillModal.agent.missing?.slice(0, 5).join('、') || '无'} />
            {fillResult && (
              <Card size="small" title={fillResult.dry_run ? '预览结果' : '写入结果'} type="inner">
                <Text style={{ fontSize: 12 }}>
                  {fillResult.dry_run
                    ? `dry-run：将补齐 ${fillResult.to_fill} 条（未写入）`
                    : `已写入 ${fillResult.filled} 条，复验变绿`}
                </Text>
                {fillResult.items && fillResult.items.length > 0 && (
                  <Space direction="vertical" size={2} style={{ marginTop: 6 }}>
                    {fillResult.items.slice(0, 8).map((it, i) => (
                      <Text key={i} code style={{ fontSize: 11 }}>{it.path}</Text>
                    ))}
                  </Space>
                )}
              </Card>
            )}
          </Space>
        )}
      </Modal>
    </Space>
  );
}
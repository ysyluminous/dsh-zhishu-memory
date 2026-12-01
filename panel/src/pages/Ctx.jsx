import { useState } from 'react';
import {
  Table, Input, Drawer, Tag, Space, Typography, Empty, Spin, Switch,
  Card, Descriptions, Alert, Progress, Collapse, Segmented,
} from 'antd';
import { useLoad, api } from '../api';

const { Text, Paragraph } = Typography;

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—');

const LIST_COLUMNS = [
  {
    title: '时间', dataIndex: 'created_at', width: 165, render: fmtTime,
  },
  { title: '来源', dataIndex: 'source', width: 100, render: (v) => <Tag>{v || '—'}</Tag> },
  { title: 'bot', dataIndex: 'bot', width: 95, ellipsis: true },
  {
    title: '查询', dataIndex: 'q', ellipsis: true,
    render: (v) => <Text>{v || '—'}</Text>,
  },
  { title: '命中', dataIndex: 'count', width: 65 },
  { title: '注入字数', dataIndex: 'injected_chars', width: 95 },
  { title: '耗时ms', dataIndex: 'latency_ms', width: 85 },
  {
    title: '结果', dataIndex: 'ok', width: 70,
    render: (v) => (v ? <Tag color="green">ok</Tag> : <Tag color="red">fail</Tag>),
  },
];

const HIT_COLUMNS = [
  { title: '#', dataIndex: 'n', width: 45 },
  {
    title: '类型', dataIndex: 'type', width: 85,
    render: (v) => {
      const color = v === 'doc' ? 'blue' : v === 'conv' ? 'purple' : v === 'entity' ? 'cyan' : 'default';
      return <Tag color={color}>{v || '—'}</Tag>;
    },
  },
  { title: 'kind', dataIndex: 'kind', width: 110, ellipsis: true },
  { title: '标题 / 路径', dataIndex: 'title', ellipsis: true },
  {
    title: '分数', dataIndex: 'score', width: 150,
    render: (v) => {
      if (v == null) return '—';
      const n = Number(v);
      // 相似度是 0~1；规则命中的 score 是优先级（如 200），两者不能画成同一根进度条
      if (Number.isFinite(n) && n >= 0 && n <= 1) {
        return (
          <Progress
            percent={Math.round(n * 100)}
            size="small"
            format={() => n.toFixed(3)}
          />
        );
      }
      return <Text code>{String(v)}</Text>;
    },
  },
];

const TRACE_COLUMNS = [
  { title: '时间', dataIndex: 'created_at', width: 150, render: fmtTime },
  { title: 'step', dataIndex: 'step', width: 60 },
  { title: 'kind', dataIndex: 'kind', width: 90, ellipsis: true },
  { title: 'model', dataIndex: 'model', width: 140, ellipsis: true },
  { title: 'ctx%', dataIndex: 'ctx_pct', width: 75, render: (v) => (v == null ? '—' : `${v}%`) },
  { title: 'ctx_tokens', dataIndex: 'ctx_tokens', width: 95 },
  { title: 'limit', dataIndex: 'ctx_limit', width: 85 },
  { title: 'compact', dataIndex: 'compaction', width: 90, render: (v) => (v ? <Tag>{v}</Tag> : '—') },
];

const HEALTH_DOC = 'ctx/health-latest';

function HealthReport() {
  const health = useLoad(() => api.doc(HEALTH_DOC), []);
  if (health.loading) return <Spin />;
  if (health.error) {
    return <Alert type="warning" showIcon message="健康报告还没生成"
      description={`先跑 tools/ctx_health_report_20261201.py --apply 写入 mem.doc（${HEALTH_DOC}）。错误：${health.error.message || health.error}`} />;
  }
  const body = health.data?.body || health.data?.doc?.body || '';
  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Card size="small" title="怎么看这份报告"
        extra={<Text type="secondary" style={{ fontSize: 12 }}>真源 token_daily / ctx_trace / conv</Text>}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          缓存命中已从 token_daily 接过来（ctx_trace 那张表不带缓存字段，别拿它判缓存）。
          关键词命中口径由用户 2026-12-01 拍板；批注按 🔴 该处理 / 🟡 该整理 / 🟢 健康 分色。
          逐条会话内容与原文在「会话」页，点左侧菜单切换。
        </Text>
      </Card>
      <Card size="small" title={health.data?.title || '上下文健康报告'}>
        <pre style={{ margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 13, lineHeight: 1.7 }}>
          {body || '（报告正文为空）'}
        </pre>
      </Card>
      <Text type="secondary" style={{ fontSize: 11 }}>
        重算：docker exec zhishu-mem-app python tools/ctx_health_report_20261201.py --apply
      </Text>
    </Space>
  );
}

export default function Ctx() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [onlyFail, setOnlyFail] = useState(false);
  const [open, setOpen] = useState(null);
  const [tab, setTab] = useState('health');
  const limit = 20;

  const { data, loading, error } = useLoad(
    () => api.ctx({ limit: 200, offset, conversation_id: q }),
    [q, offset],
  );
  const detail = useLoad(() => (open ? api.ctxDetail(open) : Promise.resolve(null)), [open]);

  // 后端只支持按 conversation_id 过滤，失败过滤在前端做（一页 200 条够筛）
  const rows = (data?.rows || []).filter((r) => (onlyFail ? !r.ok : true));

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Segmented
        value={tab}
        onChange={setTab}
        options={[
          { label: '健康报告', value: 'health' },
          { label: '门控追踪', value: 'gate' },
        ]}
      />
      {tab === 'health' ? <HealthReport /> : (
      <>
      {error && <Alert type="error" showIcon message="门控追踪读取失败" description={String(error.message || error)} />}
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="按会话 id 过滤（如 dsh:session-… / mausbot:…）"
          onSearch={(v) => { setOffset(0); setQ(v); }}
          style={{ width: 420 }}
        />
        <Space size={6}>
          <Switch size="small" checked={onlyFail} onChange={setOnlyFail} />
          <Text type="secondary">只看失败</Text>
        </Space>
        <Text type="secondary" style={{ fontSize: 12 }}>
          共 {data?.total ?? 0} 轮门控
        </Text>
      </Space>

      <Table
        size="small"
        rowKey="id"
        loading={loading}
        columns={LIST_COLUMNS}
        dataSource={rows}
        onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: 'pointer' } })}
        scroll={{ x: 950 }}
        pagination={{
          current: Math.floor(offset / limit) + 1,
          pageSize: limit,
          total: data?.total || 0,
          showSizeChanger: false,
          onChange: (p) => setOffset((p - 1) * limit),
        }}
      />

      <Drawer
        width={980}
        open={!!open}
        onClose={() => setOpen(null)}
        title={open ? `门控 #${open}` : ''}
        destroyOnClose
      >
        {detail.loading && <Spin />}
        {detail.error && <Empty description={String(detail.error.message || detail.error)} />}
        {detail.data && (() => {
          const d = detail.data;
          const g = d.gate || {};
          return (
            <Space direction="vertical" style={{ width: '100%' }} size={14}>
              <Descriptions size="small" column={2} bordered
                items={[
                  { key: 't', label: '时间', children: fmtTime(g.created_at) },
                  { key: 's', label: '来源 / bot', children: `${g.source || '—'} / ${g.bot || '—'}` },
                  { key: 'c', label: '会话', children: <Text copyable style={{ fontSize: 12 }}>{g.conversation_id || '—'}</Text> },
                  { key: 'turn', label: '轮次', children: g.turn ?? '—' },
                  { key: 'n', label: '命中', children: g.count ?? 0 },
                  { key: 'chars', label: '注入字数', children: g.injected_chars ?? 0 },
                  { key: 'tok', label: '估算 token', children: d.injected_tokens_est ?? 0 },
                  { key: 'ms', label: '耗时', children: g.latency_ms != null ? `${g.latency_ms} ms` : '—' },
                  {
                    key: 'ok', label: '结果',
                    children: g.ok ? <Tag color="green">ok</Tag> : <Tag color="red">fail</Tag>,
                  },
                  { key: 'err', label: '错误', children: g.error || '—' },
                ]}
              />

              <Card size="small" title="这一轮的查询">
                <Paragraph style={{ whiteSpace: 'pre-wrap', marginBottom: 0, fontSize: 13 }}>
                  {g.query || '（空）'}
                </Paragraph>
                <Text type="secondary" style={{ fontSize: 11 }}>{d.tokens_est_rule}</Text>
              </Card>

              <Card size="small" title={`命中还原（${(d.hits || []).length}）`}>
                {(d.hits || []).length === 0 ? (
                  <Text type="secondary">没有命中项</Text>
                ) : (
                  <Table
                    size="small"
                    rowKey={(r) => `${r.n}-${r.id}`}
                    columns={HIT_COLUMNS}
                    dataSource={d.hits}
                    pagination={false}
                    expandable={{
                      expandedRowRender: (r) => (
                        <Text type="secondary" style={{ fontSize: 12 }}>{r.id}</Text>
                      ),
                    }}
                  />
                )}
                {(d.hits || []).some((h) => h.type === 'unknown') && (
                  <Alert
                    style={{ marginTop: 8 }}
                    type="warning" showIcon
                    message="有命中项在 doc / conv / entity 三张表里都找不到"
                    description="可能已删除，或来自公共库。这里不静默留空，就是为了让「查到了但读不到」显形。"
                  />
                )}
              </Card>

              <Card
                size="small"
                title={`上下文轨迹（${(d.ctx_traces || []).length}）`}
                extra={<Text type="secondary" style={{ fontSize: 12 }}>库里共 {d.ctx_trace_rows_in_db ?? 0} 行</Text>}
              >
                {(d.ctx_traces || []).length === 0 ? (
                  <Text type="secondary">
                    未采集：`mem.ctx_trace` 里还没有这个会话的样本。有数据后这里会显示 ctx 占比、压缩和 token 实测值。
                  </Text>
                ) : (
                  <Table
                    size="small"
                    rowKey="id"
                    columns={TRACE_COLUMNS}
                    dataSource={d.ctx_traces}
                    pagination={false}
                    scroll={{ x: 800 }}
                  />
                )}
              </Card>

              <Collapse
                size="small"
                items={[{
                  key: 'around',
                  label: `这一轮前后的对话（${(d.around || []).length}）`,
                  children: (d.around || []).length === 0 ? (
                    <Text type="secondary">这个会话没有可对照的消息</Text>
                  ) : (
                    <Space direction="vertical" style={{ width: '100%' }} size={8}>
                      {d.around.map((m, i) => (
                        <div
                          key={i}
                          style={{
                            borderLeft: `3px solid ${m.role === 'user' ? '#2f6fed' : '#d0d5dd'}`,
                            paddingLeft: 8,
                          }}
                        >
                          <Text type="secondary" style={{ fontSize: 12 }}>
                            #{m.seq} {m.role} / {m.kind} · {fmtTime(m.created_at)}
                          </Text>
                          <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{m.text}</div>
                        </div>
                      ))}
                    </Space>
                  ),
                }]}
              />
            </Space>
          );
        })()}
      </Drawer>
      </>
      )}
    </Space>
  );
}

import { useState } from 'react';
import { Alert, Table, Input, Drawer, Tag, Space, Typography, Select, Spin, Empty, Tabs, Switch, Button, Modal, Card } from 'antd';
import { useLoad, api } from '../api';
import Quiz from './Quiz';

const { Text } = Typography;

const DECISION_CATS = [
  ['tasks', '任务', 'blue'], ['asks', '请示', 'purple'], ['docs', '文档', 'default'],
  ['agents', '智能体', 'cyan'], ['run_logs', '执行日志', 'green'], ['ideas', '思路', 'orange'],
];

function DecisionRel({ path, onPick }) {
  const { data, loading, error } = useLoad(() => api.collabDecisionRelated({ path }), [path]);
  if (loading) return <Spin />;
  if (error) return <Empty description={`关联读取失败：${String(error.message || error)}`} />;
  const counts = data?.counts || {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (!total) {
    return <Alert type="warning" showIcon style={{ marginTop: 8 }}
      message="暂无关联边"
      description="可通过 MCP rel_link 建边或联系补充关联；无依据的边不建（宁可少）。" />;
  }
  return (
    <Card size="small" title={`关联视图（${total} 条）`} type="inner" style={{ marginTop: 8 }}>
      {DECISION_CATS.map(([key, label, color]) => {
        const items = data?.related?.[key] || [];
        if (!items.length) return null;
        return (
          <div key={key} style={{ marginBottom: 6 }}>
            <Tag color={color}>{label} {items.length}</Tag>
            <Space size={4} wrap style={{ marginTop: 4 }}>
              {items.map((dst) => {
                const isTask = key === 'tasks' && String(dst).startsWith('task:');
                return (
                  <Button key={dst} size="small" type={isTask ? 'primary' : 'default'}
                    onClick={() => onPick({ id: String(dst).replace('task:', ''),
                      label: String(dst), type: 'task' })}>
                    {String(dst).slice(0, 34)}
                  </Button>);
              })}
            </Space>
          </div>);
      })}
    </Card>
  );
}

function DocsTable() {
  const [q, setQ] = useState('');
  const [kind, setKind] = useState('');
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  // 版本管理 B 档（2026-11-29）：默认只看最新一版，开关打开才把被接替的旧条放回来。
  const [history, setHistory] = useState(false);
  const limit = 20;

  const { data, loading, error } = useLoad(
    () => api.docs({ q, kind, limit, offset, include_history: history ? 1 : 0 }),
    [q, kind, offset, history],
  );
  const detail = useLoad(() => (open ? api.doc(open) : Promise.resolve(null)), [open]);

  // 决策关联视图（t-20261202-ded437）：L2 对象详情 / L3 执行日志
  const [relObj, setRelObj] = useState(null);
  const [logTask, setLogTask] = useState(null);
  const { data: logData, loading: logLoading, error: logError } = useLoad(
    () => (logTask ? api.collabDecisionTimeline({ task_id: logTask }) : Promise.resolve(null)),
    [logTask],
  );

  const columns = [
    { title: '路径', dataIndex: 'path', ellipsis: true },
    { title: '类型', dataIndex: 'kind', width: 110, render: (v) => <Tag>{v || '—'}</Tag> },
    { title: '标题', dataIndex: 'title', ellipsis: true },
    {
      title: '版本',
      dataIndex: 'path',
      key: 'ver',
      width: 190,
      render: (_, r) => (
        <Space size={4} wrap>
          {r.is_current === false
            ? <Tag color="orange" title={`被 ${r.superseded_by} 接替`}>旧版</Tag>
            : <Tag color="green">当前版</Tag>}
          {r.versions > 1 ? <Tag title="同标题的文档数">同题 {r.versions}</Tag> : null}
          {r.review_on ? <Tag color="blue" title="到期复审">复审 {r.review_on}</Tag> : null}
        </Space>
      ),
    },
    { title: '字数', dataIndex: 'body_len', width: 90 },
    { title: '更新时间', dataIndex: 'updated_at', width: 190 },
  ];

  if (error) return <Empty description={String(error.message || error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="搜路径或标题"
          onSearch={(v) => { setOffset(0); setQ(v); }}
          style={{ width: 320 }}
        />
        <Select
          allowClear
          placeholder="类型"
          style={{ width: 160 }}
          value={kind || undefined}
          onChange={(v) => { setOffset(0); setKind(v || ''); }}
          options={(data?.kinds || []).map((k) => ({ value: k.kind, label: `${k.kind} (${k.n})` }))}
        />
        <span style={{ fontSize: 12 }}>包含历史版本</span>
        <Switch
          size="small"
          checked={history}
          onChange={(v) => { setOffset(0); setHistory(v); }}
        />
      </Space>
      {data?.hint ? <Text type="secondary" style={{ fontSize: 12 }}>{data.hint}</Text> : null}
      <Table
        size="small"
        rowKey="path"
        loading={loading}
        columns={columns}
        dataSource={data?.rows || []}
        onRow={(r) => ({ onClick: () => setOpen(r.path), style: { cursor: 'pointer' } })}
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
        {detail.data?.doc && (
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Text type="secondary">
              {detail.data.doc.kind} · {detail.data.body_len} 字 · {detail.data.doc.updated_at}
              {detail.data.truncated ? '（已截断）' : ''}
            </Text>
            <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{detail.data.body}</div>
            {detail.data.doc.kind === 'decision' && (
              <DecisionRel path={detail.data.doc.path} onPick={setRelObj} />
            )}
          </Space>
        )}
      </Drawer>

      {/* 二级模态框：关联对象详情 */}
      <Modal open={!!relObj} onCancel={() => setRelObj(null)}
        title={relObj?.label || '关联详情'} width={640}
        footer={<Button onClick={() => setRelObj(null)}>返回</Button>}>
        {relObj?.type === 'task' ? (
          <Space direction="vertical" size={6} style={{ width: '100%' }}>
            <Text type="secondary">任务：{relObj.label}</Text>
            <Button type="primary" size="small" onClick={() => setLogTask(relObj.id)}>
              查看执行日志（三级下钻）
            </Button>
          </Space>
        ) : (
          <Text type="secondary">{relObj?.label}（{relObj?.type}）— 详情见文档区/对应页</Text>
        )}
      </Modal>

      {/* 三级模态框：任务执行日志时间线 */}
      <Modal open={!!logTask} onCancel={() => setLogTask(null)}
        title={`执行日志：${logTask || ''}`} width={900}
        footer={<Button onClick={() => setLogTask(null)}>返回上级</Button>}>
        {logLoading
          ? <Spin />
          : logError
            ? <Empty description={String(logError.message || logError)} />
            : <Table size="small" rowKey="id" pagination={false} scroll={{ x: 1100 }}
                dataSource={logData?.logs || []}
                columns={[
                  { title: '#', dataIndex: 'seq', width: 44 },
                  { title: '时间', dataIndex: 'started_at', width: 145,
                    render: (v) => <Text type="secondary" style={{ fontSize: 11 }}>{String(v).replace('T', ' ').slice(0, 19)}</Text> },
                  { title: '事件', dataIndex: 'event', width: 84,
                    render: (v) => <Tag color={v === 'finish' ? 'green' : v === 'fail' || v === 'timeout' ? 'red' : 'blue'}>{v}</Tag> },
                  { title: 'AI', dataIndex: 'ai_id', width: 90 },
                  { title: '模型', dataIndex: 'model', width: 110,
                    render: (v) => v ? <Text code style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text> },
                  { title: '方式', dataIndex: 'via', width: 70 },
                  { title: '完成项', dataIndex: 'done_items', width: 200,
                    render: (v) => (v && v.length)
                      ? <Space size={2} wrap>{(Array.isArray(v) ? v : []).slice(0, 3).map((d) => <Tag key={d} style={{ fontSize: 10 }}>{d}</Tag>)}</Space>
                      : <Text type="secondary">—</Text> },
                  { title: '验收', dataIndex: 'acceptance_result', width: 160,
                    render: (v) => v && Object.keys(v).length
                      ? <Text code style={{ fontSize: 11 }}>{JSON.stringify(v).slice(0, 40)}</Text>
                      : <Text type="secondary">—</Text> },
                ]} />}
      </Modal>
    </Space>
  );
}

export default function Docs() {
  return (
    <Tabs
      defaultActiveKey="blocks"
      items={[
        { key: 'blocks', label: '记忆块', children: <DocsTable /> },
        { key: 'quiz', label: '题库', children: <Quiz /> },
      ]}
    />
  );
}

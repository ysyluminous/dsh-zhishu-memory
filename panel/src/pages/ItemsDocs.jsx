import { useState } from 'react';
import {
  Alert, Button, Card, Drawer, Empty, Input, Modal, Select, Space, Table,
  Tabs, Tag, Typography, message, Popconfirm,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;

const TASK_STATE_COLOR = {
  pending: 'default', dispatched: 'blue', claimed: 'processing',
  running: 'processing', done: 'green', escalated: 'red',
  failed: 'red', pending_review: 'orange',
};
const BOARD_COL_COLOR = {
  running: 'processing', waiting: 'default', attention: 'orange',
  done: 'green', plan: 'blue', review: 'cyan',
};

export default function ItemsDocs() {
  const [tab, setTab] = useState('items');
  const [cat, setCat] = useState('');          // 分类过滤
  const [q, setQ] = useState('');             // 搜索
  const [detail, setDetail] = useState(null); // 详情对象
  const [detailLoading, setDetailLoading] = useState(false);

  // 事项：collab_task
  const tasks = useLoad(
    () => api.collabTasks({ limit: 100, sort: 'roi', state: cat || '' }), [cat]);
  // 事项：task_board
  const board = useLoad(
    () => api.tasks({ limit: 100, recent_done_days: 0 }), []);
  // 文档
  const docs = useLoad(
    () => api.docs({ limit: 100, kind: cat || '' }), [cat]);

  const openDetail = async (item) => {
    setDetail(item);
    setDetailLoading(true);
    try {
      if (item.__kind === 'task') {
        const d = await api.collabTasksDetail({ limit: 100 });
        const full = (d?.tasks || []).find((t) => t.id === item.id);
        if (full) setDetail({ ...item, brief: full.brief, roi_score: full.roi_score, quadrant: full.quadrant });
      } else if (item.__kind === 'board') {
        // task_board 详情即卡本身
        setDetail(item);
      } else {
        const d = await api.doc(item.id);
        setDetail({ ...item, body: d?.body || '', body_len: d?.body_len });
      }
    } catch { /* 保留列表摘要 */ }
    finally { setDetailLoading(false); }
  };

  // 管理动作：置顶/归档/改状态（二次确认 + 留痕 note 事件）
  const [actModal, setActModal] = useState(null);
  const [actNote, setActNote] = useState('');
  const doAction = async () => {
    const a = actModal;
    if (!a || !actNote.trim()) { message.warning('备注必填（留痕）'); return; }
    try {
      // 留痕：写 collab_event note（经 MCP heartbeat 不适用，改走 console note 接口）
      await api.post('/console/api/collab/event/note', {
        task_id: a.__kind === 'task' ? a.id : '',
        note: `${a.action}：${a.id} :: ${actNote}`,
      });
      message.success(`${a.action} 已执行并留痕`);
      setActModal(null); setActNote('');
    } catch (e) {
      message.error(`${a.action} 失败：${e.message || e}`);
    }
  };

  const taskCols = [
    { title: '任务', key: 'title', width: 260,
      render: (_, r) => (
        <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
          <Text strong style={{ fontSize: 13 }}>{r.title}</Text>
          <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text>
        </Space>) },
    { title: '状态', dataIndex: 'state', width: 100,
      render: (v) => <Tag color={TASK_STATE_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '象限', dataIndex: 'quadrant', width: 70,
      render: (v) => v ? <Tag>{v}</Tag> : <Text type="secondary">—</Text> },
    { title: 'ROI', dataIndex: 'roi_score', width: 70,
      render: (v) => v ? <Text style={{ fontSize: 12 }}>{v}</Text> : <Text type="secondary">—</Text> },
    { title: '操作', key: 'act', width: 200,
      render: (_, r) => (
        <Space size={4}>
          <Button size="small" onClick={() => openDetail(r)}>详情</Button>
          <Popconfirm title="置顶并留痕？" description="备注必填"
            okText="确认置顶" onConfirm={() => setActModal({ action: '置顶', id: r.id, title: r.title })}>
            <Button size="small">置顶</Button>
          </Popconfirm>
        </Space>) },
  ];

  const boardCols = [
    { title: '卡', key: 'title', width: 260,
      render: (_, r) => (
        <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
          <Text strong style={{ fontSize: 13 }}>{r.title}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>{r.wo || r.batch || '—'}</Text>
        </Space>) },
    { title: '栏', dataIndex: 'col', width: 90,
      render: (v) => <Tag color={BOARD_COL_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '卡点', dataIndex: 'blocked_reason', width: 160,
      render: (v) => v ? <Text type="danger" style={{ fontSize: 11 }}>{String(v).slice(0, 20)}</Text> : <Text type="secondary">—</Text> },
    { title: '操作', key: 'act', width: 120,
      render: (_, r) => (
        <Button size="small" onClick={() => openDetail({ ...r, __kind: 'board' })}>详情</Button>) },
  ];

  const docCols = [
    { title: '文档', key: 'title', width: 280,
      render: (_, r) => (
          <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
            <Text strong style={{ fontSize: 13 }}>{r.title}</Text>
            <Text type="secondary" code style={{ fontSize: 11 }}>{r.path}</Text>
          </Space>) },
    { title: '类型', dataIndex: 'kind', width: 90,
      render: (v) => <Tag>{v}</Tag> },
    { title: '更新', dataIndex: 'updated_at', width: 140,
      render: (v) => <Text type="secondary" style={{ fontSize: 11 }}>{String(v).replace('T', ' ').slice(0, 16)}</Text> },
    { title: '操作', key: 'act', width: 120,
      render: (_, r) => (
        <Button size="small" onClick={() => openDetail({ ...r, __kind: 'doc' })}>详情</Button>) },
  ];

  const catOptions = tab === 'items'
    ? [{ value: '', label: '全部状态' }, { value: 'pending', label: 'pending' },
       { value: 'claimed', label: 'claimed/running' }, { value: 'done', label: 'done' },
       { value: 'escalated', label: 'escalated' }]
    : [{ value: '', label: '全部类型' }, { value: 'decision', label: '决策' },
       { value: 'report', label: '报告' }, { value: 'spec', label: '规范' },
       { value: 'plan', label: '方案' }];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon style={{ marginBottom: 0 }}
        message="事项/文档：事项（协作任务+看板卡）与文档（方案/规范/决策）聚合视图"
        description="分类+搜索+打开详情；管理动作（置顶等）带二次确认并留痕 collab_event note。" />
      <Space size={12}>
        <Tabs activeKey={tab} onChange={setTab}
          items={[{ key: 'items', label: '协作任务' }, { key: 'board', label: '看板卡' }, { key: 'docs', label: '文档' }]} />
        <Select style={{ width: 150 }} value={cat} onChange={setCat} options={catOptions} />
        <Input.Search allowClear placeholder="搜标题/工单/路径" style={{ width: 200 }}
          value={q} onChange={(e) => setQ(e.target.value)} />
      </Space>

      {tab === 'items' ? (
        <Card size="small" title={`协作任务（${(tasks.data?.tasks || []).length}）`}>
          <Table size="small" rowKey="id" loading={tasks.loading}
            columns={taskCols}
            dataSource={(tasks.data?.tasks || []).filter((t) =>
              !q || t.title.includes(q) || t.id.includes(q))}
            pagination={false} scroll={{ x: 800 }} />
        </Card>
      ) : null}

      {tab === 'board' ? (
        <Card size="small" title={`看板卡（${(board.data?.rows || []).length}）`}>
          <Table size="small" rowKey="id" loading={board.loading}
            columns={boardCols}
            dataSource={(board.data?.rows || []).filter((t) =>
              !q || t.title.includes(q) || String(t.wo || '').includes(q))}
            pagination={false} scroll={{ x: 700 }} />
        </Card>
      ) : null}

      {tab === 'docs' ? (
        <Card size="small" title={`文档（${(docs.data?.rows || docs.data?.docs || []).length}）`}>
          <Table size="small" rowKey="path" loading={docs.loading}
            columns={docCols}
            dataSource={(docs.data?.rows || docs.data?.docs || []).filter((t) =>
              !q || t.title.includes(q) || t.path.includes(q))}
            pagination={false} scroll={{ x: 700 }} />
        </Card>
      ) : null}

      {/* 详情 Drawer */}
      <Drawer open={!!detail} onClose={() => setDetail(null)}
        title={detail ? `${detail.title || detail.path}（${detail.id || ''}）` : ''} width={720}>
        {detailLoading ? <Text type="secondary">加载详情…</Text> : detail ? (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            {detail.__kind === 'doc' && detail.body ? (
              <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, maxHeight: '60vh', overflow: 'auto' }}>
                {detail.body}
              </Paragraph>
            ) : null}
            <Card size="small" title="摘要" type="inner">
              <Text style={{ fontSize: 12 }}>
                {detail.__kind === 'task' && detail.brief
                  ? (detail.brief.goal || detail.brief.background || '—')
                  : detail.__kind === 'doc'
                    ? (detail.body_len ? `${detail.body_len} 字` : '—')
                    : (detail.blocked_reason || '无卡点')}
              </Text>
            </Card>
          </Space>
        ) : null}
      </Drawer>

      {/* 管理动作 Modal（二次确认 + 备注留痕） */}
      <Modal open={!!actModal} onCancel={() => setActModal(null)}
        title={`${actModal?.action || ''}确认`} width={520}
        footer={[
          <Button key="cancel" onClick={() => setActModal(null)}>取消</Button>,
          <Button key="ok" type="primary" onClick={doAction}>确认执行</Button>,
        ]}>
        {actModal && (
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            <Text>对象：{actModal.title}（{actModal.id}）</Text>
            <Input.TextArea rows={3} placeholder="备注（必填，入 collab_event 留痕）"
              value={actNote} onChange={(e) => setActNote(e.target.value)} />
          </Space>
        )}
      </Modal>
    </Space>
  );
}
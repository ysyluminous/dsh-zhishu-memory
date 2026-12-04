import { useState } from 'react';
import {
  Alert, Button, Card, Descriptions, Modal, Space, Table, Tag, Tooltip, Typography, message,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;

const STATUS_COLOR = { active: 'green', paused: 'orange', archived: 'default' };

export default function Flows() {
  const board = useLoad(api.collabFlowsBoard, []);
  const depsMap = useLoad(api.collabTaskDepsMap, {});
  const [detail, setDetail] = useState(null);
  const [runtime, setRuntime] = useState(null);   // 运行态（t-20261202-d1a8ef）
  const [editModal, setEditModal] = useState(null); // 增量编辑（节点/连线全量替换）
  const [editTitle, setEditTitle] = useState('');
  const [editDesc, setEditDesc] = useState('');

  const openRuntime = async (f) => {
    try {
      const r = await api.collabFlowRuntime({ flow_id: f.id });
      setRuntime(r);
    } catch { setRuntime(null); }
  };

  const doDuplicate = async (f) => {
    try {
      const r = await api.collabFlowDuplicate({ flow_id: f.id });
      message.success(`已复刻：${r.title}（${r.copied_nodes} 节点/${r.copied_edges} 边，独立副本）`);
      board.reload();
    } catch (e) { message.error(`复刻失败：${e.message || e}`); }
  };

  const openEdit = (f) => {
    setEditModal(f);
    setEditTitle(f.title || '');
    setEditDesc(f.description || '');
  };

  const saveEdit = async () => {
    const f = editModal;
    if (!f) return;
    // 增量维护：用详情里的 nodes/edges 全量替换
    const nodes = (f.nodes || []).map((n, i) => ({ ...n, seq: n.seq ?? i + 1 }));
    const edges = f.edges || [];
    try {
      const r = await api.collabFlowSaveEdit({ flow_id: f.id, nodes, edges, title: editTitle, description: editDesc });
      message.success('增量维护已保存');
      setEditModal(null);
      board.reload();
    } catch (e) { message.error(`保存失败：${e.message || e}`); }
  };

  // 节点就绪态（t-69d70a）：artifact/gate 绑 task-id 时继承 depends-on，
  // done 且前置全 done = 就绪；有阻塞前置 = 阻塞；未绑任务 = 不适用。
  const extractTask = (n) => {
    const text = `${n?.artifact || ''} ${n?.gate || ''}`;
    const m = String(text).match(/t-\d{8}-[0-9a-f]{6}/i);
    return m ? m[0] : '';
  };
  const nodeReady = (n) => {
    const tid = extractTask(n);
    if (!tid) return { tag: '未绑定任务', color: 'default', tid: '', blockers: [] };
    const blockers = depsMap.data?.blocked?.[tid] || [];
    const state = depsMap.data?.states?.[tid]?.state || 'unknown';
    if (blockers.length) return { tag: `被 ${blockers.join('、')} 阻塞`, color: 'orange', tid, blockers };
    return { tag: state === 'done' ? '就绪（已完成）' : '就绪（可派）', color: 'green', tid, blockers: [] };
  };

  const copyHandoff = async (f) => {
    const lines = [
      `# ${f.title}（接手说明）`,
      '',
      `> 流程 id：${f.id}｜状态：${f.status}｜绑定岗位：${f.owner_post || '未绑定'}`,
      `> 来源：${f.source_doc || '—'}`,
      '',
      '## 流程概述',
      f.description || '（无概述）',
      '',
      '## 节点要点',
      ...(f.nodes || []).map((n) =>
        `${n.seq}. ${n.title}｜执行者：${n.executor || '—'}｜门禁：${n.gate || '无'}｜` +
        `产物：${n.artifact || '—'}｜状态：${n.status}${n.source ? `｜出处：${n.source}` : ''}`),
      '',
      '## 流转边',
      ...(f.edges || []).map((e) =>
        `s${e.from_seq} --${e.relation}--> s${e.to_seq}${e.note ? `（${e.note}）` : ''}`),
      '',
      '## 依赖就绪态（depends-on，done 才解除）',
      ...Object.entries(depsMap.data?.blocked || {}).map(([tid, ups]) =>
        `- ${tid} 被 ${ups.join('、')} 阻塞（前置未 done）`),
      ...(Object.keys(depsMap.data?.blocked || {}).length ? [] : ['- 当前无阻塞依赖，全部可并行']),
      '',
      '## 接手须知',
      '- 按节点顺序走；门禁不满足时停下上报（写任务卡/请示），不要跳过。',
      '- 本地模型单槽、空闲才发；故障只写事故卡不重启。',
      '- 每条会话收工留 next_action + watcher。',
    ].join('\n');
    try {
      await navigator.clipboard.writeText(lines);
      message.success('接手说明已复制，可直接粘贴给新 AI 会话');
    } catch {
      message.info('剪贴板不可用，请在详情弹窗手动复制');
    }
    setDetail({ ...f, handoff: lines });
  };

  const cols = [
    { title: '流程', key: 'title', width: 240,
      render: (_, r) => (
        <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
          <Text strong style={{ fontSize: 13 }}>{r.title}</Text>
          <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text>
        </Space>) },
    { title: '状态', dataIndex: 'status', width: 84,
      render: (v) => <Tag color={STATUS_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '绑定岗位', dataIndex: 'owner_post', width: 90,
      render: (v) => v ? <Tag>{v}</Tag> : <Text type="secondary">—</Text> },
    { title: '节点', dataIndex: 'nodes', width: 80,
      render: (v) => <Tag color="processing">{(v || []).length}</Tag> },
    { title: '边', dataIndex: 'edges', width: 64,
      render: (v) => <Tag>{(v || []).length}</Tag> },
    { title: '来源', dataIndex: 'source_doc', width: 200,
      render: (v) => v ? <Text code style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text> },
    { title: '操作', key: 'act', width: 280,
      render: (_, r) => (
        <Space size={4}>
          <Button size="small" onClick={() => setDetail(r)}>详情</Button>
          <Button size="small" onClick={() => openRuntime(r)}>运行态</Button>
          <Button size="small" onClick={() => openEdit(r)}>增量编辑</Button>
          <Button size="small" type="primary" onClick={() => copyHandoff(r)}>复制接手说明</Button>
          <Button size="small" onClick={() => doDuplicate(r)}>复刻</Button>
        </Space>) },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon style={{ marginBottom: 0 }}
        message="流程：结构化入库（mem.flow_process/node/edge），节点带出处；岗位绑定默认流程。"
        description="点「详情」看节点序列+流转边+状态；「复制接手说明」生成流程概述+节点要点+接手须知，粘贴给新 AI 即可按流程走。" />
      {board.error && <Alert type="error" showIcon
        message={`流程读取失败：${String(board.error.message || board.error)}`} />}
      <Card size="small" title={`流程列表（${board.data?.flows?.length || 0} 个）`}>
        <Table size="small" rowKey="id" loading={board.loading}
          columns={cols} dataSource={board.data?.flows || []}
          pagination={false} scroll={{ x: 900 }} />
      </Card>

      <Modal open={!!detail} onCancel={() => setDetail(null)}
        title={`流程详情：${detail?.title || ''}`} width={900}
        footer={[
          <Button key="copy" type="primary" onClick={() => detail && copyHandoff(detail)}>复制接手说明</Button>,
          <Button key="close" onClick={() => setDetail(null)}>关闭</Button>,
        ]}>
        {detail && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="流程 id">{detail.id}</Descriptions.Item>
              <Descriptions.Item label="状态">{detail.status}</Descriptions.Item>
              <Descriptions.Item label="绑定岗位">{detail.owner_post || '—'}</Descriptions.Item>
              <Descriptions.Item label="节点数">{(detail.nodes || []).length}</Descriptions.Item>
              <Descriptions.Item label="边数">{(detail.edges || []).length}</Descriptions.Item>
              <Descriptions.Item label="来源">{detail.source_doc || '—'}</Descriptions.Item>
            </Descriptions>
            <Card size="small" title="流程概述" type="inner">
              <Paragraph style={{ margin: 0 }}>{detail.description || '（无）'}</Paragraph>
            </Card>
            <Card size="small" title="节点序列（含出处）" type="inner">
              <Table size="small" rowKey="seq" pagination={false}
                dataSource={detail.nodes || []}
                columns={[
                  { title: '#', dataIndex: 'seq', width: 44 },
                  { title: '步骤', dataIndex: 'title' },
                  { title: '执行者', dataIndex: 'executor', width: 130 },
                  { title: '门禁', dataIndex: 'gate', width: 130 },
                  { title: '产物', dataIndex: 'artifact', width: 150 },
                  { title: '绑定任务', key: 'bound', width: 140,
                    render: (_, n) => {
                      const r = nodeReady(n);
                      return r.tid
                        ? <Text code style={{ fontSize: 10 }}>{r.tid}</Text>
                        : <Text type="secondary" style={{ fontSize: 11 }}>继承流程节点</Text>;
                    } },
                  { title: '依赖就绪态', key: 'ready', width: 150,
                    render: (_, n) => {
                      const r = nodeReady(n);
                      return <Tooltip title={r.blockers.length ? `前置任务 ${r.blockers.join('、')} 未 done（depends-on）` : '依 depends-on 计算；无依赖边即可并行'}>
                        <Tag color={r.color}>{r.tag}</Tag>
                      </Tooltip>;
                    } },
                  { title: '状态', dataIndex: 'status', width: 80,
                    render: (v) => <Tag color={v === 'done' ? 'green' : v === 'active' ? 'blue' : 'default'}>{v}</Tag> },
                  { title: '出处', dataIndex: 'source', width: 200,
                    render: (v) => v ? <Text code style={{ fontSize: 10 }}>{v}</Text> : <Text type="secondary">—</Text> },
                ]} />
            </Card>
            <Card size="small" title="流转边" type="inner">
              <Space direction="vertical" size={2}>
                {(detail.edges || []).map((e) => (
                  <Text key={e.from_seq + '-' + e.to_seq} style={{ fontSize: 12 }}>
                    s{e.from_seq} --{e.relation}--> s{e.to_seq}{e.note ? `（${e.note}）` : ''}
                  </Text>))}
              </Space>
            </Card>
            <Card size="small" title="任务依赖就绪态（跨页：协作指挥台 task-deps）" type="inner">
              {Object.keys(depsMap.data?.blocked || {}).length === 0 ? (
                <Text type="secondary" style={{ fontSize: 12 }}>当前无阻塞依赖（全部可并行）</Text>
              ) : (
                <Space direction="vertical" size={4}>
                  {Object.entries(depsMap.data.blocked).map(([tid, ups]) => (
                    <div key={tid} style={{ fontSize: 12 }}>
                      <Text code>{tid}</Text>
                      <Text type="secondary"> 被 </Text>
                      {ups.map((u) => <Tag key={u} color="orange" style={{ fontSize: 11 }}>{u}</Tag>)}
                      <Text type="secondary"> 阻塞（前置未 done）</Text>
                    </div>
                  ))}
                </Space>
              )}
              <div style={{ marginTop: 6, fontSize: 11, color: '#888' }}>
                口径见 projects/task-dependency-spec-v1.md（t-7169f3）；节点 artifact/gate 写 task-id 即继承该任务的依赖状态。
              </div>
            </Card>
            {/* 运行态（t-20261202-d1a8ef）：数据来源 collab_task 状态分布 + task_run_log 执行事件 */}
            <Card size="small" title="运行态" type="inner"
              extra={<Button size="small" onClick={() => detail && openRuntime(detail)}>刷新</Button>}>
              {!runtime ? (
                <Text type="secondary" style={{ fontSize: 12 }}>点「刷新」加载运行态（来源：collab_task 状态分布 + task_run_log 执行事件）</Text>
              ) : (
                <Space direction="vertical" size={6} style={{ width: '100%' }}>
                  <Text type="secondary" style={{ fontSize: 11 }}>{runtime.source_note}</Text>
                  <div>
                    <Text strong style={{ fontSize: 12 }}>任务状态分布：</Text>
                    <Space size={4} style={{ marginTop: 4 }}>
                      {(runtime.state_dist || []).map((s) => (
                        <Tag key={s.state} color={s.state === 'claimed' || s.state === 'running' ? 'processing' : s.state === 'pending' ? 'default' : 'blue'}>
                          {s.state}: {s.n}
                        </Tag>))}
                      {!((runtime.state_dist || []).length) && <Text type="secondary">无进行中任务</Text>}
                    </Space>
                  </div>
                  <div>
                    <Text strong style={{ fontSize: 12 }}>最近执行事件（task_run_log）：</Text>
                    <Table size="small" rowKey="task_id" pagination={false}
                      dataSource={(runtime.recent_events || []).slice(0, 5)}
                      columns={[
                        { title: '任务', dataIndex: 'task_id', width: 150,
                          render: (v) => <Text code style={{ fontSize: 10 }}>{String(v).slice(0, 18)}</Text> },
                        { title: '事件', dataIndex: 'event', width: 90,
                          render: (v) => <Tag color={v === 'finish' ? 'green' : v === 'fail' || v === 'timeout' ? 'red' : 'blue'}>{v}</Tag> },
                        { title: 'AI', dataIndex: 'ai_id', width: 90 },
                        { title: '迁移', key: 'st', width: 130,
                          render: (_, r) => <Text style={{ fontSize: 11 }}>{r.state_before}→{r.state_after || '—'}</Text> },
                      ]} />
                  </div>
                </Space>
              )}
            </Card>
          </Space>)}
        </Modal>

      {/* 增量编辑 Modal（t-20261202-d1a8ef：增删改节点/连线，全量替换保存） */}
      <Modal open={!!editModal} onCancel={() => setEditModal(null)}
        title={`增量编辑：${editModal?.title || ''}`} width={860}
        footer={[
          <Button key="cancel" onClick={() => setEditModal(null)}>取消</Button>,
          <Button key="save" type="primary" onClick={saveEdit}>保存（全量替换节点/连线）</Button>,
        ]}>
        {editModal && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Alert type="info" showIcon style={{ marginBottom: 0 }}
              message="增量维护：节点/连线以全量替换方式保存（删旧插新），保存后自动刷新列表"
              description="建议先「详情」确认当前节点，再在此修改标题/描述/节点/连线后保存。" />
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="流程 id">{editModal.id}</Descriptions.Item>
              <Descriptions.Item label="节点数">{(editModal.nodes || []).length}</Descriptions.Item>
            </Descriptions>
            <Card size="small" title="标题/描述" type="inner">
              <Space direction="vertical" style={{ width: '100%' }}>
                <Input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                <Input.TextArea rows={2} value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
              </Space>
            </Card>
            <Card size="small" title={`节点（${(editModal.nodes || []).length}，全量替换）`} type="inner">
              <Table size="small" rowKey="seq" pagination={false}
                dataSource={editModal.nodes || []}
                columns={[
                  { title: '#', dataIndex: 'seq', width: 44 },
                  { title: '步骤', dataIndex: 'title' },
                  { title: '执行者', dataIndex: 'executor', width: 120 },
                  { title: '门禁', dataIndex: 'gate', width: 110 },
                  { title: '状态', dataIndex: 'status', width: 80,
                    render: (v) => <Tag color={v === 'done' ? 'green' : v === 'active' ? 'blue' : 'default'}>{v}</Tag> },
                ]} />
            </Card>
            <Card size="small" title={`连线（${(editModal.edges || []).length}）`} type="inner">
              <Space direction="vertical" size={2}>
                {(editModal.edges || []).map((e) => (
                  <Text key={e.from_seq + '-' + e.to_seq} style={{ fontSize: 12 }}>
                    s{e.from_seq} --{e.relation}--> s{e.to_seq}
                  </Text>))}
              </Space>
            </Card>
          </Space>
        )}
      </Modal>
    </Space>
  );
}
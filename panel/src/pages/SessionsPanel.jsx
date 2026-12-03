import { useState } from 'react';
import { Table, Input, Drawer, Tag, Space, Typography, Spin, Empty, Tooltip, Button } from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

// ── AI 台·多工具会话总览（t-20261202-2b36ec）────────────────────────────────
// 数据来源只两条既有链路，不新造采集：
//   ① /console/api/convs?group=1  → mem.conv 按 source 聚合（会话数/最近活动/模型样本）
//   ② /console/api/collab/roster  → mem.ai_roster（优缺点/场景/健康状态/当前任务）
// 状态与心跳为前端派生映射，无后端状态机改动：
//   进行中 ≤24h ｜ 待命 24h~7d ｜ 归档 >7d ｜ 失败=roster 健康异常 ｜ 已交接=roster 挂了当前协作任务
// 心跳停摆：最近活动超 24h 黄字「停摆 X 天」，超 7 天灰字，一眼可辨。

// 会话 source → ai_roster.id（备注/健康/当前任务取自名册；没配上的只出会话统计）。
// Strata 是 Paseo+pi 的本地模型底座，会话记在 pi/paseo 名下（名册 health_note 可见）。
const SOURCE_ROSTER = {
  workbuddy: 'workbuddy',
  dsh: 'catpaw',
  opencode: 'opencode',
  pi: 'paseo-pi',
  paseo: 'paseo-pi',
  trae: 'trae-cn',
  'claude-code': 'claude-code',
  qoder: 'qoder',
};

// source 的展示名（没列的原样显示）。
const TOOL_LABEL = {
  workbuddy: 'WorkBuddy',
  dsh: 'DSH',
  opencode: 'opencode',
  pi: 'pi · Paseo+pi（Strata 底座）',
  paseo: 'Paseo',
  trae: 'Trae',
  qoder: 'Qoder',
  'claude-code': 'Claude Code',
  'vscode-tasks': 'VSCode 任务',
  mausbot: 'MausBot',
  豆包: '豆包',
  'copilot-chat': 'Copilot Chat',
  codex: 'Codex',
  'gemini-cli': 'Gemini CLI',
  gate: '门控记录',
  probe: '探针',
  automation: '自动化',
  manual: '手动录入',
};

// 状态派生（按最近活动 epoch，秒）。
const H24 = 24 * 3600;
const D7 = 7 * 24 * 3600;
const STATUS = {
  live: { label: '进行中', color: '#35C08A' },
  standby: { label: '待命', color: '#4E9BE8' },
  archived: { label: '归档', color: '#7E8794' },
  failed: { label: '失败', color: '#E5484D' },
  handed: { label: '已交接', color: '#9B7BE8' },
};
const FAIL_STATES = new Set(['fail', 'failed', 'error', 'down', 'unhealthy']);

function statusOf(epoch, health, currentTaskId) {
  if (health && FAIL_STATES.has(String(health).toLowerCase())) return 'failed';
  if (currentTaskId) return 'handed';           // 名册挂了协作任务 = 交接在跑
  if (!epoch) return 'archived';
  const age = Date.now() / 1000 - epoch;
  if (age <= H24) return 'live';
  if (age <= D7) return 'standby';
  return 'archived';
}

function relTime(epoch) {
  if (!epoch) return '—';
  const diff = Math.max(0, Date.now() / 1000 - epoch);
  if (diff < 60) return '刚刚';
  if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
  if (diff < H24) return `${Math.floor(diff / 3600)} 小时前`;
  return `${Math.floor(diff / H24)} 天前`;
}

// 心跳渲染：≤1h 绿，≤24h 蓝，>24h 黄字带「停摆」，>7d 灰字。
function heartBeat(epoch) {
  if (!epoch) return <Text type="secondary">无记录</Text>;
  const age = Math.max(0, Date.now() / 1000 - epoch);
  const color = age <= 3600 ? '#35C08A' : age <= H24 ? '#4E9BE8' : age <= D7 ? '#E2A33C' : '#7E8794';
  const stale = age > H24 ? ` · 停摆 ${Math.floor(age / H24)} 天` : '';
  return (
    <span style={{ color, fontWeight: age > H24 ? 600 : 400, fontSize: 12 }}>
      {relTime(epoch)}{stale}
    </span>
  );
}

function statusTag(key) {
  const s = STATUS[key] || STATUS.archived;
  return <Tag style={{ fontSize: 11 }} color={key === 'live' ? 'green' : key === 'failed' ? 'red' : key === 'handed' ? 'purple' : key === 'standby' ? 'blue' : 'default'}>{s.label}</Tag>;
}

export default function SessionsPanel() {
  const [q, setQ] = useState('');
  const [source, setSource] = useState('');
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  const limit = 30;

  // 工具聚合 + 名册：两条既有接口，合并成一行一工具。
  const grouped = useLoad(() => api.convs({ group: 1 }), []);
  const roster = useLoad(() => api.collabRoster(), []);
  const rosterById = {};
  ((roster.data && roster.data.roster) || []).forEach((r) => {
    if (r && r.id) rosterById[r.id] = r;
  });
  // 名册健康心跳（ISO 串）→ epoch 秒，供停摆判断。
  const isoEpoch = (s) => {
    const t = s ? Date.parse(s) : NaN;
    return Number.isNaN(t) ? 0 : t / 1000;
  };

  const toolRows = (grouped.data?.rows || []).map((r) => {
    const rid = SOURCE_ROSTER[r.source];
    const rob = rid ? rosterById[rid] : null;
    // 心跳取会话最近活动与健康心跳的较新者。
    const hb = Math.max(r.last_epoch || 0, isoEpoch(rob?.last_health_at)) || r.last_epoch || null;
    return {
      key: r.source,
      source: r.source,
      count: r.count,
      model: r.model || rob?.model || '',
      status: statusOf(hb, rob?.health_status, rob?.current_task_id),
      hb,
      rob,
    };
  });

  const noteOf = (r) => {
    const rob = r.rob;
    if (!rob) return '（名册未建档，仅会话统计）';
    return [
      rob.current_task_id ? `当前任务：${rob.current_task_id}` : '',
      rob.pros ? `优点：${rob.pros}` : '',
      rob.cons ? `缺点：${rob.cons}` : '',
      rob.scenarios ? `适合场景：${rob.scenarios}` : '',
      rob.health_note ? `健康备注：${rob.health_note}` : '',
    ].filter(Boolean).join(' ｜ ');
  };

  // 明细列表（既有 convs 明细接口，搜索 + source 过滤都走服务端）。
  const detail = useLoad(() => api.convs({ q, source, limit, offset }), [q, source, offset]);
  const convMsgs = useLoad(() => (open ? api.conv(open) : Promise.resolve(null)), [open]);

  const toolCols = [
    { title: '工具', dataIndex: 'source', width: 190, ellipsis: true,
      render: (v) => <Text strong style={{ fontSize: 13 }}>{TOOL_LABEL[v] || v}</Text> },
    { title: '会话数', dataIndex: 'count', width: 80 },
    { title: '模型', dataIndex: 'model', width: 150, ellipsis: true,
      render: (v) => v || <Text type="secondary">待采集</Text> },
    { title: '状态', dataIndex: 'status', width: 90, render: (v) => statusTag(v) },
    { title: '心跳', dataIndex: 'hb', width: 170, render: (v) => heartBeat(v) },
    { title: '备注（优缺点 / 场景 / 当前任务）', ellipsis: true,
      render: (_, r) => (
        <Tooltip title={<span style={{ whiteSpace: 'pre-wrap' }}>{noteOf(r)}</span>}>
          <Text type="secondary" style={{ fontSize: 12 }}>{noteOf(r)}</Text>
        </Tooltip>
      ) },
  ];

  const detailCols = [
    { title: '会话', dataIndex: 'title', ellipsis: true, render: (v, r) => v || r.id },
    { title: '工具', dataIndex: 'source', width: 110,
      render: (v) => <Tag style={{ fontSize: 11 }}>{TOOL_LABEL[v] || v}</Tag> },
    { title: '模型', dataIndex: 'model', width: 140, ellipsis: true, render: (v) => v || '—' },
    { title: '条数', dataIndex: 'message_count', width: 70 },
    { key: 'status', title: '状态', dataIndex: 'updated_epoch', width: 80,
      render: (v) => statusTag(statusOf(v, '', '')) },
    { key: 'hb', title: '心跳', dataIndex: 'updated_epoch', width: 170, render: (v) => heartBeat(v) },
  ];

  if (grouped.error) return <Empty description={`会话聚合读取失败：${grouped.error.message || grouped.error}`} />;
  if (!grouped.data && grouped.loading) return <Spin />;

  const staleCount = toolRows.filter((r) => r.hb && Date.now() / 1000 - r.hb > H24).length;

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <Text strong style={{ fontSize: 14 }}>多工具会话总览</Text>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {toolRows.length} 个工具来源 · 停摆 {staleCount} 个 · 状态口径：进行中≤24h / 待命 24h~7d / 归档>7d / 失败=健康异常 / 已交接=已挂协作任务
        </Text>
        <Button size="small" style={{ marginLeft: 'auto' }} onClick={() => { grouped.reload(); roster.reload(); detail.reload(); }}>
          刷新
        </Button>
      </div>

      <Table
        size="small"
        rowKey="key"
        columns={toolCols}
        dataSource={toolRows}
        pagination={false}
        loading={grouped.loading || roster.loading}
      />

      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <Text strong style={{ fontSize: 13 }}>会话明细</Text>
        <Input.Search allowClear placeholder="搜 id 或标题" style={{ width: 240 }}
          onSearch={(v) => { setOffset(0); setQ(v); }} />
        <Input allowClear placeholder="按 source 过滤（如 opencode）" style={{ width: 200 }}
          value={source} onChange={(e) => { setOffset(0); setSource(e.target.value); }} />
        <Text type="secondary" style={{ fontSize: 12 }}>
          共 {detail.data?.total ?? '—'} 条 · 点行看正文
        </Text>
      </div>
      <Table
        size="small"
        rowKey="id"
        loading={detail.loading}
        columns={detailCols}
        dataSource={detail.data?.rows || []}
        onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: 'pointer' } })}
        pagination={{
          current: Math.floor(offset / limit) + 1,
          pageSize: limit,
          total: detail.data?.total || 0,
          showSizeChanger: false,
          onChange: (p) => setOffset((p - 1) * limit),
        }}
      />

      <Drawer width={860} open={!!open} onClose={() => setOpen(null)} title={open || ''} destroyOnClose>
        {convMsgs.loading && <Spin />}
        {convMsgs.error && <Empty description={String(convMsgs.error.message || convMsgs.error)} />}
        {convMsgs.data && (
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Text type="secondary">
              {convMsgs.data.returned} / {convMsgs.data.total} 条{convMsgs.data.truncated ? '（已截断）' : ''}
            </Text>
            {(convMsgs.data.messages || []).map((m, i) => (
              <div key={i} style={{
                borderLeft: `3px solid ${m.role === 'user' ? 'var(--ant-color-primary)' : 'var(--ant-color-border)'}`,
                paddingLeft: 8,
              }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  #{m.seq} {m.role} / {m.kind} · {m.created_at || ''}
                </Text>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{m.text}</div>
              </div>
            ))}
          </Space>
        )}
      </Drawer>
    </Space>
  );
}

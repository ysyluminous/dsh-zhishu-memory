import { useMemo, useState } from 'react';
import {
  Alert, Button, Drawer, Descriptions, Empty, Input, Modal,
  Segmented, Select, Space, Switch, Tag, Typography, message,
} from 'antd';
import { useLoad, api } from '../api';

const { Text, Paragraph, Title } = Typography;
const { TextArea } = Input;

// 看板面配色全部走 Ant Design 主题变量（2026-11-29 全站明暗切换）：
// 亮暗由 panel/src/theme.jsx 的 ConfigProvider(cssVar) 决定，这里不再自带一套深色常量，
// 也不在页面里套 darkAlgorithm——否则切到亮色时这一页还是黑的。
const BG = 'var(--ant-color-bg-layout)';
const CARD = 'var(--ant-color-bg-container)';
const SOFT = 'var(--ant-color-fill-quaternary)';
const LINE = 'var(--ant-color-border)';
const TEXT = 'var(--ant-color-text)';
const MUTED = 'var(--ant-color-text-secondary)';
// 四个状态色是分栏语义（绿=在跑、蓝=等你、黄=卡住、灰=完了），与亮暗主题无关，保留定色。
const DOT = {
  running: '#35C08A',
  waiting: '#4E9BE8',
  attention: '#E2A33C',
  done: '#7E8794',
  plan: '#7E8794',
};
const COLS = ['running', 'waiting', 'attention', 'done'];
const LABEL = { running: '运行中', waiting: '等你处理', attention: '需要关注', done: '完成' };
const BATCH_LABEL = {
  A: 'A 暴露面', B: 'B 发布链路', C: 'C 注入面', D: 'D 入口层',
  E: 'E 数据层', F: 'F 记忆本体', board: '看板自身',
};

const metaStyle = { fontSize: 12, color: MUTED };

export default function Tasks() {
  const [recentDone, setRecentDone] = useState(true);
  const { data, error, loading, reload } = useLoad(
    () => api.tasks({ recent_done_days: recentDone ? 7 : 0 }),
    [recentDone],
  );
  const [q, setQ] = useState('');
  const [batch, setBatch] = useState('');
  const [kind, setKind] = useState('all');
  const [drag, setDrag] = useState(null);
  const [over, setOver] = useState('');
  const [detail, setDetail] = useState(null);
  const [events, setEvents] = useState([]);
  const [planOpen, setPlanOpen] = useState(false);
  const [planForm, setPlanForm] = useState({ title: '', detail: '', wo: '', batch: '' });
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState(0);

  const rows = useMemo(() => {
    const all = data?.rows || [];
    const needle = q.trim().toLowerCase();
    return all.filter((r) => {
      if (batch && r.batch !== batch) return false;
      if (kind === 'plan' && r.kind !== 'plan') return false;
      if (kind === 'task' && r.kind !== 'task') return false;
      if (!needle) return true;
      return [r.title, r.detail, r.wo, r.blocked_reason]
        .join(' ').toLowerCase().includes(needle);
    });
  }, [data, q, batch, kind]);

  const byCol = useMemo(() => {
    const map = { running: [], waiting: [], attention: [], done: [] };
    (rows || []).forEach((r) => { if (map[r.col]) map[r.col].push(r); });
    return map;
  }, [rows]);
  const plans = useMemo(() => (rows || []).filter((r) => r.col === 'plan'), [rows]);

  // 写操作认登录会话（2026-11-29 用户定：登录了就代表有权限，页面不再要审核令牌）。
  const moveTo = async (card, col) => {
    setBusyId(card.id);
    try {
      await api.taskMove({ id: card.id, col, actor: 'page' });
      message.success(`「${card.title.slice(0, 20)}」→ ${LABEL[col] || col}`);
      setDetail(null);
      reload();
    } catch (e) {
      message.error(`移动失败：${e.message || e}`);
    } finally {
      setBusyId(0);
    }
  };

  const closeCard = async (card) => {
    setBusyId(card.id);
    try {
      await api.taskMove({ id: card.id, col: card.col, closed: true, note: '页面关闭', actor: 'page' });
      message.success('已关闭（卡片不删，留审计痕迹）');
      setDetail(null);
      reload();
    } catch (e) {
      message.error(`关闭失败：${e.message || e}`);
    } finally {
      setBusyId(0);
    }
  };

  const createPlan = async () => {
    if (!planForm.title.trim()) { message.warning('标题不能为空'); return; }
    setSaving(true);
    try {
      await api.taskCreate({ ...planForm, kind: 'plan', col: 'plan', owner: 'owner', actor: 'page' });
      message.success('计划已上看板');
      setPlanOpen(false);
      setPlanForm({ title: '', detail: '', wo: '', batch: '' });
      reload();
    } catch (e) {
      message.error(`新建失败：${e.message || e}`);
    } finally {
      setSaving(false);
    }
  };

  const openDetail = async (card) => {
    setDetail(card);
    setEvents([]);
    try {
      const r = await api.taskEvents(card.id);
      setEvents(r.rows || []);
    } catch { /* 留痕读不到不影响看卡片 */ }
  };

  if (error) return <Empty description={String(error.message || error)} />;

  const counts = data?.counts || {};

  const card = (r) => (
    <div
      key={r.card_key}
      draggable
      onDragStart={() => setDrag(r)}
      onDragEnd={() => { setDrag(null); setOver(''); }}
      onClick={() => openDetail(r)}
      style={{
        background: CARD, border: `1px solid ${LINE}`, borderLeft: `3px solid ${DOT[r.col] || DOT.done}`,
        borderRadius: 6, padding: '9px 11px', cursor: 'grab', opacity: r.closed ? 0.45 : 1,
      }}
    >
      <div style={{ fontSize: 13, color: TEXT, lineHeight: 1.45, fontWeight: 600 }}>
        {r.wo ? <span style={{ color: MUTED, fontWeight: 400 }}>{r.wo} · </span> : null}
        {r.title}
      </div>
      {r.detail ? (
        <div style={{ fontSize: 12, color: MUTED, marginTop: 5, lineHeight: 1.4 }}>
          {r.detail.length > 96 ? `${r.detail.slice(0, 96)}…` : r.detail}
        </div>
      ) : null}
      {r.blocked_reason ? (
        <div style={{ fontSize: 12, color: DOT.attention, marginTop: 5, lineHeight: 1.4 }}>
          卡点：{r.blocked_reason}
        </div>
      ) : null}
      <div style={{ ...metaStyle, marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {r.batch ? <span>{BATCH_LABEL[r.batch] || r.batch}</span> : null}
        {r.kind === 'plan' ? <span style={{ color: TEXT }}>计划</span> : null}
        {r.owner === 'owner' ? <span style={{ color: DOT.waiting }}>等你拍</span> : null}
        {r.col === 'done' && r.done_at ? <span>{r.done_at} 完成</span> : null}
        {r.closed ? <span style={{ color: DOT.done }}>已关闭</span> : null}
      </div>
    </div>
  );

  const column = (col) => (
    <div
      key={col}
      onDragOver={(e) => { e.preventDefault(); setOver(col); }}
      onDragLeave={() => setOver((v) => (v === col ? '' : v))}
      onDrop={(e) => {
        e.preventDefault();
        setOver('');
        const r = drag;
        setDrag(null);
        if (r && r.col !== col) moveTo(r, col);
      }}
      style={{
        background: SOFT, border: `1px solid ${over === col ? DOT[col] : LINE}`,
        borderRadius: 8, padding: 10, minHeight: 220, display: 'flex', flexDirection: 'column', gap: 8,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
        <span style={{ width: 8, height: 8, borderRadius: 4, background: DOT[col], display: 'inline-block' }} />
        <span style={{ fontSize: 15, color: TEXT, fontWeight: 600 }}>{LABEL[col]}</span>
        <span style={metaStyle}>{counts[col] || 0}</span>
      </div>
      {(byCol[col] || []).length === 0 ? (
        <div style={{ ...metaStyle, padding: '12px 2px' }}>
          {col === 'done' && recentDone ? '近 7 天没有完成的卡；关掉「近 7 天」看全部' : '这一栏是空的'}
        </div>
      ) : (byCol[col] || []).map(card)}
    </div>
  );

  return (
    <div style={{ background: BG, borderRadius: 8, padding: 16, minHeight: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <Title level={4} style={{ margin: 0, fontSize: 22 }}>任务看板</Title>
        <span style={metaStyle}>
          {data?.db || 'mem'} · 共 {data?.total ?? '—'} 张 · 等你处理 {counts.waiting || 0} · 需要关注 {counts.attention || 0}
        </span>
        <Space style={{ marginLeft: 'auto' }} size={8}>
          <Input.Search
            allowClear
            placeholder="搜标题 / 工单号 / 卡点"
            style={{ width: 210 }}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Select
            style={{ width: 130 }}
            value={batch}
            onChange={setBatch}
            options={[
              { value: '', label: '全部批次' },
              ...Object.entries(BATCH_LABEL).map(([value, label]) => ({ value, label })),
            ]}
          />
          <Segmented
            value={kind}
            onChange={setKind}
            options={[{ value: 'all', label: '全部' }, { value: 'task', label: '工单' }, { value: 'plan', label: '计划' }]}
          />
          <span style={metaStyle}>完成栏近 7 天</span>
          <Switch size="small" checked={recentDone} onChange={setRecentDone} />
          <Button size="small" onClick={reload} loading={loading}>刷新</Button>
          <Button size="small" type="primary" onClick={() => setPlanOpen(true)}>+ 计划</Button>
        </Space>
      </div>

      {plans.length > 0 && (
        <div
          onDragOver={(e) => { e.preventDefault(); setOver('plan'); }}
          onDragLeave={() => setOver('')}
          onDrop={(e) => {
            e.preventDefault();
            setOver('');
            const r = drag;
            setDrag(null);
            if (r && r.col !== 'plan') moveTo(r, 'plan');
          }}
          style={{
            marginTop: 12, border: `1px dashed ${over === 'plan' ? DOT.plan : LINE}`,
            borderRadius: 8, padding: 10, background: SOFT,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 8 }}>
            <span style={{ fontSize: 15, color: TEXT, fontWeight: 600 }}>计划</span>
            <span style={metaStyle}>你随时加的想法 · {plans.length} 张 · 拖到栏里就变成任务</span>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{plans.map(card)}</div>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 12, marginTop: 12 }}>
        {COLS.map(column)}
      </div>

      <div style={{ ...metaStyle, marginTop: 10 }}>
        拖动卡片即写回 mem.task_board；每次写都落 mem.task_event（谁动的、从哪栏到哪栏）。写操作认登录会话，没登录时写入会被拒。
      </div>

      <Modal
        title="新计划（记你的想法，不是工单）"
        open={planOpen}
        onCancel={() => setPlanOpen(false)}
        onOk={createPlan}
        okText="上看板"
        confirmLoading={saving}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Input
            placeholder="一句话标题"
            value={planForm.title}
            onChange={(e) => setPlanForm({ ...planForm, title: e.target.value })}
          />
          <TextArea
            placeholder="展开说：想达成什么、卡在哪"
            autoSize={{ minRows: 3, maxRows: 6 }}
            value={planForm.detail}
            onChange={(e) => setPlanForm({ ...planForm, detail: e.target.value })}
          />
          <Space size={8} wrap>
            <Input
              style={{ width: 110 }}
              placeholder="WO-A1"
              value={planForm.wo}
              onChange={(e) => setPlanForm({ ...planForm, wo: e.target.value })}
            />
            <Select
              style={{ width: 140 }}
              value={planForm.batch}
              onChange={(v) => setPlanForm({ ...planForm, batch: v })}
              options={[{ value: '', label: '不挂批次' }, ...Object.entries(BATCH_LABEL).map(([value, label]) => ({ value, label }))]}
            />
          </Space>
        </Space>
      </Modal>

      <Drawer
        width={720}
        open={!!detail}
        onClose={() => setDetail(null)}
        destroyOnClose
        title={detail ? `${detail.wo || detail.batch || '卡片'}｜${detail.title}` : ''}
      >
        {detail && (
          <Space direction="vertical" style={{ width: '100%' }} size={12}>
            <Descriptions
              size="small"
              column={2}
              items={[
                { key: 'col', label: '当前栏', children: <Tag color={DOT[detail.col]}>{LABEL[detail.col] || detail.col}</Tag> },
                { key: 'kind', label: '类型', children: detail.kind === 'plan' ? '计划' : '工单卡' },
                { key: 'batch', label: '批次', children: BATCH_LABEL[detail.batch] || '—' },
                { key: 'owner', label: '谁能推进', children: detail.owner === 'owner' ? '用户' : 'AI' },
                { key: 'src', label: '出处', children: <Text code style={{ fontSize: 12 }}>{detail.source || '—'}</Text> },
                { key: 'anchor', label: '锚点', children: <Text code style={{ fontSize: 12 }}>{detail.anchor || '—'}</Text> },
              ]}
            />
            <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>
              {detail.detail || '（无展开说明）'}
            </Paragraph>
            {detail.blocked_reason ? (
              <Alert type="warning" showIcon message="卡点" description={detail.blocked_reason} />
            ) : null}
            <Space size={6} wrap>
              {COLS.filter((c) => c !== detail.col).map((c) => (
                <Button key={c} size="small" loading={busyId === detail.id} onClick={() => moveTo(detail, c)}>
                  移到{LABEL[c]}
                </Button>
              ))}
              <Button size="small" danger loading={busyId === detail.id} onClick={() => closeCard(detail)}>关闭</Button>
            </Space>
            <div>
              <div style={{ ...metaStyle, marginBottom: 6 }}>操作留痕（mem.task_event，最近 {events.length} 条）</div>
              {events.length === 0 ? <div style={metaStyle}>还没有留痕记录</div> : null}
              {events.map((e) => (
                <div key={e.id} style={{ fontSize: 12, color: MUTED, lineHeight: 1.7 }}>
                  {e.created_at} · {e.action}
                  {e.from_col || e.to_col ? ` · ${LABEL[e.from_col] || e.from_col || '—'} → ${LABEL[e.to_col] || e.to_col || '—'}` : ''}
                  {e.actor ? ` · ${e.actor}` : ''}
                  {e.ok ? null : <span style={{ color: DOT.attention }}> · 被拒：{e.error}</span>}
                </div>
              ))}
            </div>
          </Space>
        )}
      </Drawer>
    </div>
  );
}

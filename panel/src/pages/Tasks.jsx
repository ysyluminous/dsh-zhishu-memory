import { useEffect, useMemo, useState } from 'react';
import {
  Alert, Button, Drawer, Descriptions, Empty, Input, Modal,
  Radio, Segmented, Select, Space, Switch, Tag, Typography, message,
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

// 请示卡详情（2026-11-29 用户定「放到看板等你处理，选 ABCD 或写批注，点确认就入库」）：
// 五段式整段摊在一张卡里（描述 / 选项+优缺点 / 客观推荐），选完或批注完点「确认入库」，
// 台账 mem.ask 落答复、卡片移「完成」并留痕，AI 侧用 ask_answers 接盘。
// 看板优先级档位（用户 2026-11-29 口径：紧急30 / 高20 / 中15 / 卡点11 / 阻塞11 / 低10）
const BANDS = [[30, '紧急'], [20, '高'], [15, '中'], [11, '卡点·阻塞'], [10, '低']];
const bandOf = (p) => {
  const n = Number(p) || 0;
  const hit = BANDS.find(([v]) => v === n);
  if (hit) return hit[1];
  if (n >= 30) return '紧急以上';
  if (n >= 20) return '高';
  if (n >= 15) return '中';
  if (n >= 11) return '卡点·阻塞';
  return '低';
};

function AskPanel({ ask, busy, onSubmit }) {
  const [key, setKey] = useState('');
  const [note, setNote] = useState('');
  const [win, setWin] = useState(null);
  const opts = ask.options || [];
  const answered = ask.status === 'answered';
  useEffect(() => {
    api.askWindow().then(setWin).catch(() => setWin(null));
  }, []);
  const windowLine = win
    ? ` · 现在 ${win.now_local}${win.in_window ? `（${win.window}时段内）` : `（非时段，下段 ${win.next_window} ${win.next_start}）`}`
    : '';

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <div style={{ ...metaStyle, fontSize: 12 }}>
        {bandOf(ask.priority)}（{ask.priority}）
        {ask.due_at ? ` · ${ask.overdue ? '已过' : '截止'} ${ask.due_at}` : ''}
        {windowLine}
      </div>
      <div>
        <div style={{ ...metaStyle, marginBottom: 4 }}>决策描述</div>
        <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>{ask.body}</Paragraph>
      </div>

      <div>
        <div style={{ ...metaStyle, marginBottom: 6 }}>
          决策选项 · 优缺点{answered ? '' : '（点一行就选中）'}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {opts.map((o) => {
            const on = key === o.key;
            return (
              <div
                key={o.key}
                onClick={() => { if (!answered) setKey(o.key); }}
                style={{
                  border: `1px solid ${on ? DOT.waiting : LINE}`, background: on ? SOFT : CARD,
                  borderRadius: 6, padding: '9px 11px', cursor: answered ? 'default' : 'pointer',
                }}
              >
                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                  <Radio checked={on} disabled={answered} />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: TEXT }}>{o.key}｜{o.label}</div>
                    {o.desc ? <div style={{ fontSize: 12, color: TEXT, marginTop: 4 }}>{o.desc}</div> : null}
                    <div style={{ fontSize: 12, color: MUTED, marginTop: 4, lineHeight: 1.6 }}>
                      <div>收益：{o.pros || '—'}</div>
                      <div>代价：{o.cons || '—'}</div>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div>
        <div style={{ ...metaStyle, marginBottom: 4 }}>客观推荐</div>
        <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>{ask.recommend}</Paragraph>
      </div>

      {answered ? (
        <Alert
          type="success"
          showIcon
          message={`已入库：选 ${ask.answer_key || '—'}${ask.answer_note ? ` · 批注「${ask.answer_note}」` : ''}`}
          description={`${ask.answered_by || ''} · ${ask.answered_at || ''} · AI 接盘后按这条执行`}
        />
      ) : (
        <>
          {ask.overdue ? (
            <Alert
              type="warning"
              showIcon
              message={`已过 ${ask.due_at} 没人拍板，AI 已转做不需决策的事`}
              description="选完点「确认入库」随时能拍；挂起不会替你做任何动作。"
            />
          ) : (
            <div style={metaStyle}>截止 {ask.due_at}：到点没回，这条自动挂起进「需要关注」。</div>
          )}
          <TextArea
            placeholder="批注（可只写批注不选选项，也可选完再补一句）"
            autoSize={{ minRows: 2, maxRows: 5 }}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <Space size={8} wrap>
            <Button
              type="primary"
              loading={busy}
              onClick={() => onSubmit(key, note.trim())}
            >
              确认入库{key ? `（选 ${key}）` : ''}
            </Button>
            <Button loading={busy} onClick={() => onSubmit('', note.trim())} disabled={!note.trim()}>
              只交批注
            </Button>
          </Space>
        </>
      )}
    </Space>
  );
}

// 2026-11-29 用户定：决策请示从聊天窗口搬进看板「等你处理」——
// 顶部五段式（标题/描述/选项+优缺点/推荐）+ 选 A/B/C/D + 批注 + 「确认入库」，
// 优先级档位（卡点11/阻塞11/紧急30/高20/中15/低10）与工作时段（上午9:00-11:30、
// 下午14:30-17:30、晚上19:00-22:00）由 app/work_window.py 统一口径，页面只展示。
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
  const [ask, setAsk] = useState(null);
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
      if (kind === 'ask' && r.kind !== 'ask') return false;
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
    setAsk(null);
    try {
      const r = await api.taskEvents(card.id);
      setEvents(r.rows || []);
    } catch { /* 留痕读不到不影响看卡片 */ }
    if (card.kind === 'ask') {
      try {
        const a = await api.askDetail({ card_id: card.id });
        setAsk(a.row);
      } catch (e) {
        message.warning(`请示正文读不到：${e.message || e}`);
      }
    }
  };

  const submitAsk = async (answerKey, note) => {
    if (!ask) return;
    if (!answerKey && !note) { message.warning('选一个选项，或写下批注'); return; }
    setBusyId(detail.id);
    try {
      const r = await api.askReply({ ask_key: ask.ask_key, answer_key: answerKey, answer_note: note });
      message.success(
        `已入库：${r.row?.answer_key ? `选 ${r.row.answer_key}` : '只交批注'} · 卡片移入「完成」 · AI 下一轮接盘`,
      );
      setDetail(null);
      setAsk(null);
      reload();
    } catch (e) {
      message.error(`入库失败：${e.message || e}`);
    } finally {
      setBusyId(0);
    }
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
        {r.kind === 'ask' ? <span style={{ color: DOT.waiting }}>请示</span> : null}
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
            options={[{ value: 'all', label: '全部' }, { value: 'task', label: '工单' }, { value: 'plan', label: '计划' }, { value: 'ask', label: '请示' }]}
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
                { key: 'kind', label: '类型', children: detail.kind === 'plan' ? '计划' : (detail.kind === 'ask' ? '决策请示' : '工单卡') },
                { key: 'batch', label: '批次', children: BATCH_LABEL[detail.batch] || '—' },
                { key: 'owner', label: '谁能推进', children: detail.owner === 'owner' ? '用户' : 'AI' },
                { key: 'src', label: '出处', children: <Text code style={{ fontSize: 12 }}>{detail.source || '—'}</Text> },
                { key: 'anchor', label: '锚点', children: <Text code style={{ fontSize: 12 }}>{detail.anchor || '—'}</Text> },
              ]}
            />
            {detail.kind === 'ask' ? (
              ask ? (
                <AskPanel ask={ask} busy={busyId === detail.id} onSubmit={submitAsk} />
              ) : (
                <div style={metaStyle}>请示正文加载中…（读不到就点「刷新」重试）</div>
              )
            ) : (
              <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>
                {detail.detail || '（无展开说明）'}
              </Paragraph>
            )}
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

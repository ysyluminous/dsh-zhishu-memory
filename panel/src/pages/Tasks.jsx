import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert, Button, Card, Descriptions, Drawer, Empty, Input, Modal, Pagination,
  Radio, Segmented, Select, Space, Spin, Switch, Tag, Typography, message,
} from 'antd';
import { useLoad, api } from '../api';
import SessionsPanel from './SessionsPanel';

const { Text, Paragraph, Title } = Typography;
const { TextArea } = Input;

// 验收标准兜底：旧数据/后端可能给字符串、对象或 null，统一成数组再渲染，
// 否则直接 .map 会白屏（2026-12-01 #tasks 决策面板报错修复）。
function asList(v) {
  if (Array.isArray(v)) return v.filter((x) => x != null && String(x).trim() !== '');
  if (v == null || v === '') return [];
  return [String(v)];
}

// 看板面配色全部走 Ant Design 主题变量（2026-11-29 全站明暗切换）。
const BG = 'var(--ant-color-bg-layout)';
const CARD = 'var(--ant-color-bg-container)';
const SOFT = 'var(--ant-color-fill-quaternary)';
const LINE = 'var(--ant-color-border)';
const TEXT = 'var(--ant-color-text)';
const MUTED = 'var(--ant-color-text-secondary)';
const PRI = 'var(--ant-color-primary)';
// 分栏语义色：绿=在跑、蓝=等人、黄=卡住、紫=待验收、灰=完了。
const DOT = {
  running: '#35C08A', waiting: '#4E9BE8', attention: '#E2A33C',
  review: '#9B7BE8', done: '#7E8794', plan: '#7E8794',
};
const LABEL = {
  running: '运行中', waiting: '等你处理', attention: '需要关注',
  review: '待验收', done: '完成', plan: '计划',
};
const BATCH_LABEL = {
  A: 'A 暴露面', B: 'B 发布链路', C: 'C 注入面', D: 'D 入口层',
  E: 'E 数据层', F: 'F 记忆本体', board: '看板自身',
};
const metaStyle = { fontSize: 12, color: MUTED };

// 一屏三列 + 每列最多 8 条：排序后分页，超出的翻页看，不再往下拖一大屏。
const PAGE_SIZE = 8;
const SORTS = {
  updated: { label: '最近更新', cmp: (a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')) },
  created: { label: '最新录入', cmp: (a, b) => Number(b.id || 0) - Number(a.id || 0) },
  title: { label: '按标题', cmp: (a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN') },
};
const sorted = (list, by) => [...(list || [])].sort((a, b) => (SORTS[by] || SORTS.updated).cmp(a, b));

// 后端把 jsonb 用 ::text 返回，可能是字符串也可能是对象，统一解析成对象。
const parseJSON = (v) => {
  if (!v) return null;
  if (typeof v === 'object') return v;
  try { return JSON.parse(v); } catch { return null; }
};

// ── 每列的业务状态 tab（真实数据：ask=answered/deferred/cancelled，验收=pass/reject，col=done/attention/closed）──
// 一条卡只落一个状态；默认第一项。列表接口不返回 ask.status，用 col + closed + 标记推断（新后端补 ask_status 后自动优先）。
const STATES = {
  idea:   [{ key: 'pending', label: '待拆' }, { key: 'answered', label: '已落地' }, { key: 'closed', label: '已关闭' }],
  decide: [{ key: 'pending', label: '待决策' }, { key: 'deferred', label: '已挂起' },
           { key: 'answered', label: '已完成' }, { key: 'cancelled', label: '已取消' }, { key: 'closed', label: '已关闭' }],
  accept: [{ key: 'pending', label: '待验收' }, { key: 'pass', label: '已通过' },
           { key: 'reject', label: '已打回' }, { key: 'closed', label: '已关闭' }],
  ai:     [{ key: 'pending', label: '进行中' }, { key: 'deferred', label: '需要关注' },
           { key: 'answered', label: '已完成' }, { key: 'closed', label: '已关闭' }],
};
function stateOf(r, section) {
  if (r.closed) return 'closed';
  const br = String(r.blocked_reason || '');
  const ar = parseJSON(r.accept_result);
  // 新后端若补了 ask_status / accept_verdict 就优先用真值
  if (r.ask_status === 'cancelled') return 'cancelled';
  if (r.ask_status === 'deferred' || r.gate === 'deferred') return 'deferred';
  if (r.ask_status === 'answered') return 'answered';
  if (r.accept_verdict || ar?.verdict) {
    const v = r.accept_verdict || ar.verdict;
    return v === 'pass' ? 'pass' : v === 'reject' ? 'reject' : 'pending';
  }
  if (section === 'accept') {
    if (br.includes('【验收通过】')) return 'pass';
    if (br.includes('【验收打回】')) return 'reject';
    return 'pending';
  }
  if (r.col === 'done') return 'answered';
  if (r.col === 'attention') return 'deferred';
  return 'pending';
}
const stateLabel = (section, key) =>
  (STATES[section] || STATES.ai).find((s) => s.key === key)?.label || key;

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

// ── 分视图：一条卡只进一个台，由 gate + kind + col 派生（底稿第六节分栏铁律）──
// 我的台＝人要动手的（思路/决策/验收）；AI 台＝AI 在跑的，人只看不动作。
// 兼容：运行容器还是 M1 前代码（没有 gate/col=review），验收卡用 blocked_reason 标记兜底；
// 新代码生效后 gate=accept / col=review 自动优先，两条路都合法。
const VERIFY_TAG = '【待验收】';
const isAccept = (r) => r.gate === 'accept' || r.col === 'review' || String(r.blocked_reason || '').includes(VERIFY_TAG);
function viewOf(r) {
  if (r.kind === 'plan') return 'me';                                  // 思路
  if (isAccept(r)) return 'me';                                        // 验收
  if (r.kind === 'ask' || r.gate === 'decide' || r.gate === 'approve' || r.col === 'waiting') return 'me'; // 决策
  return 'ai';                                                          // 其余 gate=none 的工单
}
function meSection(r) {
  if (r.kind === 'plan') return 'idea';
  if (isAccept(r)) return 'accept';
  return 'decide';
}

// 快速录入的三类落点，和 M1 写入侧铁律对齐（task 进 running/review 必须有验收标准）。
const QUICK = {
  idea: { label: '思路', help: '记想法，AI 下次接入时拆成方案', kind: 'plan', col: 'plan', gate: 'none', owner: 'owner' },
  todo: { label: '待办', help: '录了就进 AI 台运行中，晚上 AI 接走', kind: 'task', col: 'running', gate: 'none', owner: 'ai', criteria: ['交付时写清结果和改动点'] },
  decide: { label: '决策', help: '要你拍板的议题，AI 接盘时补五段式', kind: 'task', col: 'waiting', gate: 'decide', owner: 'owner' },
};

// 请示卡详情（保留既有五段式，不动存量）。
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
      <div style={metaStyle}>
        {bandOf(ask.priority)}（{ask.priority}）
        {ask.due_at ? ` · ${ask.overdue ? '已过' : '截止'} ${ask.due_at}` : ''}
        {windowLine}
      </div>
      <div>
        <div style={{ ...metaStyle, marginBottom: 4 }}>决策描述</div>
        <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>{ask.body}</Paragraph>
      </div>
      <div>
        <div style={{ ...metaStyle, marginBottom: 6 }}>决策选项 · 优缺点{answered ? '' : '（点一行就选中）'}</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {opts.map((o) => {
            const on = key === o.key;
            return (
              <div key={o.key} onClick={() => { if (!answered) setKey(o.key); }}
                style={{
                  border: `1px solid ${on ? DOT.waiting : LINE}`, background: on ? SOFT : CARD,
                  borderRadius: 6, padding: '9px 11px', cursor: answered ? 'default' : 'pointer',
                }}>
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
        <Alert type="success" showIcon
          message={`已入库：选 ${ask.answer_key || '—'}${ask.answer_note ? ` · 批注「${ask.answer_note}」` : ''}`}
          description={`${ask.answered_by || ''} · ${ask.answered_at || ''} · AI 接盘后按这条执行`} />
      ) : (
        <>
          {ask.overdue ? (
            <Alert type="warning" showIcon
              message={`已过 ${ask.due_at} 没人拍板，AI 已转做不需决策的事`}
              description="选完点「确认入库」随时能拍；挂起不会替你做任何动作。" />
          ) : (
            <div style={metaStyle}>截止 {ask.due_at}：到点没回，这条自动挂起进「需要关注」。</div>
          )}
          <TextArea placeholder="批注（可只写批注不选选项，也可选完再补一句）"
            autoSize={{ minRows: 2, maxRows: 5 }} value={note} onChange={(e) => setNote(e.target.value)} />
          <Space size={8} wrap>
            <Button type="primary" loading={busy} onClick={() => onSubmit(key, note.trim())}>
              确认入库{key ? `（选 ${key}）` : ''}
            </Button>
            <Button loading={busy} onClick={() => onSubmit('', note.trim())} disabled={!note.trim()}>只交批注</Button>
          </Space>
        </>
      )}
    </Space>
  );
}

// ── 任务树视图（t-20261202-4a7f66）：parent_card 逐层懒加载 + 面包屑 + 子树进度 + 阻塞标记 ──
// t-20261203-d39b62：加 export 供任务中心独立页复用，实现不重造
export function TaskTree() {
  const [roots, setRoots] = useState(null);
  const [expanded, setExpanded] = useState({});   // parent_id -> children[]
  const [crumb, setCrumb] = useState([]);          // 祖先链
  const [selected, setSelected] = useState(null);   // 当前节点
  const [loadingNode, setLoadingNode] = useState('');
  const [stateFilter, setStateFilter] = useState('');  // 状态筛选
  // 连点死循环防护（t-20261202-06da45）：已加载缓存（含无子节点）+ 在途去重
  const kidsCacheRef = useRef({});      // id -> children[]（折叠后仍留，再展开走缓存）
  const loadedRef = useRef(new Set());  // 已加载过的 id（含无子节点=叶子，短路后续点击）
  const loadingRef = useRef(new Set()); // 在途 id：连点第二击直接短路，不再发请求

  useEffect(() => {
    api.collabTasks({ limit: 100, parent_card: '', state: stateFilter, sort: 'roi' })
      .then((d) => setRoots(d?.tasks || [])).catch(() => setRoots([]));
  }, [stateFilter]);

  const loadChildren = async (parentId) => {
    if (loadedRef.current.has(parentId)) {
      return { kids: kidsCacheRef.current[parentId] || [], cached: true };
    }
    if (loadingRef.current.has(parentId)) return null;   // 在途：连点短路
    loadingRef.current.add(parentId);
    setLoadingNode(parentId);
    try {
      const d = await api.collabTasks({ limit: 100, parent_card: parentId, state: stateFilter, sort: 'roi' });
      const kids = d?.tasks || [];
      kidsCacheRef.current[parentId] = kids;
      loadedRef.current.add(parentId);
      return { kids, cached: false };
    } catch {
      kidsCacheRef.current[parentId] = [];
      loadedRef.current.add(parentId);
      return { kids: [], cached: false };
    } finally {
      loadingRef.current.delete(parentId);
      setLoadingNode('');
    }
  };

  const onToggle = async (node) => {
    const cur = expanded[node.id];
    if (cur !== undefined) {
      // 已加载态：有子级=折叠/展开；无子级（[]）=no-op，不发请求、不改路径
      if (cur.length > 0) {
        setExpanded((p) => { const c = { ...p }; delete c[node.id]; return c; });
      }
      return;
    }
    const res = await loadChildren(node.id);
    if (!res) return;   // 在途连点：本击不追加路径
    setExpanded((p) => ({ ...p, [node.id]: res.kids }));   // 展开/缓存再展开统一恢复
    if (res.kids.length > 0) {
      setSelected(node);
      setCrumb((c) => (c.some((n) => n.id === node.id) ? c : [...c, node]));
    }
    // 无子节点：只记 expanded=[]（后续点击 no-op），不选中、不开详情卡、不改路径
  };

  const onCrumb = (idx) => {
    setCrumb((c) => c.slice(0, idx + 1));
    setSelected(c[c.length - 1] || null);
  };

  // ── 领任务话术（t-20261202-c76d7d）──
  const [claimNode, setClaimNode] = useState(null);

  const onClaim = (node) => {
    setClaimNode(node);
  };

  const copyClaimScript = async () => {
    const n = claimNode;
    if (!n) return;
    const postName = n.want_post || n.post_name || '执行';
    const req = (n.brief?.do || ['执行任务卡交底'])[0] || n.requirement || '';
    const script = [
      '【角色前提】你将以「' + postName + '」身份执行本任务；开工前重开会话、拉取规则与记忆，确认 role 后再 claim。',
      '认领 ' + n.id + '：' + req,
      '交付物段以 cloud/owner/20261202-43feaef7.md 写回四件套为准（产出 doc+references 边／决策入 ask 台账／run_log≥3条）。',
    ].join('\n');
    try {
      await navigator.clipboard.writeText(script);
      message.success('领任务话术已复制，可直接粘贴给 AI');
    } catch {
      message.info('剪贴板不可用，请在弹窗手动复制');
    }
  };

  const STATE_COLOR = { pending: 'default', dispatched: 'blue', claimed: 'processing',
    running: 'processing', done: 'green', escalated: 'red' };
  const renderNode = (node, depth) => {
    const kids = expanded[node.id];
    const isGroup = node.kind === 'group';
    return (
      <div key={node.id}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0',
          paddingLeft: depth * 18, cursor: 'pointer' }}
          onClick={() => onToggle(node)}>
          <span style={{ fontSize: depth === 0 ? 14 : 12, fontWeight: depth === 0 ? 700 : 400 }}>
            {depth === 0 ? '📁 ' : '└ '}{node.title}
          </span>
          {isGroup && <Tag color="gold">分组</Tag>}
          <Tag color={STATE_COLOR[node.state] || 'default'} style={{ fontSize: 10 }}>{node.state}</Tag>
          {kids !== undefined && <Text type="secondary" style={{ fontSize: 11 }}>
            {kids.length ? `${kids.length} 子级` : '（无子级）'}
          </Text>}
          {node.roi_score > 0 && <Text type="secondary" style={{ fontSize: 10 }}>ROI {node.roi_score}</Text>}
          {!isGroup && (
            <Button size="small" type="link" style={{ fontSize: 11, padding: '0 4px' }}
              onClick={(e) => { e.stopPropagation(); onClaim(node); }}>领任务</Button>
          )}
        </div>
        {kids !== undefined && kids.length > 0 && (
          <div>{kids.sort((a, b) => (b.roi_score || 0) - (a.roi_score || 0)).map((c) => renderNode(c, depth + 1))}</div>
        )}
      </div>
    );
  };

  if (roots === null) return <Spin />;
  if (!roots.length) return <Empty description={stateFilter ? `无「${stateFilter}」状态任务` : '暂无根级任务（分组卡为根）'} />;

  const STATE_OPTIONS = [
    { value: '', label: '全部状态' },
    { value: 'pending', label: 'pending' },
    { value: 'dispatched', label: 'dispatched' },
    { value: 'claimed', label: 'claimed' },
    { value: 'running', label: 'running' },
    { value: 'done', label: 'done' },
    { value: 'escalated', label: 'escalated' },
  ];

  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      {/* 状态筛选 */}
      <Space size={8}>
        <Text type="secondary" style={{ fontSize: 12 }}>状态：</Text>
        <Select style={{ width: 140 }} value={stateFilter} onChange={setStateFilter}
          options={STATE_OPTIONS} />
        {stateFilter && <Text type="secondary" style={{ fontSize: 11 }}>
          （筛选后懒加载子级仍带 state 参数）
        </Text>}
      </Space>
      {/* 面包屑 */}
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
        <Text type="secondary" style={{ fontSize: 12 }}>路径：</Text>
        <a onClick={() => { setCrumb([]); setSelected(null); }}>根</a>
        {crumb.map((n, i) => (
          <span key={n.id} style={{ display: 'inline-flex', gap: 4 }}>
            <Text type="secondary">/</Text>
            <a onClick={() => onCrumb(i)}>{n.title?.slice(0, 12)}</a>
          </span>
        ))}
      </div>
      {/* 根节点列表（默认折叠，展开才拉子级） */}
      {roots.map((r) => renderNode(r, 0))}
      {loadingNode && <Text type="secondary">加载子级中…</Text>}
      {/* 选中节点详情 */}
      {selected && (
        <Card size="small" title={`${selected.title}（${selected.id}）`} type="inner">
          <Descriptions size="small" column={2}>
            <Descriptions.Item label="状态">{selected.state}</Descriptions.Item>
            <Descriptions.Item label="ROI">{selected.roi_score || '—'}</Descriptions.Item>
            <Descriptions.Item label="象限">{selected.quadrant || '—'}</Descriptions.Item>
            <Descriptions.Item label="分组">{selected.kind === 'group' ? '是' : '否'}</Descriptions.Item>
          </Descriptions>
        </Card>
      )}

      {/* 领任务话术 Modal */}
      <Modal open={!!claimNode} onCancel={() => setClaimNode(null)}
        title={`领任务：${claimNode?.title || ''}`} width={680}
        footer={[
          <Button key="copy" type="primary" onClick={copyClaimScript}>复制话术</Button>,
          <Button key="close" onClick={() => setClaimNode(null)}>关闭</Button>,
        ]}>
        {claimNode && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="任务 ID">{claimNode.id}</Descriptions.Item>
              <Descriptions.Item label="ROI">{claimNode.roi_score || '—'}</Descriptions.Item>
              <Descriptions.Item label="象限">{claimNode.quadrant || '—'}</Descriptions.Item>
              <Descriptions.Item label="状态">{claimNode.state}</Descriptions.Item>
            </Descriptions>
            <Card size="small" title="话术（复制后粘贴给 AI）" type="inner">
              <TextArea rows={6} readOnly style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }}
                value={claimNode ? [
                  '【角色前提】你将以「' + (claimNode.want_post || claimNode.post_name || '执行') + '」身份执行本任务；开工前重开会话、拉取规则与记忆，确认 role 后再 claim。',
                  '认领 ' + claimNode.id + '：' + ((claimNode.brief?.do || ['执行任务卡交底'])[0] || claimNode.requirement || ''),
                  '交付物段以 cloud/owner/20261202-43feaef7.md 写回四件套为准（产出 doc+references 边／决策入 ask 台账／run_log≥3条）。',
                ].join('\n') : ''} />
            </Card>
          </Space>
        )}
      </Modal>
    </Space>
  );
}

export default function Tasks() {
  const [recentDone, setRecentDone] = useState(true);
  const [quadrant, setQuadrant] = useState('');
  const [roiSort, setRoiSort] = useState(false);
  const { data, error, loading, reload } = useLoad(
    () => api.tasks({ recent_done_days: recentDone ? 7 : 0, quadrant, sort: roiSort ? 'roi' : 'order' }),
    [recentDone, quadrant, roiSort],
  );
  const [q, setQ] = useState('');
  const [batch, setBatch] = useState('');
  const [drag, setDrag] = useState(null);
  const [over, setOver] = useState('');
  const [detail, setDetail] = useState(null);
  const [events, setEvents] = useState([]);
  const [ask, setAsk] = useState(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState(0);

  // 三子页：读 hash（#tasks-me/ai/tree）同步视图，默认 me 保持现状
  const [view, setView] = useState(() => {
    try {
      const h = localStorage.getItem('zhishu.board.view');
      if (h === 'ai' || h === 'tree') return h;
    } catch { /* 隐私模式 */ }
    // 从 hash 读子页
    const raw = String(location.hash || '').replace(/^#\/?/, '');
    if (raw === 'tasks-ai') return 'ai';
    if (raw === 'tasks-tree') return 'tree';
    return 'me';
  });
  useEffect(() => {
    try { localStorage.setItem('zhishu.board.view', view); } catch { /* 隐私模式忽略 */ }
  }, [view]);

  // 5 秒自动刷新（t-20261202-fa8bf4）：切走页面/卸载时 clear，页面不可见暂停
  useEffect(() => {
    if (view !== 'me') return; // 仅主看板视图刷新（子页按需加载）
    const timer = setInterval(() => {
      if (document.hidden) return;          // 页面不可见暂停，省资源
      reload();                              // in-flight 锁在 useLoad 内
    }, 5000);
    return () => clearInterval(timer);       // 切走页面/卸载即停
  }, [view, reload]);
  // 同步 hash 供父菜单高亮
  useEffect(() => {
    const want = `#tasks-${view}`;
    if (location.hash !== want && !location.hash.startsWith('#tasks')) {
      history.replaceState(null, '', want);
    }
  }, [view]);
  // 菜单点击子页 → hashchange → 同步视图
  useEffect(() => {
    const onHash = () => {
      const raw = String(location.hash || '').replace(/^#\/?/, '');
      if (raw === 'tasks-ai' && view !== 'ai') setView('ai');
      else if (raw === 'tasks-tree' && view !== 'tree') setView('tree');
      else if (raw === 'tasks' || raw === '') setView('me');
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [view]);
  useEffect(() => {
    const onKey = (e) => {
      if (e.target && ['INPUT', 'TEXTAREA'].includes(e.target.tagName)) return;
      if (e.key === '1') setView('me');
      if (e.key === '2') setView('ai');
      if (e.key === '3') setView('tree');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // 每列独立页码 + 业务状态（列 key 稳定：视图+栏位）
  const [pages, setPages] = useState({});
  const [statuses, setStatuses] = useState({});
  const statusOf = (key, section) => statuses[key] || STATES[section][0].key;
  const setStatus = (key, val) => {
    setStatuses((v) => ({ ...v, [key]: val }));
    setPages((v) => ({ ...v, [key]: 1 })); // 切状态回第一页
  };
  const [sortBy, setSortBy] = useState(() => {
    try { return localStorage.getItem('zhishu.board.sort') || 'updated'; } catch { return 'updated'; }
  });
  useEffect(() => {
    try { localStorage.setItem('zhishu.board.sort', sortBy); } catch { /* 忽略 */ }
    setPages({}); // 换排序回到第一页，避免停在第 N 页看到空列
  }, [sortBy]);

  // 快速录入（t-20261202-001876：默认不再展开，改为「新增」按钮 + 模态框）
  const [quick, setQuick] = useState('idea');
  const [quickTitle, setQuickTitle] = useState('');
  const [quickContent, setQuickContent] = useState('');
  const [addOpen, setAddOpen] = useState(false);
  const [acceptOpen, setAcceptOpen] = useState(false);
  const [acceptForm, setAcceptForm] = useState({ title: '', criteria: '' });
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectNote, setRejectNote] = useState('');
  const [rejectCard, setRejectCard] = useState(null);

  const rows = useMemo(() => {
    const all = data?.rows || [];
    const needle = q.trim().toLowerCase();
    return all.filter((r) => {
      if (batch && r.batch !== batch) return false;
      if (!needle) return true;
      return [r.title, r.detail, r.wo, r.blocked_reason, r.accept_result]
        .join(' ').toLowerCase().includes(needle);
    });
  }, [data, q, batch]);

  const groups = useMemo(() => {
    const g = {
      me: { idea: [], decide: [], accept: [] },
      ai: { running: [], attention: [], done: [] },
    };
    (rows || []).forEach((r) => {
      if (viewOf(r) === 'me') g.me[meSection(r)].push(r);
      else if (g.ai[r.col]) g.ai[r.col].push(r);
    });
    return g;
  }, [rows]);
  const counts = data?.counts || {};

  // ── 写操作 ──────────────────────────────────────────────────────────────
  const moveTo = async (card, col, extra) => {
    setBusyId(card.id);
    try {
      await api.taskMove({ id: card.id, col, actor: 'page', ...(extra || {}) });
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

  // 顶部一键录入：思路 / 待办 / 决策
  const quickAdd = async () => {
    const title = quickTitle.trim();
    const content = quickContent.trim();
    if (!title) { message.warning('先写一句话标题'); return; }
    const cfg = QUICK[quick];
    setSaving(true);
    try {
      const payload = {
        title, detail: content, kind: cfg.kind, col: cfg.col, gate: cfg.gate, owner: cfg.owner,
        source: 'page-quick', actor: 'page',
      };
      if (cfg.criteria) payload.accept_criteria = cfg.criteria;
      await api.taskCreate(payload);
      message.success(cfg.help);
      setAddOpen(false);
      setQuickTitle('');
      setQuickContent('');
      // 录思路留在我的台；录待办/决策切到对应视图 immediate 可见
      if (quick === 'todo') setView('ai');
      if (quick === 'idea' || quick === 'decide') setView('me');
      reload();
    } catch (e) {
      message.error(`录入失败：${e.message || e}`);
    } finally {
      setSaving(false);
    }
  };

  // 验收：加一条待验收卡（gate=accept，带标准）
  const createAccept = async () => {
    const title = acceptForm.title.trim();
    if (!title) { message.warning('写清要验收什么'); return; }
    const criteria = acceptForm.criteria.split('\n').map((s) => s.trim()).filter(Boolean);
    setSaving(true);
    try {
      await api.taskCreate({
        // col=waiting + 【待验收】标记：旧后端也能建；gate/accept_criteria 给新后端用。
        title, kind: 'task', col: 'waiting', gate: 'accept', owner: 'owner',
        blocked_reason: VERIFY_TAG + (criteria.length ? criteria.join('；') : '按需求逐项确认'),
        accept_criteria: criteria.length ? criteria : ['按需求逐项确认'],
        source: 'page', actor: 'page',
      });
      message.success('已进「待验收」');
      setAcceptOpen(false);
      setAcceptForm({ title: '', criteria: '' });
      reload();
    } catch (e) {
      message.error(`新建失败：${e.message || e}`);
    } finally {
      setSaving(false);
    }
  };

  // 验收通过 / 打回：走 move + accept_result（新后端）+ blocked_reason 标记（旧后端可见）
  const acceptPass = (card) => moveTo(card, 'done', {
    note: '验收通过', accept_result: { verdict: 'pass', note: '' },
    blocked_reason: '【验收通过】',
  });
  const acceptRejectOpen = (card) => { setRejectCard(card); setRejectNote(''); setRejectOpen(true); };
  const acceptReject = async () => {
    if (!rejectNote.trim()) { message.warning('打回必须写一句原因'); return; }
    setBusyId(rejectCard.id);
    try {
      await api.taskMove({
        id: rejectCard.id, col: 'attention', actor: 'page',
        note: '验收打回', accept_result: { verdict: 'reject', note: rejectNote.trim() },
        blocked_reason: `【验收打回】${rejectNote.trim()}`,
      });
      message.success('已打回「需要关注」，AI 会按原因返工');
      setRejectOpen(false); setRejectCard(null); setDetail(null); reload();
    } catch (e) {
      message.error(`打回失败：${e.message || e}`);
    } finally {
      setBusyId(0);
    }
  };

  const openDetail = async (card) => {
    setDetail(card); setEvents([]); setAsk(null);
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
      if (answerKey) {
        const r = await api.askReply({ ask_key: ask.ask_key, answer_key: answerKey, answer_note: note });
        message.success(`已入库：选 ${r.row?.answer_key || answerKey} · 卡片移入「完成」 · AI 下一轮接盘`);
        setDetail(null); setAsk(null); reload();
      } else {
        // 只交批注（2026-12-01 修复死按钮）：不拍板、请示保持待决策。
        // 优先走 asks/reply（后端升级后批注进 mem.ask 批注区）；
        // 老后端硬拒空 answer_key（「answer_key 必填」），此时退回卡片留痕，同样入库可查。
        try {
          await api.askReply({ ask_key: ask.ask_key, answer_key: '', answer_note: note });
          message.success('批注已入库（请示批注区）· 请示保持待决策');
        } catch {
          await api.taskMove({ id: detail.id, col: detail.col || 'waiting', order_idx: detail.order_idx || 0, note });
          message.success('批注已入库（卡片操作留痕）· 请示保持待决策');
        }
        setDetail(null); setAsk(null); reload();
      }
    } catch (e) {
      message.error(`入库失败：${e.message || e}`);
    } finally {
      setBusyId(0);
    }
  };

  if (error) return <Empty description={String(error.message || error)} />;

  // 卡片渲染：按所在栏展示徽标；验收段额外给通过/打回按钮。
  const card = (r, section) => (
    <div key={r.card_key} draggable
      onDragStart={() => setDrag(r)} onDragEnd={() => { setDrag(null); setOver(''); }}
      onClick={() => openDetail(r)}
      style={{
        background: CARD, border: `1px solid ${LINE}`, borderLeft: `3px solid ${DOT[r.col] || DOT.done}`,
        borderRadius: 6, padding: '9px 11px', cursor: 'grab', opacity: r.closed ? 0.45 : 1,
      }}>
      <div style={{ fontSize: 13, color: TEXT, lineHeight: 1.45, fontWeight: 600 }}>
        {r.wo ? <span style={{ color: MUTED, fontWeight: 400 }}>{r.wo} · </span> : null}{r.title}
      </div>
      {r.detail ? (
        <div style={{ fontSize: 12, color: MUTED, marginTop: 5, lineHeight: 1.4 }}>
          {r.detail.length > 96 ? `${r.detail.slice(0, 96)}…` : r.detail}
        </div>
      ) : null}
      {r.blocked_reason ? (
        <div style={{ fontSize: 12, color: DOT.attention, marginTop: 5, lineHeight: 1.4 }}>卡点：{r.blocked_reason}</div>
      ) : null}
      {parseJSON(r.accept_result) ? (
        <div style={{ fontSize: 12, marginTop: 5, color: parseJSON(r.accept_result).verdict === 'pass' ? DOT.running : DOT.attention }}>
          验收{parseJSON(r.accept_result).verdict === 'pass' ? '通过' : '打回'}{parseJSON(r.accept_result).note ? `：${parseJSON(r.accept_result).note}` : ''}
        </div>
      ) : null}
      <div style={{ ...metaStyle, marginTop: 6, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {r.quadrant ? (
          <span style={{ color: r.quadrant === 'Q1' ? DOT.running : r.quadrant === 'Q2' ? '#4E9BE8' : r.quadrant === 'Q3' ? DOT.attention : MUTED, fontWeight: 600 }}>
            {r.quadrant}{r.roi_score ? ` · ROI ${r.roi_score}` : ''}
          </span>
        ) : null}
        {r.batch ? <span>{BATCH_LABEL[r.batch] || r.batch}</span> : null}
        {r.kind === 'plan' ? <span style={{ color: TEXT }}>思路</span> : null}
        {r.kind === 'ask' ? <span style={{ color: DOT.waiting }}>请示</span> : null}
        {r.gate && r.gate !== 'none' ? <span style={{ color: DOT.review }}>{{ decide: '待拍板', approve: '待授权', accept: '待验收', info: '知会' }[r.gate] || r.gate}</span> : null}
        {r.owner === 'owner' ? <span style={{ color: DOT.waiting }}>归你</span> : null}
        {r.col === 'done' && r.done_at ? <span>{r.done_at} 完成</span> : null}
        {r.closed ? <span style={{ color: DOT.done }}>已关闭</span> : null}
      </div>
      {section === 'accept' && !r.closed ? (
        <Space size={6} style={{ marginTop: 8 }} onClick={(e) => e.stopPropagation()}>
          <Button size="small" type="primary" loading={busyId === r.id} onClick={() => acceptPass(r)}>通过</Button>
          <Button size="small" danger loading={busyId === r.id} onClick={() => acceptRejectOpen(r)}>打回</Button>
        </Space>
      ) : null}
    </div>
  );

  // 每列排序 + 分页：一屏只放 8 条，超出翻页。
  const pageInfo = (key, list) => {
    const ordered = roiSort ? list : sorted(list, sortBy);
    const total = ordered.length;
    const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
    const page = Math.min(pages[key] || 1, pageCount);
    return { ordered, total, pageCount, page, slice: ordered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE) };
  };
  const pager = (key, info, compact) => info.total <= PAGE_SIZE ? null : (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, marginTop: 8 }}>
      <Pagination size="small" simple current={info.page} total={info.total} pageSize={PAGE_SIZE}
        onChange={(p) => setPages((v) => ({ ...v, [key]: p }))} />
      {!compact ? <span style={metaStyle}>{info.page}/{info.pageCount} 页</span> : null}
    </div>
  );

  // 业务状态 tab：按该列真实状态列出，每个带数量；默认第一个（待决策/待拆/待验收/进行中）。
  const statusSwitch = (key, section, list) => {
    const cur = statusOf(key, section);
    return (
      <div style={{ display: 'flex', gap: 3, flexWrap: 'wrap', marginLeft: 'auto' }}>
        {STATES[section].map((s) => {
          const n = list.filter((r) => stateOf(r, section) === s.key).length;
          const on = cur === s.key;
          return (
            <button key={s.key} type="button" onClick={() => setStatus(key, s.key)}
              style={{
                border: `1px solid ${on ? PRI : LINE}`, borderRadius: 12,
                background: on ? PRI : 'transparent', color: on ? '#fff' : MUTED,
                fontSize: 11, padding: '2px 9px', cursor: 'pointer', lineHeight: 1.6,
              }}>
              {s.label} {n}
            </button>
          );
        })}
      </div>
    );
  };

  // 通用列：按业务状态过滤 + 排序 + 分页；非 pending 状态不接受拖放。
  const column = (col, list, section, title) => {
    const key = `${view}:${col}`;
    const st = statusOf(key, section);
    const shown = list.filter((r) => stateOf(r, section) === st);
    const info = pageInfo(`${key}:${st}`, shown);
    const frozen = st !== STATES[section][0].key;
    return (
      <div key={col}
        onDragOver={(e) => { e.preventDefault(); if (!frozen) setOver(col); }}
        onDragLeave={() => setOver((v) => (v === col ? '' : v))}
        onDrop={(e) => {
          e.preventDefault(); setOver('');
          if (frozen) return;
          const r = drag; setDrag(null);
          if (r && r.col !== col) moveTo(r, col);
        }}
        style={{
          background: SOFT, border: `1px solid ${over === col ? DOT[col] : LINE}`,
          borderRadius: 8, padding: 10, display: 'flex', flexDirection: 'column', gap: 8,
          minHeight: 220, minWidth: 0,
        }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <span style={{ width: 8, height: 8, borderRadius: 4, background: DOT[col], display: 'inline-block' }} />
          <span style={{ fontSize: 15, color: TEXT, fontWeight: 600 }}>{title || LABEL[col]}</span>
          <span style={metaStyle}>{info.total}{info.total > PAGE_SIZE ? ` · 第${info.page}/${info.pageCount}页` : ''}</span>
          {col === 'review' && !frozen ? (
            <Button size="small" onClick={() => setAcceptOpen(true)}>+ 加待验收</Button>
          ) : null}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          {statusSwitch(key, section, list)}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, flex: 1, minHeight: 0 }}>
          {info.total === 0 ? (
            <div style={{ ...metaStyle, padding: '12px 2px' }}>
              {st === 'closed' ? '没有已关闭的卡' : `${stateLabel(section, st)}：空`}
            </div>
          ) : info.slice.map((r) => card(r, section))}
        </div>
        {pager(`${key}:${st}`, info, true)}
      </div>
    );
  };

  // 思路列：不接拖放（plan 不是看板栏位），同样业务状态 tab + 排序 + 分页。
  const ideaColumn = () => {
    const key = `${view}:plan`;
    const st = statusOf(key, 'idea');
    const shown = groups.me.idea.filter((r) => stateOf(r, 'idea') === st);
    const info = pageInfo(`${key}:${st}`, shown);
    return (
      <div style={{
        background: SOFT, border: `1px solid ${LINE}`, borderRadius: 8, padding: 10,
        display: 'flex', flexDirection: 'column', gap: 8, minHeight: 220, minWidth: 0,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          <span style={{ width: 8, height: 8, borderRadius: 4, background: DOT.plan, display: 'inline-block' }} />
          <span style={metaStyle}>{info.total}{info.total > PAGE_SIZE ? ` · 第${info.page}/${info.pageCount}页` : ''}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
          {statusSwitch(key, 'idea', groups.me.idea)}
        </div>
        {info.total === 0 ? (
          <div style={{ ...metaStyle, padding: '12px 2px' }}>
            {st === 'pending' ? '还没记思路。用右上「+ 新增」写一句。' : `${stateLabel('idea', st)}：空`}
          </div>
        ) : info.slice.map((r) => card(r, 'idea'))}
        {pager(`${key}:${st}`, info, true)}
      </div>
    );
  };

  const sectionTitle = (text, note, extra) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, margin: '2px 0 8px' }}>
      <Title level={5} style={{ margin: 0, fontSize: 16 }}>{text}</Title>
      <span style={metaStyle}>{note}</span>
      {extra ? <span style={{ marginLeft: 'auto' }}>{extra}</span> : null}
    </div>
  );

  const aiAttentionCards = groups.ai.attention.filter((r) => !r.closed);
  const openCount = (list) => list.filter((r) => !r.closed).length;
  const meOpen = openCount(groups.me.idea) + openCount(groups.me.decide) + openCount(groups.me.accept);
  const aiOpen = openCount(groups.ai.running) + openCount(groups.ai.attention) + openCount(groups.ai.done);

  return (
    <div style={{ background: BG, borderRadius: 8, padding: 16, minHeight: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <Title level={4} style={{ margin: 0, fontSize: 22 }}>任务看板</Title>
        <Segmented
          value={view} onChange={setView}
          options={[
            { value: 'me', label: `我的台 ${meOpen}` },
            { value: 'ai', label: `AI 台 ${aiOpen}` },
            { value: 'tree', label: '任务树' },
          ]}
        />
        <span style={metaStyle}>{data?.db || 'mem'} · 共 {data?.total ?? '—'} 张 · 快捷键 1 我的台 / 2 AI 台 / 3 任务树</span>
        <Space style={{ marginLeft: 'auto' }} size={8}>
          <Input.Search allowClear placeholder="搜标题 / 工单 / 卡点" style={{ width: 190 }}
            value={q} onChange={(e) => setQ(e.target.value)} />
          <Select style={{ width: 120 }} value={batch} onChange={setBatch}
            options={[{ value: '', label: '全部批次' }, ...Object.entries(BATCH_LABEL).map(([value, label]) => ({ value, label }))]} />
          <Select style={{ width: 112 }} value={sortBy} onChange={setSortBy}
            options={Object.entries(SORTS).map(([value, s]) => ({ value, label: s.label }))} />
          <span style={metaStyle}>每页 {PAGE_SIZE} 条</span>
          <span style={metaStyle}>完成栏近 7 天</span>
          <Switch size="small" checked={recentDone} onChange={setRecentDone} />
          <Button size="small" onClick={reload} loading={loading}>刷新</Button>
          <Button size="small" type="primary" onClick={() => setAddOpen(true)}>+ 新增</Button>
        </Space>
      </div>

      {/* 四象限筛选（t-20261202-859e8b）：口径 cloud/owner/roi-model-20261202.md */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', margin: '8px 0 10px' }}>
        <span style={metaStyle}>象限：</span>
        {[['', '全部'], ['Q1', 'Q1 重要紧急'], ['Q2', 'Q2 重要不紧急'],
          ['Q3', 'Q3 紧急不重要'], ['Q4', 'Q4 不紧急不重要']].map(([val, label]) => {
          const n = (data?.rows || []).filter((r) => r.quadrant === val).length;
          return (
            <button key={val} type="button" onClick={() => setQuadrant(val)}
              style={{
                border: `1px solid ${quadrant === val ? PRI : LINE}`, borderRadius: 12,
                background: quadrant === val ? PRI : 'transparent', color: quadrant === val ? '#fff' : MUTED,
                fontSize: 12, padding: '3px 12px', cursor: 'pointer', lineHeight: 1.6,
              }}>
              {label}{n > 0 ? ` ${n}` : ''}
            </button>);
        })}
        {roiSort ? <span style={metaStyle}>（ROI 降序：重要紧急在最前）</span> : null}
      </div>

      {view === 'tree' && <TaskTree />}

      {/* 快速录入已改为「新增」按钮 + 模态框（t-20261202-001876）：打开看板不再默认展开录入区 */}

      {/* 我的台：一屏三列 思路 / 决策 / 验收，每列最多 8 条 */}
      {view === 'me' && (
        <>
          {aiAttentionCards.length > 0 && (
            <Alert type="info" showIcon style={{ marginTop: 12 }}
              message={`需要关注 ${aiAttentionCards.length} 条 · 最老 ${Math.max(...aiAttentionCards.map((r) => r.age_h || 0)).toFixed(1)}h`}
              description="超时挂起的卡在这里汇总（详情在 AI 台）。" />
          )}
          <div style={{
            marginTop: 12, display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
            gap: 12, alignItems: 'start',
          }}>
            <section>
              <div style={{ marginBottom: 8 }}>{sectionTitle('思路', `${groups.me.idea.length} 条 · 你的想法与方向，AI 拆成方案`, null)}</div>
              {ideaColumn()}
            </section>
            {column('waiting', groups.me.decide, 'decide', '决策 · 等你拍板')}
            {column('review', groups.me.accept, 'accept', '验收 · 通过或打回')}
          </div>
        </>
      )}

      {/* AI 台：运行中 / 需要关注 / 已完成（人只看不动作） */}
      {view === 'ai' && (
        <div style={{ marginTop: 16 }}>
          {sectionTitle('AI 正在做什么 / 做完了什么', `运行中 ${groups.ai.running.length} · 需要关注 ${groups.ai.attention.length} · 已完成 ${groups.ai.done.length}`, null)}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 12, alignItems: 'start' }}>
            {column('running', groups.ai.running, 'ai')}
            {column('attention', groups.ai.attention, 'ai')}
            {column('done', groups.ai.done, 'ai')}
          </div>
          <div style={{ ...metaStyle, marginTop: 10 }}>
            这一栏的卡归 AI 推进，你在这里只看不拍板。拖动只改栏位，每次写都留痕到 mem.task_event。
          </div>
          {/* 多工具会话总览（t-20261202-2b36ec）：mem.conv 聚合 + ai_roster 名册，只读既有数据 */}
          <div style={{
            marginTop: 16, background: CARD, border: `1px solid ${LINE}`,
            borderRadius: 8, padding: 14,
          }}>
            <SessionsPanel />
          </div>
        </div>
      )}

      {/* 新待验收 */}
      <Modal title="加一条待验收" open={acceptOpen} onCancel={() => setAcceptOpen(false)}
        onOk={createAccept} okText="上加待验收" confirmLoading={saving}>
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Input placeholder="要验收什么（一句话）" value={acceptForm.title}
            onChange={(e) => setAcceptForm({ ...acceptForm, title: e.target.value })} />
          <TextArea placeholder={'验收标准，一行一条：\n服务 200、无报错\n改动写进结果说明'}
            autoSize={{ minRows: 3, maxRows: 6 }} value={acceptForm.criteria}
            onChange={(e) => setAcceptForm({ ...acceptForm, criteria: e.target.value })} />
        </Space>
      </Modal>

      {/* 新增一条：类型（思路/待办/决策）+ 标题必填（t-20261202-001876） */}
      <Modal title="新增一条" open={addOpen} onCancel={() => setAddOpen(false)}
        onOk={quickAdd} okText="保存上看板" confirmLoading={saving}>
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Segmented value={quick} onChange={setQuick}
            options={Object.entries(QUICK).map(([value, c]) => ({ value, label: c.label }))} />
          <span style={metaStyle}>{QUICK[quick].help}</span>
          <Input placeholder={quick === 'idea' ? '一句话标题（必填）：例：把 6 批授权并成一次拍板' : quick === 'todo' ? '一句话标题（必填）：例：查清 502 上游并给修复方案' : '一句话标题（必填）：例：外部还要不要访问这三站？'}
            value={quickTitle} maxLength={200}
            onChange={(e) => setQuickTitle(e.target.value)} onPressEnter={quickAdd} />
          <TextArea placeholder="可选：详细内容写这里（背景、来龙去脉、验收口径、AI 要做什么）。标题只写一句；长文本不要塞进标题。"
            maxLength={4000} autoSize={{ minRows: 3, maxRows: 8 }}
            value={quickContent} onChange={(e) => setQuickContent(e.target.value)} />
          <div style={metaStyle}>
            思路→我的台「思路」列；待办→AI 台「运行中」；决策→我的台「决策」列。保存后列表自动刷新。
          </div>
        </Space>
      </Modal>

      {/* 验收打回原因 */}
      <Modal title="打回：写清哪里不合格" open={rejectOpen} onCancel={() => setRejectOpen(false)}
        onOk={acceptReject} okText="打回" okButtonProps={{ danger: true }} confirmLoading={busyId > 0}>
        <TextArea placeholder="例：接口返回 500，改动点也没写" autoSize={{ minRows: 3, maxRows: 6 }}
          value={rejectNote} onChange={(e) => setRejectNote(e.target.value)} />
      </Modal>

      {/* 详情 + 留痕 */}
      <Drawer width={720} open={!!detail} onClose={() => setDetail(null)} destroyOnClose
        title={detail ? `${detail.wo || detail.batch || '卡片'}｜${detail.title}` : ''}>
        {detail && (
          <Space direction="vertical" style={{ width: '100%' }} size={12}>
            <Descriptions size="small" column={2} items={[
              { key: 'col', label: '当前栏', children: <Tag color={DOT[detail.col]}>{LABEL[detail.col] || detail.col}</Tag> },
              { key: 'kind', label: '类型', children: detail.kind === 'plan' ? '思路' : (detail.kind === 'ask' ? '决策请示' : '工单卡') },
              { key: 'gate', label: '等人动作', children: ({ none: '没人等', decide: '拍板', approve: '授权', accept: '验收', info: '知会' }[detail.gate]) || detail.gate || 'none' },
              { key: 'owner', label: '归谁推进', children: detail.owner === 'owner' ? '用户' : 'AI' },
              { key: 'anchor', label: '锚点', children: <Text code style={{ fontSize: 12 }}>{detail.anchor || '—'}</Text> },
            ]} />
            {asList(detail.accept_criteria).length > 0 ? (
              <div>
                <div style={{ ...metaStyle, marginBottom: 4 }}>验收标准</div>
                {asList(detail.accept_criteria).map((c, i) => <div key={i} style={{ fontSize: 13, color: TEXT }}>· {c}</div>)}
              </div>
            ) : null}
            {detail.kind === 'ask' ? (
              ask ? <AskPanel ask={ask} busy={busyId === detail.id} onSubmit={submitAsk} />
                : <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{detail.detail || '请示正文加载中…'}</Paragraph>
            ) : (
              <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>{detail.detail || '（无展开说明）'}</Paragraph>
            )}
            {detail.blocked_reason ? <Alert type="warning" showIcon message="卡点" description={detail.blocked_reason} /> : null}
            <Space size={6} wrap>
              {['running', 'waiting', 'attention', 'review', 'done'].filter((c) => c !== detail.col).map((c) => (
                <Button key={c} size="small" loading={busyId === detail.id} onClick={() => moveTo(detail, c)}>移到{LABEL[c]}</Button>
              ))}
              <Button size="small" danger loading={busyId === detail.id} onClick={() => closeCard(detail)}>关闭</Button>
            </Space>
            <div>
              <div style={{ ...metaStyle, marginBottom: 6 }}>操作留痕（最近 {events.length} 条）</div>
              {events.length === 0 ? <div style={metaStyle}>还没有留痕记录</div> : null}
              {events.map((e) => (
                <div key={e.id} style={{ fontSize: 12, color: MUTED, lineHeight: 1.7 }}>
                  {e.created_at} · {e.action}
                  {e.from_col || e.to_col ? ` · ${LABEL[e.from_col] || e.from_col || '—'} → ${LABEL[e.to_col] || e.to_col || '—'}` : ''}
                  {e.actor ? ` · ${e.actor}` : ''}
                  {e.note ? ` · 批注「${e.note}」` : ''}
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

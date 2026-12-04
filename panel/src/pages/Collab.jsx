import { useState } from 'react';
import {
  Alert, Button, Card, Descriptions, Empty, Input, InputNumber, Modal,
  Popconfirm, Row, Col, Select, Space, Spin, Statistic, Switch, Table,
  Tag, Tooltip, Typography, message,
} from 'antd';
// 勾验图标走 @ant-design/icons（t-20261202-34da4e）：antd 5 不再从主包导出图标。
import { CheckCircleOutlined, CloseCircleOutlined } from '@ant-design/icons';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

const ROLE_OPTS = [
  { value: 'worker', label: '执行者 worker' },
  { value: 'arbiter', label: '可仲裁 arbiter' },
  { value: 'human', label: '仅人工 human' },
];
const HEALTH_OPTS = [
  { value: 'ok', label: '健康 ok' },
  { value: 'degraded', label: '降级 degraded' },
  { value: 'down', label: '不可用 down' },
  { value: 'unknown', label: '未知 unknown' },
];
const HEALTH_COLOR = { ok: 'green', degraded: 'orange', down: 'red', unknown: 'default' };
const EFFECT_OPTS = [
  { value: 'allow', label: '白名单 allow' },
  { value: 'deny', label: '黑名单 deny' },
];
const SCOPE_OPTS = ['action', 'command', 'path', 'tool', 'domain'].map((v) => ({ value: v, label: v }));
const MATCH_OPTS = ['glob', 'exact', 'prefix', 'regex'].map((v) => ({ value: v, label: v }));
const LEVEL_OPTS = ['info', 'warn', 'critical'].map((v) => ({ value: v, label: v }));

const emptyRoster = {
  id: '', name: '', model: '', vendor: '', pros: '', cons: '', scenarios: '',
  capabilities: [], entrypoint: '', is_free: false, is_preferred: false,
  preferred_order: 100, enabled: true, role: 'worker', health_status: 'unknown',
  health_note: '', current_task_id: '',
};

const emptyRule = {
  id: '', effect: 'deny', scope: 'action', pattern: '', match: 'glob',
  ai_id: '', reason: '', enabled: true,
};

function Caps({ list }) {
  if (!list?.length) return <Text type="secondary">—</Text>;
  return (
    <Space size={4} wrap>
      {list.slice(0, 4).map((c) => <Tag key={c} style={{ fontSize: 11 }}>{c}</Tag>)}
      {list.length > 4 && <Tooltip title={list.join('、')}><Tag style={{ fontSize: 11 }}>+{list.length - 4}</Tag></Tooltip>}
    </Space>
  );
}

// ── 测试报告体（t-20261202-84c2b3）：用例表 + 重建横幅 + 人工复核 ──
function TestReportBody({ taskId }) {
  const { data, loading, error, reload } = useLoad(
    () => api.collabTestReportGet({ task_id: taskId }), [taskId]);
  const [reviewing, setReviewing] = useState(false);
  const [reviewer, setReviewer] = useState('');
  const [reviewNote, setReviewNote] = useState('');

  if (loading) return <Spin />;
  if (error) return <Alert type="error" showIcon message={`报告读取失败：${String(error.message || error)}`} />;
  const reports = data?.reports || [];
  if (!reports.length) {
    return <Empty description="暂无测试报告（完工自检后由执行 AI 写入）" />;
  }
  const rep = reports[0];
  const mr = rep.manual_review || {};
  const cases = Array.isArray(rep.cases) ? rep.cases : [];

  const doReview = async () => {
    if (!reviewer.trim()) { message.warning('复核人必填'); return; }
    setReviewing(true);
    try {
      await api.collabTestReportReview({ report_id: rep.id, reviewer, note: reviewNote });
      message.success('人工复核已记录');
      setReviewer(''); setReviewNote('');
      reload();
    } catch (e) { message.error(`复核失败：${e.message || e}`); }
    finally { setReviewing(false); }
  };

  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      {/* rebuild_required 醒目横幅 */}
      {rep.rebuild_required && (
        <Alert type="error" showIcon banner style={{ marginBottom: 0 }}
          message="需重建生产 · 待人工批准"
          description={`${rep.rebuild_reason || '前端产物/依赖/运行时变更需浏览器实测'}——AI 不得自行重建，需用户批准后执行。`} />
      )}
      <Descriptions size="small" column={2} bordered>
        <Descriptions.Item label="类型">{rep.kind}</Descriptions.Item>
        <Descriptions.Item label="环境">{rep.env || '—'}</Descriptions.Item>
        <Descriptions.Item label="生成时间">{String(rep.created_at).replace('T', ' ').slice(0, 19)}</Descriptions.Item>
        <Descriptions.Item label="人工复核">
          <Tag color={mr.status === 'done' ? 'green' : 'orange'}>
            {mr.status === 'done' ? `已复核（${mr.reviewer || ''}）` : '待人工复核'}
          </Tag>
        </Descriptions.Item>
      </Descriptions>
      <Card size="small" title={`用例（${cases.length}）`} type="inner">
        <Table size="small" rowKey="name" pagination={false}
          dataSource={cases}
          columns={[
            { title: '用例', dataIndex: 'name', width: 160 },
            { title: '预期', dataIndex: 'expected', width: 140,
              render: (v) => <Text style={{ fontSize: 11 }}>{v || '—'}</Text> },
            { title: '实际', dataIndex: 'actual', width: 140,
              render: (v) => <Text style={{ fontSize: 11 }}>{v || '—'}</Text> },
            { title: '结论', dataIndex: 'verdict', width: 80,
              render: (v) => <Tag color={v === 'pass' ? 'green' : v === 'fail' ? 'red' : 'default'}>{v}</Tag> },
            { title: '证据', dataIndex: 'evidence', width: 200,
              render: (v) => <Text code style={{ fontSize: 10 }}>{v || '—'}</Text> },
          ]} />
      </Card>
      {rep.summary && <Card size="small" title="摘要" type="inner">
        <Paragraph style={{ margin: 0 }}>{rep.summary}</Paragraph>
      </Card>}
      {rep.avoid_tips && <Card size="small" title="避坑" type="inner">
        <Paragraph style={{ margin: 0 }}>{rep.avoid_tips}</Paragraph>
      </Card>}
      {/* 人工复核表单（仅人工可点） */}
      <Card size="small" title="人工复核" type="inner"
        extra={mr.status === 'done' ? <Tag color="green">已复核</Tag> : <Tag color="orange">待复核</Tag>}>
        {mr.status === 'done' ? (
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="复核人">{mr.reviewer || '—'}</Descriptions.Item>
            <Descriptions.Item label="时间">{mr.at || '—'}</Descriptions.Item>
            {mr.note && <Descriptions.Item label="备注">{mr.note}</Descriptions.Item>}
          </Descriptions>
        ) : (
          <Space direction="vertical" style={{ width: '100%' }}>
            <Input placeholder="复核人（人工）" value={reviewer}
              onChange={(e) => setReviewer(e.target.value)} />
            <Input.TextArea rows={2} placeholder="复核备注" value={reviewNote}
              onChange={(e) => setReviewNote(e.target.value)} />
            <Button type="primary" loading={reviewing} onClick={doReview}>
              提交人工复核
            </Button>
          </Space>
        )}
      </Card>
    </Space>
  );
}

export default function Collab() {
  // ── 数据源 ──
  const ov = useLoad(api.collabOverview, []);
  const roster = useLoad(api.collabRoster, []);
  const rules = useLoad(api.collabRules, []);
  const msgs = useLoad(() => api.collabMessages({ limit: 50 }), []);
  const tasks = useLoad(api.collabTasksDetail, []);
  const events = useLoad(() => api.collabEvents({ limit: 80 }), []);
  // 任务依赖视图（t-69d70a）：全量依赖图，供详情/阻塞标签/筛选共用
  const depsMap = useLoad(api.collabTaskDepsMap, {});
  const [onlyBlocked, setOnlyBlocked] = useState(false);

  const [newTask, setNewTask] = useState({ title: '', capability: '', want_ai: '', want_model: '' });

  const [rosterEd, setRosterEd] = useState(null);
  const [ruleEd, setRuleEd] = useState(null);
  const [msgEd, setMsgEd] = useState(null);
  const [saving, setSaving] = useState(false);

  // 授权测试
  const [probe, setProbe] = useState({ ai: '', scope: 'action', target: '' });
  const [probeRes, setProbeRes] = useState(null);
  const [probing, setProbing] = useState(false);

  const refreshAll = () => { ov.reload(); roster.reload(); rules.reload(); msgs.reload(); tasks.reload(); events.reload(); depsMap.reload(); };

  // ── T3：复制交底 + 执行日志 ──
  const [briefTask, setBriefTask] = useState(null);
  const [logTask, setLogTask] = useState(null);
  const [reportTask, setReportTask] = useState(null);
  const [reportFilter, setReportFilter] = useState('');
  // 待复核/需重建筛选：按 test_report 拉匹配的 task_id 集合
  const { data: filterReports } = useLoad(
    () => reportFilter
      ? api.collabTestReportGet({}).then((d) => (d?.reports || []).filter((r) =>
          reportFilter === 'pending_review'
            ? (r.manual_review?.status || 'pending') === 'pending'
            : !!r.rebuild_required))
      : Promise.resolve([]),
    [reportFilter],
  );
  const runLog = useLoad(() => api.collabRunLog({ task_id: logTask?.id || '' }), [logTask?.id]);

  const copyHandoff = async (t) => {
    const brief = t.brief || {};
    // 角色前提块（协议 v1：身份声明→清场→重载→自检）
    const postName = t.post_name || '';
    const wantAi = t.want_ai || t.ai_id || '';
    const premiseBlock = postName ? [
      '## 角色前提块',
      `【身份声明】id=${wantAi || '未指定'}｜name=${postName}｜post_title=${t.want_post || postName}｜role=${t.post_role || 'worker'}`,
      '【清场】新开 AI 会话（清 AI 侧上下文；不碰用户数据）',
      '【重载】',
      `- rules_refs：${(t.post_rules_refs || []).map((r) => (typeof r === 'object' ? r.path : r)).join('、') || '无'}`,
      `- context_pack_path：${t.post_context_pack_path || '无'}`,
      `- handover_doc_path：${t.post_handover_doc_path || '无'}`,
      `【自检】role=${t.post_role || 'worker'} 确认无误 → 才 claim`,
      '',
    ] : wantAi ? [
      '## 角色前提块',
      `【身份声明】id=${wantAi}｜name=${wantAi}｜post_title=执行｜role=worker`,
      '【清场】新开 AI 会话（清 AI 侧上下文；不碰用户数据）',
      '【重载】rules_refs/context_pack_path/handover_doc_path 见任务卡交底',
      '【自检】role=worker 确认无误 → 才 claim',
      '',
    ] : [
      '## 角色前提块',
      '【身份声明】id=未指定｜name=通用执行｜post_title=执行｜role=worker',
      '【清场】新开 AI 会话（清 AI 侧上下文；不碰用户数据）',
      '【重载】按任务卡交底拉取规则与记忆',
      '【自检】role=worker 确认无误 → 才 claim',
      '',
    ];
    const handoff = [
      ...premiseBlock,
      `# ${t.title}`,
      `任务号: ${t.id}`,
      `状态: ${t.state} / 承接 AI: ${t.ai_id || '未派'}`,
      '',
      '## handoff_brief',
      `- background: ${brief.background || ''}`,
      `- constraints: ${(brief.constraints || []).join('；') || '无'}`,
      `- do: ${(brief.do || []).join('；') || '无'}`,
      `- dont: ${(brief.dont || []).join('；') || '无'}`,
      `- acceptance: ${(brief.acceptance || []).join('；') || '无'}`,
      `- handoff_hint: ${brief.handoff_hint || ''}`,
      '',
      '## 思路沉淀（收尾义务，自愿不 KPI）',
      '执行中产生的建议/踩坑/可复用思路，逐条沉 mem.idea（每条≤200字）：',
      '- 标题前缀 [思路]，body 注明卡号与 run_log seq（如 t-xxx seq=3）',
      '- MCP：idea_add(title="[思路]xxx", body="…", source_ai="catpaw", task_id="t-xxx", run_log_ref="seq=3")',
      '- 同卡多条允许；重复仅 trgm 提示不拦；status 沿用 open/decided',
    ].join('\n');
    setBriefTask({ ...t, handoff });
    try {
      await navigator.clipboard.writeText(handoff);
      message.success('交底全文已复制到剪贴板');
    } catch {
      message.info('浏览器剪贴板不可用，请在弹窗里手动复制');
    }
  };

  // ── roster 保存 / 启停 / 删除 / 上下移 ──
  const saveRoster = async () => {
    if (!rosterEd.id.trim() || !rosterEd.name.trim()) {
      message.warning('id 和名称不能为空'); return;
    }
    setSaving(true);
    try {
      await api.collabRosterSave({
        ...rosterEd,
        preferred_order: Number(rosterEd.preferred_order) || 100,
        capabilities: rosterEd.capabilities || [],
      });
      message.success(`已保存 ${rosterEd.id}`);
      setRosterEd(null); refreshAll();
    } catch (e) { message.error(`保存失败：${e.message || e}`); } finally { setSaving(false); }
  };

  const delRoster = async (r) => {
    try { await api.collabRosterDelete({ id: r.id }); message.success('已删除'); refreshAll(); }
    catch (e) { message.error(`删除失败：${e.message || e}`); }
  };

  const move = async (id, dir) => {
    const arr = [...(roster.data?.roster || [])];
    const i = arr.findIndex((x) => x.id === id);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= arr.length) return;
    [arr[i], arr[j]] = [arr[j], arr[i]];
    const orders = {};
    arr.forEach((r, k) => { orders[r.id] = (k + 1) * 10; });
    try {
      await api.collabRosterReorder({ orders });
      await roster.reload(); await ov.reload();
    } catch (e) { message.error(`调整顺序失败：${e.message || e}`); }
  };

  // ── 黑白名单 ──
  const saveRule = async () => {
    if (!ruleEd.pattern.trim()) { message.warning('匹配目标不能为空'); return; }
    setSaving(true);
    try {
      await api.collabRuleSave(ruleEd);
      message.success(ruleEd.id ? '已更新规则' : '已新建规则');
      setRuleEd(null); refreshAll();
    } catch (e) { message.error(`保存失败：${e.message || e}`); } finally { setSaving(false); }
  };

  const delRule = async (r) => {
    try { await api.collabRuleDelete({ id: r.id }); message.success('已删除'); refreshAll(); }
    catch (e) { message.error(`删除失败：${e.message || e}`); }
  };

  const runProbe = async () => {
    setProbing(true); setProbeRes(null);
    try { setProbeRes(await api.collabRuleCheck(probe)); }
    catch (e) { message.error(`判定失败：${e.message || e}`); } finally { setProbing(false); }
  };

  // ── 协作任务 / 事件（第二批）──
  const STATE_COLOR = {
    pending: 'default', dispatched: 'blue', claimed: 'cyan', running: 'processing',
    done: 'green', failed: 'red', reassigned: 'orange', escalated: 'red',
  };
  // 依赖视图（口径：done 才解除；references 不算依赖）
  const depState = (d) => d?.blocked || {};
  const blockedBy = (id) => depState(depsMap.data)[id] || [];
  const taskTitle = (id) => depsMap.data?.states?.[id]?.title || id;
  const taskState = (id) => depsMap.data?.states?.[id]?.state || 'unknown';
  const DepTag = ({ id }) => <Tag color={taskState(id) === 'done' ? 'green' : 'orange'}
    style={{ fontSize: 11 }}>{id} · {taskState(id) === 'done' ? '已完成' : (taskState(id) === 'running' || taskState(id) === 'claimed' ? '进行中' : '未完成')}</Tag>;
  const openTask = (id) => {
    const t = (tasks.data?.tasks || []).find((x) => x.id === id);
    if (t) copyHandoff(t); else message.info(`任务 ${id} 不在当前列表，可在搜索框定位`);
  };
  const CAPS_OPTS = ['doc-batch', 'label', 'code', 'browser', 'orchestrate', 'long-task']
    .map((v) => ({ value: v, label: v }));

  const taskCols = [
    { title: '任务', key: 'title', width: 240,
      render: (_, r) => (
        <Space size={4} direction="vertical">
          <Text strong style={{ fontSize: 13 }}>{r.title}</Text>
          <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text>
          {/* post × tool 双标（t-20261202-54432b④）：post=职能身份，ai=工具通道 */}
          <Space size={4} wrap>
            {r.post_name && <Tag color="geekblue" style={{ fontSize: 11 }}>post:{r.post_name}</Tag>}
            {r.ai_id && <Tag style={{ fontSize: 11 }}>tool:{r.ai_id}</Tag>}
            {!r.post_name && !r.ai_id && <Tag style={{ fontSize: 11 }}>未派</Tag>}
          </Space>
          {blockedBy(r.id).length > 0 && (
            <Tooltip title={`依赖口径：前置任务 ${blockedBy(r.id).join('、')} 未 done，不能 claim`}>
              <Tag color="orange" style={{ fontSize: 11 }}>
                被 {blockedBy(r.id).join('、')} 阻塞
              </Tag>
            </Tooltip>
          )}
          {r.capability && <Tag style={{ fontSize: 11 }}>{r.capability}</Tag>}
        </Space>) },
    { title: '状态', dataIndex: 'state', width: 96,
      render: (v) => <Tag color={STATE_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '承接 AI', dataIndex: 'ai_id', width: 110,
      render: (v) => (v ? <Tag>{v}</Tag> : <Text type="secondary">未派</Text>) },
    { title: '期望通道', key: 'channel', width: 200,
      render: (_, r) => (r.want_ai || r.want_model
        ? <Space size={4}>
            {r.want_ai && <Tag color="purple">{r.want_ai}</Tag>}
            {r.want_model && <Text code style={{ fontSize: 11 }}>{r.want_model}</Text>}
          </Space>
        : <Text type="secondary">自动</Text>) },
    { title: '尝试', key: 'att', width: 76,
      render: (_, r) => <Text style={{ fontSize: 12 }}>{r.attempt}/{r.max_attempt}</Text> },
    { title: '模型/执行方式', key: 'exec', width: 150,
      render: (_, r) => r.last_model || r.last_via
        ? <Space size={4} direction="vertical" style={{ lineHeight: 1.4 }}>
            {r.last_model && <Text code style={{ fontSize: 11 }}>{r.last_model}</Text>}
            {r.last_via && <Text type="secondary" style={{ fontSize: 11 }}>{r.last_via}{r.last_tool ? ` · ${r.last_tool}` : ''}</Text>}
          </Space>
        : <Text type="secondary">—</Text> },
    { title: '最近执行', key: 'last', width: 170,
      render: (_, r) => r.last_ts
        ? <Space size={4} direction="vertical" style={{ lineHeight: 1.4 }}>
            <Tag style={{ fontSize: 11 }}>{r.last_event}</Tag>
            <Text type="secondary" style={{ fontSize: 11 }}>{String(r.last_ts).replace('T', ' ').slice(5, 16)}</Text>
            {r.last_note && <Text type="secondary" style={{ fontSize: 11 }} title={r.last_note}>{String(r.last_note).slice(0, 14)}…</Text>}
          </Space>
        : <Text type="secondary">未执行</Text> },
    { title: '执行次数', dataIndex: 'run_count', width: 76,
      render: (v) => <Text style={{ fontSize: 12 }}>{v || 0}</Text> },
    { title: '最近更新', dataIndex: 'updated_at', width: 140,
      render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{String(v).replace('T', ' ').slice(0, 19)}</Text> },
    { title: '操作', key: 'act', width: 300,
      render: (_, r) => {
        const canDispatch = ['pending', 'dispatched', 'failed', 'reassigned'].includes(r.state);
        const canRun = ['claimed', 'running'].includes(r.state);
        return (
          <Space size={4} wrap>
            <Button size="small" onClick={() => copyHandoff(r)}>复制交底</Button>
            <Button size="small" onClick={() => setLogTask(r)}>日志</Button>
            <Button size="small" onClick={() => setReportTask(r)}>报告</Button>
            {canDispatch && <Button size="small" type="primary" onClick={() => dispatchTask(r.id)}>派单</Button>}
            {canRun && <Button size="small" type="primary" onClick={() => finishTask(r.id)}>完成</Button>}
            {canRun && <Popconfirm title="改派给下一个可用 AI？" okText="改派"
              onConfirm={() => handoffTask(r.id)}>
              <Button size="small">改派</Button>
            </Popconfirm>}
          </Space>);
      } },
  ];

  const runLogCols = [
    { title: '#', dataIndex: 'seq', width: 44, render: (v) => <Text type="secondary">{v}</Text> },
    { title: '时间', dataIndex: 'started_at', width: 145,
      render: (v) => <Text type="secondary" style={{ fontSize: 11 }}>{String(v).replace('T', ' ').slice(0, 19)}</Text> },
    { title: '事件', dataIndex: 'event', width: 84,
      render: (v) => <Tag color={v === 'finish' ? 'green' : v === 'fail' || v === 'timeout' ? 'red' : v === 'claim' ? 'blue' : 'default'}>{v}</Tag> },
    { title: 'AI', dataIndex: 'ai_id', width: 100, render: (v) => <Text code style={{ fontSize: 11 }}>{v || '—'}</Text> },
    { title: '模型', dataIndex: 'model', width: 120, render: (v) => v ? <Text code style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text> },
    { title: '方式', key: 'via', width: 80,
      render: (_, r) => <Space size={2}>{r.via && <Tag style={{ fontSize: 10 }}>{r.via}</Tag>}{r.tool && <Text type="secondary" style={{ fontSize: 10 }}>{r.tool}</Text>}</Space> },
    { title: '状态迁移', key: 'st', width: 130,
      render: (_, r) => <Text style={{ fontSize: 11 }}>{r.state_before || '—'} → {r.state_after || '—'}</Text> },
    { title: '完成项', dataIndex: 'done_items', width: 180,
      render: (v) => (v && v.length)
        ? <Space size={2} wrap>{(Array.isArray(v) ? v : []).slice(0, 3).map((d) => <Tag key={d} style={{ fontSize: 10 }}>{d}</Tag>)}</Space>
        : <Text type="secondary">—</Text> },
    { title: '未完成', dataIndex: 'undone_items', width: 120,
      render: (v) => (v && v.length)
        ? <Space size={2} wrap>{(Array.isArray(v) ? v : []).slice(0, 2).map((d) => <Tag key={d} color="orange" style={{ fontSize: 10 }}>{d}</Tag>)}</Space>
        : <Text type="secondary">—</Text> },
    { title: '验收结果', dataIndex: 'acceptance_result', width: 200,
      render: (v) => v && Object.keys(v).length
        ? <Tooltip title={<pre style={{ margin: 0, fontSize: 11 }}>{JSON.stringify(v, null, 1)}</pre>}>
            <Text code style={{ fontSize: 11 }}>{JSON.stringify(v).slice(0, 40)}</Text>
          </Tooltip>
        : <Text type="secondary">—</Text> },
    { title: '证据/备注', key: 'note', width: 200,
      render: (_, r) => <Text type="secondary" style={{ fontSize: 11 }} title={r.anchor || r.note}>{String(r.anchor || r.note || '').slice(0, 24) || '—'}</Text> },
  ];

  const eventCols = [
    { title: '时间', dataIndex: 'ts', width: 150,
      render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{String(v).replace('T', ' ').slice(0, 19)}</Text> },
    { title: '类型', dataIndex: 'type', width: 110,
      render: (v) => <Tag color={v === 'sos' ? 'red' : v === 'escalate' ? 'volcano' : v === 'dispatch' ? 'blue' : 'default'}>{v}</Tag> },
    { title: '从', dataIndex: 'from_ai', width: 100, render: (v) => <Text code>{v || '—'}</Text> },
    { title: '到', dataIndex: 'to_ai', width: 100, render: (v) => <Text code>{v || '—'}</Text> },
    { title: '任务', dataIndex: 'task_id', render: (v) => (v ? <Text type="secondary" code style={{ fontSize: 11 }}>{v}</Text> : '—') },
  ];

  const createAndDispatch = async () => {
    if (!newTask.title.trim()) { message.warning('先填任务标题'); return; }
    setSaving(true);
    try {
      const r = await api.collabTaskCreate(newTask);
      const d = await api.collabDispatch({ id: r.id });
      message.success(d.ok ? `已派给 ${d.name}（${d.ai_id}）` : `已创建，${d.error}`);
      setNewTask({ title: '', capability: '', want_ai: '', want_model: '' });
      refreshAll();
    } catch (e) { message.error(`派单失败：${e.message || e}`); } finally { setSaving(false); }
  };

  const dispatchTask = async (id) => {
    try {
      const d = await api.collabDispatch({ id });
      message.success(d.ok ? `已派给 ${d.name}（${d.ai_id}）` : d.error);
      refreshAll();
    } catch (e) { message.error(`派单失败：${e.message || e}`); }
  };

  const finishTask = async (id) => {
    try { await api.collabFinish({ id, ok: true, anchor: '面板手工确认' }); message.success('已完成'); refreshAll(); }
    catch (e) { message.error(`操作失败：${e.message || e}`); }
  };

  const handoffTask = async (id) => {
    try { await api.collabHandoff({ id, reason: '人工触发改派', from_ai: '' }); message.success('已改派'); refreshAll(); }
    catch (e) { message.error(`改派失败：${e.message || e}`); }
  };

  // ── 通知 ──
  const saveMsg = async () => {
    if (!msgEd.title.trim()) { message.warning('标题不能为空'); return; }
    setSaving(true);
    try {
      await api.collabMessageCreate(msgEd);
      message.success('已发出通知');
      setMsgEd(null); refreshAll();
    } catch (e) { message.error(`发送失败：${e.message || e}`); } finally { setSaving(false); }
  };

  const readAll = async () => {
    try { await api.collabMessageRead({ all: true }); await msgs.reload(); await ov.reload(); }
    catch (e) { message.error(`操作失败：${e.message || e}`); }
  };

  const rosterCols = [
    { title: '#', key: 'ord', width: 70, render: (_, __, i) => <Text type="secondary">{i + 1}</Text> },
    {
      title: 'AI / 模型', key: 'name', width: 190,
      render: (_, r) => (
        <Space size={4} direction="vertical">
          <Text strong>{r.name} <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text></Text>
          <Text type="secondary" style={{ fontSize: 12 }}>{r.model || '模型待采集'}{r.vendor ? ` · ${r.vendor}` : ''}</Text>
        </Space>
      ),
    },
    { title: '能力', key: 'caps', width: 150, render: (_, r) => <Caps list={r.capabilities} /> },
    { title: '适合场景', dataIndex: 'scenarios', ellipsis: true, render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{v || '—'}</Text> },
    {
      title: '免费/优先', key: 'fp', width: 90,
      render: (_, r) => (
        <Space size={4}>
          {r.is_free ? <Tag color="green">免费</Tag> : <Tag>计费</Tag>}
          {r.is_preferred && <Tag color="gold">优先</Tag>}
        </Space>
      ),
    },
    {
      title: '角色', dataIndex: 'role', width: 92,
      render: (v) => <Tag color={v === 'arbiter' ? 'blue' : v === 'human' ? 'default' : 'cyan'}>{v}</Tag>,
    },
    {
      title: '健康', dataIndex: 'health_status', width: 92,
      render: (v) => <Tag color={HEALTH_COLOR[v]}>{v}</Tag>,
    },
    {
      title: '任务(跑/等)', key: 'tk', width: 96,
      render: (_, r) => (
        <Text style={{ fontSize: 12 }}>
          <Tag color="processing">{r.running || 0}</Tag>
          <Tag color="warning">{r.waiting || 0}</Tag>
        </Text>
      ),
    },
    {
      title: '启用', dataIndex: 'enabled', width: 62,
      render: (v, r) => (
        <Switch size="small" checked={!!v} onChange={async (next) => {
          try { await api.collabRosterSave({ ...r, enabled: next }); await roster.reload(); await ov.reload(); }
          catch (e) { message.error(`操作失败：${e.message || e}`); }
        }} />
      ),
    },
    {
      title: '操作', key: 'act', width: 168,
      render: (_, r) => (
        <Space size={4}>
          <Button size="small" onClick={() => move(r.id, -1)}>↑</Button>
          <Button size="small" onClick={() => move(r.id, 1)}>↓</Button>
          <Button size="small" onClick={() => setRosterEd({ ...emptyRoster, ...r, capabilities: r.capabilities || [], _locked: true })}>编辑</Button>
          <Popconfirm title="删除该 AI 画像？" okText="删除" okButtonProps={{ danger: true }}
            onConfirm={() => delRoster(r)}>
            <Button size="small" danger>删</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const ruleCols = [
    { title: '效力', dataIndex: 'effect', width: 92,
      render: (v) => <Tag color={v === 'allow' ? 'green' : 'red'}>{v === 'allow' ? '白名单' : '黑名单'}</Tag> },
    { title: '作用域', dataIndex: 'scope', width: 90, render: (v) => <Text code>{v}</Text> },
    { title: '匹配目标', dataIndex: 'pattern', width: 220,
      render: (v, r) => <Space size={6}><Text code style={{ fontSize: 12 }}>{v}</Text><Tag style={{ fontSize: 11 }}>{r.match}</Tag></Space> },
    { title: '适用 AI', dataIndex: 'ai_id', width: 110,
      render: (v) => (v ? <Tag>{v}</Tag> : <Text type="secondary">全体</Text>) },
    { title: '理由', dataIndex: 'reason', ellipsis: true, render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{v || '—'}</Text> },
    { title: '启用', dataIndex: 'enabled', width: 62,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={async (next) => {
        try { await api.collabRuleSave({ ...r, enabled: next }); await rules.reload(); }
        catch (e) { message.error(`操作失败：${e.message || e}`); }
      }} /> },
    { title: '操作', key: 'act', width: 128,
      render: (_, r) => (
        <Space size={4}>
          <Button size="small" onClick={() => setRuleEd({ ...emptyRule, ...r })}>编辑</Button>
          <Popconfirm title="删除该规则？" okText="删除" okButtonProps={{ danger: true }}
            onConfirm={() => delRule(r)}>
            <Button size="small" danger>删</Button>
          </Popconfirm>
        </Space>
      ) },
  ];

  const msgCols = [
    { title: '级别', dataIndex: 'level', width: 84,
      render: (v) => <Tag color={v === 'critical' ? 'red' : v === 'warn' ? 'orange' : 'blue'}>{v}</Tag> },
    { title: '标题', dataIndex: 'title', render: (v, r) => (
      <Space size={6}><Text strong={!r.acked}>{v}</Text>{r.modal && <Tag color="purple">模态</Tag>}</Space>) },
    { title: '来源', dataIndex: 'source', width: 100, render: (v) => <Text type="secondary">{v || '—'}</Text> },
    { title: '时间', dataIndex: 'created_at', width: 150, render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{String(v).replace('T', ' ').slice(0, 19)}</Text> },
    { title: '状态', dataIndex: 'acked', width: 74, render: (v) => (v ? <Tag>已读</Tag> : <Tag color="red">未读</Tag>) },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Row gutter={12}>
        {[
          ['可派单 AI', (ov.data?.roster || []).filter((r) => r.enabled).length, 'geekblue'],
          ['运行中任务', (ov.data?.collab_tasks?.running || 0) + (ov.data?.collab_tasks?.claimed || 0), 'processing'],
          ['待派单/需处理', (ov.data?.collab_tasks?.pending || 0) + (ov.data?.collab_tasks?.escalated || 0), 'warning'],
          ['未读通知', ov.data?.unread_messages || 0, 'purple'],
          ['白/黑名单', `${ov.data?.rules_counts?.allow || 0}/${ov.data?.rules_counts?.deny || 0}`, 'green'],
        ].map(([label, val, color]) => (
          <Col flex="1" key={label}>
            <Card size="small"><Statistic title={label} value={val} valueStyle={{ color }} /></Card>
          </Col>
        ))}
      </Row>

      {msgs.error && <Alert type="error" showIcon message={`通知读取失败：${String(msgs.error.message || msgs.error)}`} />}

      <Card size="small" title="AI 画像与派单顺序（自动主控：小的先用，不设固定）"
        extra={<Button size="small" type="primary" onClick={() => setRosterEd({ ...emptyRoster, _locked: false })}>新增 AI</Button>}>
        <Table size="small" rowKey="id" loading={roster.loading || ov.loading}
          columns={rosterCols} dataSource={ov.data?.roster || []}
          pagination={false} scroll={{ x: 1200 }} />
        <Paragraph type="secondary" style={{ margin: '8px 0 0', fontSize: 12 }}>
          点 ↑↓ 调整派单顺序（立即生效）；「能力/场景/是否免费」供派单器匹配；健康与任务数来自任务看板聚合。
        </Paragraph>
      </Card>

      <Card size="small" title="动作黑白名单（动手前查 rules/check：deny 一票否决 → 白名单放行 → 默认转人工）"
        extra={<Button size="small" type="primary" onClick={() => setRuleEd({ ...emptyRule })}>新增规则</Button>}>
        <Alert type="info" showIcon style={{ marginBottom: 10 }}
          message="在线维护：改动立即对所有 AI 生效；「适用 AI」留空=全体。"
          description="授权语义：命中黑名单直接拒绝；未命中黑名单但命中白名单才放行；两者都不命中=ask（转人工确认）。" />
        <Table size="small" rowKey="id" loading={rules.loading}
          columns={ruleCols} dataSource={rules.data?.rules || []}
          pagination={false} scroll={{ x: 1000 }} />

        <Card size="small" style={{ marginTop: 12 }} title="授权判定测试">
          <Space wrap>
            <Select style={{ width: 130 }} value={probe.scope} onChange={(v) => setProbe({ ...probe, scope: v })}
              options={SCOPE_OPTS} />
            <Input style={{ width: 170 }} placeholder="ai_id（留空=任意）" value={probe.ai}
              onChange={(e) => setProbe({ ...probe, ai: e.target.value })} />
            <Input style={{ width: 320 }} placeholder="目标，如 launch-swift-fast.ps1 / delete / /data/x"
              value={probe.target} onChange={(e) => setProbe({ ...probe, target: e.target.value })} />
            <Button size="small" loading={probing} onClick={runProbe}>判定</Button>
            {probeRes && (
              <Tag color={probeRes.decision === 'allow' ? 'green' : probeRes.decision === 'deny' ? 'red' : 'orange'}>
                {probeRes.decision} · {probeRes.reason}{probeRes.rule_id ? `（#${probeRes.rule_id}）` : ''}
              </Tag>
            )}
          </Space>
        </Card>
      </Card>

      <Card size="small" title="协作任务（自动主控：按顺序+能力+健康派单，超时自动改派，两次即止）"
        extra={<Space>
          <Tooltip title="只显示前置任务未 done 的卡（depends-on/blocks）">
            <Switch checked={onlyBlocked} onChange={setOnlyBlocked} size="small" />
          </Tooltip>
          <Text type="secondary" style={{ fontSize: 12 }}>仅看被阻塞</Text>
          <Input style={{ width: 240 }} placeholder="新任务标题"
            value={newTask.title} onChange={(e) => setNewTask({ ...newTask, title: e.target.value })} />
          <Select style={{ width: 150 }} placeholder="能力" allowClear options={CAPS_OPTS}
            value={newTask.capability || undefined}
            onChange={(v) => setNewTask({ ...newTask, capability: v || '' })} />
          <Select style={{ width: 170 }} placeholder="指定 AI（可空）" allowClear showSearch
            optionFilterProp="label"
            options={(roster.data?.roster || []).map((r) => ({ value: r.id, label: `${r.name}（${r.model}）` }))}
            value={newTask.want_ai || undefined}
            onChange={(v) => setNewTask({ ...newTask, want_ai: v || '' })} />
          <Input style={{ width: 200 }} placeholder="指定模型（如 xing4.1-preview）"
            value={newTask.want_model}
            onChange={(e) => setNewTask({ ...newTask, want_model: e.target.value })} />
          <Button type="primary" loading={saving} onClick={createAndDispatch}>新建并派单</Button>
        </Space>}>
        <Space style={{ marginBottom: 8 }} size={8}>
          <Select style={{ width: 150 }} placeholder="报告筛选" allowClear
            value={reportFilter || undefined}
            onChange={(v) => setReportFilter(v || '')}
            options={[{ value: 'pending_review', label: '待人工复核' },
                      { value: 'rebuild', label: '需重建生产' }]} />
          {reportFilter && <Text type="secondary" style={{ fontSize: 12 }}>
            匹配 {(filterReports || []).length} 张卡
          </Text>}
        </Space>
        <Table size="small" rowKey="id" loading={tasks.loading}
          columns={taskCols}
          dataSource={(tasks.data?.tasks || []).filter((t) => {
            if (onlyBlocked && blockedBy(t.id).length === 0) return false;
            if (!reportFilter) return true;
            const ids = new Set((filterReports || []).map((r) => r.task_id));
            return ids.has(t.id);
          })}
          pagination={false} scroll={{ x: 900 }} />
      </Card>

      <Card size="small" title="事件流（派单/认领/心跳/超时/SOS/救援全留痕）">
        <Table size="small" rowKey="id" loading={events.loading}
          columns={eventCols} dataSource={events.data?.events || []}
          pagination={false} scroll={{ x: 800 }} />
      </Card>

      <Card size="small" title={`系统通知（未读 ${msgs.data?.unread ?? '—'}；打开面板自动弹模态）`}
        extra={<Space>
          <Button size="small" onClick={readAll}>全部已读</Button>
          <Button size="small" type="primary" onClick={() => setMsgEd({ title: '', body: '', level: 'info', source: 'owner', modal: true })}>发通知</Button>
        </Space>}>
        <Table size="small" rowKey="id" loading={msgs.loading}
          columns={msgCols} dataSource={msgs.data?.messages || []}
          pagination={false} scroll={{ x: 800 }} />
      </Card>

      {/* ── T3：复制交底弹窗 ── */}
      <Modal open={!!briefTask} onCancel={() => setBriefTask(null)}
        title={`复制交底：${briefTask?.title || ''}`} width={720} okText="复制并关闭"
        cancelText="关闭"
        onOk={async () => {
          try {
            await navigator.clipboard.writeText(briefTask.handoff || '');
            message.success('已复制，可直接粘贴给新会话 AI');
          } catch { message.error('剪贴板写入失败，请手动选择复制'); }
          setBriefTask(null);
        }}>
        <Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 8 }}>
          以下为 handoff_brief 全文：粘贴给任意 AI 即可开工（含背景/约束/做/不做/验收）。
        </Paragraph>
        {/* post × tool 双标（t-20261202-54432b④） */}
        <Space size={6} style={{ marginBottom: 10 }} wrap>
          <Text type="secondary" style={{ fontSize: 12 }}>身份/通道：</Text>
          {briefTask?.post_name && <Tag color="geekblue">post:{briefTask.post_name}</Tag>}
          {briefTask?.want_post && !briefTask?.post_name && <Tag color="geekblue">{briefTask.want_post}（未匹配）</Tag>}
          {briefTask?.ai_id && <Tag>tool:{briefTask.ai_id}</Tag>}
          {briefTask?.post_bound_tool && <Text type="secondary" style={{ fontSize: 11 }}>派单链路 want_post→{briefTask.post_bound_tool}</Text>}
        </Space>
        <Card size="small" title="任务依赖（前置全 done 才解除；references 不算依赖）"
          style={{ marginBottom: 10 }} bodyStyle={{ padding: 10 }}>
          {(() => {
            const id = briefTask?.id || '';
            const ups = depsMap.data?.upstream?.[id] || [];
            const downs = depsMap.data?.downstream?.[id] || [];
            const blockers = blockedBy(id);
            if (!ups.length && !downs.length) {
              return <Text type="secondary" style={{ fontSize: 12 }}>无依赖边（可并行派工）</Text>;
            }
            return (
              <Space direction="vertical" size={6} style={{ width: '100%' }}>
                {blockers.length > 0 && (
                  <Alert type="warning" showIcon style={{ padding: '4px 8px' }}
                    message={`被 ${blockers.join('、')} 阻塞`}
                    description="前置任务未 done，claim 应被拦截（口径见 t-7169f3；执行层校验见 t-b2f346）" />
                )}
                <div>
                  <Text style={{ fontSize: 12 }}>前置任务（depends-on）：</Text>
                  {ups.length ? <Space size={4} wrap style={{ marginLeft: 6 }}>
                    {ups.map((u) => <DepTag key={u} id={u} />)}
                  </Space> : <Text type="secondary" style={{ fontSize: 12 }}> 无</Text>}
                </div>
                <div>
                  <Text style={{ fontSize: 12 }}>后续任务（谁被我挡住）：</Text>
                  {downs.length ? <Space size={4} wrap style={{ marginLeft: 6 }}>
                    {downs.map((d) => (
                      <Button key={d} size="small" type="link" style={{ padding: 0, height: 20 }}
                        onClick={() => openTask(d)}>
                        {d} · {taskTitle(d)} →
                      </Button>
                    ))}
                  </Space> : <Text type="secondary" style={{ fontSize: 12 }}> 无</Text>}
                </div>
              </Space>
            );
          })()}
        </Card>
        {/* 任务卡模板 v1 勾验（t-20261202-34da4e）：交付写回四件套 + brief 必填 */}
        <Card size="small" title="任务卡模板 v1 · 交付写回四件套" style={{ marginBottom: 10 }}
          bodyStyle={{ padding: 10 }}>
          {(() => {
            const b = briefTask?.brief && typeof briefTask.brief === 'object'
              ? briefTask.brief : {};
            const logs = (runLog.data?.logs || []).filter((l) => l.task_id === briefTask?.id);
            const refs = b.references || [];
            const writeback = [
              { key: 'log', label: '①执行日志≥3条', ok: logs.length >= 3,
                detail: `${logs.length} 条` },
              { key: 'doc', label: '②产出入库+references边', ok: refs.length > 0,
                detail: `${refs.length} 条 references` },
              { key: 'ask', label: '③决策请示入台账(mem.ask)', ok: true, detail: '未接入查询，按有则记' },
              { key: 'env', label: '④DDL同步install/init.sql', ok: true, detail: '非 DDL 类免' },
            ];
            return (
              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                {writeback.map((w) => (
                  <div key={w.key} style={{ fontSize: 12 }}>
                    {w.ok
                      ? <CheckCircleOutlined style={{ color: '#52c41a', marginRight: 6 }} />
                      : <CloseCircleOutlined style={{ color: '#ff4d4f', marginRight: 6 }} />}
                    <Text style={{ fontSize: 12 }}>{w.label}</Text>
                    <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>{w.detail}</Text>
                  </div>
                ))}
              </Space>
            );
          })()}
        </Card>
        <TextArea rows={12} readOnly style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }}
          value={briefTask?.handoff || ''} />
      </Modal>

      {/* ── T3：执行日志弹窗 ── */}
      <Modal open={!!logTask} onCancel={() => setLogTask(null)}
        title={`执行日志：${logTask?.title || ''}（${logTask?.id || ''}）`} width={1200}
        footer={<Button onClick={() => setLogTask(null)}>关闭</Button>}>
        <Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 8 }}>
          时间线：每次 claim/heartbeat/progress/finish/改派/超时都留痕（AI/模型/工具/完成项/验收结果）。
        </Paragraph>
        {runLog.error && <Alert type="error" showIcon message={`日志读取失败：${String(runLog.error.message || runLog.error)}`} />}
        <Table size="small" rowKey="id" loading={runLog.loading}
          columns={runLogCols} dataSource={runLog.data?.logs || []}
          pagination={false} scroll={{ x: 1300 }} />
      </Modal>

      {/* ── 测试报告 Modal（t-20261202-84c2b3）── */}
      <Modal open={!!reportTask} onCancel={() => setReportTask(null)}
        title={`测试报告：${reportTask?.title || ''}`} width={920}
        footer={<Button onClick={() => setReportTask(null)}>关闭</Button>}>
        {reportTask && <TestReportBody taskId={reportTask.id} />}
      </Modal>

      {/* ── AI 编辑弹窗 ── */}
      <Modal open={!!rosterEd} onCancel={() => setRosterEd(null)} onOk={saveRoster}
        confirmLoading={saving} title={rosterEd?.id ? `编辑 AI：${rosterEd.id}` : '新增 AI'} width={760}
        okText="保存" cancelText="取消">
        {rosterEd && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <Row gutter={12}>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>id（英文稳定键）</Text>
                <Input value={rosterEd.id} disabled={!!rosterEd._locked}
                  onChange={(e) => setRosterEd({ ...rosterEd, id: e.target.value })} placeholder="catpaw" /></Col>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>名称</Text>
                <Input value={rosterEd.name} onChange={(e) => setRosterEd({ ...rosterEd, name: e.target.value })} /></Col>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>派单顺序（小=先用）</Text>
                <InputNumber min={0} style={{ width: '100%' }} value={rosterEd.preferred_order}
                  onChange={(v) => setRosterEd({ ...rosterEd, preferred_order: v })} /></Col>
            </Row>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>模型</Text>
                <Input value={rosterEd.model} onChange={(e) => setRosterEd({ ...rosterEd, model: e.target.value })} placeholder="swift-1.5-iq3_xxs" /></Col>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>厂商/来源</Text>
                <Input value={rosterEd.vendor} onChange={(e) => setRosterEd({ ...rosterEd, vendor: e.target.value })} placeholder="local / meituan" /></Col>
            </Row>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>能力标签（回车添加）</Text>
                <Select mode="tags" style={{ width: '100%' }} value={rosterEd.capabilities}
                  onChange={(v) => setRosterEd({ ...rosterEd, capabilities: v })}
                  options={[{ value: 'doc-batch' }, { value: 'code' }, { value: 'browser' }, { value: 'label' }]} /></Col>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>调用入口</Text>
                <Input value={rosterEd.entrypoint} onChange={(e) => setRosterEd({ ...rosterEd, entrypoint: e.target.value })} placeholder="paw cli / daemon:6767" /></Col>
            </Row>
            <div><Text type="secondary" style={{ fontSize: 12 }}>优点</Text>
              <TextArea autoSize={{ minRows: 1, maxRows: 3 }} value={rosterEd.pros}
                onChange={(e) => setRosterEd({ ...rosterEd, pros: e.target.value })} /></div>
            <div><Text type="secondary" style={{ fontSize: 12 }}>缺点</Text>
              <TextArea autoSize={{ minRows: 1, maxRows: 3 }} value={rosterEd.cons}
                onChange={(e) => setRosterEd({ ...rosterEd, cons: e.target.value })} /></div>
            <div><Text type="secondary" style={{ fontSize: 12 }}>适合场景</Text>
              <TextArea autoSize={{ minRows: 1, maxRows: 3 }} value={rosterEd.scenarios}
                onChange={(e) => setRosterEd({ ...rosterEd, scenarios: e.target.value })} /></div>
            <Row gutter={12}>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>角色</Text>
                <Select style={{ width: '100%' }} value={rosterEd.role} options={ROLE_OPTS}
                  onChange={(v) => setRosterEd({ ...rosterEd, role: v })} /></Col>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>健康</Text>
                <Select style={{ width: '100%' }} value={rosterEd.health_status} options={HEALTH_OPTS}
                  onChange={(v) => setRosterEd({ ...rosterEd, health_status: v })} /></Col>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>开关</Text>
                <Space direction="vertical" style={{ marginTop: 4 }}>
                  <Space>免费 <Switch size="small" checked={!!rosterEd.is_free} onChange={(v) => setRosterEd({ ...rosterEd, is_free: v })} /></Space>
                  <Space>优先 <Switch size="small" checked={!!rosterEd.is_preferred} onChange={(v) => setRosterEd({ ...rosterEd, is_preferred: v })} /></Space>
                  <Space>启用 <Switch size="small" checked={!!rosterEd.enabled} onChange={(v) => setRosterEd({ ...rosterEd, enabled: v })} /></Space>
                </Space>
              </Col>
            </Row>
          </Space>
        )}
      </Modal>

      {/* ── 黑白名单编辑弹窗 ── */}
      <Modal open={!!ruleEd} onCancel={() => setRuleEd(null)} onOk={saveRule}
        confirmLoading={saving} title={ruleEd?.id ? `编辑规则 #${ruleEd.id}` : '新增规则'} width={640}
        okText="保存" cancelText="取消">
        {ruleEd && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>效力</Text>
                <Select style={{ width: '100%' }} value={ruleEd.effect} options={EFFECT_OPTS}
                  onChange={(v) => setRuleEd({ ...ruleEd, effect: v })} /></Col>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>作用域</Text>
                <Select style={{ width: '100%' }} value={ruleEd.scope} options={SCOPE_OPTS}
                  onChange={(v) => setRuleEd({ ...ruleEd, scope: v })} /></Col>
            </Row>
            <div><Text type="secondary" style={{ fontSize: 12 }}>匹配目标</Text>
              <Input value={ruleEd.pattern} onChange={(e) => setRuleEd({ ...ruleEd, pattern: e.target.value })}
                placeholder="launch-swift-fast.ps1 或 /data/** 或 docker restart*" /></div>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>匹配方式</Text>
                <Select style={{ width: '100%' }} value={ruleEd.match} options={MATCH_OPTS}
                  onChange={(v) => setRuleEd({ ...ruleEd, match: v })} /></Col>
              <Col span={12}><Text type="secondary" style={{ fontSize: 12 }}>适用 AI（留空=全体）</Text>
                <Input value={ruleEd.ai_id} onChange={(e) => setRuleEd({ ...ruleEd, ai_id: e.target.value })} placeholder="catpaw" /></Col>
            </Row>
            <div><Text type="secondary" style={{ fontSize: 12 }}>理由</Text>
              <TextArea autoSize={{ minRows: 2, maxRows: 4 }} value={ruleEd.reason}
                onChange={(e) => setRuleEd({ ...ruleEd, reason: e.target.value })} /></div>
            <Space>启用 <Switch size="small" checked={!!ruleEd.enabled}
              onChange={(v) => setRuleEd({ ...ruleEd, enabled: v })} /></Space>
          </Space>
        )}
      </Modal>

      {/* ── 通知编辑弹窗 ── */}
      <Modal open={!!msgEd} onCancel={() => setMsgEd(null)} onOk={saveMsg}
        confirmLoading={saving} title="发系统通知" width={640}
        okText="发送" cancelText="取消">
        {msgEd && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <div><Text type="secondary" style={{ fontSize: 12 }}>标题</Text>
              <Input value={msgEd.title} onChange={(e) => setMsgEd({ ...msgEd, title: e.target.value })} /></div>
            <div><Text type="secondary" style={{ fontSize: 12 }}>正文</Text>
              <TextArea autoSize={{ minRows: 3, maxRows: 6 }} value={msgEd.body}
                onChange={(e) => setMsgEd({ ...msgEd, body: e.target.value })} /></div>
            <Row gutter={12}>
              <Col span={8}><Text type="secondary" style={{ fontSize: 12 }}>级别</Text>
                <Select style={{ width: '100%' }} value={msgEd.level} options={LEVEL_OPTS}
                  onChange={(v) => setMsgEd({ ...msgEd, level: v })} /></Col>
              <Col span={16}><Text type="secondary" style={{ fontSize: 12 }}>来源</Text>
                <Input value={msgEd.source} onChange={(e) => setMsgEd({ ...msgEd, source: e.target.value })} placeholder="catpaw / probe" /></Col>
            </Row>
            <Space>打开面板时弹模态框 <Switch size="small" checked={!!msgEd.modal}
              onChange={(v) => setMsgEd({ ...msgEd, modal: v })} /></Space>
          </Space>
        )}
      </Modal>
    </Space>
  );
}

// 任务中心（t-20261203-d39b62）：看板之外的独立任务页。
// ① 任务树 + 状态筛选 + ROI 排序沿用现有能力（TaskTree 从 Tasks.jsx 导出复用）；
// ② 顶部「认领」：全库可领卡（state∈pending/dispatched）按 roi_score 降序取 top1，
//    弹 Modal 展示 brief.handoff_script 全文 + 复制；历史卡缺失时兜底生成并标『自动生成』；
// ③「确认接手」走既有 POST /console/api/collab/task/claim（app/collab.py:claim，原子防重）；
// ④ 卡行展开「执行记录」子表：GET /console/api/collab/run-log，默认折叠、懒加载、可手动刷新；
//    表无 duration_ms 列，耗时=前端算 ended_at-started_at。
import { useEffect, useState } from 'react';
import {
  Button, Card, Descriptions, Input, Modal, Select, Space, Spin, Table, Tag, Typography, message,
} from 'antd';
import { useLoad, api } from '../api';
import { TaskTree } from './Tasks';

const { Text, Paragraph, Title } = Typography;
const { TextArea } = Input;

const STATE_COLOR = { pending: 'default', dispatched: 'blue', claimed: 'processing',
  running: 'processing', done: 'green', escalated: 'red' };

// 话术兜底生成（与 c76d7d 拼接函数同款三段式；80643e1c 规则下的历史卡补偿）。
function fallbackScript(t) {
  const postName = t.want_post || t.post_name || '执行';
  const brief = t.brief || {};
  const req = (brief.do || ['执行任务卡交底'])[0] || t.requirement || '';
  return [
    '【角色前提】你将以「' + postName + '」身份执行本任务；开工前重开会话、拉取规则与记忆，确认 role 后再 claim。',
    '认领 ' + t.id + '：' + req,
    '交付物段以 cloud/owner/20261202-43feaef7.md 写回四件套为准（产出 doc+references 边／决策入 ask 台账／run_log≥3条）。',
  ].join('\n');
}

// 耗时列：mem.task_run_log 无 duration_ms，前端按 ended_at-started_at 算。
function durText(row) {
  if (!row.ended_at) return '进行中';
  const ms = new Date(row.ended_at) - new Date(row.started_at);
  if (!(ms >= 0)) return '—';
  if (ms < 60000) return `${Math.round(ms / 1000)}s`;
  if (ms < 3600000) return `${Math.floor(ms / 60000)}m${Math.round((ms % 60000) / 1000)}s`;
  return `${Math.floor(ms / 3600000)}h${Math.round((ms % 3600000) / 60000)}m`;
}

const LOG_COLUMNS = [
  { title: 'seq', dataIndex: 'seq', width: 56 },
  { title: 'event', dataIndex: 'event', width: 110,
    render: (v) => <Tag style={{ fontSize: 11 }}>{v || '—'}</Tag> },
  { title: 'ai_id', dataIndex: 'ai_id', width: 110 },
  { title: '开始时间', dataIndex: 'started_at', width: 165,
    render: (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—') },
  { title: '耗时', dataIndex: '_dur', width: 90, render: (_, r) => durText(r) },
  { title: 'note', dataIndex: 'note',
    render: (v) => <Paragraph style={{ marginBottom: 0, fontSize: 12, whiteSpace: 'pre-wrap' }}>{v || '—'}</Paragraph> },
];

export default function TaskCenter() {
  // 状态筛选沿用现有口径（collabTasks state 参数）；排序默认 sort=roi（roi_score desc, created_at asc）
  const [stateFilter, setStateFilter] = useState('');
  const { data, loading, reload } = useLoad(
    () => api.collabTasks({ limit: 100, state: stateFilter, sort: 'roi' }),
    [stateFilter],
  );
  const tasks = data?.tasks || [];

  // ── 认领（top1 from pending+dispatched）──
  const [claimOpen, setClaimOpen] = useState(false);
  const [claimLoading, setClaimLoading] = useState(false);
  const [claimTop, setClaimTop] = useState(null);
  const [claimScript, setClaimScript] = useState('');
  const [scriptAuto, setScriptAuto] = useState(false);
  const [aiId, setAiId] = useState(() => {
    try { return localStorage.getItem('zhishu.claim.ai') || ''; } catch { return ''; }
  });
  const [roster, setRoster] = useState([]);
  const [claiming, setClaiming] = useState(false);

  const openClaim = async () => {
    setClaimLoading(true);
    try {
      // 全库可领卡：两个状态各拉一次（端点单值过滤），合并后按 roi_score 降序取 top1——
      // 与验收 SQL「state in ('pending','dispatched') order by importance*2+urgency*1.5 desc」一致。
      // 用 tasks-detail 端点：它回全量 brief（含 handoff_script）；tasks 端点的 _task_public_row 不回传该字段
      const [p, d] = await Promise.all([
        api.collabTasksDetail({ state: 'pending', sort: 'roi', limit: 200 }),
        api.collabTasksDetail({ state: 'dispatched', sort: 'roi', limit: 200 }),
      ]);
      const all = [...(p?.tasks || []), ...(d?.tasks || [])];
      if (!all.length) { message.info('没有可认领的卡（pending / dispatched 均为空）'); return; }
      all.sort((a, b) => (b.roi_score || 0) - (a.roi_score || 0)
        || String(a.created_at || '').localeCompare(String(b.created_at || '')));
      const top = all[0];
      const hs = String(top?.brief?.handoff_script || '').trim();
      setClaimTop(top);
      setScriptAuto(!hs);
      setClaimScript(hs || fallbackScript(top));
      setClaimOpen(true);
      api.collabRoster().then((r) => setRoster(r?.roster || [])).catch(() => setRoster([]));
    } catch (e) {
      message.error(`取可领卡失败：${e.message || e}`);
    } finally {
      setClaimLoading(false);
    }
  };

  const copyScript = async () => {
    try {
      await navigator.clipboard.writeText(claimScript);
      message.success('话术已复制，可直接粘贴给 AI');
    } catch {
      message.info('浏览器剪贴板不可用，请在弹窗里手动复制');
    }
  };

  const confirmClaim = async () => {
    if (!claimTop) return;
    const aid = aiId.trim();
    if (!aid) { message.warning('先填承接 AI 的 ai_id（认领要写归属）'); return; }
    setClaiming(true);
    try {
      const r = await api.collabClaim({ id: claimTop.id, ai_id: aid });
      try { localStorage.setItem('zhishu.claim.ai', aid); } catch { /* 忽略 */ }
      message.success(`已认领 ${claimTop.id}（${r?.run_id || 'claimed'}）→ 列表已刷新`);
      setClaimOpen(false);
      setClaimTop(null);
      reload();
    } catch (e) {
      message.error(`认领失败：${e.message || e}`);
    } finally {
      setClaiming(false);
    }
  };

  // ── 执行记录子表（默认折叠 + 懒加载 + 手动刷新）──
  const [logOpenId, setLogOpenId] = useState('');
  const [logMap, setLogMap] = useState({});
  const [logLoading, setLogLoading] = useState(false);

  const loadLog = (id) => {
    setLogLoading(true);
    api.collabRunLog({ task_id: id })
      .then((r) => setLogMap((m) => ({ ...m, [id]: r?.logs || [] })))
      .catch((e) => { setLogMap((m) => ({ ...m, [id]: [] })); message.error(`执行记录读取失败：${e.message || e}`); })
      .finally(() => setLogLoading(false));
  };
  const toggleLog = (id) => {
    if (logOpenId === id) { setLogOpenId(''); return; }   // 再点折叠
    setLogOpenId(id);
    if (!logMap[id]) loadLog(id);   // 懒加载：首次展开才请求
  };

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
    <div style={{ background: 'var(--ant-color-bg-layout)', borderRadius: 8, padding: 16, minHeight: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <Title level={4} style={{ margin: 0, fontSize: 22 }}>任务中心</Title>
        <span style={{ fontSize: 12, color: 'var(--ant-color-text-secondary)' }}>
          独立任务页 · ROI 降序（imp×2+urg×1.5）· 直达 #task-center
        </span>
        <Space style={{ marginLeft: 'auto' }} size={8}>
          <Select style={{ width: 130 }} value={stateFilter} onChange={setStateFilter}
            options={STATE_OPTIONS} />
          <Button size="middle" onClick={reload} loading={loading}>刷新</Button>
          <Button type="primary" onClick={openClaim} loading={claimLoading}>认领</Button>
        </Space>
      </div>

      <div style={{ marginTop: 10, fontSize: 12, color: 'var(--ant-color-text-secondary)' }}>
        「认领」自动命中全库可领卡（pending / dispatched）里 ROI 最高的一张，弹话术复制给 AI；
        「确认接手」直接把卡认到填写的 ai_id 名下（与其它 AI 抢卡时原子防重，冲突会明确报错）。
      </div>

      {/* 任务树 + 状态筛选 + ROI 排序：沿用 Tasks.jsx 既有实现，不重造 */}
      <div style={{ marginTop: 14 }}>
        <TaskTree />
      </div>

      {/* 平铺列表（ROI 降序，与树互补）：每张卡可展开执行记录子表 */}
      <div style={{ marginTop: 18 }}>
        <Text type="secondary" style={{ fontSize: 13 }}>
          平铺列表（ROI 降序）· 共 {tasks.length} 张 · 点「执行记录」展开子表
        </Text>
        <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 8 }}>
          {loading && <Spin />}
          {!loading && !tasks.length && (
            <Card size="small">{stateFilter ? `无「${stateFilter}」状态任务` : '暂无任务'}</Card>
          )}
          {!loading && tasks.map((t) => (
            <Card key={t.id} size="small" style={{ background: 'var(--ant-color-bg-container)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <Text strong style={{ fontSize: 14 }}>{t.title}</Text>
                <Tag color={STATE_COLOR[t.state] || 'default'} style={{ fontSize: 11 }}>{t.state}</Tag>
                {t.roi_score > 0 && <Tag style={{ fontSize: 11 }}>ROI {t.roi_score}</Tag>}
                {t.quadrant && <Tag style={{ fontSize: 11 }}>{t.quadrant}</Tag>}
                {t.ai_id && <Text type="secondary" style={{ fontSize: 11 }}>承接 {t.ai_id}</Text>}
                <Space style={{ marginLeft: 'auto' }} size={6}>
                  <Button size="small" onClick={() => toggleLog(t.id)}>
                    {logOpenId === t.id ? '收起执行记录' : '执行记录'}
                  </Button>
                </Space>
              </div>
              {/* 子表：默认折叠，展开才拉 run_log；手动刷新重拉 */}
              {logOpenId === t.id && (
                <div style={{ marginTop: 10 }}>
                  <Space size={8} style={{ marginBottom: 8 }}>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      执行记录 · task_run_log {(logMap[t.id] || []).length} 行
                    </Text>
                    <Button size="small" onClick={() => loadLog(t.id)} loading={logLoading}>手动刷新</Button>
                  </Space>
                  <Table
                    size="small" rowKey={(r) => `${r.id}`}
                    columns={LOG_COLUMNS}
                    dataSource={logMap[t.id] || []}
                    loading={logLoading}
                    pagination={false}
                    expandable={{
                      rowExpandable: () => true,
                      expandedRowRender: (r) => (
                        <div style={{ fontSize: 12, color: 'var(--ant-color-text-secondary)' }}>
                          {r.anchor ? <div>anchor：{r.anchor}</div> : null}
                          {r.state_before || r.state_after ? (
                            <div>状态：{r.state_before || '—'} → {r.state_after || '—'}</div>
                          ) : null}
                        </div>
                      ),
                    }}
                  />
                </div>
              )}
            </Card>
          ))}
        </div>
      </div>

      {/* 认领 Modal：top1 摘要 + 话术全文 + 复制 + 确认接手 */}
      <Modal open={claimOpen} onCancel={() => setClaimOpen(false)} width={720}
        title={`认领：${claimTop?.title || ''}`}
        footer={[
          <Button key="copy" onClick={copyScript}>复制话术</Button>,
          <Button key="claim" type="primary" loading={claiming} onClick={confirmClaim}>确认接手</Button>,
          <Button key="close" onClick={() => setClaimOpen(false)}>关闭</Button>,
        ]}>
        {claimTop && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="任务 ID">{claimTop.id}</Descriptions.Item>
              <Descriptions.Item label="状态">{claimTop.state}</Descriptions.Item>
              <Descriptions.Item label="ROI">{claimTop.roi_score || '—'}（{claimTop.quadrant || '—'}）</Descriptions.Item>
              <Descriptions.Item label="岗位">{claimTop.want_post || claimTop.post_name || '未指定'}</Descriptions.Item>
            </Descriptions>
            <Descriptions size="small" column={1} bordered>
              <Descriptions.Item label="承接 AI（确认接手归属）">
                <Select showSearch allowClear style={{ width: '100%' }} value={aiId || undefined}
                  placeholder="从 roster 选或直接输入 ai_id" onChange={(v) => setAiId(v || '')}
                  options={roster.map((r) => ({ value: r.id, label: `${r.id}｜${r.name || ''}` }))}
                  menuItemSelectedIcon={null} />
              </Descriptions.Item>
            </Descriptions>
            <Card size="small" title={scriptAuto ? '话术（历史卡无 handoff_script，自动生成）'
              : '话术（brief.handoff_script 原文）'} type="inner">
              {scriptAuto && <Tag color="orange" style={{ marginBottom: 8 }}>自动生成</Tag>}
              <TextArea rows={10} readOnly
                style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }}
                value={claimScript} />
            </Card>
          </Space>
        )}
      </Modal>
    </div>
  );
}

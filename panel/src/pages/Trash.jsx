import { useState, useMemo } from 'react';
import {
  Table, Tag, Space, Typography, Input, Button, Select, Popconfirm, Modal,
  Alert, Empty, Spin, message, Tooltip,
} from 'antd';
import { UndoOutlined, DeleteOutlined, ReloadOutlined } from '@ant-design/icons';
import { useLoad, api } from '../api';

const { Text } = Typography;

const KIND_COLOR = {
  conv_empty: 'orange',
  conv_stale: 'gold',
  doc_blank: 'geekblue',
  log_expired: 'default',
};

const RULE_TEXT = [
  ['conv_empty', '空会话：0 条消息且命中自测噪声前缀（selftest/hooktest/ping/pong/test-/tmp_）'],
  ['conv_stale', '过期无效会话：N 天未更新且消息数 ≤ 2'],
  ['doc_blank', '空白文档：正文去空白后 < 20 字'],
  ['log_expired', '过期日志：run_log / gate_log 超过保留期（只读统计，不可直接删）'],
];

export default function Trash() {
  const [kind, setKind] = useState('all');
  const [keepDays, setKeepDays] = useState(7);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState('');
  const [confirmOpen, setConfirmOpen] = useState(null);   // 待彻底删除的候选
  const [reason, setReason] = useState('');

  const { data, loading, error, reload } = useLoad(
    () => api.trashScan({ kind, keep_days: keepDays }),
    [kind, keepDays],
  );

  const items = useMemo(() => {
    const all = data?.items || [];
    if (!q.trim()) return all;
    const s = q.trim().toLowerCase();
    return all.filter((it) => (it.subject_id || '').toLowerCase().includes(s)
      || (it.reason || '').toLowerCase().includes(s));
  }, [data, q]);

  const counts = data?.counts || {};

  const soft = async (row) => {
    setBusy(row.subject_id);
    try {
      const res = await api.trashSoft({
        subject_type: row.subject_type, subject_id: row.subject_id,
        reason: `回收站软删：${row.reason}`, actor: 'panel',
      });
      if (res?.ok) { message.success(`已软删 ${row.subject_id}（可还原）`); reload(); }
      else message.error(res?.error || '软删失败');
    } catch (e) {
      message.error(String(e.message || e));
    } finally { setBusy(''); }
  };

  const restore = async (row) => {
    setBusy(row.subject_id);
    try {
      const res = await api.trashRestore({
        subject_type: row.subject_type, subject_id: row.subject_id, actor: 'panel',
      });
      if (res?.ok) { message.success(`已还原 ${row.subject_id}`); reload(); }
      else message.error(res?.error || '还原失败');
    } catch (e) {
      message.error(String(e.message || e));
    } finally { setBusy(''); }
  };

  const hard = async () => {
    if (!confirmOpen) return;
    const r = `确认彻底删除 ${confirmOpen.subject_id}（操作人 panel，二次确认）`;
    setBusy(confirmOpen.subject_id);
    try {
      const res = await api.trashHard({
        subject_type: confirmOpen.subject_type, subject_id: confirmOpen.subject_id,
        reason: r, actor: 'panel', confirm: true,
      });
      if (res?.ok) { message.success('已彻底删除并留痕（mem.tombstone + 审计）'); }
      else message.error(res?.error || '彻底删除失败');
      setConfirmOpen(null); setReason('');
      reload();
    } catch (e) {
      message.error(String(e.message || e));
    } finally { setBusy(''); }
  };

  const columns = [
    { title: '类别', dataIndex: 'kind', width: 120,
      render: (v) => <Tag color={KIND_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '对象', dataIndex: 'subject_id', ellipsis: true,
      render: (v) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
    { title: '原因', dataIndex: 'reason', ellipsis: true },
    {
      title: '元信息', key: 'meta', width: 200,
      render: (_, r) => {
        const m = r.meta || {};
        const bits = [];
        if (m.message_count !== undefined) bits.push(`${m.message_count} 条`);
        if (m.source) bits.push(m.source);
        if (m.count !== undefined) bits.push(`${m.count} 行`);
        if (m.updated_at) bits.push(String(m.updated_at).slice(0, 10));
        return <Text type="secondary" style={{ fontSize: 12 }}>{bits.join(' · ') || '—'}</Text>;
      },
    },
    {
      title: '操作', key: 'op', width: 230,
      render: (_, r) => (
        <Space size={4}>
          {r.meta?.destructive_ready === false ? (
            <Tooltip title="只读统计项，不提供删除">
              <Tag>仅统计</Tag>
            </Tooltip>
          ) : (
            <>
              <Popconfirm title="确认软删？可还原" onConfirm={() => soft(r)}>
                <Button size="small" icon={<DeleteOutlined />} loading={busy === r.subject_id}>
                  软删
                </Button>
              </Popconfirm>
              <Button size="small" icon={<UndoOutlined />} loading={busy === r.subject_id}
                onClick={() => restore(r)}>还原</Button>
              <Button size="small" danger
                onClick={() => { setConfirmOpen(r); setReason(''); }}>彻底删除</Button>
            </>
          )}
        </Space>
      ),
    },
  ];

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Alert type="info" showIcon
        message="回收站只做汇总与确认：软删可回滚，彻底删除需二次确认并写 mem.tombstone + 审计（操作人/时间/对象）。"
        description={
          <Space direction="vertical" size={2} style={{ marginTop: 4 }}>
            {RULE_TEXT.map(([k, v]) => (
              <Text key={k} type="secondary" style={{ fontSize: 12 }}>
                <Tag color={KIND_COLOR[k]} style={{ marginRight: 6 }}>{k}</Tag>{v}
              </Text>
            ))}
          </Space>
        } />

      <Space size={8} wrap>
        <Select style={{ width: 180 }} value={kind}
          onChange={(v) => setKind(v)}
          options={[
            { value: 'all', label: `全部（${data?.total ?? 0}）` },
            { value: 'conv_empty', label: `空会话（${counts.conv_empty ?? 0}）` },
            { value: 'conv_stale', label: `过期会话（${counts.conv_stale ?? 0}）` },
            { value: 'doc_blank', label: `空白文档（${counts.doc_blank ?? 0}）` },
            { value: 'log_expired', label: `过期日志（${counts.log_expired ?? 0}）` },
          ]} />
        <Select style={{ width: 130 }} value={keepDays} onChange={(v) => setKeepDays(v)}
          options={[3, 7, 14, 30].map((d) => ({ value: d, label: `保留 ${d} 天` }))} />
        <Input.Search allowClear placeholder="筛对象 id / 原因" style={{ width: 260 }}
          onSearch={(v) => setQ(v)} onChange={(e) => setQ(e.target.value)} />
        <Button icon={<ReloadOutlined />} onClick={reload}>重扫</Button>
      </Space>

      {error && <Empty description={String(error.message || error)} />}
      <Table
        size="small"
        rowKey={(r) => `${r.kind}:${r.subject_id}`}
        loading={loading}
        columns={columns}
        dataSource={items}
        locale={{ emptyText: '没有待删候选' }}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
      />

      <Modal open={!!confirmOpen} onCancel={() => setConfirmOpen(null)}
        title="彻底删除（不可恢复）"
        okText="我已确认，彻底删除" okButtonProps={{ danger: true }} onOk={hard}>
        <Space direction="vertical" style={{ width: '100%' }}>
          <Text>对象：<Text code>{confirmOpen?.subject_id}</Text></Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            将校验软删痕迹后物理删除，并写入 mem.tombstone 与审计（操作人/时间/对象）。
            请确认该对象确属每日复盘要清理的内容。
          </Text>
          <Input value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="删除理由（会进审计；可留空，服务端会自动补「确认彻底删除」）" />
        </Space>
      </Modal>
    </Space>
  );
}

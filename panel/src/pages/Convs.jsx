import { useState } from 'react';
import { Table, Input, Drawer, Tag, Space, Typography, Spin, Empty, Button, App } from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

// 会话维护条（2026-12-09）：采集妙手会话 / 逐条补 AI 摘要。
// 摘要口径是「一次一条」，所以按钮每点一次只处理一条，靠连点或循环调用推进；
// 绝不做批量摘要（批量喂一堆会话，质量差且无法逐条验收）。
function ConvMaintain({ onChange }) {
  const { message } = App.useApp();
  const [busy, setBusy] = useState('');
  const backlog = useLoad(() => api.convBacklog(), []);

  const run = async (key, fn) => {
    setBusy(key);
    try {
      const res = await fn();
      if (res?.ok === false) {
        message.error(res.error || '操作失败');
      } else {
        message.success(
          key === 'sync'
            ? `采集完成：会话 ${res?.after?.catpaw_convs ?? '-'} 条，执行日志 ${res?.logged?.rows ?? 0} 行`
            : res?.done
              ? '没有待补摘要的会话了'
              : `已补一条：${(res?.title || '').slice(0, 40)}`,
        );
        backlog.reload?.();
        onChange?.();
      }
    } catch (e) {
      message.error(String(e.message || e));
    } finally {
      setBusy('');
    }
  };

  const b = backlog.data || {};
  return (
    <Space size={8} wrap>
      <Text type="secondary">
        妙手会话：库内 {b.catpaw_convs ?? '-'} 条
        · 待补摘要 {b.need_summary ?? '-'} 条
        {b.not_imported ? ` · 本地未采集 ${b.not_imported} 条` : ''}
      </Text>
      <Button size="small" loading={busy === 'sync'}
        onClick={() => run('sync', () => api.convSync({ full: false }))}>
        同步妙手会话（增量）
      </Button>
      <Button size="small" type="primary" loading={busy === 'one'}
        onClick={() => run('one', () => api.convSummarize({}))}>
        补一条 AI 摘要
      </Button>
    </Space>
  );
}

export default function Convs() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const limit = 20;

  const { data, loading, error } = useLoad(() => api.convs({ q, limit, offset }), [q, offset, reloadKey]);
  const detail = useLoad(() => (open ? api.conv(open) : Promise.resolve(null)), [open]);

  const columns = [
    {
      title: '会话', dataIndex: 'title', ellipsis: true,
      render: (v, r) => <Text>{v || r.id}</Text>,
    },
    { title: '来源', dataIndex: 'source', width: 110, render: (v) => <Tag>{v}</Tag> },
    { title: '条数', dataIndex: 'message_count', width: 90 },
    { title: '模型', dataIndex: 'model', width: 150, ellipsis: true },
    { title: '更新时间', dataIndex: 'updated_at', width: 190 },
  ];

  if (error) return <Empty description={String(error.message || error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Input.Search
        allowClear
        placeholder="搜 id 或标题"
        onSearch={(v) => { setOffset(0); setQ(v); }}
        style={{ maxWidth: 360 }}
      />
      <ConvMaintain onChange={() => setReloadKey((k) => k + 1)} />
      <Table
        size="small"
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={data?.rows || []}
        onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: 'pointer' } })}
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
        {detail.data && (
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Text type="secondary">
              {detail.data.returned} / {detail.data.total} 条
              {detail.data.truncated ? '（已截断）' : ''}
            </Text>
            {(detail.data.messages || []).map((m, i) => (
              <div key={i} style={{ borderLeft: `3px solid ${m.role === 'user' ? 'var(--ant-color-primary)' : 'var(--ant-color-border)'}`, paddingLeft: 8 }}>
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

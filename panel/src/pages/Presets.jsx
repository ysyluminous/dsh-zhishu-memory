import { useState } from 'react';
import {
  Alert, Button, Descriptions, Drawer, Empty, Input, Modal, Select,
  Space, Table, Tag, Typography, message,
} from 'antd';
import { useLoad, api } from '../api';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

// 预设在线管理（2026-11-29 用户定）：预设不住本地文件，全部住 PG（mem.doc kind=preset + mem.preset_registry），
// 这一页在线看、在线改；保存走登录会话 cookie，分发单元是 install/init.sql。
const GROUP_LABEL = {
  flow: '流程规范', template: '模板', pack: '方法论包', prompt: '提示词', skill: '技能骨架', general: '通用',
};
const groupLabel = (g) => GROUP_LABEL[g] || g;

const NEW_PATH = 'presets/';

export default function Presets() {
  const [group, setGroup] = useState('');
  const [q, setQ] = useState('');
  const { data, error, loading, reload } = useLoad(
    () => api.presets({ group, q, limit: 500 }),
    [group, q],
  );
  const [detail, setDetail] = useState(null);   // { ref, row }
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ title: '', body: '', group_name: 'general', visibility: 'public' });
  const [saving, setSaving] = useState(false);
  const [newOpen, setNewOpen] = useState(false);
  const [newForm, setNewForm] = useState({ ref: '', title: '', body: '', group_name: 'general', visibility: 'public' });

  const openDetail = async (row) => {
    try {
      const r = await api.presetDetail(row.path);
      setDetail({ ref: row.path, row: r.row });
      setForm({
        title: r.row.title || '',
        body: r.row.body || '',
        group_name: row.group_name || 'general',
        visibility: r.row.visibility || 'public',
      });
      setEditing(false);
    } catch (e) {
      message.error(`读取失败：${e.message || e}`);
    }
  };

  const save = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      await api.presetSave({ ref: detail.ref, ...form, actor: 'page' });
      message.success(`已保存「${detail.ref}」（旧版本进版本管理，可在「文档」页查到）`);
      setDetail(null);
      reload();
    } catch (e) {
      message.error(`保存失败：${e.message || e}`);
    } finally {
      setSaving(false);
    }
  };

  const create = async () => {
    if (!newForm.ref.startsWith(NEW_PATH)) { message.warning(`路径必须以 ${NEW_PATH} 开头`); return; }
    if (!newForm.title.trim()) { message.warning('标题不能为空'); return; }
    setSaving(true);
    try {
      await api.presetSave({ ...newForm, actor: 'page' });
      message.success('新预设已入库');
      setNewOpen(false);
      setNewForm({ ref: '', title: '', body: '', group_name: 'general', visibility: 'public' });
      reload();
    } catch (e) {
      message.error(`新建失败：${e.message || e}`);
    } finally {
      setSaving(false);
    }
  };

  if (error) return <Empty description={String(error.message || error)} />;

  const groups = data?.groups || [];
  const columns = [
    { title: '标题', dataIndex: 'title', ellipsis: true },
    { title: '路径', dataIndex: 'path', ellipsis: true, render: (v) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
    {
      title: '分组',
      dataIndex: 'group_name',
      width: 110,
      render: (v) => <Tag>{groupLabel(v)}</Tag>,
    },
    {
      title: '可见性',
      dataIndex: 'visibility',
      width: 90,
      render: (v) => <Tag color={v === 'public' ? 'green' : 'purple'}>{v === 'public' ? '公开' : '私人'}</Tag>,
    },
    { title: '字数', dataIndex: 'body_len', width: 80, render: (v) => `${v} 字` },
    { title: '更新于', dataIndex: 'updated_at', width: 130 },
  ];

  return (
    <div style={{ minHeight: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <Typography.Title level={4} style={{ margin: 0, fontSize: 22 }}>预设</Typography.Title>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {data?.db || 'mem'} · 共 {data?.total ?? '—'} 条 · 预设住在库里，这里在线改；分发走 install/init.sql
        </Text>
        <Space style={{ marginLeft: 'auto' }} size={8}>
          <Input.Search
            allowClear
            placeholder="搜标题 / 路径"
            style={{ width: 200 }}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Select
            style={{ width: 130 }}
            value={group}
            onChange={setGroup}
            options={[
              { value: '', label: '全部分组' },
              ...groups.map((g) => ({ value: g.group_name, label: `${groupLabel(g.group_name)}（${g.n}）` })),
            ]}
          />
          <Button size="small" onClick={reload} loading={loading}>刷新</Button>
          <Button size="small" type="primary" onClick={() => setNewOpen(true)}>+ 新预设</Button>
        </Space>
      </div>

      <Table
        style={{ marginTop: 12 }}
        size="small"
        rowKey="key"
        loading={loading}
        dataSource={data?.rows || []}
        columns={columns}
        pagination={{ pageSize: 25, size: 'small', showSizeChanger: false }}
        onRow={(r) => ({ onClick: () => openDetail(r), style: { cursor: 'pointer' } })}
      />

      <div style={{ fontSize: 12, color: 'var(--ant-color-text-secondary)', marginTop: 8 }}>
        公开（public）预设进 install/init.sql 随仓库分发，私人（personal）只留本机。保存要登录会话；正文改动会走版本管理，旧条标 superseded。
      </div>

      <Modal
        title="新预设（入库存档，在线可改）"
        open={newOpen}
        width={760}
        onCancel={() => setNewOpen(false)}
        onOk={create}
        okText="入库"
        confirmLoading={saving}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <Input
            placeholder={NEW_PATH + 'flow/my-rule'}
            value={newForm.ref}
            onChange={(e) => setNewForm({ ...newForm, ref: e.target.value })}
          />
          <Input
            placeholder="标题"
            value={newForm.title}
            onChange={(e) => setNewForm({ ...newForm, title: e.target.value })}
          />
          <Space size={8} wrap>
            <Select
              style={{ width: 140 }}
              value={newForm.group_name}
              onChange={(v) => setNewForm({ ...newForm, group_name: v })}
              options={Object.entries(GROUP_LABEL).map(([value, label]) => ({ value, label }))}
            />
            <Select
              style={{ width: 150 }}
              value={newForm.visibility}
              onChange={(v) => setNewForm({ ...newForm, visibility: v })}
              options={[{ value: 'public', label: '公开（随 init.sql）' }, { value: 'personal', label: '私人（不进分发）' }]}
            />
          </Space>
          <TextArea
            placeholder="正文（Markdown）"
            autoSize={{ minRows: 8, maxRows: 20 }}
            value={newForm.body}
            onChange={(e) => setNewForm({ ...newForm, body: e.target.value })}
          />
        </Space>
      </Modal>

      <Drawer
        width={820}
        open={!!detail}
        onClose={() => setDetail(null)}
        destroyOnClose
        title={detail ? detail.ref : ''}
        extra={
          <Space size={6}>
            {editing ? (
              <Button size="small" type="primary" loading={saving} onClick={save}>保存</Button>
            ) : (
              <Button size="small" onClick={() => setEditing(true)}>编辑</Button>
            )}
          </Space>
        }
      >
        {detail && (
          <Space direction="vertical" style={{ width: '100%' }} size={12}>
            <Descriptions
              size="small"
              column={2}
              items={[
                { key: 'kind', label: '类型', children: detail.row.kind },
                { key: 'vis', label: '可见性', children: <Tag color={detail.row.visibility === 'public' ? 'green' : 'purple'}>{detail.row.visibility === 'public' ? '公开' : '私人'}</Tag> },
                { key: 'hash', label: '哈希', children: <Text code style={{ fontSize: 12 }}>{detail.row.hash}</Text> },
                { key: 'ts', label: '更新于', children: detail.row.updated_at },
              ]}
            />
            {editing ? (
              <>
                <Input
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                  placeholder="标题"
                />
                <Space size={8} wrap>
                  <Select
                    style={{ width: 140 }}
                    value={form.group_name}
                    onChange={(v) => setForm({ ...form, group_name: v })}
                    options={Object.entries(GROUP_LABEL).map(([value, label]) => ({ value, label }))}
                  />
                  <Select
                    style={{ width: 150 }}
                    value={form.visibility}
                    onChange={(v) => setForm({ ...form, visibility: v })}
                    options={[{ value: 'public', label: '公开（随 init.sql）' }, { value: 'personal', label: '私人（不进分发）' }]}
                  />
                </Space>
                <TextArea
                  autoSize={{ minRows: 18, maxRows: 40 }}
                  value={form.body}
                  onChange={(e) => setForm({ ...form, body: e.target.value })}
                />
                <Alert
                  type="info"
                  showIcon
                  message="保存即写回 mem.doc 并登记预设表；旧版本由版本管理接管，不会丢。"
                />
              </>
            ) : (
              <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 13, marginBottom: 0 }}>
                {detail.row.body || '（空）'}
              </Paragraph>
            )}
          </Space>
        )}
      </Drawer>
    </div>
  );
}

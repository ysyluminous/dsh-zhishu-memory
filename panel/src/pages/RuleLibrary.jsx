import { useState } from 'react';
import {
  Button, Card, Form, Input, InputNumber, Modal, Popconfirm, Space, Switch, Table, Tag, Typography,
} from 'antd';
import { apiAgents, useAsync } from '../apiAgents.js';

const { Text } = Typography;

// 规则库维护：新增 / 编辑 / 停用 / 删除。改一次版本 +1，各家按需增量补齐。
export default function RuleLibrary({ onSaved }) {
  const { data, loading, reload } = useAsync(() => apiAgents.rules(), []);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [form] = Form.useForm();

  const open = (row) => {
    form.setFieldsValue({
      rule_id: row?.rule_id, title: row?.title || '', text: row?.text || '',
      order: row?.order ?? 100, enabled: row?.enabled ?? true,
    });
    setEditing(row?.rule_id || 'new');
  };

  const save = async () => {
    const v = await form.validateFields();
    setBusy(true);
    try {
      if (editing === 'new') await apiAgents.ruleCreate(v);
      else await apiAgents.ruleUpdate(v);
      setEditing(null);
      reload();
      onSaved?.();
    } finally {
      setBusy(false);
    }
  };

  const remove = async (rule_id) => {
    await apiAgents.ruleDelete({ rule_id });
    reload();
    onSaved?.();
  };

  const columns = [
    { title: '顺序', dataIndex: 'order', width: 70, render: (v) => <Text code>{v}</Text> },
    { title: '标题', dataIndex: 'title', width: 220, render: (v) => <b>{v}</b> },
    { title: '内容', dataIndex: 'text', ellipsis: true },
    {
      title: '启用', dataIndex: 'enabled', width: 80,
      render: (v) => (v ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
    },
    {
      title: '操作', key: 'act', width: 150,
      render: (_, row) => (
        <Space size={4}>
          <Button size="small" onClick={() => open(row)}>编辑</Button>
          <Popconfirm title="删除后规则从块里移除，各家下次覆盖生效" onConfirm={() => remove(row.rule_id)}>
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card
      size="small"
      title={`规则库（当前版本 v${data?.version ?? '—'}）`}
      extra={<Button size="small" type="primary" onClick={() => open(null)}>新增规则</Button>}
    >
      <Table
        size="small" rowKey="rule_id" loading={loading} columns={columns}
        dataSource={(data?.rules || []).filter((r) => !r.deleted)} pagination={false}
        scroll={{ x: 760 }}
      />
      <Modal
        title={editing === 'new' ? '新增规则' : '编辑规则'}
        open={!!editing} onOk={save} onCancel={() => setEditing(null)}
        okText="保存" cancelText="取消" confirmLoading={busy} width={720}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="title" label="标题" rules={[{ required: true, message: '标题必填' }]}>
            <Input placeholder="例：先查记忆再动手" maxLength={120} />
          </Form.Item>
          <Form.Item name="text" label="内容" rules={[{ required: true, message: '内容必填' }]}>
            <Input.TextArea rows={6} placeholder="写清动作顺序，越具体越好" />
          </Form.Item>
          <Space size={16}>
            <Form.Item name="order" label="顺序" tooltip="数字小的排前面">
              <InputNumber min={0} max={9999} />
            </Form.Item>
            <Form.Item name="enabled" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Space>
        </Form>
      </Modal>
    </Card>
  );
}

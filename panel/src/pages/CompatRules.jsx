import { useState } from 'react';
import {
  Table, Tag, Space, Typography, Button, Modal, Input, Card, Alert,
  message, Spin, Switch, Tooltip,
} from 'antd';
import { useLoad, api } from '../api';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

export default function CompatRules({ onChanged }) {
  const rules = useLoad(api.compatRules);
  const [editor, setEditor] = useState(null); // {id?, title, text, order, enabled}
  const [saving, setSaving] = useState(false);
  const [modal, contextHolder] = Modal.useModal();

  const openCreate = () => setEditor({ title: '', text: '', order: '', enabled: true });
  const openEdit = (r) => setEditor({ id: r.id, title: r.title, text: r.text,
    order: r.order, enabled: r.enabled });

  const save = async () => {
    if (!editor.title.trim() || !editor.text.trim()) {
      message.warning('标题和内容不能为空'); return;
    }
    setSaving(true);
    try {
      if (editor.id) {
        await api.compatRuleUpdate({ id: editor.id, title: editor.title,
          text: editor.text, order: Number(editor.order) || 0, enabled: editor.enabled });
        message.success(`已更新规则 ${editor.id}`);
      } else {
        const r = await api.compatRuleCreate({ title: editor.title, text: editor.text,
          order: Number(editor.order) || 0, enabled: editor.enabled });
        message.success(`已新建规则 ${r.id}`);
      }
      setEditor(null);
      rules.reload();
      if (onChanged) onChanged();
    } catch (e) {
      message.error(`保存失败：${e.message || e}`);
    } finally { setSaving(false); }
  };

  const toggle = async (r, enabled) => {
    try {
      await api.compatRuleUpdate({ id: r.id, enabled });
      message.success(enabled ? '已启用' : '已停用');
      rules.reload();
      if (onChanged) onChanged();
    } catch (e) { message.error(`操作失败：${e.message || e}`); }
  };

  const remove = (r) => {
    modal.confirm({
      title: `删除规则「${r.title}」？`,
      content: '删除后拼装提示词会移除这条；工具文件里的旧块需重新「一键覆盖」才会更新。历史保留在规则库文件里。',
      okText: '删除', okButtonProps: { danger: true }, cancelText: '取消',
      onOk: async () => {
        try {
          await api.compatRuleDelete({ id: r.id });
          message.success('已删除');
          rules.reload();
          if (onChanged) onChanged();
        } catch (e) { message.error(`删除失败：${e.message || e}`); }
      },
    });
  };

  const columns = [
    { title: '顺序', dataIndex: 'order', width: 64 },
    { title: '规则', dataIndex: 'title', width: 200,
      render: (v, r) => <Space size={6}><Text strong>{v}</Text><Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text></Space> },
    { title: '内容', dataIndex: 'text', ellipsis: true,
      render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{String(v).slice(0, 80)}…</Text> },
    { title: '版本', dataIndex: 'version', width: 70, render: (v) => <Text code>v{v}</Text> },
    { title: '启用', dataIndex: 'enabled', width: 70,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={(next) => toggle(r, next)} /> },
    { title: '操作', key: 'act', width: 150,
      render: (_, r) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(r)}>编辑</Button>
          <Button size="small" danger onClick={() => remove(r)}>删除</Button>
        </Space>
      ) },
  ];

  if (rules.error) return <Alert type="error" showIcon message={String(rules.error.message || rules.error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      {contextHolder}
      <Card size="small" title="通道端规则库"
        extra={<Space>
          <Text type="secondary" style={{ fontSize: 12 }}>提示词版本 v{rules.data?.version ?? '—'} · {rules.data?.assembled_chars ?? '—'} 字</Text>
          <Button size="small" type="primary" onClick={openCreate}>新建规则</Button>
        </Space>}>
        <Alert type="info" showIcon message="每条规则独立增删改；保存后自动拼装成一份提示词并升版本。"
          description="改完规则不会自动改各工具的指令文件，请在「工具写入」页点「一键覆盖」。规则存储位置见表格下方。" />
      </Card>

      <Table size="small" rowKey="id" loading={rules.loading} columns={columns}
        dataSource={rules.data?.rules || []} pagination={false} scroll={{ x: 820 }} />
      <Text type="secondary" style={{ fontSize: 11 }}>{rules.data?.path || ''}</Text>

      <Modal open={!!editor} onCancel={() => setEditor(null)} onOk={save} confirmLoading={saving}
        title={editor?.id ? `编辑规则 ${editor.id}` : '新建规则'} width={720}
        okText="保存" cancelText="取消">
        {editor && <Space direction="vertical" style={{ width: '100%' }} size={10}>
          <div>
            <Text type="secondary" style={{ fontSize: 12 }}>标题</Text>
            <Input value={editor.title} onChange={(e) => setEditor({ ...editor, title: e.target.value })}
              placeholder="例如：开工先查门" />
          </div>
          <div>
            <Text type="secondary" style={{ fontSize: 12 }}>顺序（小的在前）</Text>
            <Input value={editor.order} onChange={(e) => setEditor({ ...editor, order: e.target.value })}
              placeholder="留空则排到最后" />
          </div>
          <div>
            <Text type="secondary" style={{ fontSize: 12 }}>规则正文</Text>
            <TextArea value={editor.text} onChange={(e) => setEditor({ ...editor, text: e.target.value })}
              autoSize={{ minRows: 10, maxRows: 20 }}
              style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }} />
          </div>
        </Space>}
      </Modal>
    </Space>
  );
}

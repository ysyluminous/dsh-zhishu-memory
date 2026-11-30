import { useState } from 'react';
import {
  Table, Tag, Space, Typography, Button, Modal, Drawer, Input, Alert,
  Card, Descriptions, message, Empty, Spin, Tooltip, Tabs,
} from 'antd';
import { useLoad, api } from '../api';
import CompatRules from './CompatRules';
import CompatEffect from './CompatEffect';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

const STATUS = {
  auto: { color: 'cyan', label: '自动注入' },
  current: { color: 'green', label: '已是最新' },
  stale: { color: 'orange', label: '版本过期' },
  no_block: { color: 'blue', label: '可追加' },
  no_file: { color: 'default', label: '文件不存在' },
  unreadable: { color: 'red', label: '读不了' },
};

function CompatTools() {
  const scan = useLoad(api.compat);
  const [preview, setPreview] = useState(null);
  const [previewData, setPreviewData] = useState(null);
  const [previewErr, setPreviewErr] = useState('');
  const [promptOpen, setPromptOpen] = useState(false);
  const [promptText, setPromptText] = useState('');
  const [promptMeta, setPromptMeta] = useState(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState('');
  const [applyAllBusy, setApplyAllBusy] = useState(false);
  const [modal, contextHolder] = Modal.useModal();

  const doApplyAll = () => {
    modal.confirm({
      title: '一键覆盖所有工具？',
      width: 560,
      content: (
        <div style={{ fontSize: 13 }}>
          <p style={{ marginBottom: 6 }}>把当前提示词（v{scan.data?.version ?? '?'}）写入所有可写的工具指令文件；已是最新和不可写的会跳过。</p>
          <p style={{ marginBottom: 0 }}>每个工具写前各自备份，单个失败不影响其它。</p>
        </div>
      ),
      okText: '确认覆盖', cancelText: '取消',
      onOk: async () => {
        setApplyAllBusy(true);
        try {
          const r = await api.compatApplyAll({ only_stale: true });
          message.success(`完成：写入 ${r.written} 个，跳过/失败 ${r.failed} 个`);
          scan.reload();
        } catch (e) { message.error(`一键覆盖失败：${e.message || e}`); }
        finally { setApplyAllBusy(false); }
      },
    });
  };

  const openPreview = async (row) => {
    setPreview(row);
    setPreviewData(null);
    setPreviewErr('');
    try {
      setPreviewData(await api.compatPreview(row.id));
    } catch (e) {
      setPreviewErr(String(e.message || e));
    }
  };

  const doApply = (row) => {
    modal.confirm({
      title: `写入 ${row.name} 的指令文件？`,
      width: 560,
      content: (
        <div style={{ fontSize: 13 }}>
          <p style={{ marginBottom: 6 }}>文件：<Text code>{row.path}</Text></p>
          <p style={{ marginBottom: 6 }}>
            只会替换 <Text code>{'<!-- zhishu-memory:begin … -->'}</Text> 到
            {' '}<Text code>{'<!-- zhishu-memory:end -->'}</Text> 之间的块，
            其它内容不动；写前会自动备份到 <Text code>data/compat/backups</Text>。
          </p>
          <p style={{ marginBottom: 0 }}>
            当前状态：{STATUS[row.status]?.label || row.status}
            {row.block_version ? `（文件里是 v${row.block_version}）` : ''}
          </p>
        </div>
      ),
      okText: '确认写入',
      cancelText: '取消',
      onOk: async () => {
        setBusyId(row.id);
        try {
          const r = await api.compatApply(row.id);
          if (r.written) message.success(`已写入 v${r.version}，${r.chars_before} → ${r.chars_after} 字`);
          else message.info(r.note || '没有变化');
          scan.reload();
        } catch (e) {
          message.error(`写入失败：${e.message || e}`);
        } finally {
          setBusyId('');
        }
      },
    });
  };

  const openPrompt = async () => {
    setPromptOpen(true);
    setSaving(false);
    try {
      const p = await api.compatPrompt();
      setPromptMeta(p);
      setPromptText(p.text || '');
    } catch (e) {
      message.error(`读取提示词失败：${e.message || e}`);
    }
  };

  const savePrompt = () => {
    if (!promptText.trim()) { message.warning('提示词不能为空'); return; }
    modal.confirm({
      title: '保存提示词并升版本？',
      content: (
        <div style={{ fontSize: 13 }}>
          <p>保存后版本从 <Text code>v{promptMeta?.version ?? '?'}</Text> 升到
            {' '}<Text code>v{(promptMeta?.version ?? 0) + 1}</Text>。</p>
          <p style={{ marginBottom: 0 }}>
            已经写过块的工具会全部变成「版本过期」，需要你逐个点写入才会更新——
            不会自动改任何文件。
          </p>
        </div>
      ),
      okText: '保存',
      cancelText: '取消',
      onOk: async () => {
        setSaving(true);
        try {
          const r = await api.compatSavePrompt(promptText);
          setPromptMeta(r);
          message.success(`已保存 v${r.version}（${promptText.trim().length} 字）`);
          scan.reload();
        } catch (e) {
          // 失败保留编辑器内容，不清空
          message.error(`保存失败：${e.message || e}`);
        } finally {
          setSaving(false);
        }
      },
    });
  };

  const data = scan.data;
  const columns = [
    {
      title: '工具', dataIndex: 'name', width: 180,
      render: (v, r) => (
        <Space size={6}>
          <Text strong>{v}</Text>
          {r.auto ? <Tag color="cyan">自动</Tag> : null}
        </Space>
      ),
    },
    {
      title: '状态', dataIndex: 'status', width: 120,
      render: (v) => <Tag color={STATUS[v]?.color}>{STATUS[v]?.label || v}</Tag>,
    },
    {
      title: '文件里的版本', dataIndex: 'block_version', width: 120,
      render: (v) => (v ? <Text code>v{v}</Text> : '—'),
    },
    { title: '说明', dataIndex: 'note', ellipsis: true },
    {
      title: '路径', dataIndex: 'path', ellipsis: true,
      render: (v) => (v ? <Text type="secondary" style={{ fontSize: 12 }}>{v}</Text> : '—'),
    },
    {
      title: '操作', key: 'act', width: 170,
      render: (_, row) => {
        if (row.auto) return <Text type="secondary">无需写文件</Text>;
        const disabled = !row.writable || row.status === 'unreadable' || row.status === 'current';
        return (
          <Space size={4}>
            <Button size="small" onClick={() => openPreview(row)}>预览</Button>
            <Tooltip title={disabled ? (row.status === 'current' ? '已是最新' : '不可写') : ''}>
              <Button
                size="small" type="primary" disabled={disabled}
                loading={busyId === row.id}
                onClick={() => doApply(row)}
              >
                写入
              </Button>
            </Tooltip>
          </Space>
        );
      },
    },
  ];

  if (scan.error) return <Empty description={String(scan.error.message || scan.error)} />;

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      {contextHolder}

      <Card
        size="small"
        title="提示词单一真源"
        extra={<Button size="small" onClick={openPrompt}>编辑提示词</Button>}
      >
        {scan.loading ? <Spin /> : (
          <Descriptions size="small" column={3}
            items={[
              { key: 'v', label: '当前版本', children: <Text code>v{data?.version ?? '—'}</Text> },
              { key: 'c', label: '字数', children: data?.prompt_chars ?? '—' },
              {
                key: 'p', label: '存储位置',
                children: <Text type="secondary" style={{ fontSize: 12 }}>{data?.prompt_path || '—'}</Text>,
              },
            ]}
          />
        )}
        <Alert
          style={{ marginTop: 10 }}
          type="info" showIcon
          message="这些工具是「拉取式」的：模型不会主动调 gate，所以把使用顺序写进它们每次会话必读的指令文件。"
          description="写入只替换 zhishu-memory 的标记块，其它内容不动；每次写前自动备份。改了提示词不会自动改文件，需要你逐个点写入。"
        />
      </Card>

      <Table
        size="small"
        rowKey="id"
        loading={scan.loading}
        columns={columns}
        dataSource={data?.tools || []}
        pagination={false}
        scroll={{ x: 900 }}
      />

      <Space size={8} wrap>
        <Button type="primary" loading={applyAllBusy} onClick={doApplyAll}>一键覆盖所有工具</Button>
        {Object.entries(data?.counts || {}).map(([k, v]) => (
          <Tag key={k} color={STATUS[k]?.color}>{STATUS[k]?.label || k} · {v}</Tag>
        ))}
      </Space>

      <Drawer
        width={860}
        open={!!preview}
        onClose={() => setPreview(null)}
        title={preview ? `预览：${preview.name}` : ''}
        destroyOnClose
      >
        {previewErr && <Alert type="error" showIcon message="预览失败" description={previewErr} />}
        {!previewData && !previewErr && <Spin />}
        {previewData && (
          <Space direction="vertical" style={{ width: '100%' }} size={12}>
            <Descriptions size="small" column={2}
              items={[
                { key: 'p', label: '文件', children: <Text code style={{ fontSize: 12 }}>{previewData.path || '—'}</Text> },
                { key: 's', label: '当前状态', children: <Tag color={STATUS[previewData.status]?.color}>{STATUS[previewData.status]?.label || previewData.status}</Tag> },
                { key: 'e', label: '文件已存在', children: previewData.exists ? '是' : '否（会新建）' },
                { key: 'd', label: '这次的变化', children: previewData.diff || '无变化' },
              ]}
            />
            {previewData.next ? (
              <Card size="small" title="将写入的块">
                <Paragraph style={{ whiteSpace: 'pre-wrap', fontSize: 12, marginBottom: 0 }}>
                  {previewData.next}
                </Paragraph>
              </Card>
            ) : null}
            <Button
              type="primary"
              disabled={!preview?.writable || preview?.status === 'current'}
              onClick={() => { setPreview(null); doApply(preview); }}
            >
              写入这个工具
            </Button>
          </Space>
        )}
      </Drawer>

      <Drawer
        width={760}
        open={promptOpen}
        onClose={() => setPromptOpen(false)}
        title="编辑提示词"
        destroyOnClose
        extra={(
          <Space>
            <Text type="secondary" style={{ fontSize: 12 }}>
              v{promptMeta?.version ?? '—'} · {promptText.trim().length} 字
            </Text>
            <Button type="primary" loading={saving} onClick={savePrompt}>保存（升版本）</Button>
          </Space>
        )}
      >
        <TextArea
          value={promptText}
          onChange={(e) => setPromptText(e.target.value)}
          autoSize={{ minRows: 18, maxRows: 30 }}
          style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }}
        />
        <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
          {promptMeta?.path ? `保存到 ${promptMeta.path}` : ''}
          {promptMeta?.updated_at ? ` · 上次更新 ${promptMeta.updated_at}` : ''}
        </Text>
      </Drawer>
    </Space>
  );
}

export default function Compat() {
  const [tab, setTab] = useState('tools');
  return (
    <Tabs activeKey={tab} onChange={setTab} size="small"
      items={[
        { key: 'tools', label: '工具写入', children: <CompatTools /> },
        { key: 'rules', label: '规则管理', children: <CompatRules /> },
        { key: 'effect', label: '生效复盘', children: <CompatEffect /> },
      ]}
    />
  );
}

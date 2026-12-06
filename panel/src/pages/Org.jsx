import { useState } from 'react';
import {
  Alert, Button, Card, Input, InputNumber, Modal, Popconfirm, Row, Col,
  Select, Space, Switch, Table, Tag, Typography, message,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

const emptyVendor = {
  id: '', vendor_key: '', name: '', base_url: '', api_key: '', auth_style: 'bearer',
  is_free: false, priority_order: 100, status: 'active',
};
const emptyPost = {
  id: '', post_key: '', title: '', description: '', do_rules: '', dont_rules: '',
  rule_refs: [], plan_refs: [], context_pack: {}, deliverable_spec: '', status: 'active',
};

const AUTH_OPTS = [{ value: 'bearer', label: 'Authorization: Bearer' }, { value: 'header', label: 'x-api-key' }];
const STATUS_VENDOR = ['active', 'paused', 'error'].map((v) => ({ value: v, label: v }));
const STATUS_POST = ['active', 'idle', 'archived'].map((v) => ({ value: v, label: v }));

// 组织与模型：岗位（可换人）+ 供应商 + 模型库。2026-12-01 用户拍板。
export default function Org() {
  const vendors = useLoad(() => api.orgVendors(), []);
  const models = useLoad(() => api.orgModels(), []);
  const posts = useLoad(() => api.orgPosts(), []);
  const roster = useLoad(() => api.collabRoster(), []);

  const [vendorEd, setVendorEd] = useState(null); // null | 'new' | row
  const [postEd, setPostEd] = useState(null);
  const [switchFor, setSwitchFor] = useState(null); // post row
  const [swForm, setSwForm] = useState({ roster_id: '', provider_desc: '', reason: '' });
  const [modelFilter, setModelFilter] = useState('');
  const [busy, setBusy] = useState(false);

  const refresh = () => { vendors.reload(); models.reload(); posts.reload(); };

  const rosterName = (id) => (roster.data?.roster || []).find((r) => r.id === id)?.name || id || '—';

  async function saveVendor(values) {
    setBusy(true);
    try {
      await api.orgVendorSave(values);
      message.success('供应商已保存');
      setVendorEd(null);
      await vendors.reload();
      if (values.vendor_key) await doSyncLast(values.vendor_key);
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(false); }
  }

  async function doSync(id) {
    setBusy(true);
    try {
      const r = await api.orgVendorSync({ id });
      message.success(`同步完成：${r.synced} 个模型，免费 ${r.free.length}`);
      await models.reload();
      await vendors.reload();
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(false); }
  }

  async function doSyncLast(vendorKey) {
    const v = (vendors.data?.vendors || []).find((x) => x.vendor_key === vendorKey);
    if (v) await doSync(v.id);
  }

  async function doTest(id) {
    setBusy(true);
    try {
      const r = await api.orgVendorTest({ id });
      if (r.ok) message.success(`连通正常：${r.model}，${r.latency_ms}ms，回复「${r.reply || '—'}」`);
      else message.error(`连通失败：${r.error || '未知错误'}`);
      await vendors.reload();
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(false); }
  }

  async function switchHolder(postId) {
    if (!swForm.roster_id || !swForm.provider_desc) { message.warning('选担任 AI 并写明通道'); return; }
    setBusy(true);
    try {
      await api.orgHolderSwitch({ post_id: postId, ...swForm });
      message.success('已换人，旧任职留痕');
      setSwitchFor(null); setSwForm({ roster_id: '', provider_desc: '', reason: '' });
      await posts.reload();
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(false); }
  }

  async function savePost(values) {
    setBusy(true);
    try {
      await api.orgPostSave(values);
      message.success('岗位已保存');
      setPostEd(null);
      await posts.reload();
    } catch (e) { message.error(String(e.message || e)); } finally { setBusy(false); }
  }

  const vendorCols = [
    { title: '供应商', render: (_, r) => <Text strong>{r.name}</Text>, key: 'name' },
    { title: 'key', dataIndex: 'vendor_key' },
    { title: 'base_url', dataIndex: 'base_url', ellipsis: true },
    { title: '密钥', render: (_, r) => <Tag color={r.key_encrypted ? 'green' : 'orange'}>{r.api_key_mask || '未配置'}</Tag> },
    { title: '状态', render: (_, r) => <Tag color={r.status === 'active' ? 'green' : 'red'}>{r.status}</Tag> },
    { title: '同步', render: (_, r) => r.last_sync_at ? <Text type="secondary">{new Date(r.last_sync_at).toLocaleString('zh-CN')}</Text> : <Text type="secondary">未同步</Text> },
    {
      title: '操作', key: 'op', width: 240,
      render: (_, r) => (
        <Space>
          <Button size="small" onClick={() => setVendorEd({ ...r, api_key: '' })}>编辑</Button>
          <Button size="small" loading={busy} onClick={() => doSync(r.id)}>同步模型</Button>
          <Button size="small" loading={busy} onClick={() => doTest(r.id)}>测连通</Button>
          <Popconfirm title="删除供应商及其全部模型？" onConfirm={async () => { await api.orgVendorDelete({ id: r.id }); await vendors.reload(); await models.reload(); }}>
            <Button size="small" danger>删</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const modelRows = (models.data?.models || []).filter((m) => !modelFilter || m.vendor_id === modelFilter);
  const modelCols = [
    { title: '供应商', dataIndex: 'vendor_key' },
    { title: '模型', render: (_, r) => <Text strong>{r.model_id}</Text> },
    { title: '上下文', render: (_, r) => r.context_len ? r.context_len.toLocaleString() : '—', width: 90 },
    { title: '最大输出', render: (_, r) => r.max_output ? r.max_output.toLocaleString() : '—', width: 90 },
    {
      title: '免费', dataIndex: 'is_free', width: 70,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={async (c) => { await api.orgModelSave({ id: r.id, is_free: c }); await models.reload(); }} />,
    },
    {
      title: '默认', dataIndex: 'is_default', width: 70,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={async (c) => { await api.orgModelSave({ id: r.id, is_default: c }); await models.reload(); }} />,
    },
    {
      title: '优先(派单)', dataIndex: 'is_preferred', width: 90,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={async (c) => { await api.orgModelSave({ id: r.id, is_preferred: c }); await models.reload(); }} />,
    },
    {
      title: '启用', dataIndex: 'enabled', width: 70,
      render: (v, r) => <Switch size="small" checked={!!v} onChange={async (c) => { await api.orgModelSave({ id: r.id, enabled: c }); await models.reload(); }} />,
    },
    {
      title: '排序(小=先用)', dataIndex: 'priority_order', width: 110,
      render: (v, r) => <InputNumber size="small" min={0} value={v}
        onChange={async (n) => { if (n != null) { await api.orgModelSave({ id: r.id, priority_order: n }); await models.reload(); } }} />,
    },
    {
      title: '说明', dataIndex: 'description', width: 180,
      render: (v, r) => <Input size="small" defaultValue={v || ''} placeholder="用途/场景"
        onBlur={async (e) => { if (e.target.value !== (v || '')) { await api.orgModelSave({ id: r.id, description: e.target.value }); await models.reload(); } }} />,
    },
    {
      title: '', key: 'del', width: 50,
      render: (_, r) => (
        <Popconfirm title="删除该模型？" onConfirm={async () => { await api.orgModelDelete({ id: r.id }); await models.reload(); }}>
          <Button size="small" danger>删</Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert type="info" showIcon
        message="组织体系：岗位（可换人）+ 供应商 + 模型库"
        description={`派单选模型口径 = 启用 + 免费优先 + 排序升序；限流时顺延下一档。密钥加密入库（api_key_enc），页面只显示掩码。把某个模型开关「默认」后，llm_config.get_endpoint() 会取它作为端点。当前共 ${(models.data?.models || []).length} 个模型、${(vendors.data?.vendors || []).length} 家供应商、${(posts.data?.posts || []).length} 个岗位。`} />

      {/* ── 岗位 ─────────────────────────────────────────────── */}
      <Card title="岗位与任职（换人留痕：今天 Strata+OpenCode，后天 pi…）"
        extra={<Button type="primary" onClick={() => setPostEd({ ...emptyPost })}>新增岗位</Button>}>
        <Row gutter={[12, 12]}>
          {(posts.data?.posts || []).map((p) => {
            const cur = p.current_holder;
            return (
              <Col xs={24} md={12} key={p.id}>
                <Card size="small" type="inner" title={<Space><Text strong>{p.title}</Text><Tag>{p.post_key}</Tag><Tag color={p.status === 'active' ? 'green' : 'default'}>{p.status}</Tag></Space>}
                  extra={
                    <Space>
                      <Button size="small" onClick={() => { setSwitchFor(p); setSwForm({ roster_id: cur?.roster_id || '', provider_desc: cur?.provider_desc || '', reason: '' }); }}>换人</Button>
                      <Button size="small" onClick={() => setPostEd({
                        ...p,
                        rule_refs: p.rule_refs || [], plan_refs: p.plan_refs || [],
                        context_pack: p.context_pack || {},
                      })}>编辑</Button>
                      <Popconfirm title="删除岗位（任职记录一并删）？" onConfirm={async () => { await api.orgPostDelete({ id: p.id }); await posts.reload(); }}>
                        <Button size="small" danger>删</Button>
                      </Popconfirm>
                    </Space>
                  }>
                  <Paragraph type="secondary" style={{ marginBottom: 6 }}>{p.description}</Paragraph>
                  <div>现任：<Text strong>{cur ? rosterName(cur.roster_id) : '空缺'}</Text>{cur ? <Text type="secondary">（{cur.provider_desc}）</Text> : null}</div>
                  {p.do_rules ? <div style={{ marginTop: 4 }}><Tag color="green">要做</Tag><span>{p.do_rules}</span></div> : null}
                  {p.dont_rules ? <div style={{ marginTop: 2 }}><Tag color="red">不做</Tag><span>{p.dont_rules}</span></div> : null}
                  {p.rule_refs?.length ? <div style={{ marginTop: 2 }}><Tag color="blue">规则</Tag><span>{(Array.isArray(p.rule_refs) ? p.rule_refs : [p.rule_refs]).join('、')}</span></div> : null}
                  {p.plan_refs?.length ? <div style={{ marginTop: 2 }}><Tag color="geekblue">方案</Tag><span>{(Array.isArray(p.plan_refs) ? p.plan_refs : [p.plan_refs]).join('、')}</span></div> : null}
                  {p.deliverable_spec ? <div style={{ marginTop: 2 }}><Tag>合格产出</Tag><span>{p.deliverable_spec}</span></div> : null}
                </Card>
              </Col>
            );
          })}
        </Row>
      </Card>

      {/* ── 供应商 ───────────────────────────────────────────── */}
      <Card title="模型供应商（base_url + api_key → /models 自动同步）"
        extra={<Button type="primary" onClick={() => setVendorEd({ ...emptyVendor })}>新增供应商</Button>}>
        <Table size="small" rowKey="id" loading={vendors.loading} dataSource={vendors.data?.vendors || []}
          columns={vendorCols} pagination={false} />
      </Card>

      {/* ── 模型库 ───────────────────────────────────────────── */}
      <Card title={`模型库（${modelRows.length} 个）`}
        extra={
          <Select allowClear placeholder="按供应商筛选" style={{ width: 180 }} value={modelFilter || undefined}
            onChange={(v) => setModelFilter(v || '')}
            options={(vendors.data?.vendors || []).map((v) => ({ value: v.id, label: v.vendor_key }))} />
        }>
        <Table size="small" rowKey="id" loading={models.loading} dataSource={modelRows}
          columns={modelCols} pagination={{ pageSize: 20 }} scroll={{ x: 1000 }} />
      </Card>

      {/* ── 新增/编辑供应商 ──────────────────────────────────── */}
      <Modal open={!!vendorEd} title={vendorEd?.vendor_key ? `编辑供应商 ${vendorEd.vendor_key}` : '新增供应商'}
        onCancel={() => setVendorEd(null)} footer={null} destroyOnClose>
        {vendorEd && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <div><Text type="secondary">vendor_key（唯一，如 qiniu）</Text>
              <Input value={vendorEd.vendor_key} disabled={!!vendorEd.vendor_key}
                onChange={(e) => setVendorEd({ ...vendorEd, vendor_key: e.target.value })} /></div>
            <div><Text type="secondary">名称</Text>
              <Input value={vendorEd.name} onChange={(e) => setVendorEd({ ...vendorEd, name: e.target.value })} /></div>
            <div><Text type="secondary">base_url（不含 /models）</Text>
              <Input value={vendorEd.base_url} placeholder="https://api.qnaigc.com/v1"
                onChange={(e) => setVendorEd({ ...vendorEd, base_url: e.target.value })} /></div>
            <div><Text type="secondary">api_key（保存后只显示掩码；留空则不改动原密钥）</Text>
              <Input.Password value={vendorEd.api_key} placeholder="sk-..."
                onChange={(e) => setVendorEd({ ...vendorEd, api_key: e.target.value })} /></div>
            <div><Text type="secondary">鉴权方式</Text>
              <Select style={{ width: '100%' }} value={vendorEd.auth_style} options={AUTH_OPTS}
                onChange={(v) => setVendorEd({ ...vendorEd, auth_style: v })} /></div>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary">排序（小=先用）</Text>
                <InputNumber style={{ width: '100%' }} min={0} value={vendorEd.priority_order}
                  onChange={(n) => setVendorEd({ ...vendorEd, priority_order: n })} /></Col>
              <Col span={12}><Text type="secondary">状态</Text>
                <Select style={{ width: '100%' }} value={vendorEd.status} options={STATUS_VENDOR}
                  onChange={(v) => setVendorEd({ ...vendorEd, status: v })} /></Col>
            </Row>
            <div><Text type="secondary">免费通道</Text>
              <Switch checked={!!vendorEd.is_free} onChange={(c) => setVendorEd({ ...vendorEd, is_free: c })} /></div>
            <Space>
              <Button type="primary" loading={busy} onClick={() => saveVendor(vendorEd)}>保存</Button>
              <Button onClick={() => setVendorEd(null)}>取消</Button>
            </Space>
          </Space>
        )}
      </Modal>

      {/* ── 新增/编辑岗位 ────────────────────────────────────── */}
      <Modal open={!!postEd} title={postEd?.post_key && postEd?.title ? `编辑岗位 ${postEd.title}` : '新增岗位'}
        onCancel={() => setPostEd(null)} footer={null} width={720} destroyOnClose>
        {postEd && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <Row gutter={12}>
              <Col span={8}><Text type="secondary">post_key（唯一）</Text>
                <Input value={postEd.post_key} disabled={!!postEd.id && !!postEd.title}
                  onChange={(e) => setPostEd({ ...postEd, post_key: e.target.value })} /></Col>
              <Col span={10}><Text type="secondary">岗位名</Text>
                <Input value={postEd.title} onChange={(e) => setPostEd({ ...postEd, title: e.target.value })} /></Col>
              <Col span={6}><Text type="secondary">状态</Text>
                <Select style={{ width: '100%' }} value={postEd.status} options={STATUS_POST}
                  onChange={(v) => setPostEd({ ...postEd, status: v })} /></Col>
            </Row>
            <div><Text type="secondary">职责描述</Text>
              <TextArea rows={2} value={postEd.description} onChange={(e) => setPostEd({ ...postEd, description: e.target.value })} /></div>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary">要做（do）</Text>
                <TextArea rows={3} value={postEd.do_rules} onChange={(e) => setPostEd({ ...postEd, do_rules: e.target.value })} /></Col>
              <Col span={12}><Text type="secondary">不做（don't）</Text>
                <TextArea rows={3} value={postEd.dont_rules} onChange={(e) => setPostEd({ ...postEd, dont_rules: e.target.value })} /></Col>
            </Row>
            <Row gutter={12}>
              <Col span={12}><Text type="secondary">关联规则（rule/redline topics，顿号分隔）</Text>
                <Input value={(postEd.rule_refs || []).join('、')} placeholder="TABLE_REUSE_FIRST、跑批两次即止"
                  onChange={(e) => setPostEd({ ...postEd, rule_refs: e.target.value.split(/[、,，]/).map((s) => s.trim()).filter(Boolean) })} /></Col>
              <Col span={12}><Text type="secondary">关联方案（文档锚点，顿号分隔）</Text>
                <Input value={(postEd.plan_refs || []).join('、')}
                  onChange={(e) => setPostEd({ ...postEd, plan_refs: e.target.value.split(/[、,，]/).map((s) => s.trim()).filter(Boolean) })} /></Col>
            </Row>
            <div><Text type="secondary">常驻上下文 context_pack（0 上下文注入，JSON）</Text>
              <TextArea rows={2} value={typeof postEd.context_pack === 'string' ? postEd.context_pack : JSON.stringify(postEd.context_pack || {}, null, 2)}
                onChange={(e) => setPostEd({ ...postEd, context_pack: e.target.value })} /></div>
            <div><Text type="secondary">合格产出（deliverable_spec）</Text>
              <TextArea rows={2} value={postEd.deliverable_spec} onChange={(e) => setPostEd({ ...postEd, deliverable_spec: e.target.value })} /></div>
            <Space>
              <Button type="primary" loading={busy} onClick={async () => {
                let cp = postEd.context_pack;
                if (typeof cp === 'string') { try { cp = JSON.parse(cp || '{}'); } catch { message.error('context_pack 不是合法 JSON'); return; } }
                await savePost({ ...postEd, context_pack: cp });
              }}>保存</Button>
              <Button onClick={() => setPostEd(null)}>取消</Button>
            </Space>
          </Space>
        )}
      </Modal>

      {/* ── 换人 ─────────────────────────────────────────────── */}
      <Modal open={!!switchFor} title={switchFor ? `换人：${switchFor.title}` : ''}
        onCancel={() => setSwitchFor(null)} footer={null} destroyOnClose>
        {switchFor && (
          <Space direction="vertical" style={{ width: '100%' }} size={10}>
            <Alert type="info" showIcon message="切换会立即生效；旧任职保留 ended_at 留痕，随时可查。" />
            <div><Text type="secondary">由哪个 AI 担任（来自协作指挥台画像表）</Text>
              <Select style={{ width: '100%' }} value={swForm.roster_id || undefined}
                options={(roster.data?.roster || []).map((r) => ({ value: r.id, label: `${r.name}（${r.model}）` }))}
                onChange={(v) => setSwForm({ ...swForm, roster_id: v })} /></div>
            <div><Text type="secondary">通道描述（如 七牛 conatus-free + pi）</Text>
              <Input value={swForm.provider_desc} onChange={(e) => setSwForm({ ...swForm, provider_desc: e.target.value })} /></div>
            <div><Text type="secondary">换人原因</Text>
              <Input value={swForm.reason} onChange={(e) => setSwForm({ ...swForm, reason: e.target.value })} /></div>
            <Space>
              <Button type="primary" loading={busy} onClick={() => switchHolder(switchFor.id)}>确认换人</Button>
              <Button onClick={() => setSwitchFor(null)}>取消</Button>
            </Space>
          </Space>
        )}
      </Modal>
    </Space>
  );
}

import { useMemo, useState } from 'react';
import {
  Alert, Badge, Button, Card, Col, Descriptions, Divider, Drawer, Empty, Form, Input,
  InputNumber, Modal, Popconfirm, Row, Segmented, Select, Space, Statistic, Switch,
  Table, Tabs, Tag, Tooltip, Typography, message,
} from 'antd';
import {
  ReloadOutlined, ImportOutlined, PlusOutlined, SearchOutlined,
} from '@ant-design/icons';
import { apiSkills, useAsync } from '../apiSkills.js';

const { Text, Paragraph } = Typography;

// Skill 库（2026-12-01 用户拍板）：把「技能」当核心资产管理。
// 三件事必须在这一页做得舒服，否则这页就没人用：
//   ① 一眼看清有多少条、哪些从没被用过（僵尸 skill 该删）；
//   ② 按分类/标签/来源/关键词找得到，且列表不带正文（正文单独开抽屉看）；
//   ③ 命中情况可复盘——哪条常被召回但没人展开，说明描述写得不准。
const CATEGORY_COLOR = {
  审查类: 'red', 工程类: 'blue', 主题类: 'green', 写作类: 'purple',
  规划类: 'orange', 上下文类: 'cyan', 工具类: 'default',
};

const SOURCE_LABEL = { local: '本地', 'mcode-stack': 'mcode', manual: '手写' };

export default function SkillLibrary({ onSaved }) {
  const [filters, setFilters] = useState({ category: '', tag: '', q: '', source: '', enabled: 'all' });
  const [detail, setDetail] = useState(null);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [form] = Form.useForm();
  const [msg, holder] = message.useMessage();

  const list = useAsync(() => apiSkills.list({ ...filters, limit: 500 }), [JSON.stringify(filters)]);
  const stats = useAsync(() => apiSkills.stats(30), []);

  const rows = list.data?.items || [];
  const knownCats = list.data?.known_categories || Object.keys(CATEGORY_COLOR);
  const allTags = useMemo(() => {
    const s = new Set();
    rows.forEach((r) => (r.tags || []).forEach((t) => s.add(t)));
    return [...s].sort();
  }, [rows]);

  const openDetail = async (row) => {
    setDetail({ ...row, body: '', loading: true });
    try {
      const d = await apiSkills.detail(row.id);
      setDetail({ ...row, ...d, loading: false });
    } catch (e) {
      msg.error(`读取正文失败：${e.message}`);
      setDetail({ ...row, body: '', loading: false });
    }
  };

  const openEdit = (row) => {
    form.setFieldsValue({
      id: row?.id || '',
      title: row?.title || '',
      description: row?.description || '',
      when_to_use: row?.when_to_use || '',
      when_not: row?.when_not || '',
      category: row?.category || '工具类',
      tags: row?.tags || [],
      priority: row?.priority ?? 50,
      pinned: row?.pinned ?? false,
      enabled: row?.enabled ?? true,
      note: row?.note || '',
      body: row?.body || '',
    });
    setEditing(row?.id || 'new');
    if (row?.id && !row.body) {
      apiSkills.detail(row.id).then((d) => form.setFieldsValue({ body: d.body || '' })).catch(() => {});
    }
  };

  const save = async () => {
    const v = await form.validateFields();
    setBusy(true);
    try {
      const r = await apiSkills.save(v);
      msg.success(`已保存 ${r.id}（版本 v${r.version}${r.changed ? '，内容有变' : '，内容未变'}）`);
      setEditing(null);
      list.reload();
      stats.reload();
      onSaved?.();
    } catch (e) {
      msg.error(`保存失败：${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (row, enabled) => {
    try {
      await apiSkills.toggle({ id: row.id, enabled });
      list.reload();
      stats.reload();
    } catch (e) {
      msg.error(`切换失败：${e.message}`);
    }
  };

  const remove = async (row) => {
    try {
      await apiSkills.remove({ id: row.id, purge_body: false });
      msg.success(`已删除 ${row.id}（正文保留，可从记忆页恢复）`);
      list.reload();
      stats.reload();
    } catch (e) {
      msg.error(`删除失败：${e.message}`);
    }
  };

  const doImport = async () => {
    setBusy(true);
    try {
      const r = await apiSkills.import({});
      msg.success(`导入完成：新增/更新 ${(r.imported || []).length}，跳过 ${(r.skipped || []).length}，失败 ${(r.failed || []).length}`);
      list.reload();
      stats.reload();
    } catch (e) {
      msg.error(`导入失败：${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const cols = [
    {
      title: 'ID / 标题', dataIndex: 'id', width: 260,
      render: (id, row) => (
        <Space direction="vertical" size={0}>
          <a onClick={() => openDetail(row)}><b>{row.title || id}</b></a>
          <Text type="secondary" style={{ fontSize: 12 }}>{id}</Text>
        </Space>
      ),
    },
    {
      title: '分类', dataIndex: 'category', width: 96,
      render: (v) => <Tag color={CATEGORY_COLOR[v] || 'default'}>{v || '未分类'}</Tag>,
    },
    {
      title: '适合场景', dataIndex: 'when_to_use',
      render: (v) => (v ? <Text ellipsis={{ tooltip: v }} style={{ maxWidth: 380 }}>{v}</Text> : <Text type="secondary">—</Text>),
    },
    {
      title: '标签', dataIndex: 'tags', width: 200,
      render: (tags) => (
        <Space size={[2, 2]} wrap>
          {(tags || []).slice(0, 3).map((t) => <Tag key={t} bordered={false}>{t}</Tag>)}
          {(tags || []).length > 3 && <Tooltip title={(tags || []).slice(3).join(' / ')}><Tag bordered={false}>+{tags.length - 3}</Tag></Tooltip>}
        </Space>
      ),
    },
    {
      title: '优先级', dataIndex: 'priority', width: 80,
      sorter: (a, b) => a.priority - b.priority,
      render: (v, row) => <Space size={4}>{row.pinned ? <Tag color="gold">置顶</Tag> : null}<Text code>{v}</Text></Space>,
    },
    {
      title: '命中', dataIndex: 'hit_count', width: 96,
      sorter: (a, b) => a.hit_count - b.hit_count,
      render: (v, row) => (
        <Tooltip title={`最近命中：${row.last_hit_at || '从未'}`}>
          <Badge count={v} showZero color={v ? '#1677ff' : '#d9d9d9'} overflowCount={9999} />
        </Tooltip>
      ),
    },
    {
      title: '来源', dataIndex: 'source', width: 96,
      render: (v) => <Tag bordered={false}>{SOURCE_LABEL[v] || v || '—'}</Tag>,
    },
    {
      title: '启用', dataIndex: 'enabled', width: 72,
      render: (v, row) => <Switch size="small" checked={v} onChange={(x) => toggle(row, x)} />,
    },
    {
      title: '操作', key: 'act', width: 130,
      render: (_, row) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(row)}>编辑</Button>
          <Popconfirm title="停用比删除安全；删除只移出注册表，正文仍留在记忆页" onConfirm={() => remove(row)}>
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const summary = stats.data?.summary || {};
  const byCat = stats.data?.by_category || [];
  const neverHit = stats.data?.never_hit || [];
  const topHit = stats.data?.top_hit || [];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      {holder}

      <Row gutter={12}>
        <Col span={6}><Card size="small"><Statistic title="Skill 总数" value={summary.total ?? 0} suffix={<Text type="secondary" style={{ fontSize: 12 }}>条</Text>} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="已启用" value={summary.enabled ?? 0} valueStyle={{ color: '#1677ff' }} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title={`近 ${stats.data?.days ?? 30} 天命中`} value={summary.total_hits ?? 0} valueStyle={{ color: '#52c41a' }} /></Card></Col>
        <Col span={6}><Card size="small"><Statistic title="从未命中" value={neverHit.length} valueStyle={{ color: neverHit.length ? '#faad14' : undefined }} suffix={<Text type="secondary" style={{ fontSize: 12 }}>条待复盘</Text>} /></Card></Col>
      </Row>

      <Card size="small">
        <Space wrap size={8}>
          <Select
            allowClear placeholder="分类" style={{ width: 130 }}
            value={filters.category || undefined}
            onChange={(v) => setFilters((f) => ({ ...f, category: v || '' }))}
            options={knownCats.map((c) => ({ value: c, label: `${c}（${byCat.find((x) => x.category === c)?.count ?? 0}）` }))}
          />
          <Select
            allowClear showSearch placeholder="标签" style={{ width: 150 }}
            value={filters.tag || undefined}
            onChange={(v) => setFilters((f) => ({ ...f, tag: v || '' }))}
            options={allTags.map((t) => ({ value: t, label: t }))}
          />
          <Select
            allowClear placeholder="来源" style={{ width: 120 }}
            value={filters.source || undefined}
            onChange={(v) => setFilters((f) => ({ ...f, source: v || '' }))}
            options={[{ value: 'local', label: '本地' }, { value: 'mcode-stack', label: 'mcode' }, { value: 'manual', label: '手写' }]}
          />
          <Segmented
            value={filters.enabled}
            onChange={(v) => setFilters((f) => ({ ...f, enabled: v }))}
            options={[{ value: 'all', label: '全部' }, { value: 'true', label: '启用' }, { value: 'false', label: '停用' }]}
          />
          <Input
            allowClear prefix={<SearchOutlined />} placeholder="搜标题 / 描述 / 场景" style={{ width: 240 }}
            value={filters.q}
            onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
          />
          <Button icon={<ReloadOutlined />} onClick={() => { list.reload(); stats.reload(); }}>刷新</Button>
          <Button icon={<PlusOutlined />} type="primary" onClick={() => openEdit(null)}>新建</Button>
          <Popconfirm title="扫描 ~/.workbuddy/skills 并镜像进库（只读本地，不改本地文件）" onConfirm={doImport}>
            <Button icon={<ImportOutlined />} loading={busy}>从本地导入</Button>
          </Popconfirm>
        </Space>
      </Card>

      <Card size="small" styles={{ body: { padding: 0 } }}>
        <Table
          rowKey="id"
          size="small"
          loading={list.loading}
          dataSource={rows}
          columns={cols}
          pagination={{ pageSize: 20, showSizeChanger: true, showTotal: (t) => `共 ${t} 条` }}
          scroll={{ x: 1280 }}
        />
      </Card>

      <Tabs
        size="small"
        items={[
          {
            key: 'top', label: `命中 Top（${topHit.length}）`,
            children: topHit.length ? (
              <Table
                rowKey="id" size="small" pagination={false}
                dataSource={topHit}
                columns={[
                  { title: 'Skill', dataIndex: 'id', render: (v, r) => <a onClick={() => openDetail(r)}>{r.title || v}</a> },
                  { title: '命中次数', dataIndex: 'hit_count', width: 110 },
                  { title: '最近命中', dataIndex: 'last_hit_at', width: 170, render: (v) => v || '—' },
                ]}
              />
            ) : <Empty description="近 30 天还没有命中记录（模型调 skill_recall / skill_get 后才会产生）" />,
          },
          {
            key: 'never', label: `从未命中（${neverHit.length}）`,
            children: neverHit.length ? (
              <>
                <Alert
                  type="warning" showIcon style={{ marginBottom: 8 }}
                  message="这些 skill 近 30 天一次都没被召回。要么描述写的不是用户会说的话，要么根本用不上——前者改 when_to_use，后者建议停用。"
                />
                <Table
                  rowKey="id" size="small" pagination={{ pageSize: 10 }}
                  dataSource={neverHit}
                  columns={[
                    { title: 'Skill', dataIndex: 'id', render: (v, r) => <b>{r.title || v}</b> },
                    { title: '分类', dataIndex: 'category', width: 100, render: (v) => <Tag color={CATEGORY_COLOR[v] || 'default'}>{v}</Tag> },
                    { title: '适合场景', dataIndex: 'when_to_use', render: (v) => v || <Text type="secondary">（空：这就是召不回来的原因）</Text> },
                    { title: '操作', width: 90, render: (_, r) => <Button size="small" onClick={() => openEdit(r)}>去改</Button> },
                  ]}
                />
              </>
            ) : <Empty description="所有 skill 都有命中过" />,
          },
        ]}
      />

      <Drawer
        open={!!detail} onClose={() => setDetail(null)} width={720}
        title={detail ? `${detail.title || detail.id}` : ''}
        extra={detail && (
          <Space>
            <Button size="small" onClick={() => { setDetail(null); openEdit(detail); }}>编辑</Button>
            <Tag color={CATEGORY_COLOR[detail.category] || 'default'}>{detail.category}</Tag>
          </Space>
        )}
      >
        {detail && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="ID" span={2}><Text code>{detail.id}</Text></Descriptions.Item>
              <Descriptions.Item label="来源">{SOURCE_LABEL[detail.source] || detail.source}</Descriptions.Item>
              <Descriptions.Item label="版本">v{detail.version}</Descriptions.Item>
              <Descriptions.Item label="优先级">{detail.priority}</Descriptions.Item>
              <Descriptions.Item label="命中次数">{detail.hit_count}</Descriptions.Item>
              <Descriptions.Item label="适合场景" span={2}>{detail.when_to_use || <Text type="secondary">—</Text>}</Descriptions.Item>
              <Descriptions.Item label="不适合" span={2}>{detail.when_not || <Text type="secondary">—</Text>}</Descriptions.Item>
              <Descriptions.Item label="标签" span={2}>
                <Space size={[2, 2]} wrap>{(detail.tags || []).map((t) => <Tag key={t} bordered={false}>{t}</Tag>)}</Space>
              </Descriptions.Item>
            </Descriptions>
            <div>
              <Text strong>描述</Text>
              <Paragraph type="secondary" style={{ marginTop: 4 }}>{detail.description || '—'}</Paragraph>
            </div>
            <Divider style={{ margin: '4px 0' }}>正文（{detail.body_len || 0} 字符，按需加载）</Divider>
            <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12, background: 'rgba(127,127,127,.08)', padding: 12, borderRadius: 6, maxHeight: 420, overflow: 'auto' }}>
              {detail.loading ? '加载中…' : (detail.body || '（无正文）')}
            </pre>
          </Space>
        )}
      </Drawer>

      <Modal
        open={!!editing} onCancel={() => setEditing(null)} onOk={save} confirmLoading={busy}
        width={820} title={editing === 'new' ? '新建 Skill' : `编辑 ${editing}`} destroyOnClose
      >
        <Form form={form} layout="vertical" size="small">
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="id" label="ID" rules={[{ required: true, message: '必填' }]}
                extra="小写字母/数字/-/_//，如 mcode/pr-review">
                <Input disabled={editing !== 'new'} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="title" label="标题" rules={[{ required: true, message: '必填' }]}><Input /></Form.Item>
            </Col>
          </Row>
          <Form.Item name="description" label="描述（常驻可查的一句话）"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="when_to_use" label="适合场景（写用户会说的话，这是召回命中的关键）">
            <Input.TextArea rows={2} placeholder="例：用户说「帮我审查这个 PR」「看下这个分支能不能合」" />
          </Form.Item>
          <Form.Item name="when_not" label="不适合场景（防误用）"><Input.TextArea rows={2} /></Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item name="category" label="分类"><Select options={Object.keys(CATEGORY_COLOR).map((c) => ({ value: c, label: c }))} /></Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="tags" label="标签"><Select mode="tags" tokenSeparators={[',', '，', ' ']} /></Form.Item>
            </Col>
            <Col span={4}>
              <Form.Item name="priority" label="优先级"><InputNumber min={0} max={100} style={{ width: '100%' }} /></Form.Item>
            </Col>
            <Col span={2}>
              <Form.Item name="pinned" label="置顶" valuePropName="checked"><Switch size="small" /></Form.Item>
            </Col>
            <Col span={2}>
              <Form.Item name="enabled" label="启用" valuePropName="checked"><Switch size="small" /></Form.Item>
            </Col>
          </Row>
          <Form.Item name="body" label="正文（Markdown，按需加载时才取）">
            <Input.TextArea rows={12} style={{ fontFamily: 'ui-monospace, monospace', fontSize: 12 }} />
          </Form.Item>
          <Form.Item name="note" label="备注"><Input placeholder="迁移来源、维护人、注意事项" /></Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}

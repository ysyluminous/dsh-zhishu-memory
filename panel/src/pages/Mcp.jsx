import { useEffect, useRef, useState } from 'react';
import QRCode from 'qrcode';
import {
  Alert, Button, Card, Col, Input, message, Modal, Popconfirm, Row, Space,
  Statistic, Table, Tag, Typography, Empty, Spin, Segmented,
} from 'antd';
import { useLoad, api } from '../api';
import {
  buildPairUrl, clearSavedBaseUrl, maskKey, normalizeBaseUrl, resolveBaseUrl,
  saveBaseUrl, validateBaseUrl,
} from '../mem_pair';

const { Text } = Typography;

const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—');

// ── 手机接入（扫码配对，2026-12-19）─────────────────────────────────────────
// 码内容 zhishu://mem/add?v=1&url=<服务地址>&key=<明文>，由 App 端 MemPairCodec 解析。
// 零后端改动：数据直接复用 KeyManager 已加载的 keys 列表，不新增任何 /console/api 调用。
function QrBody({ url }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    // M 级纠错：手机相机在屏幕上扫，沾一点反光/摩尔纹也还能读出来。
    QRCode.toCanvas(canvas, url, { width: 264, margin: 1, errorCorrectionLevel: 'M' })
      .catch(() => message.error('二维码生成失败，刷新后重试'));
  }, [url]);

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <div style={{ textAlign: 'center' }}>
        <canvas ref={canvasRef} />
      </div>
      <Text type="secondary" style={{ fontSize: 12 }}>
        用手机「智枢」App 扫上面的码：服务地址与 API Key 一次填好，App 里点保存才生效。
      </Text>
      <Text code copyable style={{ fontSize: 12, wordBreak: 'break-all' }}>{url}</Text>
      <Alert
        type="warning" showIcon
        message="二维码里含 API Key 明文，等同把钥匙交给这台手机：只在自己的设备上扫，不要截图、不要外发。"
      />
    </Space>
  );
}

function PhoneAccessCard({ rows }) {
  const [baseUrl, setBaseUrl] = useState(() => resolveBaseUrl(window.location.origin));
  const [draft, setDraft] = useState('');
  const [qr, setQr] = useState(null); // { url, row }

  const codable = rows.filter((r) => r.key_plain);
  const legacyCount = rows.length - codable.length;

  const save = () => {
    const value = draft.trim();
    const err = validateBaseUrl(value);
    if (err) { message.error(err); return; }
    saveBaseUrl(value);
    setBaseUrl(normalizeBaseUrl(value));
    message.success('已记住这个服务地址');
  };

  const resetDefault = () => {
    clearSavedBaseUrl();
    const fallback = import.meta.env?.VITE_PANEL_PUBLIC_BASE_URL?.trim() || window.location.origin;
    setBaseUrl(normalizeBaseUrl(fallback));
    message.success('已恢复默认（构建期变量或当前站点地址）');
  };

  const openQr = (row) => {
    setQr({
      row,
      url: buildPairUrl({ baseUrl, apiKey: row.key_plain, name: row.name }),
    });
  };

  return (
    <>
      <Card size="small" title="手机接入（扫码配对）">
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <Alert
            type="info" showIcon
            message="手机扫一下就能加记忆模块：服务地址 + API Key 一次填好，App 里确认后才保存。"
          />
          <Space wrap>
            <Text type="secondary">服务地址：</Text>
            <Input
              style={{ width: 320 }}
              value={draft}
              placeholder={baseUrl || 'http://192.168.31.11:41012'}
              onChange={(e) => setDraft(e.target.value)}
              onPressEnter={save}
            />
            <Button onClick={save} disabled={!draft.trim()}>记住并用这个</Button>
            <Button type="text" onClick={resetDefault}>恢复默认</Button>
          </Space>
          <Text type="secondary" style={{ fontSize: 12 }}>
            当前使用：<Text code>{baseUrl || '（空，出码前请先填）'}</Text>
            ，手机必须能访问到它。默认取构建期 PANEL_PUBLIC_BASE_URL，没配就用当前站点地址。
          </Text>

          {rows.length === 0 ? (
            <Empty description="还没有 key，先在上面生成一个" />
          ) : codable.length === 0 ? (
            <Alert
              type="warning" showIcon
              message="这些 key 都没存明文，出不了码。老 key 的明文从未落盘——新建一个专供手机的 key（上限 20），出码只认新 key。"
            />
          ) : (
            <Space direction="vertical" style={{ width: '100%' }} size={8}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                点「出码」生成该 key 的配对二维码（{codable.length} 个可出码）：
              </Text>
              {codable.map((r) => (
                <div
                  key={r.id}
                  style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
                >
                  <Space size={8}>
                    <Text strong>{r.name || '未命名'}</Text>
                    <Text type="secondary" code>{r.fingerprint}</Text>
                    <Text type="secondary" style={{ fontSize: 12 }}>{maskKey(r.key_plain)}</Text>
                  </Space>
                  <Button size="small" onClick={() => openQr(r)}>出码</Button>
                </div>
              ))}
              {legacyCount > 0 ? (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  另有 {legacyCount} 个老 key 未存明文，无法出码。
                </Text>
              ) : null}
            </Space>
          )}
        </Space>
      </Card>

      <Modal
        open={!!qr}
        onCancel={() => setQr(null)}
        footer={null}
        width={560}
        title={qr ? `配对码：${qr.row.name || qr.row.fingerprint}` : ''}
      >
        {qr ? <QrBody url={qr.url} /> : null}
      </Modal>
    </>
  );
}


// ── API Key 管理（2026-12-01 用户定：key 只能在页面生成，新 key 存明文可眼睛查看）──
function KeyManager() {
  const { data, loading, error, reload } = useLoad(api.keys);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [creating, setCreating] = useState(false);
  const [revealed, setRevealed] = useState({}); // hash -> true
  const [freshKey, setFreshKey] = useState(null); // 刚生成弹窗展示一次

  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;

  const rows = data?.rows || [];

  const create = async () => {
    if (!name.trim()) { message.warning('先填名称（给哪个智能体/设备用）'); return; }
    setCreating(true);
    try {
      const r = await api.keysCreate({ name, note });
      setFreshKey(r.row);
      setName(''); setNote('');
      message.success(`已生成：${r.row.fingerprint}`);
      reload();
    } catch (e) {
      message.error(`生成失败：${e.message || e}`);
    } finally {
      setCreating(false);
    }
  };

  const revoke = async (id) => {
    try {
      await api.keysRevoke({ id });
      message.success('已吊销');
      reload();
    } catch (e) {
      message.error(`吊销失败：${e.message || e}`);
    }
  };

  const copy = async (text) => {
    try { await navigator.clipboard.writeText(text); message.success('已复制'); }
    catch { message.warning('复制失败，请手动选择复制'); }
  };

  const columns = [
    { title: '名称', dataIndex: 'name', width: 180, render: (v) => <Text strong>{v || '—'}</Text> },
    // 说明：出码入口不放在这一列，而在下方「手机接入」卡里（带安全提示与服务地址设置）。
    { title: '备注', dataIndex: 'note', width: 220, ellipsis: true, render: (v) => v || <Text type="secondary">—</Text> },
    {
      title: '指纹', dataIndex: 'fingerprint', width: 120,
      render: (v) => <Text code>{v}</Text>,
    },
    {
      title: 'Key 明文', dataIndex: 'key_plain', width: 260,
      render: (v, r) => {
        if (!v) return <Text type="secondary">未存明文（老key，需全文请重新生成）</Text>;
        return (
          <Space size={4}>
            <Text code style={{ fontSize: 12 }}>
              {revealed[r.id] ? v : `${v.slice(0, 5)}${'•'.repeat(18)}`}
            </Text>
            <Button
              size="small" type="text"
              onClick={() => setRevealed((s) => ({ ...s, [r.id]: !s[r.id] }))}
            >
              {revealed[r.id] ? '隐藏' : '👁 查看'}
            </Button>
            {revealed[r.id] ? <Button size="small" type="text" onClick={() => copy(v)}>复制</Button> : null}
          </Space>
        );
      },
    },
    { title: '创建', dataIndex: 'created_at', width: 150, render: fmtTime },
    { title: '最近使用', dataIndex: 'last_used_at', width: 150, render: fmtTime },
    {
      title: '操作', width: 90,
      render: (_, r) => (
        <Popconfirm title={`吊销 ${r.name || r.fingerprint}？使用它的客户端会立即断`} onConfirm={() => revoke(r.id)}>
          <Button size="small" danger type="text">吊销</Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Alert
        type="warning" showIcon
        message="MCP 已强制鉴权：不带 x-api-key 的调用会直接报错（有日志有审计）。配置写法见 docs/agents-onboarding.md。"
      />
      <Card size="small" title="生成新 Key">
        <Space direction="vertical" style={{ width: '100%' }} size={8}>
          <Space wrap>
            <Input
              style={{ width: 260 }} placeholder="名称（必填，如：妙手AI / DSH桥）"
              value={name} maxLength={40} onChange={(e) => setName(e.target.value)}
              onPressEnter={create}
            />
            <Input
              style={{ width: 320 }} placeholder="备注（可选，用途/给的谁/日期）"
              value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
              onPressEnter={create}
            />
            <Button type="primary" loading={creating} onClick={create}>生成</Button>
          </Space>
          <Text type="secondary" style={{ fontSize: 12 }}>
            生成后明文立即入库（供上面眼睛按钮随时查看）；上限 20 把，不用的先吊销。
          </Text>
        </Space>
      </Card>
      <Table
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={rows}
        pagination={false}
        scroll={{ x: 1100 }}
      />
      <PhoneAccessCard rows={rows} />
      <Modal
        open={!!freshKey} onCancel={() => setFreshKey(null)} footer={null} width={560}
        title={`新 Key 已生成：${freshKey?.fingerprint || ''}`}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={8}>
          <Text type="secondary">明文已入库，之后随时可在列表点「👁 查看」取回。</Text>
          <Text code copyable style={{ fontSize: 13, wordBreak: 'break-all' }}>{freshKey?.key || ''}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            客户端配置：headers 加 {"{"} "x-api-key": "上面这串" {"}"}，见 docs/agents-onboarding.md。
          </Text>
        </Space>
      </Modal>
    </Space>
  );
}

const CLIENT_COLUMNS = [
  {
    title: '客户端', dataIndex: 'client', ellipsis: true,
    render: (v, r) => (
      <Space size={6}>
        <Text strong>{v || '未知'}</Text>
        {r.version ? <Tag>{r.version}</Tag> : null}
        {r.active ? <Tag color="green">在线</Tag> : null}
      </Space>
    ),
  },
  { title: '用户', dataIndex: 'user_name', width: 110, render: (v, r) => v || r.user || '—' },
  { title: 'Key', dataIndex: 'key_fp', width: 110, render: (v) => (v ? <Text code>{v}</Text> : '—') },
  { title: 'IP', dataIndex: 'ip', width: 130 },
  { title: '会话', dataIndex: 'sessions', width: 70 },
  { title: '调用', dataIndex: 'calls', width: 70 },
  {
    title: '失败', dataIndex: 'errors', width: 70,
    render: (v) => (v ? <Tag color="red">{v}</Tag> : <Text type="secondary">0</Text>),
  },
  { title: '最近工具', dataIndex: 'last_tool', width: 150, ellipsis: true },
  { title: '最后活跃', dataIndex: 'last', width: 170, render: fmtTime },
];

const EVENT_COLUMNS = [
  { title: '时间', dataIndex: 't', width: 170, render: fmtTime },
  {
    title: '类型', dataIndex: 'k', width: 90,
    render: (v) => <Tag>{v === 'tool' ? '调用' : v === 'session' ? '会话' : v === 'list' ? '列表' : v || '—'}</Tag>,
  },
  { title: '工具', dataIndex: 'tool', width: 180, ellipsis: true },
  {
    title: '结果', dataIndex: 'ok', width: 80,
    render: (v) => (v === false ? <Tag color="red">失败</Tag> : <Tag color="green">ok</Tag>),
  },
  { title: '耗时ms', dataIndex: 'ms', width: 90, render: (v) => (v ? v : '—') },
  { title: '用户', dataIndex: 'un', width: 110, render: (v, r) => v || r.u || '—' },
  { title: '客户端', dataIndex: 'cv', width: 140, ellipsis: true },
];

export default function Mcp() {
  const [tab, setTab] = useState('keys');
  const { data, loading, error } = useLoad(api.mcp);

  if (loading) return <Spin />;
  if (error) return <Empty description={String(error.message || error)} />;

  const s = data?.summary || {};
  const srv = data?.server || {};
  const scan = data?.scan || {};

  return (
    <Space direction="vertical" style={{ width: '100%' }} size={12}>
      <Row gutter={[12, 12]}>
        <Col xs={12} md={6}><Card size="small"><Statistic title="在线客户端" value={s.active ?? 0} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="今日调用" value={s.calls_24h ?? 0} /></Card></Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="今日失败"
              value={s.errors_24h ?? 0}
              valueStyle={(s.errors_24h ?? 0) > 0 ? { color: '#c0392b' } : undefined}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="暴露工具数" value={srv.tools ?? 0} /></Card></Col>
      </Row>

      <Card size="small" title="服务入口">
        <Row gutter={[12, 6]}>
          <Col span={12}><Text type="secondary">MCP 地址：</Text><Text code>{srv.endpoint || '—'}</Text></Col>
          <Col span={6}><Text type="secondary">传输：</Text>{srv.transport || '—'}</Col>
          <Col span={6}>
            <Text type="secondary">鉴权：</Text>
            {srv.require_key ? <Tag color="red">必须 x-api-key</Tag> : <Tag>本地免 key</Tag>}
          </Col>
          <Col span={12}><Text type="secondary">实例：</Text>{srv.env || '—'} · {srv.db || '—'}</Col>
          <Col span={12}>
            <Text type="secondary">审计：</Text>
            {scan.kept ?? '—'} 条留存
            {scan.path ? <Text type="secondary">（{scan.path}）</Text> : null}
          </Col>
        </Row>
      </Card>

      <Segmented
        value={tab}
        onChange={setTab}
        options={[
          { label: 'API Key 管理', value: 'keys' },
          { label: `客户端 ${(data?.clients || []).length}`, value: 'clients' },
          { label: `最近事件 ${(data?.events || []).length}`, value: 'events' },
        ]}
      />

      {tab === 'keys' ? <KeyManager /> : tab === 'clients' ? (
        <Table
          size="small"
          rowKey={(r) => `${r.client}|${r.version}|${r.user}|${r.key_fp}|${r.ip}`}
          columns={CLIENT_COLUMNS}
          dataSource={data?.clients || []}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          scroll={{ x: 1100 }}
          rowClassName={(r) => (r.errors ? 'row-has-errors' : '')}
        />
      ) : (
        <Table
          size="small"
          rowKey={(r, i) => `${r.ms || ''}-${r.tool || ''}-${i}`}
          columns={EVENT_COLUMNS}
          dataSource={data?.events || []}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          scroll={{ x: 900 }}
        />
      )}

      <Text type="secondary" style={{ fontSize: 12 }}>
        这一页读的是本机审计 JSONL，不查数据库：库挂了也能看到「谁在调、调没调通」。
        生成时间 {data?.generated_at || '—'}
      </Text>
    </Space>
  );
}

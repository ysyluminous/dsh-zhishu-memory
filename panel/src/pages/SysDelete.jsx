// 预删除台账（sys_delete）：按「类型 + 类型 id」查看全部内容，二选一决策。
import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Button, Card, Drawer, Empty, Input, Radio, Space, Table, Tag, Typography, message,
} from 'antd';
import { DeleteOutlined, EyeOutlined, ReloadOutlined, SafetyOutlined } from '@ant-design/icons';
import * as api from '../api';

const { Text, Title } = Typography;

const STATE_COLOR = { pending: 'gold', deleted: 'red', kept: 'green', expired: 'default' };
const BUCKET_LABEL = {
  direct_del: '可直接删',
  manual_confirm: '人工确认',
  human_review: '需人工看',
};
const BUCKET_COLOR = { direct_del: 'red', manual_confirm: 'gold', human_review: 'blue' };

export default function SysDelete() {
  const [state, setState] = useState('pending');
  const [bucket, setBucket] = useState('');
  const [objType, setObjType] = useState('');
  const [items, setItems] = useState([]);
  const [stats, setStats] = useState({});
  const [buckets, setBuckets] = useState({});
  const [busy, setBusy] = useState(false);

  const [detailOpen, setDetailOpen] = useState(false);
  const [cur, setCur] = useState(null);      // 当前台账记录
  const [snap, setSnap] = useState(null);    // 对象完整快照
  const [note, setNote] = useState('');
  const [deciding, setDeciding] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const d = await api.sysDeleteList({ state, bucket, obj_type: objType, limit: 300 });
      setItems(d.items || []);
      setStats(d.stats || {});
      setBuckets(d.buckets || {});
    } catch (e) {
      message.error(`加载失败：${e?.message || e}`);
    } finally {
      setBusy(false);
    }
  }, [state, bucket, objType]);

  useEffect(() => { load(); }, [load]);

  async function openDetail(rec) {
    setCur(rec); setSnap(null); setNote(rec.note || '');
    setDetailOpen(true);
    try {
      const d = await api.sysDeleteDetail({ id: rec.id });
      setSnap(d.snapshot || null);
    } catch (e) {
      message.error(`详情加载失败：${e?.message || e}`);
    }
  }

  async function decide(action) {
    if (!cur) return;
    setDeciding(true);
    try {
      const r = await api.sysDeleteDecide({ id: cur.id, action, note });
      if (r.ok) {
        message.success(action === 'delete' ? '已确认删除（原表记录已移除，台账归档）' : '已标记保留');
        setDetailOpen(false);
        load();
      } else {
        message.error(r.error || '操作失败');
      }
    } catch (e) {
      message.error(`操作失败：${e?.message || e}`);
    } finally {
      setDeciding(false);
    }
  }

  const cols = [
    { title: '类型', dataIndex: 'obj_type', width: 90 },
    { title: '对象 ID', dataIndex: 'obj_id', ellipsis: true,
      render: (v) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
    { title: '标题', dataIndex: 'title', ellipsis: true },
    { title: '档位', dataIndex: 'bucket', width: 100,
      render: (v) => <Tag color={BUCKET_COLOR[v]}>{BUCKET_LABEL[v] || v}</Tag> },
    { title: '状态', dataIndex: 'state', width: 90,
      render: (v) => <Tag color={STATE_COLOR[v]}>{v}</Tag> },
    { title: '命中规则', dataIndex: 'reason', ellipsis: true },
    { title: '登记时间', dataIndex: 'created_at', width: 110,
      render: (v) => v ? String(v).slice(5, 16).replace('T', ' ') : '' },
    { title: '', width: 80, render: (_, r) =>
      <Button size="small" icon={<EyeOutlined />} onClick={() => openDetail(r)}>查看</Button> },
  ];

  const totalPending = stats.pending || 0;

  return (
    <div>
      <Title level={4} style={{ marginTop: 0 }}>
        <SafetyOutlined /> 预删除台账
        <Text type="secondary" style={{ fontSize: 13, fontWeight: 400, marginLeft: 8 }}>
          候选先入台账；点「查看」可看该对象全部内容，再决定 删除 / 保留
        </Text>
      </Title>

      <Alert type="info" showIcon style={{ marginBottom: 12 }}
        message={`待确认 ${totalPending} 条 · 已删 ${(stats.deleted || 0)} 条归档 · 已保留 ${(stats.kept || 0)} 条`}
        description="确认删除会把记录从**原表物理移除**（并清理其关联数据），同时在台账留档；保留则原样不动。删除前请确保已有备份（backups/）。" />

      <Card size="small" style={{ marginBottom: 12 }}>
        <Space wrap>
          <Radio.Group value={state} onChange={(e) => setState(e.target.value)}>
            <Radio.Button value="">全部</Radio.Button>
            <Radio.Button value="pending">待确认</Radio.Button>
            <Radio.Button value="deleted">已删</Radio.Button>
            <Radio.Button value="kept">已保留</Radio.Button>
          </Radio.Group>
          <Radio.Group value={bucket} onChange={(e) => setBucket(e.target.value)}>
            <Radio.Button value="">全部档位</Radio.Button>
            <Radio.Button value="direct_del">可直接删</Radio.Button>
            <Radio.Button value="manual_confirm">人工确认</Radio.Button>
            <Radio.Button value="human_review">需人工看</Radio.Button>
          </Radio.Group>
          <Radio.Group value={objType} onChange={(e) => setObjType(e.target.value)}>
            <Radio.Button value="">全部类型</Radio.Button>
            <Radio.Button value="conv">会话</Radio.Button>
            <Radio.Button value="entity">实体</Radio.Button>
            <Radio.Button value="doc">文档</Radio.Button>
          </Radio.Group>
          <Button icon={<ReloadOutlined />} onClick={load} loading={busy}>刷新</Button>
        </Space>
      </Card>

      <Table size="small" rowKey="id" columns={cols} dataSource={items}
        pagination={{ pageSize: 30, hideOnSinglePage: true }}
        locale={{ emptyText: <Empty description="没有匹配的记录" /> }} />

      <Drawer open={detailOpen} onClose={() => setDetailOpen(false)}
        width={900} title={cur ? `对象详情：${cur.obj_type} / ${cur.obj_id}` : ''}>
        {!cur ? null : (
          <>
            <Space wrap style={{ marginBottom: 12 }}>
              <Tag color={BUCKET_COLOR[cur.bucket]}>{BUCKET_LABEL[cur.bucket]}</Tag>
              <Tag color={STATE_COLOR[cur.state]}>{cur.state}</Tag>
              <Text type="secondary">{cur.reason}</Text>
            </Space>

            <Card size="small" title="对象完整内容" style={{ marginBottom: 12 }}>
              {!snap ? <Text type="secondary">加载中…</Text> : (
                Object.entries(snap.rows || {}).map(([tbl, rows]) => (
                  <div key={tbl} style={{ marginBottom: 10 }}>
                    <Text strong style={{ fontSize: 12 }}>{tbl}</Text>
                    <Text type="secondary" style={{ fontSize: 12 }}>（{rows.length} 行）</Text>
                    {(rows || []).length === 0
                      ? <div style={{ color: '#999', fontSize: 12 }}>（空）</div>
                      : (
                        <pre style={{
                          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                          background: '#f8faff', border: '1px solid #eef', borderRadius: 8,
                          padding: 8, fontSize: 12, maxHeight: 260, overflow: 'auto',
                          marginTop: 4,
                        }}>
                          {rows.map((r, i) => (
                            <div key={i} style={{ marginBottom: 6 }}>
                              {Object.entries(r).filter(([, v]) => v !== null && v !== '')
                                .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v).slice(0, 400)}`)
                                .join('  |  ')}
                            </div>
                          ))}
                        </pre>
                      )}
                  </div>
                ))
              )}
              {snap && snap.refs && Object.keys(snap.refs).length > 0 && (
                <div style={{ marginTop: 6 }}>
                  <Text strong style={{ fontSize: 12 }}>关联引用：</Text>
                  <Text style={{ fontSize: 12 }}>
                    {' '}{Object.entries(snap.refs).map(([k, v]) => `${k}=${v}`).join('，')}
                  </Text>
                </div>
              )}
            </Card>

            {cur.state === 'pending' ? (
              <>
                <Input.TextArea rows={2} value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="备注（可选）：为什么删/留" style={{ marginBottom: 12 }} />
                <Space>
                  <Button danger icon={<DeleteOutlined />} loading={deciding}
                    onClick={() => decide('delete')}>确认删除</Button>
                  <Button icon={<SafetyOutlined />} loading={deciding}
                    onClick={() => decide('keep')}>保留</Button>
                </Space>
                <Text type="secondary" style={{ marginLeft: 12, fontSize: 12 }}>
                  确认删除：从原表物理移除并归档到本台账
                </Text>
              </>
            ) : (
              <Space>
                <Alert type="success" showIcon style={{ flex: 1 }}
                  message={`该记录已处理：${cur.state === 'deleted' ? '已删除' : '已保留'}`}
                  description={`决策人 ${cur.decided_by || '-'} ｜ ${String(cur.decided_at || '').slice(0, 19).replace('T', ' ')}`} />
                <Button size="small" onClick={() => decide('reopen')}>撤销，回到待确认</Button>
              </Space>
            )}
          </>
        )}
      </Drawer>
    </div>
  );
}

import { useState } from 'react';
import {
  Alert, Button, Card, Col, Descriptions, Modal, Row, Space, Table, Tag, Tooltip,
  Typography, message,
} from 'antd';
import { api, useLoad } from '../api';

const { Text, Paragraph } = Typography;

const ROLE_COLOR = { arbiter: 'gold', worker: 'blue', reviewer: 'cyan', human: 'default' };

export default function PostBoard() {
  const board = useLoad(api.collabPostsBoard, []);
  const [detail, setDetail] = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  const refreshHandover = async (post) => {
    setRefreshing(true);
    try {
      const r = await api.collabHandoverRefresh({ post: post.id });
      message.success(`交接包已生成：${r.path}`);
      board.reload();
      setDetail({ ...post, handover_path: r.path });
    } catch (e) {
      message.error(`生成失败：${e.message || e}`);
    } finally {
      setRefreshing(false);
    }
  };

  const copyHandover = async (post) => {
    if (!post.handover_path) {
      message.warning('尚无交接包，先点「生成交接包」');
      return;
    }
    try {
      const r = await api.collabHandoverRefresh({ post: post.id });
      await navigator.clipboard.writeText(r.path);
      message.success(`交接包路径已复制：${r.path}`);
    } catch (e) {
      message.error(`复制失败：${e.message || e}`);
    }
  };

  const cols = [
    { title: '岗位', key: 'post', width: 220,
      render: (_, r) => (
        <Space size={6} direction="vertical" style={{ lineHeight: 1.4 }}>
          <Space size={4}>
            <Text strong style={{ fontSize: 13 }}>{r.post_title || r.role}</Text>
            {r.exclusive && <Tag color="gold">一岗一主</Tag>}
          </Space>
          <Text type="secondary" code style={{ fontSize: 11 }}>{r.id}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>{r.name}</Text>
        </Space>) },
    { title: '角色', dataIndex: 'role', width: 90,
      render: (v) => <Tag color={ROLE_COLOR[v] || 'default'}>{v}</Tag> },
    { title: '模型', dataIndex: 'model', width: 130,
      render: (v) => v ? <Text code style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text> },
    { title: '健康', dataIndex: 'health_status', width: 84,
      render: (v) => <Tag color={v === 'ok' ? 'green' : v === 'down' ? 'red' : v === 'degraded' ? 'orange' : 'default'}>{v}</Tag> },
    { title: '未结任务', dataIndex: 'open_tasks', width: 84,
      render: (v) => v ? <Tag color="processing">{v}</Tag> : <Text type="secondary">0</Text> },
    { title: '待审', key: 'pend', width: 100,
      render: (_, r) => (
        <Space size={2}>
          {r.pending_asks > 0 && <Tag color="purple">{r.pending_asks} 请示</Tag>}
          {r.pending_docs > 0 && <Tag>{r.pending_docs} 文档</Tag>}
        </Space>) },
    { title: '规则', dataIndex: 'rules_refs', width: 70,
      render: (v) => (v && v.length) ? <Tag>{v.length}</Tag> : <Text type="secondary">—</Text> },
    { title: '会话圈定', key: 'conv', width: 150,
      render: (_, r) => r.conv_scoped && Object.keys(r.conv_scoped).length
        ? <Space size={2} wrap>
            {Object.entries(r.conv_scoped).map(([k, v]) => (
              <Tag key={k} style={{ fontSize: 10 }}>{k}:{v}</Tag>))}
          </Space>
        : <Text type="secondary">—</Text> },
    { title: '交接包', key: 'ho', width: 120,
      render: (_, r) => r.handover_path
        ? <Tag color="green">已有</Tag>
        : <Tag>未生成</Tag> },
    { title: '操作', key: 'act', width: 220,
      render: (_, r) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => setDetail(r)}>档案</Button>
          <Button size="small" type="primary" loading={refreshing}
            onClick={() => refreshHandover(r)}>生成交接包</Button>
          <Button size="small" onClick={() => copyHandover(r)}>复制</Button>
        </Space>) },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon style={{ marginBottom: 0 }}
        message="岗位：一岗一主（arbiter 互斥，数据库层强制）；档案含职责/规则引用/上下文摘要/交接包。"
        description="点击「生成交接包」按岗位聚合（未结任务/待审/决策/时间线/来源圈定）写入 mem.doc handover/<date>-<post>.md；「复制」复制交接包文档路径。" />
      {board.error && <Alert type="error" showIcon
        message={`岗位读取失败：${String(board.error.message || board.error)}`} />}
      <Card size="small" title={`岗位列表（${board.data?.posts?.length || 0} 个）`}>
        <Table size="small" rowKey="id" loading={board.loading}
          columns={cols} dataSource={board.data?.posts || []}
          pagination={false} scroll={{ x: 1300 }} />
      </Card>

      <Modal open={!!detail} onCancel={() => setDetail(null)}
        title={`岗位档案：${detail?.post_title || detail?.role || ''}`} width={860}
        footer={[
          <Button key="ho" type="primary" onClick={() => detail && refreshHandover(detail)}>生成交接包</Button>,
          <Button key="close" onClick={() => setDetail(null)}>关闭</Button>,
        ]}>
        {detail && (
          <Space direction="vertical" size={10} style={{ width: '100%' }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="岗位 id">{detail.id}</Descriptions.Item>
              <Descriptions.Item label="名称">{detail.name}</Descriptions.Item>
              <Descriptions.Item label="角色">{detail.role}</Descriptions.Item>
              <Descriptions.Item label="模型">{detail.model || '—'}</Descriptions.Item>
              <Descriptions.Item label="供应商">{detail.vendor || '—'}</Descriptions.Item>
              <Descriptions.Item label="健康">{detail.health_status}（{detail.health_note || '无备注'}）</Descriptions.Item>
              <Descriptions.Item label="互斥">{detail.exclusive ? '是（一岗一主）' : '否'}</Descriptions.Item>
              <Descriptions.Item label="当前任务">{detail.current_task_id || '无'}</Descriptions.Item>
            </Descriptions>
            <Card size="small" title="职责" type="inner">
              <Paragraph style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{detail.duties || '（待补）'}</Paragraph>
            </Card>
            <Card size="small" title="规则引用" type="inner">
              {(detail.rules_refs || []).length
                ? <Space direction="vertical" size={4}>
                    {(detail.rules_refs || []).map((r, i) => (
                      <Text key={i} code style={{ fontSize: 11 }}>
                        {r.path}{r.anchor ? `:${r.anchor}` : ''}{r.note ? ` —— ${r.note}` : ''}
                      </Text>))}
                  </Space>
                : <Text type="secondary">（待补）</Text>}
            </Card>
            <Card size="small" title="关联文档与任务" type="inner">
              <Space direction="vertical" size={4}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  上下文摘要文档：{detail.context_pack_path || '（待补）'}
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  交接包：{detail.handover_path || '（未生成）'}
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  未结任务（{detail.open_tasks || 0}）：
                  {(detail.open_task_ids || []).join('、') || '无'}
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  会话圈定：{Object.entries(detail.conv_scoped || {}).map(([k, v]) => `${k}=${v}`).join('，') || '无'}
                </Text>
              </Space>
            </Card>
          </Space>)}
        </Modal>
    </Space>
  );
}
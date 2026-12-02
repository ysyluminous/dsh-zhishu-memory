// 面板穿透（t-20261202-029fb5）：跨实体详情模态。
// 复用既有 Modal 与 api.entityBrief，按类型展示标题/状态/关键字段/正文摘要。
// 找不到实体时显示「无关联」，不白屏、不报错。
import {
  Modal, Spin, Empty, Descriptions, Tag, Button, Space, Typography, Alert,
} from 'antd';
import { useLoad, api } from '../api';

const { Text } = Typography;

const TYPE_LABEL = {
  task: '任务', doc: '文档', rule: '规则', idea: '思路',
  agent: '智能体', ask: '请示', run: '执行运行',
};

export default function RefDetailModal({ target, onClose, onDrillTask }) {
  const { data, loading, error } = useLoad(
    () => (target ? api.entityBrief({ type: target.type, id: target.id }) : Promise.resolve(null)),
    [target?.type, target?.id],
  );

  const open = !!target;
  const title = target?.label || data?.title || '实体详情';
  const found = data?.found !== false;

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title={(
        <Space size={8}>
          <Tag color="blue">{TYPE_LABEL[target?.type] || target?.type || '实体'}</Tag>
          <span>{title}</span>
        </Space>
      )}
      width={720}
      footer={(
        <Button onClick={onClose}>返回</Button>
      )}
    >
      {loading && <Spin />}
      {!loading && error && <Empty description={`详情读取失败：${String(error.message || error)}`} />}
      {!loading && !error && data && !found && (
        <Alert
          type="warning" showIcon
          message="无关联内容"
          description={`未找到 ${target?.type || ''} 实体：${target?.id || '—'}（可能未入库或已归档）`}
        />
      )}
      {!loading && !error && data && found && (
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Descriptions size="small" column={2} bordered
            items={Object.entries(data.fields || {}).map(([k, v]) => ({
              key: k, label: k,
              children: <Text style={{ fontSize: 12 }}>{v === '' || v == null ? '—' : String(v)}</Text>,
            }))}
          />
          {data.summary
            ? (
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>正文摘要</Text>
                <pre style={{
                  whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 12,
                  maxHeight: 360, overflow: 'auto', marginTop: 4,
                  background: 'rgba(128,128,128,0.08)', padding: 10, borderRadius: 6,
                }}
                >
                  {data.summary}
                </pre>
              </div>
            )
            : null}
          {data.type === 'task' && onDrillTask && (
            <Button type="primary" size="small" onClick={() => { onDrillTask(target.id); }}>
              查看执行日志（三级下钻）
            </Button>
          )}
        </Space>
      )}
    </Modal>
  );
}

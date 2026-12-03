import { useState } from 'react';
import { Input, Empty, Tag, Typography, List, Modal, Spin, message } from 'antd';
import { FileTextOutlined, LinkOutlined } from '@ant-design/icons';

import { useLoad, api } from '../api';

const { Title, Text, Paragraph } = Typography;

const KIND_COLOR = {
  spec: 'blue', note: 'default', decision: 'green', report: 'purple', rule: 'gold',
};

/** 单条来源：点一下拉跨实体摘要（t-20261202-29eace 方案页来源跳转） */
function SourceLink({ id }) {
  const [open, setOpen] = useState(false);
  const [brief, setBrief] = useState(null);
  const [loading, setLoading] = useState(false);

  // id 形如 idea:xxx / task:t-xxx / doc:projects/xxx.md / rule:cloud/owner/xxx.md
  const [type, raw] = String(id).split(/:(.*)/).filter(Boolean);
  const label = String(id).replace(/^(idea|task|doc|rule):/, '');

  const onClick = async () => {
    setOpen(true);
    setLoading(true);
    try {
      const d = await api.entityBrief({ type, id: raw || label });
      setBrief(d && d.ok ? d : null);
    } catch (e) {
      message.warning(`来源读取失败：${String(e)}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <a onClick={onClick} style={{ marginRight: 8 }}>
        <LinkOutlined /> {label.length > 42 ? `${label.slice(0, 42)}…` : label}
      </a>
      <Modal open={open} title={`来源：${id}`} footer={null} onCancel={() => setOpen(false)} width={680}>
        {loading ? <Spin /> : brief ? (
          <Paragraph style={{ whiteSpace: 'pre-wrap' }}>
            {JSON.stringify(brief, null, 2).slice(0, 4000)}
          </Paragraph>
        ) : <Empty description="无摘要" />}
      </Modal>
    </>
  );
}

const SRC_KEY = {
  tasks: 'task:', asks: 'ask:', docs: 'doc:',
  agents: 'agent:', run_logs: 'run:', ideas: 'idea:',
};

/** 方案来源：走现有 /console/api/collab/decision/related（只读，含 implements/references/derives）。 */
function Sources({ path }) {
  const { data } = useLoad(() => api.collabDecisionRelated({ path }), [path]);
  const rel = (data && data.related) || {};
  const keys = ['tasks', 'docs', 'ideas', 'asks', 'agents', 'run_logs'];
  const total = keys.reduce((n, k) => n + ((rel[k] || []).length), 0);
  if (!data) return <Spin size="small" />;
  if (total === 0) return <Text type="secondary" style={{ fontSize: 12 }}>暂无关联来源</Text>;
  return (
    <div style={{ marginTop: 8, marginLeft: 24 }}>
      {keys.map((k) => (
        <div key={k} style={{ marginBottom: 4 }}>
          <Text type="secondary" style={{ fontSize: 12, marginRight: 8 }}>
            {k}({rel[k] ? rel[k].length : 0})
          </Text>
          {(rel[k] || []).map((s) => <SourceLink key={s} id={s} />)}
        </div>
      ))}
    </div>
  );
}

export default function Plans() {
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [expanded, setExpanded] = useState(null);

  // 列表走现有 /console/api/docs（无需重启即可用），前端按 projects/ 前缀过滤。
  // 后端聚合接口 /console/api/collab/plans 待服务重启后生效，届时可切回。
  const { data, loading, error } = useLoad(
    () => api.docs({ q: submitted, limit: 200 }), [submitted]);

  const plans = ((data && data.rows) || [])
    .filter((d) => String(d.path || '').startsWith('projects/'));

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0 }}>方案</Title>
        <Text type="secondary">历史 AI 方案（projects/）· 由 idea→plan→doc 沉淀</Text>
        <Input.Search
          allowClear
          placeholder="按标题/路径检索，如 任务树 / 角色 / 协议"
          style={{ maxWidth: 420, marginLeft: 'auto' }}
          onSearch={setSubmitted}
        />
      </div>

      {loading && <Spin />}
      {error && <Text type="danger">加载失败：{String(error)}</Text>}
      {!loading && !error && plans.length === 0 && (
        <Empty description={submitted ? `没有匹配「${submitted}」的方案` : '暂无方案'} />
      )}

      <List
        dataSource={plans}
        renderItem={(p) => (
          <List.Item
            key={p.path}
            style={{ display: 'block', padding: '12px 8px', borderBottom: '1px solid var(--ant-color-border-secondary)' }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <FileTextOutlined />
              <b>{p.title || p.path}</b>
              <Tag color={KIND_COLOR[p.kind] || 'default'}>{p.kind}</Tag>
              <Text type="secondary" style={{ fontSize: 12 }}>{p.path}</Text>
              <a
                style={{ marginLeft: 'auto', fontSize: 12 }}
                onClick={() => setExpanded(expanded === p.path ? null : p.path)}
              >
                {expanded === p.path ? '收起来源' : '来源'}
              </a>
            </div>
            {p.updated_at && (
              <Text type="secondary" style={{ fontSize: 12, marginLeft: 24 }}>
                更新 {String(p.updated_at).replace('T', ' ').slice(0, 19)}
              </Text>
            )}
            {expanded === p.path && <Sources path={p.path} />}
          </List.Item>
        )}
      />
    </div>
  );
}

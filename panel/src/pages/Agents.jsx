import { useState } from 'react';
import {
  Alert, Button, Card, Progress, Space, Table, Tag, Tooltip, Typography,
} from 'antd';
import { apiAgents, useAsync } from '../apiAgents.js';
import RuleLibrary from './RuleLibrary.jsx';
import WatchSettings from './WatchSettings.jsx';

const { Text, Paragraph } = Typography;

const STATUS = {
  current: { color: 'green', label: '最新' },
  stale: { color: 'orange', label: '过期' },
  no_block: { color: 'red', label: '未写入' },
  no_file: { color: 'default', label: '文件不存在' },
  parent_missing: { color: 'default', label: '未安装' },
  unreadable: { color: 'default', label: '读不了' },
  auto: { color: 'green', label: '插件注入' },
};

const COLOR = { green: '#16a34a', yellow: '#d97706', red: '#dc2626', gray: '#94a3b8' };

function CoverageCell({ row }) {
  const pct = Math.round((row.ratio || 0) * 100);
  return (
    <Space size={6}>
      <Progress
        type="circle" size={44} percent={pct}
        strokeColor={COLOR[row.color]}
        format={() => `${row.covered}/${row.total}`}
      />
      {row.missing?.length > 0 && (
        <Tooltip title={row.missing.map((m) => m.title).join('、')}>
          <Text type="danger" style={{ fontSize: 12 }}>缺 {row.missing.length} 条</Text>
        </Tooltip>
      )}
    </Space>
  );
}

function Matrix({ onSynced }) {
  const { data, loading, reload } = useAsync(() => apiAgents.coverage(), []);
  const [busy, setBusy] = useState(false);

  const syncAll = async () => {
    setBusy(true);
    try {
      await apiAgents.sync();
      reload();
      onSynced?.();
    } finally {
      setBusy(false);
    }
  };

  const syncOne = async (id) => {
    setBusy(true);
    try {
      await apiAgents.sync([id]);
      reload();
      onSynced?.();
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    { title: '智能体', dataIndex: 'name', width: 130, render: (v) => <b>{v}</b> },
    { title: '规则覆盖', key: 'cov', width: 150, render: (_, row) => <CoverageCell row={row} /> },
    {
      title: '块状态', dataIndex: 'status', width: 90,
      render: (v) => <Tag color={STATUS[v]?.color}>{STATUS[v]?.label || v}</Tag>,
    },
    {
      title: '缺少的规则', key: 'miss', ellipsis: true,
      render: (_, row) => (row.auto
        ? <Text type="secondary">{row.detail}</Text>
        : (row.missing?.length
          ? <Text type="danger">{row.missing.map((m) => m.title).join('、')}</Text>
          : <Text type="secondary">已覆盖全部</Text>)),
    },
    {
      title: '操作', key: 'act', width: 110,
      render: (_, row) => (row.auto || row.color === 'gray'
        ? <Text type="secondary">—</Text>
        : (
          <Button size="small" disabled={row.color === 'green' || busy} onClick={() => syncOne(row.id)}>
            补齐
          </Button>
        )),
    },
  ];

  const bad = data?.counts?.red || 0;
  const warn = data?.counts?.yellow || 0;

  return (
    <Card
      size="small"
      title={`智能体规则覆盖矩阵（规则库 v${data?.rule_version ?? '—'}，共 ${data?.rule_count ?? 0} 条）`}
      extra={<Button size="small" type="primary" loading={busy} onClick={syncAll}>一键增量补齐</Button>}
    >
      {(bad > 0 || warn > 0) && (
        <Alert
          style={{ marginBottom: 10 }} type="warning" showIcon
          message={`${bad} 家完全没覆盖，${warn} 家缺部分规则`}
          description="夜里自动跑任务时，规则过期的那家会按旧口径干活。点「一键增量补齐」按规则库重写标记块。"
        />
      )}
      <Table
        size="small" rowKey="id" loading={loading} columns={columns}
        dataSource={data?.tools || []} pagination={false} scroll={{ x: 800 }}
      />
      <Paragraph type="secondary" style={{ margin: '8px 0 0', fontSize: 12 }}>
        覆盖判定：逐条规则把「标题 + 正文前 80 字」归一化后到各家文件里比对，块存在只取块内文本。
        灰色 = 本机未安装，不计入报警、不给补齐按钮。
      </Paragraph>
    </Card>
  );
}

export default function Agents() {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }} key={refreshKey}>
      <Matrix onSynced={bump} />
      <RuleLibrary onSaved={bump} />
      <WatchSettings />
    </Space>
  );
}

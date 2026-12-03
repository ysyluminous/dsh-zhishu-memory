import { useState } from 'react';
import { Input, Empty, Tag, Typography, List, Alert } from 'antd';
import { CalendarOutlined } from '@ant-design/icons';

import { SCHEDULES, SCHEDULE_SOURCE } from '../schedules';

const { Title, Text } = Typography;

/**
 * 「计划列表」（t-20261202-7c9cb2）：定时任务 / 周期逻辑清单 —— 展示层。
 * 数据为静态清单（库内无结构化 automation 表），执行层待 t-20261202-1d298a 接入。
 */
export default function Schedule() {
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');

  const rows = SCHEDULES.filter((s) => {
    if (!submitted) return true;
    const hay = `${s.name} ${s.description} ${s.owner} ${s.cycle}`.toLowerCase();
    return hay.includes(submitted.toLowerCase());
  });

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
        <Title level={4} style={{ margin: 0 }}>计划列表</Title>
        <Text type="secondary">定时任务 / 周期逻辑清单（展示层）</Text>
        <Input.Search
          allowClear
          placeholder="按名称/描述/负责人/周期检索"
          style={{ maxWidth: 380, marginLeft: 'auto' }}
          onSearch={setSubmitted}
        />
      </div>

      <Alert
        type="info" showIcon style={{ marginBottom: 12 }}
        message={SCHEDULE_SOURCE.note}
        description={`维护入口：panel/src/schedules.js（最近更新 ${SCHEDULE_SOURCE.updatedAt}）。`}
      />

      {rows.length === 0 ? (
        <Empty description={submitted ? `没有匹配「${submitted}」的计划` : '暂无计划'} />
      ) : (
        <List
          dataSource={rows}
          renderItem={(s) => (
            <List.Item key={s.id} style={{ display: 'block', padding: '12px 8px',
              borderBottom: '1px solid var(--ant-color-border-secondary)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <CalendarOutlined />
                <b>{s.name}</b>
                <Tag color="blue">{s.cycle}</Tag>
                <Tag color="default">{s.status}</Tag>
                <Text type="secondary" style={{ marginLeft: 'auto', fontSize: 12 }}>
                  上次运行：{s.lastRun}
                </Text>
              </div>
              <div style={{ marginTop: 6, marginLeft: 24 }}>
                {s.description}
              </div>
              <div style={{ marginTop: 4, marginLeft: 24, fontSize: 12 }}>
                <Text type="secondary">负责 AI：{s.owner}　来源：{s.source}</Text>
              </div>
            </List.Item>
          )}
        />
      )}
    </div>
  );
}

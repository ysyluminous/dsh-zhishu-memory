import { Button, Card, InputNumber, Space, Switch, Typography } from 'antd';
import { apiAgents, useAsync } from '../apiAgents.js';

const { Text, Paragraph } = Typography;

// 定时检测设置：间隔 / 自动覆盖 / 连发几次报警。真正的定时执行由外部计划任务调 check。
export default function WatchSettings({ onAlert }) {
  const { data, loading, reload } = useAsync(() => apiAgents.watch(), []);
  const watch = data?.watch || {};

  const set = async (payload) => {
    await apiAgents.watchSet(payload);
    reload();
  };

  const runCheck = async () => {
    const r = await apiAgents.check();
    if (r.alert && r.alert.ok) onAlert?.(r.alert);
    reload();
  };

  return (
    <Card size="small" title="定时检测与报警" loading={loading}>
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        <Space size={16} wrap>
          <Space size={6}>
            <Text>启用检测</Text>
            <Switch size="small" checked={!!watch.enabled} onChange={(v) => set({ enabled: v })} />
          </Space>
          <Space size={6}>
            <Text>间隔（分钟）</Text>
            <InputNumber
              size="small" min={5} max={1440} value={watch.interval_minutes ?? 60}
              onChange={(v) => v && set({ interval_minutes: v })}
            />
          </Space>
          <Space size={6}>
            <Text>发现缺口自动覆盖</Text>
            <Switch size="small" checked={!!watch.auto_apply} onChange={(v) => set({ auto_apply: v })} />
          </Space>
          <Space size={6}>
            <Text>连发几次报警</Text>
            <InputNumber
              size="small" min={1} max={20} value={watch.alert_threshold ?? 3}
              onChange={(v) => v && set({ alert_threshold: v })}
            />
          </Space>
          <Button size="small" onClick={runCheck}>立即检测一次</Button>
        </Space>
        <Paragraph type="secondary" style={{ margin: 0, fontSize: 12 }}>
          报警走现有决策请示：优先级「阻塞」，各家 AI 提问前必须先看到它。
          连续 {watch.alert_threshold ?? 3} 次检测都有缺口才发一条，避免刷屏。
          自动覆盖只重写本系统标记的块，各家自己写的规则内容不动。
        </Paragraph>
        {watch.updated_at && (
          <Text type="secondary" style={{ fontSize: 12 }}>配置更新：{watch.updated_at}</Text>
        )}
      </Space>
    </Card>
  );
}

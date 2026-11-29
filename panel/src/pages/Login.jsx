import { useState } from 'react';
import { Alert, Button, Card, Form, Input, Space, Typography } from 'antd';
import { LockOutlined, UserOutlined } from '@ant-design/icons';
import { api } from '../api';

const { Text, Paragraph } = Typography;

// 登录页：口令只在这次请求里，前端不落盘（会话是服务端 HttpOnly cookie）。
// 未配置登录时服务端回 503，这里把「怎么配」原样显示出来，不让人对着空白页猜。
export default function Login({ status, onDone }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const cfg = status?.config || {};
  const notConfigured = status && status.configured === false;

  const submit = async (values) => {
    setBusy(true);
    setErr('');
    try {
      await api.login(String(values.user || '').trim(), values.password);
      onDone();
    } catch (e) {
      setErr(String(e?.message || '登录失败'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: 'var(--ant-color-bg-layout)' }}>
      <Card style={{ width: 380 }} title="智枢记忆 · 管理面登录">
        {notConfigured && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message="服务端还没配登录"
            description={
              <span>
                管理面按 fail-closed 全部拒绝。配一次就长期用：
                <br />
                <Text code>python tools/set_panel_password.py</Text>
                <br />
                口令只在终端里输，不进聊天、不进文档、不进 git。
              </span>
            }
          />
        )}
        {cfg.allow_remote === '1' && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message="暴露面开关已打开（PANEL_ALLOW_REMOTE=1）"
            description="管理面已不只在本站；必须同时有 HTTPS 与 Secure cookie，口令才是加密传输。"
          />
        )}
        <Form layout="vertical" onFinish={submit} disabled={busy || notConfigured}>
          <Form.Item name="user" label="账号" initialValue={status?.user || 'owner'} rules={[{ required: true, message: '填账号' }]}>
            <Input prefix={<UserOutlined />} autoComplete="username" placeholder="owner" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true, message: '填密码' }]}>
            <Input.Password prefix={<LockOutlined />} type="password" autoComplete="current-password" placeholder="密码" />
          </Form.Item>
          {err && (
            <Alert type="error" showIcon style={{ marginBottom: 12 }} message={err}
              description={err.includes('秒后重试') ? '失败次数过多已锁定，等锁定结束再试' : undefined} />
          )}
          <Button type="primary" htmlType="submit" block loading={busy}>登录</Button>
        </Form>
        <Space direction="vertical" size={2} style={{ marginTop: 12 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            会话 {cfg.session_hours || 12} 小时，签名 cookie（HttpOnly / SameSite=Lax）
          </Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            暴露面：{cfg.allow_remote === '1' ? '已开放（要 HTTPS）' : '仅本机 127.0.0.1'}
            ；面板写操作认这次登录的会话，不再单独要审核令牌
          </Text>
        </Space>
      </Card>
    </div>
  );
}

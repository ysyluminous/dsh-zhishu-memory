// 流水线页（t-20261208-0dd36f）：两条流水线（摘要 / 向量）的配置、进度、日志。
// 后端：app/pipeline_api.py（/console/api/pipeline*，设计文档 review/pipeline-panel-design-20261208.md）。
// 口径：配置住 mem.prompt_template（一 key 一行）；进度按 recipe_key 聚合 agent_job；
// 日志读 logs/pipeline/<key>.jsonl 尾部 200 行；本地/远端单槽，concurrency 服务端强制 1。
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert, Button, Card, Collapse, Empty, Input, InputNumber, Progress, Segmented,
  Space, Switch, Tag, Typography,
} from 'antd';
import {
  PauseOutlined, PlayCircleOutlined, ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons';
import * as api from '../api';

const { Text, Title } = Typography;

const KEYS = ['pipeline-summarize-doc', 'pipeline-embed-entity'];
const KEY_SHORT = { 'pipeline-summarize-doc': '摘要', 'pipeline-embed-entity': '向量' };
const MAX_BATCH = 50; // 与后端 RUN_LIMIT_CAP 对齐
const MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
const LOG_TICK_MS = 10000; // 日志 + 进度自动刷新间隔

function fmtClock(v) {
  if (!v) return '-';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleTimeString('zh-CN', { hour12: false });
}

export default function Pipeline() {
  const [configs, setConfigs] = useState({}); // key -> 配置
  const [statsMap, setStatsMap] = useState({}); // key -> 进度
  const [loadError, setLoadError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState({}); // key -> 最近一次操作回执
  const [logKey, setLogKey] = useState(KEYS[0]);
  const [logs, setLogs] = useState([]);
  const [logTotal, setLogTotal] = useState(0);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const logBoxRef = useRef(null);
  const logKeyRef = useRef(logKey);
  logKeyRef.current = logKey;

  // 日志尾部（只读；接口未部署时静默，页面顶部已有「加载失败」提示）
  const loadLogs = useCallback(async (key) => {
    try {
      const r = await api.getPipelineLogs({ key, tail: 200 });
      setLogs(r.lines || []);
      setLogTotal(r.total || 0);
    } catch { /* 日志拉不到不打扰主界面 */ }
  }, []);

  // 两条流水线的进度（GET stats，失败静默）
  const refreshStats = useCallback(async () => {
    const fresh = await Promise.all(KEYS.map(async (k) => {
      try { return [k, await api.getPipelineStats(k)]; } catch { return [k, null]; }
    }));
    setStatsMap((prev) => {
      const next = { ...prev };
      for (const [k, s] of fresh) if (s) next[k] = s;
      return next;
    });
  }, []);

  // 配置列表（GET /pipeline 一次带回两条配置 + 进度摘要）
  const loadAll = useCallback(async () => {
    setBusy(true);
    try {
      const list = await api.getPipelines();
      const map = {};
      const sm = {};
      for (const cfg of list.pipelines || []) {
        map[cfg.key] = cfg;
        if (cfg.stats) sm[cfg.key] = cfg.stats;
      }
      setConfigs(map);
      setStatsMap(sm);
      setLoadError(null);
      await refreshStats(); // 进度再刷一次（列表里的是稍旧值）
      await loadLogs(logKeyRef.current);
    } catch (e) {
      setLoadError(e); // 后端未部署时页面显示「加载失败」，构建不受影响
    } finally {
      setBusy(false);
    }
  }, [refreshStats]);

  useEffect(() => { loadAll(); }, [loadAll]);
  useEffect(() => { loadLogs(logKey); }, [logKey, loadLogs]);

  // 10 秒自动刷新（日志 + 进度），可暂停
  useEffect(() => {
    if (!autoRefresh) return undefined;
    const id = setInterval(() => {
      loadLogs(logKeyRef.current);
      refreshStats();
    }, LOG_TICK_MS);
    return () => clearInterval(id);
  }, [autoRefresh, loadLogs, refreshStats]);

  // 新日志到达自动滚到底（等宽面板）
  useEffect(() => {
    const el = logBoxRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [logs]);

  // 改配置（模型 / prompt / batch_size / enabled），失焦或拨动即保存
  const saveField = (key, patch, action) => {
    api.putPipeline(key, patch)
      .then((cfg) => {
        setConfigs((prev) => ({ ...prev, [key]: cfg }));
        setNote((prev) => ({ ...prev, [key]: `${action}成功 ${fmtClock(new Date().toISOString())}` }));
      })
      .catch((e) => setNote((prev) => ({ ...prev, [key]: `${action}失败：${e.message || e}` })));
  };

  const runBatch = (key) => {
    api.runPipeline(key, {})
      .then((r) => setNote((prev) => ({
        ...prev,
        [key]: `本批 picked=${r.picked ?? 0} · done=${r.done ?? 0} · failed=${r.failed ?? 0}`
          + (r.avg_ms ? ` · 平均 ${r.avg_ms}ms` : ''),
      })))
      .catch((e) => setNote((prev) => ({ ...prev, [key]: `跑批失败：${e.message || e}` })))
      .finally(() => refreshStats());
  };

  const pauseOne = (key) => {
    api.pausePipeline(key)
      .then((r) => {
        if (r.config) setConfigs((prev) => ({ ...prev, [key]: r.config }));
        setNote((prev) => ({ ...prev, [key]: '已暂停（enabled=false，10 秒内停止取新任务）' }));
      })
      .catch((e) => setNote((prev) => ({ ...prev, [key]: `暂停失败：${e.message || e}` })))
      .finally(() => refreshStats());
  };

  const renderCard = (key) => {
    const cfg = configs[key];
    if (!cfg) {
      return (
        <Card key={key} size="small" style={{ minHeight: 220 }}>
          <Text type="secondary">加载中…</Text>
        </Card>
      );
    }
    const st = statsMap[key];
    const total = st?.total || 0;
    const done = st?.done || 0;
    const failed = st?.failed || 0;
    const remaining = Number.isFinite(st?.remaining) ? st.remaining : Math.max(0, total - done - failed);
    const percent = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
    return (
      <Card key={key} size="small" style={{ minWidth: 0 }}
        title={
          <Space wrap>
            <Text strong>{cfg.title}</Text>
            <Tag color={cfg.enabled ? 'green' : 'default'}>{cfg.enabled ? '已启用' : '已停用'}</Tag>
          </Space>
        }
        extra={<Tag color="geekblue">{cfg.output_target || '-'}</Tag>}>
        <Space direction="vertical" style={{ width: '100%' }} size={10}>
          {/* 模型：显示当前 model，失焦保存 */}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <Text type="secondary" style={{ flex: '0 0 52px' }}>模型</Text>
            <Input size="small" style={{ flex: 1 }} defaultValue={cfg.model}
              placeholder="mem.llm_model 的模型 id（mdl-…）"
              onBlur={(e) => {
                const v = e.target.value.trim();
                if (v && v !== cfg.model) saveField(key, { model: v }, '保存模型');
              }} />
          </div>

          {/* prompt 折叠框 */}
          <Collapse ghost items={[{
            key: 'prompt',
            label: 'Prompt 模板（可折叠）',
            children: (
              <Input.TextArea size="small" autoSize={{ minRows: 3, maxRows: 10 }}
                defaultValue={cfg.template}
                placeholder="{{name}} / {{kind}} 等占位符按流水线替换"
                onBlur={(e) => { if (e.target.value !== cfg.template) saveField(key, { template: e.target.value }, '保存 Prompt'); }} />
            ),
          }]} />

          {/* 批次 / 并发 */}
          <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
            <span>
              <Text type="secondary" style={{ marginRight: 6 }}>批次</Text>
              <InputNumber size="small" min={1} max={MAX_BATCH} defaultValue={cfg.batch_size}
                onChange={(v) => { if (v && v !== cfg.batch_size) saveField(key, { batch_size: v }, '保存批次'); }} />
            </span>
            <span>
              <Text type="secondary" style={{ marginRight: 6 }}>并发</Text>
              <InputNumber size="small" min={1} max={4} defaultValue={cfg.concurrency}
                onChange={(v) => { if (v && v !== cfg.concurrency) saveField(key, { concurrency: v }, '保存并发'); }} />
            </span>
          </div>
          <Text type="secondary" style={{ fontSize: 11 }}>
            本地/远端单槽模型：并发服务端强制 1；单批上限 {MAX_BATCH}
          </Text>

          {/* 总开关 */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text>总开关</Text>
            <Switch size="small" checked={cfg.enabled}
              onChange={(v) => saveField(key, { enabled: v }, v ? '启用' : '暂停')} />
          </div>

          {/* 进度条：已处理 / 总数、剩余、失败 */}
          <div>
            <Progress percent={percent} size="small" status={failed > 0 ? 'exception' : 'active'} />
            <Text type="secondary" style={{ fontSize: 12 }}>
              已处理 {done}/{total} · 剩余 {remaining} · 失败 {failed}
              {st?.last_run_at ? ` · 最近 ${fmtClock(st.last_run_at)}` : ''}
            </Text>
          </div>

          {/* 按钮：立即跑一批 / 暂停 / 刷新 */}
          <Space wrap>
            <Button size="small" type="primary" icon={<PlayCircleOutlined />}
              onClick={() => runBatch(key)}>立即跑一批</Button>
            <Button size="small" icon={<PauseOutlined />} onClick={() => pauseOne(key)}>暂停</Button>
            <Button size="small" icon={<ReloadOutlined />} loading={busy}
              onClick={() => loadAll()}>刷新</Button>
          </Space>
          {note[key] ? <Text type="secondary" style={{ fontSize: 12 }}>{note[key]}</Text> : null}
        </Space>
      </Card>
    );
  };

  return (
    <div>
      <Title level={4} style={{ marginTop: 0 }}>
        <ThunderboltOutlined /> 流水线（摘要 / 向量）
        <Text type="secondary" style={{ fontSize: 13, fontWeight: 400, marginLeft: 8 }}>
          配置住 mem.prompt_template，进度按 agent_job 聚合，日志读尾部 200 行；改配置即时生效，不用重启
        </Text>
      </Title>

      {loadError && (
        <Alert type="error" showIcon closable style={{ marginBottom: 12 }}
          message="流水线接口加载失败（后端 /console/api/pipeline 未部署或未登录）"
          description={String(loadError.message || loadError)}
          action={<Button size="small" onClick={() => loadAll()}>重试</Button>} />
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(430px, 1fr))', gap: 12 }}>
        {KEYS.map(renderCard)}
      </div>

      {/* 下半区：日志尾部（等宽、自动滚底、10 秒自动刷新、可暂停） */}
      <Card size="small" title={
        <Space wrap>
          <Text strong>日志尾部</Text>
          <Segmented size="small" value={logKey} onChange={(v) => setLogKey(v)}
            options={KEYS.map((k) => ({ label: KEY_SHORT[k], value: k }))} />
        </Space>
      }
        extra={
          <Space size={10}>
            <Text type="secondary" style={{ fontSize: 12 }}>自动刷新</Text>
            <Switch size="small" checked={autoRefresh} onChange={setAutoRefresh} />
            <Button size="small" icon={<ReloadOutlined />} onClick={() => loadLogs(logKey)}>刷新</Button>
          </Space>
        }
        style={{ marginTop: 12 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          共 {logTotal} 行 · 显示尾部 {logs.length} 行（{KEY_SHORT[logKey]}流水线，10 秒自动刷新，可暂停）
        </Text>
        <div ref={logBoxRef} style={{
          marginTop: 8, maxHeight: 360, overflowY: 'auto',
          background: 'var(--ant-color-bg-layout)', border: '1px solid var(--ant-color-border)',
          borderRadius: 6, padding: 8,
        }}>
          {logs.length ? logs.map((line, i) => {
            const rest = { ...line };
            const ts = String(rest.ts || '');
            delete rest.ts;
            return (
              <div key={i} style={{ fontFamily: MONO, fontSize: 12, lineHeight: 1.6 }}>
                <span style={{ color: 'var(--ant-color-text-secondary)' }}>{ts}</span> {' '}
                <span>{JSON.stringify(rest)}</span>
              </div>
            );
          }) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="暂无日志（打开开关跑一批后这里出日志）" />
          )}
        </div>
      </Card>
    </div>
  );
}

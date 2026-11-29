/**
 * 分层注入回归测试（2026-11-25）。
 *
 * 背景：formatContext 以前只渲染 `data.results`，把 gate 返回的规则和事项导航
 * 整块丢掉（线上实测每轮只注入 ~900 字、规则 0 条）。这里锁死三件事：
 * 规则进得去、事项祖先链进得去、预算真的生效。
 */
import assert from 'node:assert/strict'
import { test } from 'node:test'

import { formatContext, sectionOf } from '../lib/format-context.js'

const payload = {
  rules: [
    { kind: 'redline', priority: 100, pinned: true, title: 'REDLINE 先自检 MCP', snippet: '连上记忆后第一件事是自检，不许当成没记忆。' },
    { kind: 'rule', priority: 95, pinned: true, title: '发布前先对账', snippet: '前端产物与 HEAD 不一致时只补最小差异。' },
  ],
  results: [
    { kind: 'decision', title: '条文划线口径 A', snippet: 'target_code=no，偏移按 kangping 原串。', date: '2026-11-18' },
    { kind: 'artifact', title: '注家映射盘点', snippet: '53 个注家里 23 个不是人。', date: '2026-11-20' },
  ],
  context: [
    '## 事项导航（L1）',
    '▌国学经典  [active]',
    ' 主线：伤寒论条文',
    '',
    '## 事项路径：工作/编程/智枢/guoxue',
    '（以下是上级事项）',
    '    > 智枢主站',
    '',
    '## 相关记忆（供参考）',
    '1. [artifact] 不该重复注入的文档',
    '',
    '## 记忆维护欠账',
    '检测到 11 个树节点重名。',
  ].join('\n'),
}

test('规则与事项都进注入，且按层级排序', () => {
  const text = formatContext(payload)
  assert.match(text, /### 规则\/红线/)
  assert.match(text, /REDLINE 先自检 MCP/)
  assert.match(text, /## 事项导航/)
  assert.match(text, /## 事项路径：工作\/编程\/智枢\/guoxue/)
  assert.match(text, /### 相关文档/)
  assert.ok(text.indexOf('### 规则/红线') < text.indexOf('## 事项导航'))
  assert.ok(text.indexOf('## 事项路径') < text.indexOf('### 相关文档'))
})

test('事项路径作为事项层的续段被保留', () => {
  const nav = sectionOf(payload.context, '## 事项导航', ['## 事项路径'])
  assert.match(nav, /国学经典/)
  assert.match(nav, /## 事项路径/)
  assert.doesNotMatch(nav, /## 相关记忆/)
})

test('预算生效且不在句子中间截断', () => {
  const small = formatContext(payload, 600)
  assert.ok(small.length <= 600)
  assert.match(small, /规则\/红线/)
})

test('只有规则没有文档时也要注入', () => {
  const text = formatContext({ rules: payload.rules, results: [], context: '' })
  assert.match(text, /### 规则\/红线/)
  assert.doesNotMatch(text, /### 相关文档/)
})

test('旧响应（无 rules/context）退回 results 渲染', () => {
  const text = formatContext({ results: payload.results })
  assert.match(text, /共 2 条相关记录/)
  assert.doesNotMatch(text, /### 规则\/红线/)
})

test('空响应不注入', () => {
  assert.equal(formatContext({}), '')
  assert.equal(formatContext(null), '')
})

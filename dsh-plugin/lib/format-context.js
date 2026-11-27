/**
 * Model-facing renderer for the gate payload.
 *
 * 2026-11-25 修复：注入层此前只渲染 `data.results`（文档），把 gate 已经算好的
 * 「规则/红线」和「事项导航（含祖先链）」整块丢掉 —— 结果每轮只给模型 3 条文档、
 * 90 字/条，规则 0 条、事项 0 条。这里改成按信息层级拼：规则 → 事项 → 文档，
 * 总预算默认 3000 字，超预算先砍文档、再缩规则摘要，规则永远优先保留。
 *
 * 兼容旧服务：没有 `context`/`rules` 字段时退回原来的 results 渲染，行为不变。
 */

/** 单次注入的总字符预算（含标题）。 */
export const DEFAULT_BUDGET = 3000

const HEADER = [
  '## 记忆检索（dsh-zhishu-memory 自动注入 · 分层）',
  '按「规则/红线 → 事项导航 → 相关文档」排列；与本次无关可忽略，要更多再调 search。',
  '',
]

const RULE_MAX = 6
const DOC_MAX = 5
const DOC_SNIPPET = 300

/** 折叠空白，避免多行摘要把注入撑成一大段。 */
function flat(value) {
  return String(value == null ? '' : value).replace(/\s+/g, ' ').trim()
}

/** 按字符截断并标注省略号。 */
function clip(value, max) {
  const text = flat(value)
  if (max <= 0) return ''
  return text.length <= max ? text : `${text.slice(0, Math.max(1, max - 1))}…`
}

/**
 * Take one `##` section out of the server-built context, optionally continuing
 * into following headings that belong to the same layer.
 *
 * 事项层是两段：`## 事项导航`（卡）+ `## 事项路径：…`（祖先链）。只取第一段会把
 * 「自己在哪一支」丢掉，所以 keep 里带上事项路径。
 *
 * @param {string} context - `data.context`.
 * @param {string} prefix - Heading prefix, e.g. `## 事项导航`.
 * @param {string[]} [keep] - Further heading prefixes that stay in the section.
 * @returns {string} Section text without the trailing next heading.
 */
export function sectionOf(context, prefix, keep = []) {
  const lines = String(context || '').split('\n')
  const start = lines.findIndex((line) => line.startsWith(prefix))
  if (start < 0) return ''
  let end = lines.length
  for (let i = start + 1; i < lines.length; i += 1) {
    if (!lines[i].startsWith('## ')) continue
    if (keep.some((item) => lines[i].startsWith(item))) continue
    end = i
    break
  }
  return lines.slice(start, end).join('\n').trim()
}

/** Trim at a line boundary, keeping the layer's line structure. */
function clampLines(text, max) {
  if (text.length <= max) return text
  const cut = text.slice(0, Math.max(1, max - 12))
  const at = cut.lastIndexOf('\n')
  return `${at > 0 ? cut.slice(0, at) : cut}\n…（截断）`
}

/** Render the rule layer; snippets shrink when the budget is tight. */
function renderRules(rules, snippetMax) {
  const picked = rules.slice(0, RULE_MAX)
  const lines = [`### 规则/红线（${picked.length} 条 · pinned 常驻）`]
  picked.forEach((item, index) => {
    const kind = item.kind || 'rule'
    const priority = item.priority == null ? '-' : item.priority
    const pin = item.pinned ? ' pin' : ''
    lines.push(`${index + 1}. [${kind}/${priority}${pin}] ${clip(item.title, 80)}`)
    const snippet = clip(item.snippet, snippetMax)
    if (snippet) lines.push(`   ${snippet}`)
  })
  return lines.join('\n')
}

/** Render one文档 entry, same shape the old formatter used. */
function renderDoc(item, index) {
  const kind = item.kind || item.scope || ''
  const title = clip(item.title, 80)
  const date = item.date ? ` · ${item.date}` : ''
  const snippet = clip(item.snippet, DOC_SNIPPET)
  return [`${index + 1}. [${kind}] ${title}${date}`, snippet ? `   ${snippet}` : '']
    .filter(Boolean)
    .join('\n')
}

/** Hard cap at a line boundary so a sentence is never cut in half. */
function clamp(text, budget) {
  if (text.length <= budget) return text
  const mark = '\n…（超出本轮预算，已截断）'
  const cut = text.slice(0, Math.max(1, budget - mark.length))
  const at = cut.lastIndexOf('\n')
  return `${at > 0 ? cut.slice(0, at) : cut}${mark}`
}

/**
 * Render the model-facing memory block.
 *
 * @param {any} data - `/gate` response.
 * @param {number} [budget] - Total character budget.
 * @returns {string} Markdown block, empty when there is nothing to inject.
 */
export function formatContext(data, budget = DEFAULT_BUDGET) {
  const payload = data || {}
  const results = Array.isArray(payload.results) ? payload.results : []
  const rules = Array.isArray(payload.rules) ? payload.rules : []
  const context = typeof payload.context === 'string' ? payload.context : ''
  const nav = sectionOf(context, '## 事项导航', ['## 事项路径'])
  const reads = sectionOf(context, '## 开工必读')
  const debt = sectionOf(context, '## 记忆维护欠账')

  // 旧服务/旧响应：没有规则也没有 context，退回原来「只渲染 results」的行为。
  if (rules.length === 0 && !nav && !debt) {
    if (results.length === 0) return ''
    const lines = [...HEADER, `共 ${results.length} 条相关记录。`]
    results.slice(0, DOC_MAX).forEach((item, index) => lines.push(renderDoc(item, index)))
    return clamp(lines.join('\n'), budget)
  }

  const stats = [
    `规则 ${Math.min(rules.length, RULE_MAX)}`,
    nav ? '事项 命中' : '事项 未命中',
    `文档 ${Math.min(results.length, DOC_MAX)}`,
  ].join(' · ')

  let snippetMax = 160
  let navText = nav
  let readsText = reads
  let debtText = debt
  let docs = results.slice(0, DOC_MAX)

  const build = () => {
    const parts = [...HEADER, stats, '']
    if (rules.length) parts.push(renderRules(rules, snippetMax), '')
    if (readsText) parts.push(clampLines(readsText, 400), '')
    if (navText) parts.push(clampLines(navText, 900), '')
    if (docs.length) {
      parts.push('### 相关文档')
      docs.forEach((item, index) => parts.push(renderDoc(item, index)))
      parts.push('')
    }
    if (debtText) parts.push(clampLines(debtText, 300))
    return parts.join('\n').trim()
  }

  let text = build()
  // 超预算：先砍文档（最低优先级），再缩规则摘要，最后砍事项/欠账。
  while (text.length > budget && docs.length > 0) {
    docs = docs.slice(0, -1)
    text = build()
  }
  if (text.length > budget) {
    snippetMax = 100
    text = build()
  }
  if (text.length > budget) {
    snippetMax = 60
    readsText = clampLines(readsText, 150)
    navText = clampLines(navText, 300)
    debtText = clampLines(debtText, 150)
    text = build()
  }
  return clamp(text, budget)
}

export default formatContext

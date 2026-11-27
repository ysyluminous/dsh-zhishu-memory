/**
 * 桥的请求头自测（真实构造请求，不 mock postJson）。
 *
 * 为什么要有它：2026-11-26 桥改成「加 x-api-key 头」时报的是 `node --check` 通过，
 * 但 apiKeyNow() 全仓没有定义 —— 编译过 ≠ 跑得过。这个脚本把一个本地 HTTP 服务当服务端，
 * 让 postJson 真发一次请求，把**真正发出去的 headers** 打出来。
 *
 * 用法（在 D:\code\dsh-zhishu-memory 下）：
 *   node tools/test_bridge_headers.mjs                    # 无 key 形态
 *   MEM_API_KEY=<从 .secrets 读> node tools/test_bridge_headers.mjs   # 带 key 形态
 *   ECHO_STATUS=401 node tools/test_bridge_headers.mjs     # 401 → authRejected
 *
 * 只打印 key 的长度，绝不打印值。
 */
import http from 'node:http'
import { __postJsonForTest } from '../dsh-plugin/index.js'

const seen = []
const status = Number(process.env.ECHO_STATUS || 200)
const server = http.createServer((req, res) => {
  const headers = {}
  for (const [name, value] of Object.entries(req.headers)) {
    headers[name] = name === 'x-api-key' ? `len(${String(value).length})` : value
  }
  seen.push({ url: req.url, headers })
  res.writeHead(status, { 'content-type': 'application/json' })
  res.end(JSON.stringify({ ok: status === 200 }))
})

await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
const { port } = server.address()
const result = await __postJsonForTest(`http://127.0.0.1:${port}/gate`, { query: 'header-test' }, 3000)
server.close()

const headers = (seen[0] && seen[0].headers) || {}
const hasKey = Object.prototype.hasOwnProperty.call(headers, 'x-api-key')
const hasClient = Object.prototype.hasOwnProperty.call(headers, 'x-client')
const expectKey = Boolean((process.env.MEM_API_KEY || '').trim())

console.log('RESULT ', JSON.stringify(result))
console.log('HEADERS', JSON.stringify(headers))

const problems = []
if (headers['content-type'] !== 'application/json; charset=utf-8') problems.push('content-type 不对')
if (!hasClient) problems.push('没有 x-client')
if (headers['x-client'] !== (process.env.EXPECT_CLIENT || 'dsh-bridge')) {
  problems.push(`x-client=${headers['x-client']}，期望 ${process.env.EXPECT_CLIENT || 'dsh-bridge'}`)
}
if (expectKey && !hasKey) problems.push('带了 MEM_API_KEY 但请求头里没有 x-api-key')
if (expectKey && headers['x-api-key'] !== 'len(43)') problems.push(`x-api-key 长度不是 43：${headers['x-api-key']}`)
if (!expectKey && hasKey) problems.push('没有 key 却发了 x-api-key')
if (status === 401 && result.authRejected !== true) problems.push('401 没有被标成 authRejected')

if (problems.length) {
  console.log('VERDICT FAIL ' + problems.join('；'))
  process.exit(1)
}
console.log('VERDICT PASS 请求头符合预期')

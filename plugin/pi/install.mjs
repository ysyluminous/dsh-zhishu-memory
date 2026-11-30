#!/usr/bin/env node
/**
 * 把 plugin/pi 挂到 Pi 的自动发现目录：~/.pi/agent/extensions/zhishu-memory-gate/
 *
 * 做法：只写一个「转发壳」指回仓库源码，源码只有一份、跟着 git 走。
 *   ~/.pi/agent/extensions/zhishu-memory-gate/
 *     ├── index.ts     export { default } from "D:/code/dsh-zhishu-memory/plugin/pi/index.ts"
 *     └── package.json { "pi": { "extensions": ["./index.ts"] } }
 *
 * 用法：
 *   node install.mjs            安装 / 覆盖
 *   node install.mjs --check    只检查是否已安装、指向对不对
 *   node install.mjs --uninstall 删除挂载壳
 */
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = resolve(HERE, "index.ts");
const TARGET_DIR = join(homedir(), ".pi", "agent", "extensions", "zhishu-memory-gate");
const SHIM = join(TARGET_DIR, "index.ts");
const MANIFEST = join(TARGET_DIR, "package.json");

const shimText = (source) =>
  [
    "// 由 D:/code/dsh-zhishu-memory/plugin/pi/install.mjs 生成，指向仓库源码，勿手改。",
    `export { default } from ${JSON.stringify(source.replace(/\\/g, "/"))};`,
    "",
  ].join("\n");

const manifestText = JSON.stringify(
  {
    name: "zhishu-memory-gate",
    version: "0.1.0",
    private: true,
    type: "module",
    pi: { extensions: ["./index.ts"] },
  },
  null,
  2,
) + "\n";

const mode = process.argv[2] || "";

if (mode === "--uninstall") {
  rmSync(TARGET_DIR, { recursive: true, force: true });
  console.log(`已移除挂载壳：${TARGET_DIR}`);
  process.exit(0);
}

if (mode === "--check") {
  if (!existsSync(SHIM)) {
    console.log(`未安装：${SHIM} 不存在`);
    process.exit(1);
  }
  const current = readFileSync(SHIM, "utf8");
  const points = current.includes(SOURCE.replace(/\\/g, "/"));
  console.log(`${points ? "已安装且指向正确" : "已安装但指向不对"}：${SHIM}`);
  console.log(`源码：${SOURCE}（${existsSync(SOURCE) ? "存在" : "缺失"}）`);
  process.exit(points && existsSync(SOURCE) ? 0 : 1);
}

if (!existsSync(SOURCE)) {
  console.error(`源码缺失：${SOURCE}`);
  process.exit(1);
}

mkdirSync(TARGET_DIR, { recursive: true });
writeFileSync(SHIM, shimText(SOURCE), { encoding: "utf8" });
writeFileSync(MANIFEST, manifestText, { encoding: "utf8" });
console.log("已安装 Pi 扩展：");
console.log(`  挂载壳  ${SHIM}`);
console.log(`  指向    ${SOURCE}`);
console.log("新开 Pi 会话生效；已开着的会话里用 /reload 热加载。");

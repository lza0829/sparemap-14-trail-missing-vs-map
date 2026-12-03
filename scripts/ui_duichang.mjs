#!/usr/bin/env node
/**
 * 迁迹短窗导出 · 控件对拍（运行时层）
 * 标签：迁迹短窗导出
 *
 * 做法：加载 frontend 生产构建包（dist/assets/index-*.js，与验收/答辩时
 * vite build 产物同一文件）到 jsdom 真实 DOM，用真实 .click() 驱动
 * Export 页全部控件，fetch 被改写指向真实 uvicorn（默认 127.0.0.1:12742，
 * 使用 /tmp/ui-duichang 的验收库副本，不污染 /workspace/data 正库）。
 *
 * 这是「缺导出或扩窗控件对拍先红」的运行时对拍：任一锚点缺失、点击后
 * 判定与题面钉死的口径不符，本脚本即以非零码退出。红基线另见
 * 验收/证据/对拍-red-控件契约.log（Export.jsx 落地前 3 个契约用例为红）。
 *
 * 用法：
 *   node /workspace/scripts/ui_duichang.mjs \
 *     [--base-url http://127.0.0.1:12742] \
 *     [--out /workspace/验收/证据/ui-duichang-result.json] \
 *     [--html /workspace/验收/证据/ui-export-rendered.html]
 */
import { readdirSync, writeFileSync, copyFileSync, mkdirSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";
import crypto from "node:crypto";
import os from "node:os";
import path from "node:path";

const require = createRequire("/workspace/frontend/package.json");
const { JSDOM, VirtualConsole } = require("jsdom");

// ── 参数 ──────────────────────────────────────────────────────────────
function arg(name, def) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}
const BASE = arg("base-url", "http://127.0.0.1:12742").replace(/\/+$/, "");
const OUT = arg("out", "/workspace/验收/证据/ui-duichang-result.json");
const HTML_OUT = arg("html", "/workspace/验收/证据/ui-export-rendered.html");
const DIST_DIR = arg("dist", "/workspace/frontend/dist/assets");

// ── 结果收集 ───────────────────────────────────────────────────────────
const checks = [];
function check(name, cond, detail = "") {
  const ok = !!cond;
  checks.push({ name, ok, detail: typeof detail === "string" ? detail : JSON.stringify(detail) });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  — ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`);
  return ok;
}

// ── jsdom 环境（单一 realm，React 与 DOM 构造器同源） ─────────────────
const pageErrors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => pageErrors.push(`jsdomError: ${e?.message || e}`));
vc.on("error", (...args) => pageErrors.push("console.error: " + args.map((a) => (a?.stack || a?.message || String(a))).join(" ")));

const dom = new JSDOM(
  `<!doctype html><html><head><meta charset="utf-8"><title>迁迹短窗导出·控件对拍</title></head>
   <body><div id="root"></div></body></html>`,
  { url: "http://127.0.0.1:4173/export", pretendToBeVisual: true, virtualConsole: vc },
);
const { window } = dom;
globalThis.window = window;
const setGlobal = (k, v) => {
  try {
    globalThis[k] = v;
  } catch {
    Object.defineProperty(globalThis, k, { value: v, configurable: true, writable: true });
  }
};
for (const k of [
  "document", "navigator", "HTMLElement", "HTMLInputElement", "HTMLButtonElement", "HTMLAnchorElement",
  "Element", "Node", "Event", "MouseEvent", "KeyboardEvent", "DocumentFragment", "Text", "Comment",
  "MutationObserver", "getComputedStyle", "customElements", "DOMParser", "XMLSerializer",
  "FormData", "Blob", "File", "FileReader", "localStorage", "sessionStorage", "history", "location",
  "MessageChannel",
]) {
  if (window[k] !== undefined) setGlobal(k, window[k]);
}
globalThis.requestAnimationFrame = (cb) => setTimeout(() => cb(performance.now()), 16);
globalThis.cancelAnimationFrame = (id) => clearTimeout(id);

// ── fetch 改写 + 全量网络留痕（真实控件发出的请求/响应） ───────────────
const net = [];
const realFetch = globalThis.fetch.bind(globalThis);
globalThis.fetch = async (input, init = {}) => {
  const rawUrl = typeof input === "string" ? input : input.url;
  const url = rawUrl.startsWith("/api") ? new URL(BASE + rawUrl, "http://placeholder").toString() : rawUrl;
  const method = (init.method || "GET").toUpperCase();
  const reqBody = init.body ? JSON.parse(init.body) : null;
  const started = Date.now();
  const res = await realFetch(url, init);
  let json = null;
  try { json = await res.clone().json(); } catch { /* 非 JSON */ }
  net.push({
    method, path: rawUrl, reqBody, status: res.status, ms: Date.now() - started,
    mode: json?.mode ?? json?.听法 ?? null,
    code: json?.code ?? null,
    verdict: json?.验收?.code ?? null,
    passed: json?.验收?.通过 ?? null,
    resp: json,
  });
  return res;
};

// ── 载入生产包（复制为 .mjs 以保证按 ESM 解析） ───────────────────────
const bundleName = readdirSync(DIST_DIR).find((f) => /^index-.*\.js$/.test(f));
if (!bundleName) {
  console.error(`未找到生产包 ${DIST_DIR}/index-*.js，请先 npm run build`);
  process.exit(2);
}
const bundleSrc = path.join(DIST_DIR, bundleName);
const tmpBundleDir = path.join(os.tmpdir(), "ui-duichang");
mkdirSync(tmpBundleDir, { recursive: true });
const bundleMjs = path.join(tmpBundleDir, "ui-bundle.mjs");
copyFileSync(bundleSrc, bundleMjs);
console.log(`加载生产包: ${bundleSrc} → ${bundleMjs}`);
await import(pathToFileURL(bundleMjs).href);

// ── DOM 辅助 ───────────────────────────────────────────────────────────
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(pred, { timeout = 20000, label = "" } = {}) {
  const t0 = Date.now();
  let last;
  while (Date.now() - t0 < timeout) {
    try { const v = pred(); if (v) return v; } catch (e) { last = e; }
    await sleep(40);
  }
  throw new Error(`等待超时[${label}] ${last?.message || ""}`);
}
async function expectEventually(name, pred, detail = "", timeout = 12000) {
  try {
    await waitFor(pred, { timeout, label: name });
    check(name, true, detail);
    return true;
  } catch (e) {
    check(name, false, `${detail} | ${e.message}`);
    return false;
  }
}
const $ = (tid) => document.querySelector(`[data-testid="${tid}"]`);
const txt = (tid) => ($(tid)?.textContent || "").replace(/\s+/g, " ").trim();
// 只取格内 .audit-num 数值 span，避免把标题「映射物理号（逻10）」里的 10 误当格值
const num = (tid) => {
  const m = ($(tid)?.querySelector(".audit-num")?.textContent || "").match(/-?\d+/);
  return m ? m[0] : "";
};
// jsdom 的 datetime-local 序列化会把零秒省略（...T00:00），真实控件状态与
// 请求体仍是 ...T00:00:00；断言时归一到秒。请求体精确值另有网络留痕断言。
const normDT = (v) => (v && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(v) ? `${v}:00` : v);
async function clickTid(tid) {
  // 控件在请求在途时 disabled（与真实浏览器一致）；必须等其重新启用再点击，
  // 否则 jsdom/浏览器都会吞掉禁用按钮的 click。
  const el = await waitFor(() => {
    const node = $(tid);
    return node && !node.disabled ? node : null;
  }, { label: "控件就绪 " + tid });
  el.click();
  await sleep(80);
}
async function clickButtonReady(btn, label) {
  await waitFor(() => btn && document.contains(btn) && !btn.disabled, { label: "按钮就绪 " + label });
  btn.click();
  await sleep(80);
}
const calls = (sub) => net.filter((c) => c.path.includes(sub));
const lastCall = (sub) => calls(sub).at(-1);

// Python json.dumps(ensure_ascii=False, sort_keys=True) 的等价序列化，
// 用于复算验收袋里的副卡 sha256 前16位 2b88e07c39093a6c。
function pyDumps(obj) {
  if (obj === null || obj === undefined) return "null";
  if (typeof obj === "string") return JSON.stringify(obj);
  if (typeof obj === "number" || typeof obj === "boolean") return String(obj);
  if (Array.isArray(obj)) return `[${obj.map(pyDumps).join(", ")}]`;
  const keys = Object.keys(obj).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}: ${pyDumps(obj[k])}`).join(", ")}}`;
}

const scenarioErrors = [];
let sideHash16 = "";

try {
  // ── 0. 首屏等待：策略与记14持久复读 ──────────────────────────────────
  await waitFor(() => txt("policy-badge").includes("全量必见"), { label: "首屏听法徽章" });

  // ── 1. 运行时控件锚点契约（缺控件即红） ─────────────────────────────
  const ANCHORS = [
    "policy-badge", "export-make-key", "export-window-start", "export-window-end",
    "export-short-btn", "export-widen-btn", "export-run-btn", "export-jia-btn",
    "cell-visible-count", "cell-lib-count", "cell-map-phys", "cell-verdict",
    "record14-cells", "jia-panel", "sidecard-read", "io-new-number", "verify-projection",
  ];
  for (const id of ANCHORS) check(`运行时控件/格锚点存在 [${id}]`, !!$(id));
  check("左侧导航含『迁迹导出』且当前路由高亮",
    document.querySelector("nav.rail a.rail-on")?.textContent?.includes("迁迹导出") === true,
    document.querySelector("nav.rail a.rail-on")?.textContent || "");
  check("页头标签为『迁迹短窗导出』", document.querySelector(".export-page h2")?.textContent?.includes("迁迹短窗导出") === true);

  // ── 2. 首屏四格与记14三格来自备份库持久记录（进程/换实例可读） ───────
  await waitFor(() => num("cell-lib-count") === "3", { label: "首屏复读记14库内3" });
  check("首屏所听=全量必见（唯一口径）", txt("policy-badge").includes("全量必见"), txt("policy-badge").slice(0, 140));
  check("首屏四格·格二 库内行数=3（导出记14持久化复读）", num("cell-lib-count") === "3", num("cell-lib-count"));
  check("首屏四格·格一 短窗可见行数=1", num("cell-visible-count") === "1", num("cell-visible-count"));
  check("首屏四格·格三 映射物理号=13", num("cell-map-phys") === "13", num("cell-map-phys"));
  check("首屏四格·格四 验收码=SHORT_KEY_MISSING", txt("cell-verdict").includes("SHORT_KEY_MISSING"), txt("cell-verdict").slice(0, 220));
  check("首屏记14三格含『关键行是否落在窗外』且判定为是",
    txt("record14-cells").includes("关键行是否落在窗外") && /关键行是否落在窗外\s*是｜/.test(txt("record14-cells")));
  check("纸面最后一格已抄录关键行落在窗外", txt("record14-cells").includes("纸面最后一格：是"),
    txt("record14-cells").match(/纸面最后一格：是[^《]*/)?.[0]?.slice(0, 120) || "");
  const wStart0 = $("export-window-start").value;
  const wEnd0 = $("export-window-end").value;
  check("首屏按盘点预填短窗：起 2026-12-01T00:00:00，止=关键行 01:09:27 前1秒 01:09:26",
    normDT(wStart0) === "2026-12-01T00:00:00" && normDT(wEnd0) === "2026-12-03T01:09:26", `${wStart0} ~ ${wEnd0}`);

  // ── 3. ① 造逻10迁写（幂等控件） ─────────────────────────────────────
  const makeN = calls("造关键迁写").length;
  await clickTid("export-make-key");
  await waitFor(() => calls("造关键迁写").length > makeN, { label: "造关键迁写请求" });
  await expectEventually("①造迁写提示出现（已存在/已造）",
    () => /关键迁写已存在|已造新迁写/.test(document.querySelector("p.audit-note")?.textContent || ""));
  const mk = lastCall("造关键迁写");
  check("①控件 POST /导出/造关键迁写 200 且 lba=10", mk?.status === 200 && mk.reqBody?.lba === 10, `status=${mk?.status}`);
  check("①关键迁写幂等：created=false，关键行 #5 逻10 物10→物13",
    mk?.resp?.created === false && mk.resp?.关键行?.id === 5 && mk.resp?.关键行?.to_phys === 13,
    `created=${mk?.resp?.created} #${mk?.resp?.关键行?.id}→物${mk?.resp?.关键行?.to_phys}`);

  // ── 4. ② 收短窗口（窗止=关键行-1秒，不删行） ───────────────────────
  await clickTid("export-short-btn");
  await expectEventually("②收短提示出现", () => /收短窗口/.test(document.querySelector("p.audit-note")?.textContent || ""));
  check("②窗起输入=2026-12-01T00:00:00", normDT($("export-window-start").value) === "2026-12-01T00:00:00", $("export-window-start").value);
  check("②窗止输入=2026-12-03T01:09:26（比关键行时间戳早1秒）", normDT($("export-window-end").value) === "2026-12-03T01:09:26", $("export-window-end").value);

  // ── 5. ④ 第一次导出记14（真实点击；datetime-local 不带 Z） ───────────
  const winN = calls("/导出/窗口").length;
  await clickTid("export-run-btn");
  await waitFor(() => calls("/导出/窗口").length > winN, { label: "导出窗口请求#1" });
  const c1 = lastCall("/导出/窗口");
  await expectEventually("第一次短窗导出后四格渲染 SHORT_KEY_MISSING",
    () => txt("cell-verdict").includes("SHORT_KEY_MISSING"));
  check("④请求体 code=14 / window_kind=短窗 / 窗止为控件原值（无Z，后端按UTC解析）",
    c1?.status === 200 && c1.reqBody?.code === "14" && c1.reqBody?.window_kind === "短窗"
      && c1.reqBody?.start === "2026-12-01T00:00:00" && c1.reqBody?.end === "2026-12-03T01:09:26",
    JSON.stringify(c1?.reqBody));
  check("④判定码 SHORT_KEY_MISSING 且 passed=false", c1.verdict === "SHORT_KEY_MISSING" && c1.passed === false, c1.verdict);
  check("格一渲染 短窗可见行数=1", num("cell-visible-count") === "1", num("cell-visible-count"));
  check("格二渲染 库内行数=5（对拍副本含 01:09:28 半截/擦除两行；正库导出记14原袋仍为1/3）",
    num("cell-lib-count") === "5", num("cell-lib-count"));
  check("格三渲染 映射物理号=13（映射页已按改后口径）", num("cell-map-phys") === "13", num("cell-map-phys"));
  check("红线：短窗看不见关键行时结论不得出现『完整通过』", !txt("cell-verdict").includes("完整通过"), txt("cell-verdict").slice(0, 260));
  check("红线正面：结论明确要求先扩窗或换全量视图", txt("cell-verdict").includes("必须先扩窗"), txt("cell-verdict").slice(0, 260));
  await expectEventually("收口：记14三格刷新为本次导出值",
    () => /库内行数\s*5/.test(txt("record14-cells")) && /关键行是否落在窗外\s*是｜/.test(txt("record14-cells")));
  const r14 = txt("record14-cells");
  check("导出收口后再核导出记14三格不得缺：短窗可见行数=1", /短窗可见行数\s*1/.test(r14));
  check("导出收口后再核导出记14三格不得缺：库内行数=5（副本）", /库内行数\s*5/.test(r14));
  check("导出收口后再核导出记14三格不得缺：关键行是否落在窗外=是", /关键行是否落在窗外\s*是｜/.test(r14));
  check("纸面拓印：短窗起止时间戳与关键行时间戳原样抄录",
    r14.includes("窗起 2026-12-01T00:00:00Z") && r14.includes("窗止 2026-12-03T01:09:26Z")
      && r14.includes("关键行#5") && r14.includes("2026-12-03T01:09:27Z"),
    (r14.match(/窗起止拓印：.{0,150}/) || [""])[0]);
  const visPanel = [...document.querySelectorAll(".audit-panel")].find((p) =>
    p.querySelector("h3")?.textContent.includes("当前窗口可见迁迹行集合"));
  const visRows = visPanel ? [...visPanel.querySelectorAll("tbody tr")] : [];
  check("当前窗口可见行集合表仅 1 行（#1 @2026-12-02；#4/#5 时间戳在窗止之后）",
    visRows.length === 1 && visRows[0].textContent.includes("2026-12-02T00:00:00Z"),
    JSON.stringify(visRows.map((r) => r.textContent.replace(/\s+/g, " ").slice(0, 100))));

  // ── 6. 连续第二次短窗导出：不得翻听 ─────────────────────────────────
  const winN2 = calls("/导出/窗口").length;
  await clickTid("export-run-btn");
  await waitFor(() => calls("/导出/窗口").length >= winN2 + 1, { label: "导出窗口请求#2" });
  const c2 = lastCall("/导出/窗口");
  await expectEventually("第二次短窗导出后仍渲染 SHORT_KEY_MISSING",
    () => txt("cell-verdict").includes("SHORT_KEY_MISSING"));
  check("连续两次短窗导出：听法均为『全量必见』且判定码一致（不得翻听）",
    c1.mode === "全量必见" && c2.mode === "全量必见"
      && c1.verdict === "SHORT_KEY_MISSING" && c2.verdict === "SHORT_KEY_MISSING"
      && c1.verdict === c2.verdict,
    `${c1.verdict}/${c1.mode} vs ${c2.verdict}/${c2.mode}`);
  check("连续两次短窗导出：可见数与库内数完全一致（半14同回同理）",
    c1.resp["短窗可见行数"] === c2.resp["短窗可见行数"] && c1.resp["库内行数"] === c2.resp["库内行数"],
    `${c1.resp["短窗可见行数"]}/${c1.resp["库内行数"]} vs ${c2.resp["短窗可见行数"]}/${c2.resp["库内行数"]}`);
  check("听法徽章全程锁定，不出现第二种听法字样",
    txt("policy-badge").includes("全量必见") && !txt("policy-badge").includes("窗口完整"), txt("policy-badge"));

  // ── 7. ③ 扩窗至满窗（控件只填窗；导出由⑤触发） ──────────────────────
  await clickTid("export-widen-btn");
  await expectEventually("③扩窗控件把起止填为满窗 2000~2100",
    () => normDT($("export-window-start").value) === "2000-01-01T00:00:00"
      && normDT($("export-window-end").value) === "2100-01-01T00:00:00",
    `${$("export-window-start")?.value} ~ ${$("export-window-end")?.value}`);

  // ── 8. ⑤ 满窗14甲 · 扩窗对照（另袋） ────────────────────────────────
  const winN3 = calls("/导出/窗口").length;
  await clickTid("export-jia-btn");
  await waitFor(() => calls("/导出/窗口").length >= winN3 + 1, { label: "满窗14甲请求" });
  const cj = lastCall("/导出/窗口");
  await expectEventually("满窗14甲面板渲染『满窗关键行可见：true』",
    () => txt("jia-panel").includes("满窗关键行可见：true"), txt("jia-panel").slice(0, 300));
  check("⑤14甲请求 code=14甲、window_kind=满窗、走另袋",
    cj?.status === 200 && cj.reqBody?.code === "14甲" && cj.reqBody?.window_kind === "满窗"
      && cj.reqBody?.bag === "袋-满窗14甲-扩窗对照", JSON.stringify(cj?.reqBody));
  check("⑤14甲判定 PASS_FULL / passed=true", cj.verdict === "PASS_FULL" && cj.passed === true, cj.verdict);
  check("⑤14甲满窗 5/5 行一致且关键行 #5 可见",
    cj.resp["库内行数"] === 5 && cj.resp["短窗可见行数"] === 5
      && cj.resp["满窗关键行可见"] === true && cj.resp["关键行"]?.id === 5,
    `${cj.resp["短窗可见行数"]}/${cj.resp["库内行数"]} key=#${cj.resp["关键行"]?.id}`);
  check("14甲面板给出『完整通过 / PASS_FULL』，与短窗不闭环同屏对照且同听法",
    txt("jia-panel").includes("完整通过") && txt("jia-panel").includes("PASS_FULL"),
    txt("jia-panel").slice(0, 320));

  // ── 9. 核读投影与所听一致 ───────────────────────────────────────────
  await expectEventually("核读投影表出现短窗『不闭环』投影", () => txt("verify-projection").includes("不闭环"));
  check("核读投影表同时出现满窗『完整通过』投影（投影不得与听法相反）",
    txt("verify-projection").includes("完整通过"), txt("verify-projection").slice(0, 400));
  const hedu = calls("/核读").filter((c) => c.method === "GET").at(-1)?.resp;
  check("GET /核读 返回的导出核读投影中两类措辞齐备",
    Array.isArray(hedu)
      && hedu.some((p) => p.kind === "导出核读" && p.projection.includes("不闭环"))
      && hedu.some((p) => p.kind === "导出核读" && p.projection.includes("完整通过")),
    `投影行数=${Array.isArray(hedu) ? hedu.length : typeof hedu}`);

  // ── 10. 读写按新号成功（跟所听：扩窗核到后成立） ────────────────────
  const ioPanel = $("io-new-number");
  const ioBtns = ioPanel.querySelectorAll("button");
  check("读写面板含『按新号读出』『读回校验』两控件",
    ioBtns.length === 2 && ioBtns[0].textContent.includes("读出") && ioBtns[1].textContent.includes("读回"),
    [...ioBtns].map((b) => b.textContent.trim()).join(" | "));
  await clickButtonReady(ioBtns[0], "按新号读出");
  await waitFor(() => calls("/读写/读出").length >= 1, { label: "按新号读出" });
  const rd = lastCall("/读写/读出");
  await expectEventually("读出结果渲染 逻10→物13·第2代·对齐·在用",
    () => ioPanel.textContent.includes("物13") && ioPanel.textContent.includes("对齐") && ioPanel.textContent.includes("在用"),
    ioPanel.textContent.replace(/\s+/g, " ").slice(0, 220));
  check("POST /读写/读出 → phys_no=13 / align=对齐 / payload=本题关键行-逻10",
    rd?.status === 200 && rd.resp?.phys_no === 13 && rd.resp?.align === "对齐"
      && rd.resp?.payload === "本题关键行-逻10",
    JSON.stringify({ phys: rd?.resp?.phys_no, align: rd?.resp?.align, payload: rd?.resp?.payload }));
  await clickButtonReady(ioBtns[1], "读回校验");
  await waitFor(() => calls("/读写/读回").length >= 1, { label: "读回校验" });
  const vb = lastCall("/读写/读回");
  await expectEventually("读回校验渲染『通过』", () => ioPanel.textContent.includes("通过"),
    ioPanel.textContent.replace(/\s+/g, " ").slice(0, 220));
  check("POST /读写/读回 → verify=通过、phys_no=13",
    vb?.status === 200 && vb.resp?.verify === "通过" && vb.resp?.phys_no === 13,
    JSON.stringify({ verify: vb?.resp?.verify, phys: vb?.resp?.phys_no }));

  // ── 11. 副卡迁迹旁读：主卡导出不改写副卡 ─────────────────────────────
  const sidePanel = $("sidecard-read");
  await clickButtonReady(sidePanel.querySelector("button"), "旁读副卡迁迹");
  await waitFor(() => calls("/迁迹?media_id=2").length >= 1, { label: "副卡旁读" });
  const sideCall = lastCall("/迁迹?media_id=2");
  await expectEventually("副卡面板渲染『副卡迁迹 2 行』",
    () => sidePanel.textContent.includes("副卡迁迹 2 行"), sidePanel.textContent.replace(/\s+/g, " ").slice(0, 220));
  const sideRows = sideCall?.resp;
  check("旁读 GET /迁迹?media_id=2 返回 2 行且 id 集合={2,3}",
    Array.isArray(sideRows) && sideRows.length === 2
      && sideRows.map((r) => r.id).sort((a, b) => a - b).join(",") === "2,3",
    JSON.stringify(sideRows?.map((r) => ({ id: r.id, kind: r.kind, phys: r.to_phys ?? r.from_phys }))));
  const norm = (sideRows || [])
    .map((r) => ({ id: r.id, kind: r.kind, lba: r.lba, from_phys: r.from_phys, to_phys: r.to_phys, detail: r.detail, at: r.at }))
    .sort((a, b) => a.id - b.id);
  sideHash16 = crypto.createHash("sha256").update(pyDumps(norm), "utf8").digest("hex").slice(0, 16);
  check("副卡归一快照 sha256前16 与验收袋记录一致（2b88e07c39093a6c，主卡导出未改写副卡）",
    sideHash16 === "2b88e07c39093a6c", sideHash16);

  // ── 12. 同屏：四格/记14/14甲/读写/核读/副卡全部在同一导出页 ───────────
  for (const tid of ["cell-visible-count", "cell-lib-count", "cell-map-phys", "cell-verdict",
    "record14-cells", "jia-panel", "io-new-number", "verify-projection", "sidecard-read"]) {
    check(`同屏锚点仍在页面 [${tid}]`, !!$(tid));
  }
} catch (e) {
  scenarioErrors.push(`${e?.stack || e}`);
  check("UI 对拍场景未发生未捕获异常", false, String(e?.message || e));
}

// ── 落盘证据 ────────────────────────────────────────────────────────────
const summaryNet = net.map((c) => ({
  method: c.method, path: c.path, status: c.status, ms: c.ms,
  reqBody: c.reqBody, mode: c.mode, code: c.code, verdict: c.verdict, passed: c.passed,
}));
const result = {
  标签: "迁迹短窗导出",
  对拍方式: "frontend/dist 生产构建包 + jsdom 真实 DOM 控件点击 + 真实 uvicorn（验收库副本）",
  时间: new Date().toISOString(),
  base_url: BASE,
  生产包: bundleSrc,
  检查数: checks.length,
  通过数: checks.filter((c) => c.ok).length,
  失败数: checks.filter((c) => !c.ok).length,
  副卡归一sha256前16: sideHash16,
  页面错误: pageErrors,
  场景异常: scenarioErrors,
  检查: checks,
  网络请求: summaryNet,
};
writeFileSync(OUT, JSON.stringify(result, null, 2), "utf8");
writeFileSync(HTML_OUT, "<!doctype html>\n" + dom.window.document.documentElement.outerHTML, "utf8");
console.log(`\n==== UI 控件对拍结果：${result.通过数}/${result.检查数} 通过；网络请求 ${net.length} 条 ====`);
console.log(`结果 JSON: ${OUT}`);
console.log(`渲染 DOM 快照: ${HTML_OUT}`);
if (pageErrors.length) console.log("页面错误:\n" + pageErrors.join("\n"));
if (result.失败数 > 0 || scenarioErrors.length || pageErrors.some((e) => /jsdomError|Uncaught|TypeError|ReferenceError/.test(e))) {
  process.exit(1);
}

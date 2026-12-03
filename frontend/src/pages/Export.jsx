import React, { useEffect, useState } from "react";
import { api } from "../api";

const KEY_LBA = 10;
const FULL_START = "2000-01-01T00:00:00";
const FULL_END = "2100-01-01T00:00:00";

function toInput(canonical) {
  return canonical ? String(canonical).replace("Z", "") : "";
}

function verdictTone(code) {
  if (!code) return "tone-idle";
  return code.startsWith("PASS") ? "tone-good" : "tone-bad";
}

export default function Export() {
  const [policy, setPolicy] = useState(null);
  const [inventory, setInventory] = useState(null);
  const [winStart, setWinStart] = useState("");
  const [winEnd, setWinEnd] = useState("");
  const [kind, setKind] = useState("短窗");
  const [result, setResult] = useState(null);
  const [record14, setRecord14] = useState(null);
  const [jia, setJia] = useState(null);
  const [recordJia, setRecordJia] = useState(null);
  const [projs, setProjs] = useState([]);
  const [side, setSide] = useState(null);
  const [io, setIo] = useState(null);
  const [makeInfo, setMakeInfo] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const loadPolicy = async () => setPolicy(await api("/导出/听法"));
  const loadRecord = async (code) => api(`/导出/记录/${encodeURIComponent(code)}`);
  const loadProjs = async () => {
    const rows = await api("/核读");
    setProjs((rows || []).filter((p) => p.kind === "导出核读").slice(0, 8));
  };
  const loadInventory = async () => {
    const inv = await api(`/导出/盘点?lba=${KEY_LBA}`);
    setInventory(inv);
    return inv;
  };

  useEffect(() => {
    (async () => {
      try {
        await loadPolicy();
        const inv = await loadInventory();
        if (inv?.建议短窗) {
          setWinStart(toInput(inv.建议短窗.start));
          setWinEnd(toInput(inv.建议短窗.end));
        }
        try { setRecord14(await loadRecord("14")); } catch { setRecord14(null); }
        try { setRecordJia(await loadRecord("14甲")); } catch { setRecordJia(null); }
        await loadProjs();
      } catch (e) {
        setErr(e.message);
      }
    })();
  }, []);

  const run = async (label, fn) => {
    setErr("");
    setBusy(label);
    try {
      await fn();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy("");
    }
  };

  const makeKey = () => run("make", async () => {
    const r = await api("/导出/造关键迁写", { method: "POST", body: JSON.stringify({ lba: KEY_LBA }) });
    setMakeInfo(r.created
      ? `已造新迁写关键行 #${r.关键行?.id}：逻${KEY_LBA}→物${r.映射?.phys_no}`
      : `关键迁写已存在（幂等不重造）：#${r.关键行?.id} 逻${KEY_LBA}→物${r.关键行?.to_phys}`);
    const inv = await loadInventory();
    if (inv?.建议短窗) {
      setWinStart(toInput(inv.建议短窗.start));
      setWinEnd(toInput(inv.建议短窗.end));
    }
  });

  const fillShort = () => run("short", async () => {
    const inv = await loadInventory();
    setKind("短窗");
    setWinStart(toInput(inv.建议短窗?.start || "2026-12-01T00:00:00Z"));
    setWinEnd(toInput(inv.建议短窗?.end));
    setMakeInfo("已按关键行时间戳收短窗口：窗止比关键行早 1 秒，关键行将落在窗外（不删任何迁迹行）");
  });

  const fillWiden = () => run("widen", async () => {
    setKind("满窗");
    setWinStart(FULL_START);
    setWinEnd(FULL_END);
    setMakeInfo("已扩窗至满窗（2000～2100），等价全量视图，关键行必须可见");
  });

  const doExport = async (code, windowKind, start, end, bag) => {
    const r = await api("/导出/窗口", {
      method: "POST",
      body: JSON.stringify({ code, bag, window_kind: windowKind, start, end, lba: KEY_LBA }),
    });
    if (code === "14") {
      setResult(r);
      setRecord14(await loadRecord("14"));
    } else {
      setJia(r);
      setRecordJia(await loadRecord("14甲"));
    }
    await loadProjs();
    return r;
  };

  const export14 = () => run("export14", () => doExport("14", kind, winStart || null, winEnd || null, "袋-迁迹短窗导出-记14"));
  const exportJia = () => run("jia", () => {
    setKind("满窗");
    setWinStart(FULL_START);
    setWinEnd(FULL_END);
    return doExport("14甲", "满窗", FULL_START, FULL_END, "袋-满窗14甲-扩窗对照");
  });

  const readSide = () => run("side", async () => {
    const rows = await api(`/迁迹?media_id=2`);
    setSide(rows);
  });

  const ioRead = () => run("io-read", async () => {
    setIo(await api("/读写/读出", { method: "POST", body: JSON.stringify({ lba: KEY_LBA }) }));
  });
  const ioVerify = () => run("io-verify", async () => {
    setIo(await api("/读写/读回", { method: "POST", body: JSON.stringify({ lba: KEY_LBA }) }));
  });

  const four = result?.四格 || (record14 ? {
    库内行数: record14.lib_count,
    短窗可见行数: record14.visible_count,
    映射物理号: record14.map_phys,
    验收结论: record14.verdict,
  } : null);
  const verdictCode = result?.验收?.code || record14?.verdict_code || "";
  const cells = record14?.三格 || result?.三格 || null;
  const jiaView = jia || (recordJia ? {
    库内行数: recordJia.lib_count, 短窗可见行数: recordJia.visible_count,
    满窗关键行可见: recordJia.full_key_visible === 1, 验收: { code: recordJia.verdict_code, 结论: recordJia.verdict },
    关键行: { id: recordJia.key_trail_id, at: recordJia.key_at },
  } : null);
  const visibleRows = result?.可见行 || [];

  return (
    <section className="sheet export-page">
      <h2>
        迁迹短窗导出
        <span className="tag" data-testid="policy-badge">
          所听：{policy?.mode || "…"}（一次只听一种 · 连续短窗不翻听 · 重启沿用）
        </span>
        <span className="tag">{policy?.tag || "迁迹短窗导出"}</span>
      </h2>

      {err && <p className="err" data-testid="export-error">{err}</p>}
      {makeInfo && <p className="audit-note">{makeInfo}</p>}

      {/* 页序操作条：迁写 → 短窗 → 扩窗 → 导出 */}
      <div className="form-line audit-controls">
        <button data-testid="export-make-key" onClick={makeKey} disabled={!!busy}>
          ① 造逻10迁写
        </button>
        <label className="win-field">窗起
          <input type="datetime-local" step="1" data-testid="export-window-start"
            value={winStart} onChange={(e) => setWinStart(e.target.value)} />
        </label>
        <label className="win-field">窗止
          <input type="datetime-local" step="1" data-testid="export-window-end"
            value={winEnd} onChange={(e) => setWinEnd(e.target.value)} />
        </label>
        <button className="ghost" data-testid="export-short-btn" onClick={fillShort} disabled={!!busy}>
          ② 收短窗口（关键行出窗）
        </button>
        <button className="ghost" data-testid="export-widen-btn" onClick={fillWiden} disabled={!!busy}>
          ③ 扩窗至满窗
        </button>
        <button data-testid="export-run-btn" onClick={export14} disabled={!!busy}>
          ④ 导出记14（当前{kind}窗）
        </button>
        <button className="ghost" data-testid="export-jia-btn" onClick={exportJia} disabled={!!busy}>
          ⑤ 扩窗对照·满窗14甲
        </button>
      </div>

      {/* 导出联调总核：四格并排 */}
      <h3 className="audit-h">导出联调总核 · 四格并排</h3>
      <div className="audit-grid">
        <div className={`audit-cell ${verdictTone(verdictCode)}`} data-testid="cell-visible-count">
          <b>格一 · 短窗可见行数</b>
          <span className="audit-num">{four ? four["短窗可见行数"] : "—"}</span>
          <small>当前导出窗口内核到的迁迹行数</small>
        </div>
        <div className="audit-cell" data-testid="cell-lib-count">
          <b>格二 · 库内行数</b>
          <span className="audit-num">{four ? four["库内行数"] : "—"}</span>
          <small>导出前抄库、与库内直查对拍</small>
        </div>
        <div className="audit-cell" data-testid="cell-map-phys">
          <b>映射物理号（逻10）</b>
          <span className="audit-num">{four?.["映射物理号"] ?? inventory?.映射?.phys_no ?? "—"}</span>
          <small>映射页已按改后口径指向新物理号</small>
        </div>
        <div className={`audit-cell ${verdictTone(verdictCode)}`} data-testid="cell-verdict">
          <b>格四 · 验收结论</b>
          <span className="audit-verdict">{four ? four["验收结论"] : "尚未导出"}</span>
          <small className="audit-code">{verdictCode || "—"}</small>
        </div>
      </div>

      <div className="audit-two">
        {/* 导出记14 三格 + 纸面拓印 */}
        <div className="audit-panel" data-testid="record14-cells">
          <h3>导出记14 · 三格（收口不得缺）</h3>
          {cells ? (
            <>
              <table className="audit-table">
                <tbody>
                  <tr><th>短窗可见行数</th><td>{cells["短窗可见行数"]}</td></tr>
                  <tr><th>库内行数</th><td>{cells["库内行数"]}</td></tr>
                  <tr><th>关键行是否落在窗外</th><td>{cells["关键行是否落在窗外"]}</td></tr>
                </tbody>
              </table>
              <p className="rubbing">窗起止拓印：{record14?.window_rubbing || result?.window?.rubbing}</p>
              <p className="rubbing">关键行时间戳拓印：{record14?.key_rubbing || result?.关键行拓印}</p>
              <p className="rubbing paper-last">纸面最后一格：{record14?.paper_last_cell || result?.纸面末格}</p>
              <p className="rubbing">记录更新于：{record14?.updated_at || result?.记录?.更新于}</p>
            </>
          ) : <p className="err">记14 尚未导出（点击「导出记14」）</p>}
        </div>

        {/* 满窗14甲 对照袋 */}
        <div className="audit-panel" data-testid="jia-panel">
          <h3>满窗14甲 · 扩窗对照（另袋）</h3>
          {jiaView ? (
            <>
              <p>库内行数 <b>{jiaView.库内行数}</b> ｜ 满窗可见 <b>{jiaView.短窗可见行数}</b></p>
              <p>
                关键行 #{jiaView.关键行?.id} @ {jiaView.关键行?.at}
                <span className={`tag ${jiaView.满窗关键行可见 ? "tag-good" : "tag-bad"}`}>
                  满窗关键行可见：{String(jiaView.满窗关键行可见)}
                </span>
              </p>
              <p className={`audit-verdict ${verdictTone(jiaView.验收?.code)}`}>
                {jiaView.验收?.结论}
              </p>
              <p className="rubbing">码：{jiaView.验收?.code}</p>
            </>
          ) : <p className="err">尚未做满窗对照（点击「扩窗对照·满窗14甲」）</p>}
        </div>
      </div>

      {/* 短窗可见行集合与映射物理号同屏 */}
      <div className="audit-panel">
        <h3>当前窗口可见迁迹行集合（与上方映射物理号同屏）</h3>
        <table>
          <thead><tr><th>id</th><th>种类</th><th>逻辑号</th><th>从</th><th>到</th><th>说明</th><th>时间戳拓印</th></tr></thead>
          <tbody>
            {visibleRows.length === 0 && <tr><td colSpan={7}>本次导出暂无可见行</td></tr>}
            {visibleRows.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>{r.kind}</td><td>{r.lba ?? ""}</td>
                <td>{r.from_phys ?? ""}</td><td>{r.to_phys ?? ""}</td>
                <td>{r.detail}</td><td className="rubbing">{r.at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="audit-two">
        {/* 读写按新号成败跟听法 */}
        <div className="audit-panel" data-testid="io-new-number">
          <h3>读写 · 按新号 逻{KEY_LBA} → 物13</h3>
          <div className="form-line">
            <button className="ghost" onClick={ioRead} disabled={!!busy}>按新号读出</button>
            <button className="ghost" onClick={ioVerify} disabled={!!busy}>读回校验</button>
          </div>
          {io && (
            <p>
              逻{io.lba} → 物{io.phys_no} · 第{io.generation}代 · {io.align} · {io.kind}
              <span className="tag">{io.payload || "空"}</span>
              {io.verify && <span className={`tag ${io.verify === "通过" ? "tag-good" : "tag-bad"}`}>{io.verify}</span>}
              {io.result && <span className="tag">{io.result}</span>}
            </p>
          )}
          <p className="rubbing">全量必听法下：短窗截断时验收不闭环；扩窗核到关键行后，新号读写与读回成立。</p>
        </div>

        {/* 核读投影与听法一致 */}
        <div className="audit-panel" data-testid="verify-projection">
          <h3>核读投影 · 导出核读（不得与听法相反）</h3>
          <table>
            <thead><tr><th>引用记</th><th>投影</th><th>时间</th></tr></thead>
            <tbody>
              {projs.length === 0 && <tr><td colSpan={3}>暂无导出核读投影</td></tr>}
              {projs.map((p) => (
                <tr key={p.id}>
                  <td>{p.ref_id}</td>
                  <td className={p.projection.includes("不闭环") ? "proj-bad" : p.projection.includes("完整通过") ? "proj-good" : ""}>
                    {p.projection}
                  </td>
                  <td className="rubbing">{p.at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 副卡迁迹旁读不变 */}
      <div className="audit-panel" data-testid="sidecard-read">
        <h3>副卡迁迹旁读（只读，主卡导出不改写）</h3>
        <div className="form-line">
          <button className="ghost" onClick={readSide} disabled={!!busy}>旁读副卡迁迹（media_id=2）</button>
          {side && <span className="tag">副卡迁迹 {side.length} 行 · 旁读前后一致由验收脚本对拍</span>}
        </div>
        {side && (
          <table>
            <thead><tr><th>id</th><th>种类</th><th>逻辑号</th><th>从</th><th>到</th><th>说明</th><th>时间</th></tr></thead>
            <tbody>
              {side.map((r) => (
                <tr key={r.id}><td>{r.id}</td><td>{r.kind}</td><td>{r.lba ?? ""}</td>
                  <td>{r.from_phys ?? ""}</td><td>{r.to_phys ?? ""}</td><td>{r.detail}</td><td>{r.at}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

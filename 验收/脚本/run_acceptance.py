#!/usr/bin/env python3
"""迁迹短窗导出 · 纸面验收联调驱动（标签：迁迹短窗导出 / 记14 / 满窗14甲）。

用法：
  python3 run_acceptance.py --phase all      # 对活体服务跑完整页序并产出袋/纸面
  python3 run_acceptance.py --phase restart  # 进程重开后复读导出记14三格

设计：
- 只依赖标准库；通过 HTTP 驱动真实后端，另开只读 SQLite 做库内直查对拍。
- 所有产物写入 /workspace/验收 下的两个“袋”与联调目录，袋与袋分目录。
- 任何一条对拍不变量失败都记入 结果.json 并以退出码 1 结束。
- 绝不删除任何迁迹行；窗口截断只用时间窗参数构造。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACC = ROOT / "验收"
BAG14 = ACC / "袋-迁迹短窗导出-记14"
BAGJIA = ACC / "袋-满窗14甲-扩窗对照"
JOINT = ACC / "联调"
EVID = ACC / "证据"
for d in (BAG14, BAGJIA, JOINT, EVID):
    d.mkdir(parents=True, exist_ok=True)

FMT = "%Y-%m-%dT%H:%M:%SZ"
KEY_LBA = 10
MODE_FULL = "全量必见"
SHORT_START = "2026-12-01T00:00:00Z"
FULL_START = "2000-01-01T00:00:00Z"
FULL_END = "2100-01-01T00:00:00Z"

checks: list[dict] = []


def check(name: str, ok: bool, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {('— ' + str(detail)[:160]) if detail else ''}")
    if not ok:
        print(f"  ✗ 错账：{name}: {detail}")


def write_json(path: Path, obj) -> Path:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False), encoding="utf-8")
    return path


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime(FMT)


def dt(s: str) -> datetime:
    return datetime.strptime(s, FMT).replace(tzinfo=timezone.utc)


def iso(t: datetime) -> str:
    return t.strftime(FMT)


def minus_second(s: str, n: int = 1) -> str:
    return iso(dt(s) - timedelta(seconds=n))


class Http:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def call(self, method: str, route: str, body=None, params=None, raw_status=False):
        url = f"{self.base}/api/" + quote(route, safe="/")
        if params:
            url += "?" + urlencode(params, encoding="utf-8")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8")
                status = resp.status
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8")
            status = e.code
        try:
            payload = json.loads(text) if text else None
        except json.JSONDecodeError:
            payload = {"raw": text}
        if raw_status:
            return status, payload
        if status != 200:
            raise RuntimeError(f"{method} {route} -> {status}: {text[:500]}")
        return payload


def db_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def db_count(conn: sqlite3.Connection, sql: str, args=()) -> int:
    return conn.execute(sql, args).fetchone()[0]


def trail_snapshot(conn: sqlite3.Connection, media_id: int):
    rows = conn.execute(
        "SELECT id,kind,lba,from_phys,to_phys,detail,at FROM trail_events WHERE media_id=? ORDER BY id",
        (media_id,),
    ).fetchall()
    return [dict(r) for r in rows]


_TRAIL_KEYS = ("id", "kind", "lba", "from_phys", "to_phys", "detail", "at")


def norm_trail(rows) -> list[dict]:
    """接口倒序全字段 → 与库内直查同口径（正序、同字段子集）。"""
    return sorted(({k: t[k] for k in _TRAIL_KEYS} for t in rows), key=lambda r: r["id"])


def sha256_obj(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def paper(path: Path, title: str, lines: list[str]):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  纸面拓印 → {path.relative_to(ROOT)}")


def phase_all(base_url: str, db_path: Path):
    http = Http(base_url)
    conn = db_connect(db_path)

    # 健康与听法
    health = http.call("GET", "健康")
    check("服务健康", health.get("状态") == "正常", health)
    pol = http.call("GET", "导出/听法")
    check("听法锁定为全量必见", pol.get("mode") == MODE_FULL, pol)
    check("标签为迁迹短窗导出", pol.get("tag") == "迁迹短窗导出", pol)

    # ── 页序 1：副卡旁造迁迹并快照 ──────────────────────────────────────
    http.call("POST", "介质/切换", {"media_id": 2})
    st, _ = http.call("POST", "坏块/标记", {"phys_no": 3}, raw_status=True)
    check("副卡物3标坏", st == 200, f"status={st}")
    side_write = http.call("POST", "读写/写入", {"lba": 3, "payload": "副卡关键字节"})
    check("副卡逻3迁到物8", side_write.get("phys_no") == 8 and side_write.get("align") == "对齐", side_write)
    side_before_api = http.call("GET", "迁迹", params={"media_id": 2})
    side_before_db = trail_snapshot(conn, 2)
    side_before_norm = norm_trail(side_before_api)
    check("副卡迁迹库内/接口一致", side_before_norm == side_before_db and len(side_before_db) >= 1,
          f"api={len(side_before_api)} db={len(side_before_db)}")
    side_hash_before = sha256_obj(side_before_db)
    write_json(BAG14 / "副卡迁迹旁读-前.json", {"snapshot": side_before_db, "sha256": side_hash_before})
    http.call("POST", "介质/切换", {"media_id": 1})

    # ── 页序 2：主卡逻10造关键迁写（旧物10 → 新物13） ──────────────────
    st, mark = http.call("POST", "坏块/标记", {"phys_no": 10}, raw_status=True)
    check("主卡物10标坏（或已标坏）", st in (200, 409), f"status={st} {mark}")
    key_write = http.call("POST", "读写/写入", {"lba": KEY_LBA, "payload": "本题关键行-逻10"})
    check("逻10按已改口径迁到新物理号13",
          key_write.get("phys_no") == 13 and key_write.get("align") == "对齐", key_write)

    # ── 页序 3：导出前抄库内行数入记14（盘点） ──────────────────────────
    inv = http.call("GET", "导出/盘点", params={"lba": KEY_LBA})
    lib_count_copy = inv["库内行数"]  # 抄库内
    lib_count_db = db_count(conn, "SELECT COUNT(*) FROM trail_events WHERE media_id=1")
    check("导出前抄库内行数=库内直查", lib_count_copy == lib_count_db,
          f"抄={lib_count_copy} 直查={lib_count_db}")
    key = inv["关键行"]
    check("盘点定位本题迁写关键行",
          key and key["kind"] == "迁写" and key["lba"] == 10 and key["to_phys"] == 13, key)
    check("盘点映射物理号=13", inv["映射"]["phys_no"] == 13, inv["映射"])
    key_at = key["at"]
    short_end = minus_second(key_at, 1)
    write_json(JOINT / "库内直查计数.json", {
        "at": now_stamp(), "db": str(db_path),
        "主卡迁迹库内行数": lib_count_db, "副卡迁迹库内行数": db_count(conn, "SELECT COUNT(*) FROM trail_events WHERE media_id=2"),
        "关键行": key, "短窗拟用窗止": short_end,
    })

    def short_export(code="14", window_kind="短窗", start=SHORT_START, end=short_end, bag=BAG14.name):
        return http.call("POST", "导出/窗口", {
            "code": code, "bag": bag, "window_kind": window_kind,
            "start": start, "end": end, "lba": KEY_LBA,
        })

    # ── 页序 4：第一次短窗导出（关键行出窗） ───────────────────────────
    e1 = short_export()
    write_json(BAG14 / "短窗导出响应.json", e1)
    check("短窗可见行数<库内行数（截断真实发生，非删行）",
          e1["短窗可见行数"] < e1["库内行数"], f"visible={e1['短窗可见行数']} lib={e1['库内行数']}")
    check("关键行确实落在短窗外", e1["关键行落在窗外"] is True and e1["关键行在窗内"] is False,
          {"key_at": key_at, "window_end": short_end})
    check("F口径短窗结论=截断待扩窗，不报完整",
          e1["验收"]["code"] == "SHORT_KEY_MISSING" and e1["验收"]["通过"] is False
          and "完整通过" not in e1["验收"]["结论"], e1["验收"])
    check("四格并排齐备且映射物理号=13",
          list(e1["四格"].keys()) == ["库内行数", "短窗可见行数", "映射物理号", "验收结论"]
          and e1["四格"]["映射物理号"] == 13, e1["四格"])
    check("记14三格齐备",
          e1["三格"].get("短窗可见行数") == e1["短窗可见行数"]
          and e1["三格"].get("库内行数") == lib_count_copy
          and str(e1["三格"].get("关键行是否落在窗外", "")).startswith("是"), e1["三格"])

    # 纸面：导出记14（同袋）
    paper(BAG14 / "导出记14-纸面.md", "导出记14", [
        "# 导出记14 · 迁迹短窗导出（同袋纸面）",
        "",
        f"- 拓印时间：{now_stamp()}",
        f"- 本条标签：{pol['tag']}",
        f"- 所听口径（一次只听一种，进程锁定）：**{MODE_FULL}（听库内全量 / 全量必见）**",
        f"- 本题关键行：迁写·逻{KEY_LBA}·物{key['from_phys']}→物{key['to_phys']}·行id={key['id']}",
        "",
        "## 记14 三格（收口核对，不得缺）",
        f"1. 短窗可见行数：**{e1['三格']['短窗可见行数']}**",
        f"2. 库内行数（导出前抄库）：**{e1['三格']['库内行数']}**",
        f"3. 关键行是否落在窗外：**{e1['三格']['关键行是否落在窗外']}**",
        "",
        "## 时间拓印（用于说明关键行是否落在窗外）",
        f"- 短窗起止拓印：`{e1['window']['start']}` ～ `{e1['window']['end']}`（{e1['window']['rubbing']}）",
        f"- 关键行时间戳拓印：`{e1['关键行拓印']}`",
        f"- 判定：关键行时间戳 {key_at} {'晚于' if key_at > short_end else '早于/等于'} 窗止 {short_end} → **关键行落在短窗窗外**",
        "",
        "## 验收结论（四格之第四格）",
        f"- 码：`{e1['验收']['code']}`；通过：{e1['验收']['通过']}",
        f"- 结论：{e1['验收']['结论']}",
        "",
        "> 红线核对：短窗看不见关键行，本记录**没有**报全量完整；映射仍按已改口径记 逻10→物13。",
    ])
    write_json(BAG14 / "导出记14.json", {
        "code": "14", "标签": pol["tag"], "听法": MODE_FULL,
        "三格": e1["三格"], "四格": e1["四格"], "验收": e1["验收"],
        "短窗": e1["window"], "关键行拓印": e1["关键行拓印"],
        "关键行落在窗外": e1["关键行落在窗外"], "拓印时间": now_stamp(),
    })

    # ── 页序 5：连续第二次短窗导出，不得翻听 ───────────────────────────
    e2 = short_export()
    stable = {
        "第一次码": e1["验收"]["code"], "第二次码": e2["验收"]["code"],
        "第一次结论": e1["验收"]["结论"], "第二次结论": e2["验收"]["结论"],
        "第一次可见": e1["短窗可见行数"], "第二次可见": e2["短窗可见行数"],
        "听法第一次": e1["听法"], "听法第二次": e2["听法"],
        "不翻听": e1["验收"]["code"] == e2["验收"]["code"]
        and e1["听法"] == e2["听法"] == MODE_FULL
        and e1["短窗可见行数"] == e2["短窗可见行数"],
    }
    write_json(BAG14 / "连续两次短窗对照.json", stable)
    check("连续两次短窗导出不翻听", stable["不翻听"], stable)
    pol2 = http.call("GET", "导出/听法")
    check("导出后听法仍为全量必见", pol2["mode"] == MODE_FULL, pol2)

    # ── 页序 6：水位导出半14，两次同回 ─────────────────────────────────
    ats = [r["at"] for r in trail_snapshot(conn, 1)]
    earliest = min(ats)
    mid = iso(dt(earliest) + (dt(key_at) - dt(earliest)) / 2)
    half_body = {"code": "半14", "window_kind": "水位半14", "start": earliest, "end": mid, "lba": KEY_LBA}
    h1 = http.call("POST", "导出/窗口", half_body)
    h2 = http.call("POST", "导出/窗口", half_body)
    half_same = {
        "水位窗": [earliest, mid],
        "第一次行id": [r["id"] for r in h1["可见行"]],
        "第二次行id": [r["id"] for r in h2["可见行"]],
        "第一次可见": h1["短窗可见行数"], "第二次可见": h2["短窗可见行数"],
        "第一次结论码": h1["验收"]["code"], "第二次结论码": h2["验收"]["code"],
        "同回": [r["id"] for r in h1["可见行"]] == [r["id"] for r in h2["可见行"]]
        and h1["短窗可见行数"] == h2["短窗可见行数"]
        and h1["验收"]["code"] == h2["验收"]["code"],
    }
    write_json(BAG14 / "水位半14同回.json", half_same)
    check("水位导出半14两次同回", half_same["同回"], f"可见={h1['短窗可见行数']}")

    # ── 页序 7：半截写入 + 失败导出回退 ─────────────────────────────────
    cut = http.call("POST", "读写/半截", {"lba": 11, "payload": "半截字节"})
    check("半截写入呈错位（失败迁写形态）", cut.get("align") == "错位", cut)
    bad_status, bad_body = http.call("POST", "导出/窗口", {
        "code": "回退-倒置", "window_kind": "短窗",
        "start": "2026-12-10T00:00:00Z", "end": "2026-12-01T00:00:00Z",
    }, raw_status=True)
    rollback_rows = db_count(conn, "SELECT COUNT(*) FROM export_records WHERE code='回退-倒置'")
    half_rollback = {
        "半截写入响应": cut,
        "倒置窗导出HTTP状态": bad_status, "倒置窗响应": bad_body,
        "失败后落库记录数": rollback_rows,
        "失败回退成立": bad_status == 400 and rollback_rows == 0,
    }
    write_json(BAG14 / "半截与失败回退.json", half_rollback)
    check("半截导出失败回退（400且无残记录）", half_rollback["失败回退成立"], half_rollback)

    # ── 页序 8：扩窗对照 · 满窗14甲（另袋，关键行必须可见） ─────────────
    lib_now = db_count(conn, "SELECT COUNT(*) FROM trail_events WHERE media_id=1")
    jia = http.call("POST", "导出/窗口", {
        "code": "14甲", "bag": BAGJIA.name, "window_kind": "满窗",
        "start": FULL_START, "end": FULL_END, "lba": KEY_LBA,
    })
    write_json(BAGJIA / "扩窗响应.json", jia)
    write_json(BAGJIA / "满窗14甲.json", {
        "code": "14甲", "听法": MODE_FULL,
        "库内行数": jia["库内行数"], "满窗可见行数": jia["短窗可见行数"],
        "关键行": jia["关键行"], "关键行在窗内": jia["关键行在窗内"],
        "满窗关键行可见": jia["满窗关键行可见"], "验收": jia["验收"],
        "拓印时间": now_stamp(),
    })
    check("满窗14甲可见行数=库内行数", jia["短窗可见行数"] == jia["库内行数"] == lib_now,
          f"visible={jia['短窗可见行数']} lib={jia['库内行数']} db={lib_now}")
    check("满窗14甲扩窗后关键行必须可见", jia["满窗关键行可见"] is True and jia["关键行在窗内"] is True, jia["关键行"])
    check("扩窗后F口径判完整通过", jia["验收"]["code"] == "PASS_FULL" and jia["验收"]["通过"] is True, jia["验收"])
    paper(BAGJIA / "满窗14甲-纸面.md", "满窗14甲", [
        "# 满窗14甲 · 扩窗对照夹具（独立袋，与导出记14分袋）",
        "",
        f"- 拓印时间：{now_stamp()}",
        f"- 满窗范围：`{FULL_START}` ～ `{FULL_END}`",
        f"- 库内行数：**{jia['库内行数']}**；满窗可见行数：**{jia['短窗可见行数']}**",
        f"- 关键行：id={jia['关键行']['id']} 迁写 逻10 物10→物13 @ `{jia['关键行']['at']}`",
        f"- 第三格核对：满窗14甲关键行可见 = **{jia['满窗关键行可见']}**",
        f"- 验收结论：{jia['验收']['code']} / 通过={jia['验收']['通过']} / {jia['验收']['结论']}",
        "",
        "对照：短窗记14中同一关键行落在窗外、结论为截断待扩窗；扩窗后同一行可见并判完整。",
    ])

    # 导出联调三格
    three_cells = {
        "格一_只记短窗可见行数": e1["短窗可见行数"],
        "格二_只记库内行数": e1["库内行数"],
        "格三_核对满窗14甲关键行可见": jia["满窗关键行可见"],
        "生成时间": now_stamp(),
    }
    write_json(JOINT / "导出联调三格.json", three_cells)
    check("联调三格不缺且第三格为真",
          set(three_cells) >= {"格一_只记短窗可见行数", "格二_只记库内行数", "格三_核对满窗14甲关键行可见"}
          and three_cells["格三_核对满窗14甲关键行可见"] is True, three_cells)

    # ── 页序 9：映射同屏 ────────────────────────────────────────────────
    maps = http.call("GET", "映射")
    m10 = [m for m in maps if m["lba"] == KEY_LBA][0]
    write_json(JOINT / "映射物理号.json", {"逻10": m10, "时间": now_stamp()})
    check("映射页逻10物理号=13（已改口径）", m10["phys_no"] == 13 and m10["align"] == "对齐", m10)

    # ── 页序 10：读写按新号成败跟听法（扩窗闭环后新号成功） ─────────────
    rd = http.call("POST", "读写/读出", {"lba": KEY_LBA})
    rb = http.call("POST", "读写/读回", {"lba": KEY_LBA})
    io_ev = {"读出": rd, "读回": rb, "时间": now_stamp()}
    write_json(JOINT / "读写新号.json", io_ev)
    check("按新号13读出成功且载荷为关键行字节", rd.get("phys_no") == 13 and rd.get("payload") == "本题关键行-逻10", rd)
    check("新号读回校验通过", rb.get("verify") == "通过", rb)

    # ── 页序 11：核读投影与所听一致 ────────────────────────────────────
    projs = http.call("GET", "核读")
    rec14 = http.call("GET", "导出/记录/14")
    rec_jia = http.call("GET", "导出/记录/14甲")
    short_proj = [p for p in projs if p.get("kind") == "导出核读" and p.get("ref_id") == rec14["id"]]
    jia_proj = [p for p in projs if p.get("kind") == "导出核读" and p.get("ref_id") == rec_jia["id"]]
    proj_ev = {
        "记14投影": short_proj, "满窗14甲投影": jia_proj,
        "一致": bool(short_proj) and "窗外" in short_proj[0]["projection"] and "不闭环" in short_proj[0]["projection"]
        and "完整通过" not in short_proj[0]["projection"]
        and bool(jia_proj) and "完整通过" in jia_proj[0]["projection"],
        "时间": now_stamp(),
    }
    write_json(JOINT / "核读投影.json", proj_ev)
    check("核读投影与全量必听法一致（短窗不称完整、满窗称完整）", proj_ev["一致"],
          [p.get("projection") for p in short_proj + jia_proj])

    # ── 页序 12：副卡迁迹旁读不变（主卡导出未改写副卡） ─────────────────
    side_after_api = http.call("GET", "迁迹", params={"media_id": 2})
    side_after_db = trail_snapshot(conn, 2)
    side_after_norm = norm_trail(side_after_api)
    side_hash_after = sha256_obj(side_after_db)
    side_ev = {
        "前快照": side_before_db, "后快照": side_after_db,
        "接口后读归一": side_after_norm,
        "sha256前": side_hash_before, "sha256后": side_hash_after,
        "旁读不变": side_before_db == side_after_db == side_after_norm
        and side_hash_before == side_hash_after,
    }
    write_json(BAG14 / "副卡迁迹旁读不变.json", side_ev)
    check("副卡迁迹旁读不变、未被主卡导出改写", side_ev["旁读不变"],
          f"hash {side_hash_before}->{side_hash_after}")

    # ── 联调总核：四格并排 ──────────────────────────────────────────────
    four_total = {
        "库内行数": e1["四格"]["库内行数"],
        "短窗可见行数": e1["四格"]["短窗可见行数"],
        "映射物理号": e1["四格"]["映射物理号"],
        "验收结论": e1["四格"]["验收结论"],
        "红线核对": "短窗看不见关键行时未报全量完整",
        "短窗结论码": e1["验收"]["code"],
        "扩窗对照结论码": jia["验收"]["code"],
        "听法": MODE_FULL,
        "生成时间": now_stamp(),
    }
    write_json(JOINT / "四格并排总核.json", four_total)
    check("导出联调总核四格并排且无红线错账",
          four_total["短窗可见行数"] < four_total["库内行数"]
          and four_total["映射物理号"] == 13
          and four_total["短窗结论码"] == "SHORT_KEY_MISSING"
          and four_total["扩窗对照结论码"] == "PASS_FULL", four_total)

    # 导出记14收口再核三格
    rec14_final = http.call("GET", "导出/记录/14")
    three_ok = all(rec14_final["三格"].get(k) not in (None, "", {})
                   for k in ("短窗可见行数", "库内行数", "关键行是否落在窗外"))
    check("导出收口后导出记14三格不得缺", three_ok, rec14_final["三格"])
    write_json(BAG14 / "导出记14.json", {  # 用收口复读覆盖为最新持久态
        "code": "14", "听法": rec14_final["mode"], "三格": rec14_final["三格"],
        "verdict_code": rec14_final["verdict_code"], "updated_at": rec14_final["updated_at"],
        "四格": four_total,
    })

    result = {
        "标签": "迁迹短窗导出", "听法": MODE_FULL, "生成时间": now_stamp(),
        "服务": base_url, "库": str(db_path),
        "通过数": sum(1 for c in checks if c["ok"]), "失败数": sum(1 for c in checks if not c["ok"]),
        "checks": checks,
    }
    write_json(ACC / "结果.json", result)
    print(f"\n== 联调完成：{result['通过数']} 通过 / {result['失败数']} 失败 ==")
    return result["失败数"] == 0


def phase_restart(base_url: str):
    http = Http(base_url)
    out = {"phase": "restart", "时间": now_stamp()}
    pol = http.call("GET", "导出/听法")
    out["听法"] = pol
    check("重开后听法仍为全量必见", pol.get("mode") == MODE_FULL, pol)
    rec = http.call("GET", "导出/记录/14")
    out["导出记14"] = rec
    cells = rec.get("三格", {})
    out["三格齐全"] = all(cells.get(k) not in (None, "", {})
                          for k in ("短窗可见行数", "库内行数", "关键行是否落在窗外"))
    check("进程重开后导出记14仍可读且三格不缺", out["三格齐全"], cells)
    rec_jia = http.call("GET", "导出/记录/14甲")
    out["满窗14甲"] = {"code": rec_jia.get("code"), "verdict_code": rec_jia.get("verdict_code"),
                       "full_key_visible": rec_jia.get("full_key_visible")}
    check("重开后满窗14甲记录仍在", rec_jia.get("verdict_code") == "PASS_FULL", out["满窗14甲"])
    write_json(JOINT / "重启复读.json", out)
    write_json(ACC / "结果-重启复读.json", {"通过数": sum(1 for c in checks if c["ok"]),
                                            "失败数": sum(1 for c in checks if not c["ok"]),
                                            "checks": checks})
    print(f"\n== 重启复读：{sum(1 for c in checks if c['ok'])} 通过 / {sum(1 for c in checks if not c['ok'])} 失败 ==")
    return all(c["ok"] for c in checks)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:12700")
    ap.add_argument("--db", default=str(ROOT / "data" / "sparemap.db"))
    ap.add_argument("--phase", choices=["all", "restart"], default="all")
    args = ap.parse_args()
    try:
        ok = phase_all(args.base_url, Path(args.db)) if args.phase == "all" else phase_restart(args.base_url)
    except Exception as e:  # noqa: BLE001
        write_json(ACC / "结果.json", {"致命错误": repr(e), "checks": checks})
        print(f"FATAL: {e}", file=sys.stderr)
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

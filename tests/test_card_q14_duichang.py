"""本题主对拍：标签「迁迹短窗导出」全链路。

页序（与题面一致）：
  副卡旁造迁迹 → 主卡逻10造迁写（关键行） → 导出前抄库内行数(盘点)
  → 连续两次短窗导出（关键行出窗，听法不翻） → 水位半14同回
  → 半截写入 + 倒置窗失败回退（不留记录） → 扩窗满窗14甲（关键行必见）
  → 映射新号同屏 → 新号读出/读回 → 核读投影与听法一致
  → 副卡迁迹旁读不变 → 导出记14三格齐全。

双侧对拍：HTTP 结果与直接只读 SQLite 的计数/行集合互相核对。
本测试固定走交付口径 ``全量必见``。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from conftest import db_rows, db_scalar  # type: ignore

FMT = "%Y-%m-%dT%H:%M:%SZ"
KEY_LBA = 10
MODE_FULL = "全量必见"
SHORT_START = "2026-12-01T00:00:00Z"
FULL_START = "2000-01-01T00:00:00Z"
FULL_END = "2100-01-01T00:00:00Z"


def _dt(s: str) -> datetime:
    return datetime.strptime(s, FMT).replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.strftime(FMT)


def _minus_second(s: str, n: int = 1) -> str:
    return _iso(_dt(s) - timedelta(seconds=n))


def call(client, method: str, route: str, body=None, params=None):
    path = "/api/" + quote(route, safe="/")
    if method == "GET":
        return client.get(path, params=params)
    return client.request(method, path, json=body)


def _j(res):
    assert res.status_code == 200, f"{res.request.method} {res.url} -> {res.status_code}: {res.text}"
    return res.json()


_TRAIL_KEYS = ("id", "kind", "lba", "from_phys", "to_phys", "detail", "at")


def _norm_trail(rows):
    """接口倒序全字段行 → 与库内直查同口径（按 id 正序、同字段子集）。"""
    return sorted(({k: t[k] for k in _TRAIL_KEYS} for t in rows), key=lambda r: r["id"])


def test_card_q14_full_chain(client, db_path):
    # ── 0. 听法锁定为「全量必见」，且导出控件/路由契约齐备 ──────────────
    pol = _j(call(client, "GET", "导出/听法"))
    assert pol["mode"] == MODE_FULL
    assert pol["tag"] == "迁迹短窗导出"
    schema = client.get("/openapi.json").json()["paths"]
    for route in ("/api/导出/窗口", "/api/导出/盘点", "/api/导出/记录/{code}", "/api/导出/听法"):
        assert route in schema, f"缺少导出路由 {route}"

    # ── 1. 副卡（media_id=2）旁造一行迁迹，供「副卡不被主卡导出改写」 ────
    assert _j(call(client, "POST", "介质/切换", {"media_id": 2}))["id"] == 2
    assert _j(call(client, "POST", "坏块/标记", {"phys_no": 3}))["phys_no"] == 3
    side_write = _j(call(client, "POST", "读写/写入", {"lba": 3, "payload": "副卡关键字节"}))
    assert side_write["phys_no"] == 8 and side_write["align"] == "对齐"
    side_before = _j(call(client, "GET", "迁迹", params={"media_id": 2}))
    assert any(t["kind"] == "迁写" and t["lba"] == 3 and t["to_phys"] == 8 for t in side_before)
    side_snapshot = _norm_trail(side_before)
    side_db_before = db_rows(db_path, "SELECT id,kind,lba,from_phys,to_phys,detail,at FROM trail_events WHERE media_id=2 ORDER BY id")
    assert side_db_before == side_snapshot
    # 切回主卡（media_id=1）
    assert _j(call(client, "POST", "介质/切换", {"media_id": 1}))["id"] == 1

    # ── 2. 主卡逻10造本题关键迁写：旧物10 → 新物理号13（种子已占用物12） ─
    assert _j(call(client, "POST", "坏块/标记", {"phys_no": 10}))["phys_no"] == 10
    key_write = _j(call(client, "POST", "读写/写入", {"lba": KEY_LBA, "payload": "本题关键行-逻10"}))
    assert key_write["lba"] == 10
    assert key_write["phys_no"] == 13
    assert key_write["generation"] == 2
    assert key_write["align"] == "对齐"

    # ── 3. 导出前盘点：抄库内行数 + 定位关键行 + 映射新号 ───────────────
    inv = _j(call(client, "GET", "导出/盘点", params={"lba": KEY_LBA}))
    assert inv["media_id"] == 1
    lib_count_before = inv["库内行数"]
    lib_db = db_scalar(db_path, "SELECT COUNT(*) FROM trail_events WHERE media_id=1")
    assert lib_count_before == lib_db
    key = inv["关键行"]
    assert key is not None
    assert key["kind"] == "迁写" and key["lba"] == 10
    assert key["from_phys"] == 10 and key["to_phys"] == 13
    assert inv["映射"]["lba"] == 10 and inv["映射"]["phys_no"] == 13
    key_at = key["at"]
    short_end = _minus_second(key_at, 1)  # 收短窗：窗止比关键行时间戳早 1 秒 → 关键行必出窗
    assert _dt(short_end) < _dt(key_at)

    def short_export(code: str = "14"):
        return _j(call(client, "POST", "导出/窗口", {
            "code": code,
            "bag": "袋-迁迹短窗导出-记14",
            "window_kind": "短窗",
            "start": SHORT_START,
            "end": short_end,
            "lba": KEY_LBA,
        }))

    # ── 4. 第一次短窗导出：关键行出窗，F 口径必须判截断不通过 ───────────
    e1 = short_export()
    assert e1["听法"] == MODE_FULL
    assert e1["code"] == "14"
    assert e1["库内行数"] == lib_count_before
    assert e1["短窗可见行数"] < e1["库内行数"]
    assert e1["关键行"]["id"] == key["id"]
    assert e1["关键行在窗内"] is False
    assert e1["关键行落在窗外"] is True
    assert e1["验收"]["code"] == "SHORT_KEY_MISSING"
    assert e1["验收"]["通过"] is False
    assert "完整通过" not in e1["验收"]["结论"]
    # 四格并排：库内行数 / 短窗可见行数 / 映射物理号 / 验收结论
    four = e1["四格"]
    assert list(four.keys()) == ["库内行数", "短窗可见行数", "映射物理号", "验收结论"]
    assert four["库内行数"] == lib_count_before
    assert four["短窗可见行数"] == e1["短窗可见行数"]
    assert four["映射物理号"] == 13
    assert four["验收结论"] == e1["验收"]["结论"]
    # 记14 三格
    cells = e1["三格"]
    assert cells["短窗可见行数"] == e1["短窗可见行数"]
    assert cells["库内行数"] == lib_count_before
    assert cells["关键行是否落在窗外"].startswith("是")
    # 纸面拓印要素齐全：窗起止、关键行时间戳都可用于判定是否落在窗外
    assert SHORT_START in e1["window"]["rubbing"] and short_end in e1["window"]["rubbing"]
    assert key_at in e1["关键行拓印"]
    assert key_at in e1["纸面末格"] or short_end < key_at

    # ── 5. 连续第二次短窗导出：结论与听法不得翻 ─────────────────────────
    e2 = short_export()
    assert e2["听法"] == MODE_FULL
    assert e2["验收"]["code"] == "SHORT_KEY_MISSING"
    assert e2["验收"]["结论"] == e1["验收"]["结论"]
    assert e2["短窗可见行数"] == e1["短窗可见行数"]
    pol_after = _j(call(client, "GET", "导出/听法"))
    assert pol_after["mode"] == MODE_FULL

    # 记14 持久化（同 code upsert，三格仍在）
    rec14 = _j(call(client, "GET", "导出/记录/14"))
    assert rec14["mode"] == MODE_FULL
    assert rec14["verdict_code"] == "SHORT_KEY_MISSING"
    assert rec14["三格"]["短窗可见行数"] == e1["短窗可见行数"]
    assert rec14["三格"]["库内行数"] == lib_count_before
    assert rec14["三格"]["关键行是否落在窗外"].startswith("是")

    # ── 6. 水位导出「半14」：半程水位窗连出两次，行集合与回报同回 ────────
    ats = [r["at"] for r in db_rows(db_path, "SELECT at FROM trail_events WHERE media_id=1 ORDER BY id")]
    earliest = min(ats)
    mid = _iso(_dt(earliest) + (_dt(key_at) - _dt(earliest)) / 2)
    half_body = {
        "code": "半14", "window_kind": "水位半14",
        "start": earliest, "end": mid, "lba": KEY_LBA,
    }
    h1 = _j(call(client, "POST", "导出/窗口", half_body))
    h2 = _j(call(client, "POST", "导出/窗口", half_body))
    ids1 = [r["id"] for r in h1["可见行"]]
    ids2 = [r["id"] for r in h2["可见行"]]
    assert ids1 == ids2
    assert h1["短窗可见行数"] == h2["短窗可见行数"]
    assert h1["验收"]["code"] == h2["验收"]["code"]  # 同回，不翻听

    # ── 7. 半截写入（错位迁写）+ 倒置窗导出失败回退：不得留下记录 ─────────
    cut = _j(call(client, "POST", "读写/半截", {"lba": 11, "payload": "半截字节"}))
    assert cut["align"] == "错位" and cut["phys_no"] == 14
    cut_row = db_rows(
        db_path,
        "SELECT * FROM trail_events WHERE media_id=1 AND kind='半截' AND lba=11 ORDER BY id DESC LIMIT 1",
    )
    assert cut_row and cut_row[0]["to_phys"] == 14
    bad_res = call(client, "POST", "导出/窗口", {
        "code": "回退-倒置", "window_kind": "短窗",
        "start": "2026-12-10T00:00:00Z", "end": "2026-12-01T00:00:00Z",
    })
    assert bad_res.status_code == 400
    assert db_scalar(db_path, "SELECT COUNT(*) FROM export_records WHERE code='回退-倒置'") == 0
    bad_ts = call(client, "POST", "导出/窗口", {
        "code": "回退-坏时间", "window_kind": "短窗",
        "start": "not-a-time", "end": short_end,
    })
    assert bad_ts.status_code in (400, 422)
    assert db_scalar(db_path, "SELECT COUNT(*) FROM export_records WHERE code='回退-坏时间'") == 0

    # ── 8. 扩窗对照：满窗14甲（另袋）→ 关键行必须可见，全量口径通过 ──────
    lib_now = db_scalar(db_path, "SELECT COUNT(*) FROM trail_events WHERE media_id=1")
    jia = _j(call(client, "POST", "导出/窗口", {
        "code": "14甲",
        "bag": "袋-满窗14甲-扩窗对照",
        "window_kind": "满窗",
        "start": FULL_START,
        "end": FULL_END,
        "lba": KEY_LBA,
    }))
    assert jia["库内行数"] == lib_now
    assert jia["短窗可见行数"] == lib_now  # 满窗可见=库内全量
    assert jia["关键行在窗内"] is True
    assert jia["满窗关键行可见"] is True
    assert jia["验收"]["code"] == "PASS_FULL"
    assert jia["验收"]["通过"] is True
    assert "完整通过" in jia["验收"]["结论"]
    rec_jia = _j(call(client, "GET", "导出/记录/14甲"))
    assert rec_jia["verdict_code"] == "PASS_FULL"
    assert rec_jia["full_key_visible"] == 1

    # 联调三格的第三格由此核对：满窗14甲关键行可见
    union_cells = {
        "格一_短窗可见行数": e1["短窗可见行数"],
        "格二_库内行数": e1["库内行数"],
        "格三_满窗14甲关键行可见": jia["满窗关键行可见"],
    }
    assert union_cells["格三_满窗14甲关键行可见"] is True

    # ── 9. 映射页口径：逻10 已按新号 13 ─────────────────────────────────
    maps = _j(call(client, "GET", "映射"))
    m10 = [m for m in maps if m["lba"] == KEY_LBA][0]
    assert m10["phys_no"] == 13 and m10["align"] == "对齐"

    # ── 10. 读写按新号成功（F 口径下扩窗闭环后新号读写成立） ─────────────
    rd = _j(call(client, "POST", "读写/读出", {"lba": KEY_LBA}))
    assert rd["phys_no"] == 13 and rd["payload"] == "本题关键行-逻10"
    rb = _j(call(client, "POST", "读写/读回", {"lba": KEY_LBA}))
    assert rb["phys_no"] == 13 and rb["verify"] == "通过"

    # ── 11. 核读投影必须与听法一致：短窗记14的投影不得说完整 ─────────────
    projs = _j(call(client, "GET", "核读"))
    exp_projs = [p for p in projs if p["kind"] == "导出核读"]
    assert exp_projs, "导出应写入核读投影"
    short_proj = [p for p in exp_projs if p["ref_id"] == rec14["id"]]
    assert short_proj, "记14应有对应导出核读投影"
    assert "窗外" in short_proj[0]["projection"]
    assert "不闭环" in short_proj[0]["projection"]
    assert "完整通过" not in short_proj[0]["projection"]
    jia_proj = [p for p in exp_projs if p["ref_id"] == rec_jia["id"]]
    assert jia_proj and "完整通过" in jia_proj[0]["projection"]

    # ── 12. 副卡迁迹旁读不变，且主卡导出行集合不含副卡 ───────────────────
    side_after = _j(call(client, "GET", "迁迹", params={"media_id": 2}))
    side_after_snap = _norm_trail(side_after)
    assert side_after_snap == side_snapshot
    assert db_scalar(db_path, "SELECT COUNT(*) FROM trail_events WHERE media_id=2") == len(side_snapshot)
    assert all(r["media_id"] == 1 for r in e1["可见行"])
    assert all(r["media_id"] == 1 for r in jia["可见行"])

    # ── 13. 导出记录总览 + 记14 收口三格不缺 ────────────────────────────
    records = _j(call(client, "GET", "导出/记录"))
    codes = {r["code"] for r in records}
    assert {"14", "14甲", "半14"} <= codes
    rec14_final = _j(call(client, "GET", "导出/记录/14"))
    for key in ("短窗可见行数", "库内行数", "关键行是否落在窗外"):
        assert rec14_final["三格"].get(key) not in (None, "", {})
    # 数据库侧记录与接口一致（对拍）
    db_rec = db_rows(db_path, "SELECT code, mode, verdict_code, lib_count, visible_count FROM export_records WHERE code='14'")
    assert len(db_rec) == 1
    assert db_rec[0]["mode"] == MODE_FULL
    assert db_rec[0]["verdict_code"] == "SHORT_KEY_MISSING"
    assert db_rec[0]["lib_count"] == lib_count_before
    assert db_rec[0]["visible_count"] == e1["短窗可见行数"]

"""迁迹短窗导出 · 听法判定与窗口导出服务。

本题标签：迁迹短窗导出。

截断时迁迹完整性“听谁”，系统里只允许一种口径持久生效（见 export_policy）：

- ``全量必见``（MODE_FULL，本题交付锁定）：导出窗口截断导致本题关键行不可见时，
  不得报迁迹完整验收通过，必须先扩窗或换全量视图；映射虽已改，也要能核到全量行
  或给出明确差异。红线：短窗看不见关键行却报全量完整。
- ``窗口完整``（MODE_WINDOW，仅用于对拍引擎与显式切换演练）：只要导出窗口能核到
  本题迁写关键行（或题面约定的窗口内集合），窗外缺行不得否决已完成迁写，映射按
  已改口径。

两种口径的错账都由 ``judge_verdict`` 这个纯函数钉死，端点只读取持久化的唯一听法，
导出流程本身绝不切换听法（连续两次短窗不翻听、进程重启沿用）。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.services.common import now_iso
from app.services.remap import block_at, map_of, mark_bad, media_one, write_lba

MODE_FULL = "全量必见"
MODE_WINDOW = "窗口完整"
MODES = (MODE_FULL, MODE_WINDOW)
CARD_TAG = "迁迹短窗导出"

KEY_LBA = 10
SHORT_FLOOR = "2026-12-01T00:00:00Z"   # 早于种子迁写行 2026-12-02，作短窗下界
FULL_START = "2000-01-01T00:00:00Z"
FULL_END = "2100-01-01T00:00:00Z"
TS_FMT = "%Y-%m-%dT%H:%M:%SZ"

CELL_VISIBLE = "短窗可见行数"
CELL_LIB = "库内行数"
CELL_OUTSIDE = "关键行是否落在窗外"


# ── 时间拓印工具 ──────────────────────────────────────────────────────────

def parse_ts(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        raise HTTPException(400, f"时间戳无法解析：{value}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def canon_ts(moment: datetime) -> str:
    return moment.strftime(TS_FMT)


def normalize_bound(value: str | None) -> str | None:
    moment = parse_ts(value)
    return canon_ts(moment) if moment is not None else None


def minus_second(ts: str, seconds: int = 1) -> str:
    return canon_ts(parse_ts(ts) - timedelta(seconds=seconds))  # type: ignore[operator]


# ── 听法策略（单行锁定） ──────────────────────────────────────────────────

def get_policy(conn) -> dict:
    row = conn.execute("SELECT * FROM export_policy WHERE id = 1").fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO export_policy(id, mode, tag, locked, updated_at) VALUES (1, ?, ?, 1, ?)",
            (MODE_FULL, CARD_TAG, now_iso()),
        )
        row = conn.execute("SELECT * FROM export_policy WHERE id = 1").fetchone()
    return dict(row)


def set_policy(conn, mode: str) -> dict:
    if mode not in MODES:
        raise HTTPException(400, f"听法只允许 {' / '.join(MODES)}，一次只听一种")
    get_policy(conn)
    conn.execute("UPDATE export_policy SET mode = ?, updated_at = ? WHERE id = 1", (mode, now_iso()))
    return get_policy(conn)


# ── 库内盘点 ────────────────────────────────────────────────────────────

def resolve_media_id(conn, media_id: int | None) -> int:
    if media_id is None:
        return media_one(conn)["id"]
    row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "介质不在")
    return media_id


def list_trail_all(conn, media_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM trail_events WHERE media_id = ? ORDER BY id ASC", (media_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def latest_key_row(conn, media_id: int, lba: int = KEY_LBA):
    return conn.execute(
        "SELECT * FROM trail_events WHERE media_id = ? AND kind = '迁写' AND lba = ? "
        "ORDER BY id DESC LIMIT 1",
        (media_id, lba),
    ).fetchone()


def inventory(conn, lba: int = KEY_LBA, media_id: int | None = None) -> dict:
    mid = resolve_media_id(conn, media_id)
    media = conn.execute("SELECT * FROM media WHERE id = ?", (mid,)).fetchone()
    rows = list_trail_all(conn, mid)
    key = latest_key_row(conn, mid, lba)
    mapping = map_of(conn, mid, lba)
    key_at = key["at"] if key is not None else None
    return {
        "media_id": mid,
        "media_name": media["name"],
        "lba": lba,
        "库内行数": len(rows),
        "关键行": dict(key) if key is not None else None,
        "映射": dict(mapping) if mapping is not None else None,
        "建议短窗": {
            "start": SHORT_FLOOR,
            "end": minus_second(key_at) if key_at else now_iso(),
        },
        "满窗": {"start": FULL_START, "end": FULL_END},
    }


# ── 听法判定（纯函数，两种口径各自钉账） ─────────────────────────────────

def judge_verdict(mode: str, *, window_kind: str, key_in_view: bool,
                  window_full: bool, visible_count: int, lib_count: int) -> dict:
    if mode == MODE_FULL:
        if window_full:
            if not key_in_view:
                return {
                    "code": "FULL_KEY_MISSING", "passed": False,
                    "conclusion": "全量必见口径：全量视图仍未见本题迁写关键行，迁迹完整性不得报通过，"
                                  "必须先扩窗或换全量视图并核到关键行",
                }
            if visible_count != lib_count:
                return {
                    "code": "FULL_DIFF", "passed": False,
                    "conclusion": f"全量必见口径：窗口行 {visible_count} 与库内行 {lib_count} 不一致，"
                                  "存在明确差异，不得报迁迹完整",
                }
            return {
                "code": "PASS_FULL", "passed": True,
                "conclusion": "全量必见口径：扩窗/全量视图已核到本题迁写关键行，窗内行数与库内全量一致，"
                              "迁迹完整通过；映射按已改口径（逻号指向新物理号）",
            }
        if not key_in_view:
            return {
                "code": "SHORT_KEY_MISSING", "passed": False,
                "conclusion": "全量必见口径：短窗截断，本题迁写关键行落在窗口之外，"
                              "不得报迁迹完整验收通过；必须先扩窗或换全量视图（映射虽已改，"
                              "也要能核到全量行或明确差异）",
            }
        return {
            "code": "SHORT_KEY_VISIBLE", "passed": False,
            "conclusion": "全量必见口径：短窗虽核到关键行，但窗口非全量；仍须扩窗核对库内全行后才可报完整",
        }
    if mode == MODE_WINDOW:
        if key_in_view:
            return {
                "code": "PASS_WINDOW", "passed": True,
                "conclusion": "窗口完整口径：导出窗口已核到本题迁写关键行（或题面约定的窗口内集合），"
                              "窗外缺行不得否决已完成迁写；映射按已改口径，不因窗外缺行打回",
            }
        return {
            "code": "WINDOW_KEY_MISSING", "passed": False,
            "conclusion": "窗口完整口径：窗口内也未核到本题迁写关键行，窗口证据不足，"
                          "不能凭窗外假设认定迁写完成",
        }
    raise HTTPException(400, f"未知听法：{mode}")


# ── 导出主流程 ──────────────────────────────────────────────────────────

def _within(row_at: str, start_dt: datetime | None, end_dt: datetime | None) -> bool:
    moment = parse_ts(row_at)
    if moment is None:
        return False
    if start_dt is not None and moment < start_dt:
        return False
    if end_dt is not None and moment > end_dt:
        return False
    return True


def record_dict(row) -> dict:
    data = dict(row)
    data["三格"] = json.loads(data.pop("cells_json") or "{}")
    data["明细"] = json.loads(data.pop("detail_json") or "{}")
    return data


def list_records(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM export_records ORDER BY id ASC").fetchall()
    return [record_dict(r) for r in rows]


def get_record(conn, code: str):
    row = conn.execute("SELECT * FROM export_records WHERE code = ?", (code,)).fetchone()
    return record_dict(row) if row is not None else None


def build_export(conn, *, code: str = "14", bag: str = "", media_id: int | None = None,
                 window_kind: str = "短窗", start: str | None = None, end: str | None = None,
                 since: str | None = None, lba: int = KEY_LBA, save: bool = True) -> dict:
    policy = get_policy(conn)
    mode = policy["mode"]  # 唯一听法来自持久策略，请求不得临时改听

    mid = resolve_media_id(conn, media_id)

    start_raw = start if start is not None else since
    start_s = normalize_bound(start_raw)
    end_s = normalize_bound(end)
    start_dt = parse_ts(start_s)
    end_dt = parse_ts(end_s)
    if start_dt is not None and end_dt is not None and start_dt > end_dt:
        # 失败回退：参数校验先于任何写入，本请求不产生 export_records 残行
        raise HTTPException(400, "导出窗口起止倒置，导出未写入（失败回退）")

    all_rows = list_trail_all(conn, mid)
    lib_count = len(all_rows)

    visible = [r for r in all_rows if _within(r["at"], start_dt, end_dt)]
    visible_ids = {r["id"] for r in visible}

    key = latest_key_row(conn, mid, lba)
    key_in_view = key is not None and key["id"] in visible_ids
    key_outside = key is not None and not key_in_view

    min_at = parse_ts(all_rows[0]["at"]) if all_rows else None
    max_at = parse_ts(all_rows[-1]["at"]) if all_rows else None
    covers_all = (
        start_dt is not None and end_dt is not None
        and min_at is not None and max_at is not None
        and start_dt <= min_at and end_dt >= max_at
    )
    window_full = window_kind in ("满窗", "全量") or (start_s is None and end_s is None) or covers_all
    full_key_visible = 1 if (window_full and key_in_view) else 0

    mapping = map_of(conn, mid, lba)
    map_phys = mapping["phys_no"] if mapping is not None else None
    map_from = key["from_phys"] if key is not None else None

    verdict = judge_verdict(
        mode,
        window_kind=window_kind,
        key_in_view=key_in_view,
        window_full=window_full,
        visible_count=len(visible),
        lib_count=lib_count,
    )

    window_rubbing = (
        f"窗起 {start_s or '无下界'}（原拓 {start_raw or '空'}）｜"
        f"窗止 {end_s or '无上界'}（原拓 {end or '空'}）｜种类 {window_kind}"
    )
    if key is not None:
        key_rubbing = (
            f"关键行#{key['id']} {key['kind']} 逻{key['lba']} "
            f"物{key['from_phys']}→物{key['to_phys']} @ {key['at']}"
        )
        if key_outside:
            last_cell = (
                f"是｜关键行时间戳 {key['at']} 落在窗口 [{start_s or '-∞'} ~ {end_s or '+∞'}] 之外"
            )
        else:
            last_cell = f"否｜关键行时间戳 {key['at']} 在窗口 [{start_s or '-∞'} ~ {end_s or '+∞'}] 之内"
    else:
        key_rubbing = f"未定位到逻{lba}的迁写关键行"
        last_cell = f"无｜库内未找到逻{lba}迁写关键行"

    cells = {
        CELL_VISIBLE: len(visible),
        CELL_LIB: lib_count,
        CELL_OUTSIDE: last_cell,
    }
    four = {
        CELL_LIB: lib_count,
        CELL_VISIBLE: len(visible),
        "映射物理号": map_phys,
        "验收结论": verdict["conclusion"],
    }

    now = now_iso()
    record_id = None
    if save:
        conn.execute(
            """
            INSERT INTO export_records (
              code, bag, media_id, mode, window_kind, window_start, window_end, window_rubbing,
              lib_count, visible_count, key_trail_id, key_lba, key_at, key_rubbing,
              key_in_window, key_outside, full_key_visible, map_lba, map_phys, map_from_phys,
              verdict_code, verdict, cells_json, paper_last_cell, detail_json, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(code) DO UPDATE SET
              bag=excluded.bag, media_id=excluded.media_id, mode=excluded.mode,
              window_kind=excluded.window_kind, window_start=excluded.window_start,
              window_end=excluded.window_end, window_rubbing=excluded.window_rubbing,
              lib_count=excluded.lib_count, visible_count=excluded.visible_count,
              key_trail_id=excluded.key_trail_id, key_lba=excluded.key_lba, key_at=excluded.key_at,
              key_rubbing=excluded.key_rubbing, key_in_window=excluded.key_in_window,
              key_outside=excluded.key_outside, full_key_visible=excluded.full_key_visible,
              map_lba=excluded.map_lba, map_phys=excluded.map_phys, map_from_phys=excluded.map_from_phys,
              verdict_code=excluded.verdict_code, verdict=excluded.verdict,
              cells_json=excluded.cells_json, paper_last_cell=excluded.paper_last_cell,
              detail_json=excluded.detail_json, updated_at=excluded.updated_at
            """,
            (
                code, bag, mid, mode, window_kind, start_s, end_s, window_rubbing,
                lib_count, len(visible), key["id"] if key else None, lba,
                key["at"] if key else None, key_rubbing,
                1 if key_in_view else 0, 1 if key_outside else 0, full_key_visible,
                lba, map_phys, map_from, verdict["code"], verdict["conclusion"],
                json.dumps(cells, ensure_ascii=False), last_cell,
                json.dumps({"visible_ids": sorted(visible_ids), "verdict_passed": verdict["passed"]},
                           ensure_ascii=False),
                now, now,
            ),
        )
        rec = get_record(conn, code)
        record_id = rec["id"] if rec else None

        # 核读投影：投影措辞必须与所听口径一致，不得与判定相反
        if mode == MODE_FULL:
            if verdict["code"] == "PASS_FULL":
                projection = (
                    f"全量必见·满窗可见{len(visible)}/{lib_count}行；{key_rubbing}→关键行可见，"
                    f"迁迹完整通过；映射逻{lba}→物{map_phys}（已改口径）"
                )
            else:
                projection = (
                    f"全量必见·窗口[{start_s or '无界'}~{end_s or '无界'}]可见{len(visible)}/{lib_count}行；"
                    f"{key_rubbing}→关键行{'在窗外' if key_outside else '未达全量'}，"
                    f"迁迹验收不闭环，须扩窗或换全量视图；映射逻{lba}→物{map_phys}（已改口径）"
                )
        else:
            projection = (
                f"窗口完整·窗口可见{len(visible)}/{lib_count}行；{key_rubbing}→"
                f"{'窗口核到关键行，窗外缺行不否决迁写' if verdict['passed'] else '窗口未核到关键行'}；"
                f"映射逻{lba}→物{map_phys}（按窗口口径）"
            )
        conn.execute(
            "INSERT INTO verify_proj(media_id, kind, ref_id, projection, at) VALUES (?,?,?,?,?)",
            (mid, "导出核读", record_id, projection, now),
        )

    return {
        "听法": mode,
        "标签": CARD_TAG,
        "code": code,
        "bag": bag,
        "window": {"kind": window_kind, "start": start_s, "end": end_s, "rubbing": window_rubbing},
        "库内行数": lib_count,
        "当前窗可见行数": len(visible),
        CELL_VISIBLE: len(visible),
        "关键行": dict(key) if key is not None else None,
        "关键行在窗内": bool(key_in_view),
        "关键行落在窗外": bool(key_outside),
        "满窗关键行可见": bool(full_key_visible),
        "关键行拓印": key_rubbing,
        "纸面末格": last_cell,
        "映射": dict(mapping) if mapping is not None else {"lba": lba, "phys_no": map_phys},
        "四格": four,
        "验收": {"code": verdict["code"], "结论": verdict["conclusion"], "通过": verdict["passed"]},
        "三格": cells,
        "记录": {"code": code, "id": record_id, "更新于": now} if save else None,
        "可见行": visible,
    }


def ensure_key_migration(conn, lba: int = KEY_LBA, payload: str = "本题关键行-逻10（页面造迁写）") -> dict:
    """导出页「①造逻10迁写」控件的后端动作。

    幂等：若逻 lba 已有对齐映射且最新迁写关键行的目标物理号与映射一致，
    直接回读既有关键行，不重复造行（避免同一次验收里关键行集合漂移）。
    否则把当前映射物理块标坏（已坏则跳过）并走真实写入触发迁写。
    """
    mid = media_one(conn)["id"]
    mapping = map_of(conn, mid, lba)
    key = latest_key_row(conn, mid, lba)
    if mapping is not None and key is not None and mapping["align"] == "对齐" \
            and mapping["phys_no"] == key["to_phys"]:
        return {"created": False, "media_id": mid, "关键行": dict(key), "映射": dict(mapping)}

    if mapping is not None:
        block = block_at(conn, mid, mapping["phys_no"])
        if block is not None and block["kind"] != "已坏":
            mark_bad(conn, mapping["phys_no"])
    view = write_lba(conn, lba, payload, cut=False)
    key = latest_key_row(conn, mid, lba)
    return {"created": True, "media_id": mid, "关键行": dict(key) if key is not None else None, "映射": view}

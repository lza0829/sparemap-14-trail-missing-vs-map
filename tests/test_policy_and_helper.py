"""听法策略切换演练 + 导出页「造逻10迁写」控件幂等对拍。

注意：本文件在主链路之后运行于同一会话库（逻10关键行已存在）。
策略切换用例在 finally 中把听法还原为交付口径 ``全量必见``，
保证整套对拍结束时系统仍只听一种。
"""
from __future__ import annotations

from urllib.parse import quote

from conftest import db_rows, db_scalar  # type: ignore

MODE_FULL = "全量必见"
MODE_WINDOW = "窗口完整"
FULL_START = "2000-01-01T00:00:00Z"
FULL_END = "2100-01-01T00:00:00Z"


def _post(client, route, body):
    return client.post("/api/" + quote(route, safe="/"), json=body)


def _get(client, route, params=None):
    return client.get("/api/" + quote(route, safe="/"), params=params)


def test_policy_row_is_single_and_switch_works_then_restores(client, db_path):
    r = _post(client, "导出/听法", {"mode": MODE_WINDOW})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == MODE_WINDOW
    # 听法是单行锁定表，切换不是新增第二种听法
    assert db_scalar(db_path, "SELECT COUNT(*) FROM export_policy") == 1
    assert db_rows(db_path, "SELECT mode FROM export_policy WHERE id=1")[0]["mode"] == MODE_WINDOW

    try:
        # 窗口完整口径下，满窗核到关键行即 PASS_WINDOW（即使库内还有别的行）
        r = _post(client, "导出/窗口", {
            "code": "政策演练-W", "window_kind": "满窗",
            "start": FULL_START, "end": FULL_END, "lba": 10,
        })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["听法"] == MODE_WINDOW
        assert body["验收"]["code"] == "PASS_WINDOW"
        assert body["验收"]["通过"] is True

        # 非法听法被拒，且不产生第三种口径
        bad = _post(client, "导出/听法", {"mode": "随便听一种"})
        assert bad.status_code == 400
    finally:
        _post(client, "导出/听法", {"mode": MODE_FULL})

    pol = _get(client, "导出/听法").json()
    assert pol["mode"] == MODE_FULL


def test_make_key_control_is_idempotent(client, db_path):
    n_before = db_scalar(
        db_path,
        "SELECT COUNT(*) FROM trail_events WHERE media_id=1 AND kind='迁写' AND lba=10",
    )
    r1 = _post(client, "导出/造关键迁写", {"lba": 10})
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    r2 = _post(client, "导出/造关键迁写", {"lba": 10})
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    n_after = db_scalar(
        db_path,
        "SELECT COUNT(*) FROM trail_events WHERE media_id=1 AND kind='迁写' AND lba=10",
    )
    assert b1["created"] is False and b2["created"] is False
    assert b1["关键行"]["to_phys"] == 13
    assert n_before == n_after >= 1

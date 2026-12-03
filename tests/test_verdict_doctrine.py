"""听法判定纯函数对拍：两种听法各钉死自己的账，禁止错账。

本题交付系统锁定 ``全量必见`` 一种口径；但判定引擎必须能表达另一种
``窗口完整`` 口径，以便对拍证明：
- 全量必见：短窗把关键行截在窗外时，绝不报完整，必须扩窗/全量；
- 窗口完整：窗口内核到关键行时，窗外缺行不得否决已完成迁写、不得打回映射。
"""
from __future__ import annotations

import pytest

from app.services.export_audit import (
    MODE_FULL,
    MODE_WINDOW,
    judge_verdict,
)


def test_full_doctrine_short_window_key_out_is_not_complete():
    v = judge_verdict(
        MODE_FULL,
        window_kind="短窗",
        key_in_view=False,
        window_full=False,
        visible_count=3,
        lib_count=5,
    )
    assert v["code"] == "SHORT_KEY_MISSING"
    assert v["passed"] is False
    assert "扩窗" in v["conclusion"] or "全量" in v["conclusion"]
    # 红线：关键行看不见时，结论里不得出现“完整通过”
    assert "完整通过" not in v["conclusion"]


def test_full_doctrine_full_window_key_visible_and_counts_match_passes():
    v = judge_verdict(
        MODE_FULL,
        window_kind="满窗",
        key_in_view=True,
        window_full=True,
        visible_count=5,
        lib_count=5,
    )
    assert v["code"] == "PASS_FULL"
    assert v["passed"] is True
    assert "完整通过" in v["conclusion"]


def test_full_doctrine_full_view_still_missing_key_fails():
    v = judge_verdict(
        MODE_FULL,
        window_kind="满窗",
        key_in_view=False,
        window_full=True,
        visible_count=5,
        lib_count=5,
    )
    assert v["code"] == "FULL_KEY_MISSING"
    assert v["passed"] is False


def test_full_doctrine_short_window_happens_to_show_key_still_needs_full():
    v = judge_verdict(
        MODE_FULL,
        window_kind="短窗",
        key_in_view=True,
        window_full=False,
        visible_count=2,
        lib_count=5,
    )
    assert v["passed"] is False
    assert v["code"] == "SHORT_KEY_VISIBLE"


def test_window_doctrine_key_in_window_passes_despite_outside_rows():
    v = judge_verdict(
        MODE_WINDOW,
        window_kind="短窗",
        key_in_view=True,
        window_full=False,
        visible_count=1,
        lib_count=9,
    )
    assert v["code"] == "PASS_WINDOW"
    assert v["passed"] is True
    # 窗口口径下映射按已改口径，不得因窗外缺行打回
    assert "映射" in v["conclusion"]


def test_window_doctrine_key_out_fails_window_claim():
    v = judge_verdict(
        MODE_WINDOW,
        window_kind="短窗",
        key_in_view=False,
        window_full=False,
        visible_count=3,
        lib_count=9,
    )
    assert v["code"] == "WINDOW_KEY_MISSING"
    assert v["passed"] is False


@pytest.mark.parametrize("mode", [MODE_FULL, MODE_WINDOW])
def test_no_doctrine_allows_the_redline_combo(mode):
    """任何听法下，关键行不可见都不允许产出“完整通过”。"""
    v = judge_verdict(
        mode,
        window_kind="短窗",
        key_in_view=False,
        window_full=False,
        visible_count=2,
        lib_count=8,
    )
    assert v["passed"] is False
    assert "完整通过" not in v["conclusion"]

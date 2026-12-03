"""前端控件对拍（静态契约层）。

题面要求「缺导出或扩窗控件对拍先红」：导出页必须具备可被对拍定位的
导出控件、收短窗控件、扩窗控件，以及四格与记14三格的稳定锚点。
红基线见 ``验收/证据/对拍-red-控件契约.log``（Export.jsx 落地前 3 用例为红）。

运行时控件点击对拍由 ``scripts/ui_duichang.mjs`` 执行：它加载
``frontend/dist`` 生产构建包到 jsdom 真实 DOM，用真实 click 驱动全部控件，
并对拍真实 uvicorn（``scripts/run_ui_duichang.sh`` 一键起副本库后端）。
本极简镜像缺少 Playwright/Chromium 系统库（libatomic/nss/gtk 等），
故未走原生浏览器；jsdom 层跑的是同一生产包与同一套 React 事件链路，
结果见 ``验收/证据/ui-duichang-result.json``（77/77）。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "Export.jsx"
APP = ROOT / "frontend" / "src" / "App.jsx"


def test_export_page_file_exists():
    assert PAGE.exists(), "缺少导出页 frontend/src/pages/Export.jsx（导出/扩窗控件缺失，对拍应先红）"


def test_export_controls_have_stable_anchors():
    page = PAGE.read_text(encoding="utf-8")
    required_testids = [
        "policy-badge",          # 所听口径同屏
        "export-make-key",       # 页序第一步：造逻10迁写
        "export-window-start",   # 短窗起止输入
        "export-window-end",
        "export-short-btn",      # 收短窗口（关键行出窗）
        "export-widen-btn",      # 扩窗至满窗14甲
        "export-run-btn",        # 导出记14
        "export-jia-btn",        # 满窗14甲对照导出
        "cell-visible-count",    # 格一：短窗可见行数
        "cell-lib-count",        # 格二：库内行数
        "cell-map-phys",         # 格三/四格：映射物理号
        "cell-verdict",          # 四格：验收结论
        "record14-cells",        # 导出记14三格
        "sidecard-read",         # 副卡迁迹旁读
        "io-new-number",         # 按新号读写
        "verify-projection",     # 核读投影
    ]
    missing = [t for t in required_testids if f'data-testid="{t}"' not in page]
    assert not missing, f"导出页缺少控件/格锚点: {missing}"

    for label in ("迁迹短窗导出", "扩窗", "导出", "满窗14甲", "导出记14"):
        assert label in page, f"导出页缺少题面字样: {label}"


def test_route_and_nav_registered():
    app = APP.read_text(encoding="utf-8")
    assert 'import Export from "./pages/Export"' in app
    assert 'path="/export"' in app
    assert "迁迹导出" in app

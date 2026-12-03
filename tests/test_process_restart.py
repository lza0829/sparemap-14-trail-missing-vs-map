"""进程重开对拍：uvicorn 子进程用独立 SQLite 跑完整短窗场景，
杀掉进程后用同一库文件拉起第二个进程，导出记14仍可读、听法仍为全量必见。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit, urlunsplit
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
FMT = "%Y-%m-%dT%H:%M:%SZ"
PORT = 12741


def _quote_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/"), parts.query, parts.fragment))


def _http(method: str, url: str, body=None, timeout: int = 15):
    url = _quote_url(url)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def _wait_health(port: int, log: Path, timeout_s: int = 45):
    deadline = time.time() + timeout_s
    last = ""
    while time.time() < deadline:
        try:
            status, body = _http("GET", f"http://127.0.0.1:{port}/api/健康", timeout=3)
            if status == 200 and body.get("状态") == "正常":
                return
        except Exception as e:  # noqa: BLE001
            last = repr(e)
        time.sleep(0.5)
    raise AssertionError(f"uvicorn 未就绪: {last}\n{log.read_text(errors='replace')[-3000:]}")


def _spawn(db: Path, log: Path):
    env = {**os.environ, "SPAREMAP_DB": str(db)}
    log_f = open(log, "wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BACKEND_DIR), env=env, stdout=log_f, stderr=subprocess.STDOUT,
    )
    return proc, log_f


def test_export_record14_survives_process_restart(tmp_path):
    db = tmp_path / "restart.db"
    log1 = tmp_path / "uvicorn1.log"
    log2 = tmp_path / "uvicorn2.log"
    proc, log_f = _spawn(db, log1)
    log_f.close()
    try:
        _wait_health(PORT, log1)

        status, _ = _http("POST", f"http://127.0.0.1:{PORT}/api/坏块/标记", {"phys_no": 10})
        assert status == 200
        status, write = _http("POST", f"http://127.0.0.1:{PORT}/api/读写/写入",
                              {"lba": 10, "payload": "重启关键行-逻10"})
        assert status == 200 and write["phys_no"] == 13, write

        status, inv = _http("GET", f"http://127.0.0.1:{PORT}/api/导出/盘点?lba=10")
        assert status == 200
        key_at = inv["关键行"]["at"]
        end = (datetime.strptime(key_at, FMT).replace(tzinfo=timezone.utc)
               - timedelta(seconds=1)).strftime(FMT)

        status, exp = _http("POST", f"http://127.0.0.1:{PORT}/api/导出/窗口", {
            "code": "14", "window_kind": "短窗",
            "start": "2026-12-01T00:00:00Z", "end": end, "lba": 10,
        })
        assert status == 200, exp
        assert exp["验收"]["code"] == "SHORT_KEY_MISSING"

        status, rec = _http("GET", f"http://127.0.0.1:{PORT}/api/导出/记录/14")
        assert status == 200
        cells_first = rec["三格"]
        assert cells_first["短窗可见行数"] > 0
        assert cells_first["库内行数"] >= 2
        assert cells_first["关键行是否落在窗外"].startswith("是")
        assert rec["mode"] == "全量必见"

        # ── 杀掉进程，用同一库文件重拉 ──
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)

    proc2, log_f2 = _spawn(db, log2)
    log_f2.close()
    try:
        _wait_health(PORT, log2)
        status, rec2 = _http("GET", f"http://127.0.0.1:{PORT}/api/导出/记录/14")
        assert status == 200, rec2
        assert rec2["code"] == "14"
        assert rec2["mode"] == "全量必见"
        assert rec2["verdict_code"] == "SHORT_KEY_MISSING"
        assert rec2["三格"] == cells_first  # 三格原样可读
        status, pol = _http("GET", f"http://127.0.0.1:{PORT}/api/导出/听法")
        assert status == 200 and pol["mode"] == "全量必见"
    finally:
        proc2.terminate()
        try:
            proc2.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc2.kill()
            proc2.wait(timeout=10)

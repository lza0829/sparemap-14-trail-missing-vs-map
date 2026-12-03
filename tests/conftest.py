"""迁迹短窗导出 · 对拍套件公共夹具。

关键约定：
- 每个 pytest 会话使用独立临时 SQLite（SPAREMAP_DB 在导入 app 之前设定），
  绝不污染 /workspace/data/sparemap.db 这份纸面验收库。
- 对拍双侧：HTTP 契约（TestClient / 子进程 uvicorn）+ 直接只读 SQLite 计数。
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

_TMP_DIR = Path(tempfile.mkdtemp(prefix="sparemap-duichang-"))
os.environ.setdefault("SPAREMAP_DB", str(_TMP_DIR / "pytest.db"))

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
ROOT_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def db_path() -> Path:
    return Path(os.environ["SPAREMAP_DB"])


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as c:
        yield c


def db_scalar(db_path: Path, sql: str, args: tuple = ()):
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(sql, args).fetchone()[0]
    finally:
        conn.close()


def db_rows(db_path: Path, sql: str, args: tuple = ()):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()

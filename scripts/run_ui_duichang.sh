#!/usr/bin/env bash
# 迁迹短窗导出 · UI 控件对拍一键复跑（jsdom + 生产构建包 + 真实 uvicorn）。
#
# 做三件事：
#   1. 把验收正库 /workspace/data/sparemap.db 在线备份到临时副本（绝不污染正库）；
#   2. 在 127.0.0.1:${PORT:-12744} 起一个使用副本库的 uvicorn；
#   3. 运行 scripts/ui_duichang.mjs（77 项控件/格/网络断言），结束后杀掉后端。
#
# 前置：frontend 已 npm run build（dist/assets/index-*.js 存在）；
#       frontend/node_modules 下有 jsdom（本环境用
#       `npm install --no-save jsdom --cache /tmp/npm-cache-node` 安装）；
#       /workspace/.venv 存在（含 fastapi/uvicorn）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-12744}"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="python3"
FIXDIR="$(mktemp -d /tmp/ui-duichang-run-XXXX)"
FIXDB="$FIXDIR/sparemap.db"
SERVER_LOG="$ROOT/验收/证据/uvicorn-ui-wrapper.log"

cleanup() {
  if [ -n "${SRV_PID:-}" ] && kill -0 "$SRV_PID" 2>/dev/null; then
    kill "$SRV_PID" 2>/dev/null || true
    wait "$SRV_PID" 2>/dev/null || true
  fi
  rm -rf "$FIXDIR"
}
trap cleanup EXIT

echo "[ui-duichang] 备份验收正库 -> $FIXDB"
"$PY" - "$ROOT/data/sparemap.db" "$FIXDB" <<'EOF'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1]); dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
EOF

echo "[ui-duichang] 启动副本后端 127.0.0.1:$PORT（日志 $SERVER_LOG）"
(
  cd "$ROOT/backend"
  SPAREMAP_DB="$FIXDB" PYTHONPATH="$ROOT/backend" \
    exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" \
    > "$SERVER_LOG" 2>&1
) &
SRV_PID=$!

echo "[ui-duichang] 等待后端健康"
"$PY" - "$PORT" <<'EOF'
import sys, time, urllib.request, urllib.parse
port = sys.argv[1]
url = f"http://127.0.0.1:{port}/api/" + urllib.parse.quote("导出/听法", safe="/")
for _ in range(60):
    try:
        urllib.request.urlopen(url, timeout=2).read()
        print("backend ready")
        break
    except Exception:
        time.sleep(0.5)
else:
    raise SystemExit("后端 30s 内未就绪，见 " + "验收/证据/uvicorn-ui-wrapper.log")
EOF

echo "[ui-duichang] 运行控件对拍"
node "$ROOT/scripts/ui_duichang.mjs" --base-url "http://127.0.0.1:$PORT"

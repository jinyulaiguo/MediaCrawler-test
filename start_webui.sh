#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -d "webui/node_modules" ]; then
  echo "首次运行，正在安装前端依赖..."
  if command -v pnpm >/dev/null 2>&1; then
    pnpm --dir webui install
  else
    npm --prefix webui install --maxsockets 3
  fi
fi

cleanup() {
  if [ -n "${API_PID:-}" ] && kill -0 "$API_PID" 2>/dev/null; then
    kill "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "启动后端 API: http://127.0.0.1:8080"
uv run uvicorn api.main:app --host 127.0.0.1 --port 8080 --reload &
API_PID=$!

echo "启动前端页面: http://localhost:5173 (按 Ctrl+C 同时停止前后端)"
if command -v pnpm >/dev/null 2>&1; then
  pnpm --dir webui run dev
else
  npm --prefix webui run dev
fi

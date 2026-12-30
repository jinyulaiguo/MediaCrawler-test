#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

API_PORT=8080
WEB_PORT=5173

for cmd in uv curl lsof; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "缺少必要依赖: $cmd，请先安装后再运行。"
    exit 1
  fi
done

if command -v pnpm >/dev/null 2>&1; then
  PKG_MGR="pnpm"
elif command -v npm >/dev/null 2>&1; then
  PKG_MGR="npm"
else
  echo "缺少前端包管理器 (pnpm 或 npm)，请先安装后再运行。"
  exit 1
fi

free_port() {
  local port="$1"
  local pids
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [ -z "$pids" ]; then
    return 0
  fi

  echo "检测到端口 $port 已被占用 (PID: $pids)，正在停止旧进程..."
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true

  for _ in $(seq 1 15); do
    if [ -z "$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)" ]; then
      return 0
    fi
    sleep 0.2
  done

  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$pids" ]; then
    echo "端口 $port 未在 3s 内释放，强制结束旧进程 (PID: $pids)..."
    # shellcheck disable=SC2086
    kill -9 $pids 2>/dev/null || true
    sleep 0.3
  fi
}

free_port "$WEB_PORT"
free_port "$API_PORT"

if [ ! -d "webui/node_modules" ]; then
  echo "首次运行，正在使用 $PKG_MGR 安装前端依赖..."
  if [ "$PKG_MGR" = "pnpm" ]; then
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

echo "启动后端 API: http://127.0.0.1:$API_PORT"
uv run uvicorn api.main:app --host 127.0.0.1 --port "$API_PORT" --reload --reload-dir api --reload-dir analytics &
API_PID=$!

echo "等待后端健康检查就绪..."
ready=0
for _ in $(seq 1 40); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "后端进程异常退出，请检查控制台日志。"
    exit 1
  fi
  if curl -sf "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.5
done

if [ "$ready" -ne 1 ]; then
  echo "后端在 20s 内未就绪，已中止启动。"
  exit 1
fi

echo "后端已就绪，启动前端页面: http://localhost:$WEB_PORT (按 Ctrl+C 同时停止前后端)"
if [ "$PKG_MGR" = "pnpm" ]; then
  pnpm --dir webui run dev -- --port "$WEB_PORT" --strictPort
else
  npm --prefix webui run dev -- --port "$WEB_PORT" --strictPort
fi

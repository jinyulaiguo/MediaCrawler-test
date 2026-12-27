#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ $# -eq 0 ]; then
  echo "用法: $0 \"关键词1,关键词2\" [额外参数...]"
  echo "示例: $0 \"AI工作流\" --max-notes 5"
  exit 1
fi

KEYWORDS="$1"
shift

exec uv run python run_xhs_ego_agent.py --keywords "$KEYWORDS" "$@"

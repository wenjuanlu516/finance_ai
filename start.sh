#!/usr/bin/env bash
# ============================================================
# Finance Judge — 服务启动脚本
# 固定使用项目 .venv/bin/python -m uvicorn，避免污染系统 Python
# ============================================================
set -euo pipefail

# ---------- 路径：基于脚本位置，允许从任意目录调用 ----------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR"
VENV_DIR="$PROJECT_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

RED="\033[31m"; GREEN="\033[32m"; YELLOW="\033[33m"; BLUE="\033[36m"; RESET="\033[0m"

log_info() { echo -e "${BLUE}▶${RESET} $*"; }
log_ok()   { echo -e "${GREEN}✔${RESET} $*"; }
log_warn() { echo -e "${YELLOW}!${RESET} $*"; }
log_err()  { echo -e "${RED}✖${RESET} $*" >&2; }

# ---------- 参数解析 ----------
MODE="dev"          # dev | prod
HOST="0.0.0.0"
PORT="8000"
WORKERS="1"

for arg in "$@"; do
  case "$arg" in
    --dev)         MODE="dev" ;;
    --prod)        MODE="prod" ;;
    --mock)        export JUDGE_MOCK=1 ;;
    --live)        unset JUDGE_MOCK ;;
    --port=*)      PORT="${arg#*=}" ;;
    --host=*)      HOST="${arg#*=}" ;;
    --workers=*)   WORKERS="${arg#*=}" ;;
    -h|--help)
      echo "Usage: $0 [options]"
      echo "  --dev          开发模式（MockJudge + reload，默认）"
      echo "  --prod         生产模式（真实 LLM + workers）"
      echo "  --mock         强制使用 MockJudge（离线联调）"
      echo "  --live         强制使用真实 LLM Judge"
      echo "  --host=ADDR    监听地址，默认 0.0.0.0"
      echo "  --port=NUM     监听端口，默认 8000"
      echo "  --workers=N    生产模式 worker 数，默认 2"
      exit 0
      ;;
  esac
done

# ---------- 环境校验 ----------
if [ ! -x "$VENV_PY" ]; then
  log_err ".venv 不存在或不可执行：$VENV_PY"
  echo "  请先执行：${YELLOW}bash setup.sh${RESET} 或 ${YELLOW}make setup${RESET}"
  exit 1
fi

# 确认真的在 venv 中
IN_VENV=$("$VENV_PY" -c 'import sys; print(1 if (hasattr(sys,"base_prefix") and sys.base_prefix!=sys.prefix) else 0)')
if [ "$IN_VENV" != "1" ]; then
  log_err "解释器未进入 venv：$($VENV_PY --version)"
  exit 1
fi
log_ok "虚拟环境校验通过：$($VENV_PY -c 'import sys; print(sys.executable)')"

# 加载 .env（若存在）
ENV_FILE="$PROJECT_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  log_info "已加载 $ENV_FILE"
else
  log_warn "未找到 .env，将依赖现有环境变量"
fi

# ---------- 按模式推导参数 ----------
RELOAD_FLAG="--reload"
WORKERS_FLAG=""
EXTRA_ENV=""

if [ "$MODE" = "dev" ]; then
  # 开发模式：MockJudge + reload + 单 worker
  if [ -z "${JUDGE_MOCK:-}" ]; then
    export JUDGE_MOCK=1
  fi
  EXTRA_ENV="（MockJudge + reload）"
  WORKERS=1
else
  # 生产模式：禁用 reload，多 worker
  RELOAD_FLAG=""
  WORKERS_FLAG="--workers ${WORKERS}"
  EXTRA_ENV="（真实 LLM Judge · workers=$WORKERS）"
fi

# ---------- 启动 ----------
echo ""
echo "╔════════════════════════════════════════════════════╗"
echo "║  Finance Judge                                     ║"
echo "║  Mode   : ${MODE}${EXTRA_ENV}                        ║"
echo "║  Listen : http://${HOST}:${PORT}                     ║"
echo "║  Health : http://${HOST}:${PORT}/health              ║"
echo "╚════════════════════════════════════════════════════╝"
echo ""

# 固定使用 .venv/bin/python -m uvicorn，避免 PATH 错乱
exec "$VENV_PY" -m uvicorn app.main:app \
  --host "$HOST" \
  --port "$PORT" \
  $RELOAD_FLAG \
  $WORKERS_FLAG \
  --app-dir "$PROJECT_DIR" \
  --log-level info

#!/usr/bin/env bash
# ============================================================
# Finance Judge MVP — 一键初始化脚本
# ============================================================
# 功能：
#   1. 检测 Python 版本
#   2. 创建虚拟环境 .venv
#   3. 安装依赖
#   4. 生成 .env（从 .env.example）
#   5. 打印后续步骤
#
# 用法：
#   bash setup.sh        # 完整初始化
#   bash setup.sh --venv # 仅创建虚拟环境
#   bash setup.sh --force # 强制重建虚拟环境
# ============================================================
set -euo pipefail

RED="\033[31m"
GREEN="\033[32m"
YELLOW="\033[33m"
BLUE="\033[36m"
BOLD="\033[1m"
RESET="\033[0m"

VENV_DIR=".venv"
# 优先探测 uv 安装的 Python 3.12（本机路径），再回退到 PATH 中的 python3.12
UV_PY312="$HOME/.local/share/uv/python/cpython-3.12.13-macos-x86_64-none/bin/python3.12"
PYTHON_CMDS=("$UV_PY312" "python3.12" "python3.11" "python3.10" "python3")

# ---------- 工具函数 ----------
log_info()  { echo -e "${BLUE}▶${RESET} $*"; }
log_ok()    { echo -e "${GREEN}✔${RESET} $*"; }
log_warn()  { echo -e "${YELLOW}!${RESET} $*"; }
log_err()   { echo -e "${RED}✖${RESET} $*" >&2; }

banner() {
  echo ""
  echo "╔══════════════════════════════════════════════════════╗"
  echo "║  ${BOLD}Finance Judge MVP — 项目脚手架${RESET}                       ║"
  echo "║  金融领域智能答案评分器（LLM-as-Judge）              ║"
  echo "╚══════════════════════════════════════════════════════╝"
  echo ""
}

detect_python() {
  for cmd in "${PYTHON_CMDS[@]}"; do
    if command -v "$cmd" &>/dev/null; then
      # 版本 >= 3.10
      local ver
      ver=$("$cmd" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
      local major minor
      IFS=. read -r major minor <<<"$ver"
      if [ "$major" -eq 3 ] && [ "$minor" -ge 10 ]; then
        echo "$cmd"
        return 0
      fi
    fi
  done
  return 1
}

# ---------- 参数解析 ----------
ONLY_VENV=false
FORCE=false
for arg in "$@"; do
  case "$arg" in
    --venv)   ONLY_VENV=true  ;;
    --force)  FORCE=true      ;;
    -h|--help)
      echo "Usage: $0 [--venv] [--force]"
      echo "  --venv   仅创建虚拟环境"
      echo "  --force  强制重建虚拟环境（删除原有）"
      exit 0
      ;;
  esac
done

# ---------- 主流程 ----------
main() {
  banner

  # 1. 检测 Python
  log_info "检测 Python 环境（要求 >= 3.10）..."
  PYTHON_BIN=$(detect_python) || {
    log_err "未找到可用的 Python 3.10+，请先安装 Python 3.10 或更高版本。"
    exit 1
  }
  PY_VER=$("$PYTHON_BIN" --version 2>&1)
  log_ok "已找到 $PY_VER ($PYTHON_BIN)"

  # 2. 创建虚拟环境
  if [ -d "$VENV_DIR" ]; then
    if [ "$FORCE" = true ]; then
      log_warn "已存在 $VENV_DIR，--force 模式下将删除重建..."
      rm -rf "$VENV_DIR"
    else
      log_warn "已存在 $VENV_DIR，跳过创建（如需重建请加 --force）"
    fi
  fi

  if [ ! -d "$VENV_DIR" ]; then
    log_info "创建虚拟环境 $VENV_DIR ..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
    log_ok "虚拟环境创建完成"
  fi

  VENV_PY="$VENV_DIR/bin/python"
  VENV_PIP="$VENV_DIR/bin/pip"

  if [ "$ONLY_VENV" = true ]; then
    echo ""
    log_ok "虚拟环境已就绪！激活方式："
    echo -e "  ${YELLOW}source $VENV_DIR/bin/activate${RESET}"
    exit 0
  fi

  # 3. 安装依赖
  log_info "升级 pip ..."
  "$VENV_PIP" install --quiet --upgrade pip

  log_info "安装项目依赖（requirements.txt）..."
  "$VENV_PIP" install --quiet -r requirements.txt

  log_info "安装开发辅助（python-dotenv、pytest、ruff）..."
  "$VENV_PIP" install --quiet python-dotenv pytest ruff mypy
  log_ok "全部依赖安装完成"

  # 4. 生成 .env
  if [ ! -f ".env" ]; then
    cp .env.example .env
    log_ok "已创建 .env（从 .env.example 复制）"
  else
    log_warn ".env 已存在，保留现有配置"
  fi

  # 5. 确保辅助目录
  mkdir -p logs data config
  log_ok "辅助目录就绪（logs/ data/ config/）"

  # 6. 快速自检
  echo ""
  log_info "快速自检（导入测试）..."
  if "$VENV_PY" -c "from app.main import app; print('FastAPI 导入 OK')" >/dev/null; then
    log_ok "代码导入正常"
  else
    log_warn "导入测试失败，请检查是否缺少依赖"
  fi

  # ---------- 总结 ----------
  echo ""
  echo "╔══════════════════════════════════════════════════════╗"
  echo "║  ${GREEN}${BOLD}初始化完成！${RESET}                                         ║"
  echo "╠══════════════════════════════════════════════════════╣"
  echo "║  激活虚拟环境：                                       ║"
  echo "║    ${YELLOW}source .venv/bin/activate${RESET}                        ║"
  echo "║                                                      ║"
  echo "║  建议后续步骤：                                       ║"
  echo "║  1. ${BLUE}编辑 .env${RESET}，填入真实的 OPENAI_API_KEY         ║"
  echo "║  2. ${BLUE}运行冒烟测试${RESET}：${YELLOW}make test${RESET} 或 bash tests/smoke_test.sh ║"
  echo "║  3. ${BLUE}启动开发服务${RESET}：${YELLOW}make dev${RESET}（MockJudge，离线）     ║"
  echo "║     或 ${YELLOW}make start${RESET}（真实 LLM）                       ║"
  echo "║  4. ${BLUE}查看全部命令${RESET}：${YELLOW}make help${RESET}                        ║"
  echo "╚══════════════════════════════════════════════════════╝"
}

main "$@"

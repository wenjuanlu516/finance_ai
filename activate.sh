#!/usr/bin/env bash
# ============================================================
# 便捷激活脚本：source activate.sh
# 直接执行会提示用 source 方式，避免子进程激活无效
# ============================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
ACTIVATE_SCRIPT="$VENV_DIR/bin/activate"

if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
  echo "ℹ  此脚本必须通过 source 方式执行，才能在当前 shell 中激活虚拟环境："
  echo ""
  echo "   ${YELLOW:-}source ${BASH_SOURCE[0]}${RESET:-}"
  echo "   或者"
  echo "   ${YELLOW:-}. ${BASH_SOURCE[0]}${RESET:-}"
  echo ""
  exit 1
fi

if [ ! -f "$ACTIVATE_SCRIPT" ]; then
  echo "[activate] 未找到 $ACTIVATE_SCRIPT，请先创建虚拟环境："
  echo "         bash setup.sh   或   make venv"
  return 1 2>/dev/null || exit 1
fi

# shellcheck disable=SC1090
source "$ACTIVATE_SCRIPT"

# 激活后给出环境信息
echo "✔ 已激活 Finance Judge 虚拟环境"
echo "  VIRTUAL_ENV = $VIRTUAL_ENV"
echo "  Python      = $(python3 --version) @ $(which python3)"
echo "  pip         = $(which pip)"
echo ""
echo "  可用命令："
echo "    python3 tests/smoke_test.py   冒烟测试"
echo "    uvicorn app.main:app --reload 启动服务"
echo "    deactivate                    退出虚拟环境"

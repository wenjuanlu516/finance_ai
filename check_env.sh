#!/usr/bin/env bash
# ============================================================
# 环境校验脚本：检查 venv、依赖、.env、关键导入
# ============================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR"
VENV_DIR="$PROJECT_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

PASS=0
FAIL=0

pass() { echo "  ✔ $*"; PASS=$((PASS+1)); }
fail() { echo "  ✖ $*"; FAIL=$((FAIL+1)); }
section() { echo ""; echo "▶ $*"; }

echo "═══════════════════════════════════════════"
echo " Finance Judge — Environment Health Check "
echo "═══════════════════════════════════════════"

# ---------- 1. 虚拟环境 ----------
section "1. 虚拟环境"
if [ -d "$VENV_DIR" ]; then
  pass ".venv 目录存在"
else
  fail ".venv 目录缺失，请运行 bash setup.sh"
fi

if [ -x "$VENV_PY" ]; then
  V=$("$VENV_PY" --version 2>&1)
  IN_VENV=$("$VENV_PY" -c 'import sys; print(1 if (hasattr(sys,"base_prefix") and sys.base_prefix!=sys.prefix) else 0)')
  pass ".venv/bin/python 可执行：$V"
  if [ "$IN_VENV" = "1" ]; then
    pass "解释器处于虚拟环境（base_prefix != prefix）"
  else
    fail "解释器未进入虚拟环境"
  fi
else
  fail ".venv/bin/python 不存在或不可执行"
fi

# ---------- 2. 依赖导入 ----------
section "2. 核心依赖"
if [ -x "$VENV_PY" ]; then
  "$VENV_PY" -c "import fastapi" 2>/dev/null && pass "fastapi 导入正常" || fail "fastapi 缺失"
  "$VENV_PY" -c "import uvicorn" 2>/dev/null && pass "uvicorn 导入正常" || fail "uvicorn 缺失"
  "$VENV_PY" -c "import yaml"    2>/dev/null && pass "PyYAML 导入正常"  || fail "PyYAML 缺失"
  "$VENV_PY" -c "import pydantic" 2>/dev/null && pass "pydantic 导入正常" || fail "pydantic 缺失"
  "$VENV_PY" -c "import openai"  2>/dev/null && pass "openai 导入正常"  || fail "openai 缺失"
  "$VENV_PY" -c "import httpx"   2>/dev/null && pass "httpx 导入正常"   || fail "httpx 缺失"
  "$VENV_PY" -c "from dotenv import load_dotenv" 2>/dev/null && pass "python-dotenv 导入正常" || fail "python-dotenv 缺失（pip install python-dotenv）"
else
  fail "跳过依赖检查：无可用 venv Python"
fi

# ---------- 3. 应用模块 ----------
section "3. 应用模块"
if [ -x "$VENV_PY" ]; then
  if "$VENV_PY" -c "from app.main import app" 2>/dev/null; then
    pass "app.main (FastAPI) 导入正常"
  else
    fail "app.main 导入失败（可能缺少依赖或路径问题）"
  fi
  "$VENV_PY" -c "from app import models, rubric, rules, judge, scorer, gateway" 2>/dev/null \
    && pass "全部子模块（models/rubric/rules/judge/scorer/gateway）导入正常" \
    || fail "子模块导入失败"
fi

# ---------- 4. Rubric ----------
section "4. Rubric 量规"
RUBRIC_1="$PROJECT_DIR/rubric/finance_rubric_v1.0.yaml"
RUBRIC_ENV=$("$VENV_PY" -c 'from app.config import RUBRIC_PATH; print(RUBRIC_PATH)' 2>/dev/null || echo "")
[ -f "$RUBRIC_1" ] && pass "量规文件存在：rubric/finance_rubric_v1.0.yaml" || fail "默认量规缺失"
if [ -n "$RUBRIC_ENV" ] && [ -f "$RUBRIC_ENV" ]; then
  pass "config 解析的量规路径有效：$RUBRIC_ENV"
else
  fail "config 解析的量规路径无效：${RUBRIC_ENV:-未获取}"
fi

# ---------- 5. 环境变量 / .env ----------
section "5. .env 配置"
ENV_FILE="$PROJECT_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  pass ".env 文件存在"
  # 通过 venv Python + dotenv 显式加载 .env 后再读（否则子进程继承不到）
  KEY=$("$VENV_PY" -c '
from dotenv import load_dotenv
import os
load_dotenv("'"$ENV_FILE"'")
print(os.environ.get("OPENAI_API_KEY",""))
' 2>/dev/null || echo "")
  MOCK=$("$VENV_PY" -c '
from dotenv import load_dotenv
import os
load_dotenv("'"$ENV_FILE"'")
print(os.environ.get("JUDGE_MOCK",""))
' 2>/dev/null || echo "")
  if [ -n "$MOCK" ] && [ "$MOCK" = "1" ]; then
    pass "JUDGE_MOCK=1：离线联调模式（无需真实 Key）"
  elif [ -n "$KEY" ] && [[ "$KEY" != sk-xxxx* ]]; then
    pass "OPENAI_API_KEY 已配置（非占位符）"
  else
    fail "OPENAI_API_KEY 缺失或为占位符，且 JUDGE_MOCK 未启用"
  fi
else
  fail ".env 文件缺失，建议：cp .env.example .env"
fi

# ---------- 6. 辅助目录 ----------
section "6. 辅助目录"
[ -d "$PROJECT_DIR/logs" ]   && pass "logs/ 目录存在"   || fail "logs/ 目录缺失"
[ -d "$PROJECT_DIR/data" ]   && pass "data/ 目录存在"   || fail "data/ 目录缺失"
[ -d "$PROJECT_DIR/config" ] && pass "config/ 目录存在" || fail "config/ 目录缺失"

# ---------- 总结 ----------
echo ""
echo "═══════════════════════════════════════════"
echo " 结果：✔ $PASS 通过  ·  ✖ $FAIL 未通过 "
echo "═══════════════════════════════════════════"
if [ "$FAIL" -eq 0 ]; then
  echo "✔ 环境完全就绪！运行方式："
  echo "   source activate.sh       激活环境"
  echo "   make test                冒烟测试"
  echo "   make dev                 启动开发服务"
  exit 0
else
  echo "✖ 存在未通过项，请根据提示修复后重新检查。"
  exit 1
fi

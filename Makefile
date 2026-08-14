# ============================================================
# Finance Judge MVP — 项目脚手架 Makefile
# ============================================================
# 使用方法：
#   make help          查看全部可用命令
#   make venv          创建虚拟环境
#   make install       安装依赖
#   make setup         一键初始化（venv + install + env）
#   make test          运行冒烟测试
#   make dev           启动开发服务（JUDGE_MOCK=1）
#   make start         启动生产模式服务
# ============================================================

# ---------- 变量 ----------
# 设计原则：
#   1. 所有 Python 命令一律走 $(VENV_PY) -m 模块入口，避免 PATH 顺序问题
#   2. 不依赖 source activate 的跨进程持久化（不可靠）
#   3. 遇到 PEP668（外部管理环境）也不会污染系统 Python
PYTHON       ?= python3
VENV          = .venv
VENV_PY       = $(PROJECT_DIR)/$(VENV)/bin/python
VENV_PIP      = $(VENV_PY) -m pip
VENV_UVICORN  = $(VENV_PY) -m uvicorn
VENV_PYTEST   = $(VENV_PY) -m pytest
VENV_RUFF     = $(VENV_PY) -m ruff
VENV_MYPY     = $(VENV_PY) -m mypy
# allure-combine：将 allure-results 转换为单文件 HTML（无需 Java/CLI）
VENV_ALLURE_COMBINE = $(VENV_PY) -m allure_combine

# 读取 Makefile 所在目录（允许从任意位置调用 make -C path）
PROJECT_DIR  := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

.PHONY: help venv install setup env test test-pytest lint format type-check check \
        check-env dev start health shell repl clean distclean \
        test-allure allure-report allure-open

# ---------- 默认目标 ----------
help: ## 显示帮助信息
	@awk 'BEGIN {FS = ":.*##"; printf "\n\033[1mFinance Judge MVP\033[0m — 可用命令：\n\n"} \
		/^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2 } \
		/^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) }' $(MAKEFILE_LIST)

##@ 环境初始化 ————————————————————————————————

# venv 缺失时的通用检查（确保后续命令不报错）
ensure-venv:
	@if [ ! -x "$(VENV_PY)" ]; then \
		echo "✖ 未找到虚拟环境解释器：$(VENV_PY)"; \
		echo "  请先运行：\033[36mmake setup\033[0m  或  \033[36mbash setup.sh\033[0m"; \
		exit 1; \
	fi

venv: ## 创建 Python 虚拟环境 (.venv)
	@cd "$(PROJECT_DIR)" && \
	if [ ! -d "$(VENV)" ]; then \
		echo "▶ 创建虚拟环境 $(VENV)（使用 $(PYTHON)）..."; \
		$(PYTHON) -m venv $(VENV); \
		echo "✔ 虚拟环境创建完成：$(VENV_PY)"; \
	else \
		echo "ℹ  虚拟环境已存在，跳过创建"; \
	fi
	@echo "  激活命令：\033[33msource activate.sh\033[0m  或  \033[33msource $(VENV)/bin/activate\033[0m"

install: venv ## 安装项目依赖（requirements.txt + dev 依赖）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 升级 pip ..." && \
	$(VENV_PIP) install --upgrade pip && \
	echo "▶ 安装项目依赖 ..." && \
	$(VENV_PIP) install -r requirements.txt && \
	echo "▶ 安装开发工具（python-dotenv、pytest、ruff、mypy）..." && \
	$(VENV_PIP) install python-dotenv pytest ruff mypy && \
	echo "✔ 依赖安装完成（全部安装到 $(VENV)）"

env: ## 生成 .env 文件（从 .env.example 复制）
	@cd "$(PROJECT_DIR)" && \
	if [ ! -f ".env" ]; then \
		cp .env.example .env && \
		echo "✔ .env 已创建，请根据实际情况填写（\033[31m特别是 OPENAI_API_KEY\033[0m）"; \
	else \
		echo "ℹ  .env 已存在，跳过生成"; \
	fi

setup: venv install env ## 一键初始化：虚拟环境 + 依赖 + .env
	@echo ""
	@echo "╔═══════════════════════════════════════════╗"
	@echo "║  ✔ 项目初始化完成！                        ║"
	@echo "╠═══════════════════════════════════════════╣"
	@echo "║  下一步：                                  ║"
	@echo "║  1. \033[36mmake check-env\033[0m 运行环境自检              ║"
	@echo "║  2. 编辑 .env 填写真实配置                 ║"
	@echo "║  3. \033[36mmake test\033[0m      执行冒烟测试                ║"
	@echo "║  4. \033[36mmake dev\033[0m       启动开发服务                ║"
	@echo "╚═══════════════════════════════════════════╝"

##@ 环境校验与交互 ——————————————————————————

check-env: ensure-venv ## 运行环境健康检查（venv/依赖/模块/.env）
	@cd "$(PROJECT_DIR)" && bash check_env.sh

shell: ensure-venv ## 进入带 venv 环境的子 shell（bash）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 进入带 .venv 的子 shell（退出用 exit / Ctrl+D）" && \
	echo "  Python: $$($(VENV_PY) --version)" && \
	export VIRTUAL_ENV="$(PROJECT_DIR)/$(VENV)" && \
	export PATH="$(PROJECT_DIR)/$(VENV)/bin:$$PATH" && \
	exec bash --rcfile <(cat ~/.bashrc 2>/dev/null; echo 'PS1="(finance-judge) \w \$ "') -i

repl: ensure-venv ## 打开项目内的 Python REPL（已在 venv 中）
	@cd "$(PROJECT_DIR)" && exec $(VENV_PY)

##@ 开发与测试 ————————————————————————————————

test: ensure-venv ## 运行冒烟测试（离线 Mock，无需 LLM Key）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 运行冒烟测试（MockJudge 模式）..." && \
	export JUDGE_MOCK=1 && \
	$(VENV_PY) tests/smoke_test.py

test-pytest: ensure-venv ## 运行 pytest 测试套件（不含真实 LLM API 依赖用例）
	@cd "$(PROJECT_DIR)" && $(VENV_PYTEST) tests/ -v --ignore=tests/test_judge_api.py

test-allure: ensure-venv ## 运行 pytest + Allure：真实 Judge API（test_judge_api.py），输出 allure-results
	@cd "$(PROJECT_DIR)" && echo "▶ 运行 Finance Judge pytest + Allure（真实 LLM，6 单条 + 1 批量）..." && \
	$(VENV_PYTEST) tests/test_judge_api.py -v || true
	@echo ""
	@echo "✔ Allure 结果已生成：$(PROJECT_DIR)/tests/allure-results/"
	@echo "  下一步：\033[36mmake allure-report\033[0m  生成单文件 HTML 报告"

allure-report: ensure-venv ## 将 allure-results 打包为单文件 HTML 报告（allure-combine，无需 Java/CLI）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 调用 allure-combine 封装脚本生成单文件报告..." && \
	$(VENV_PY) tests/build_allure_report.py

allure-open: ensure-venv ## 启动静态服务预览最新 Allure 报告（避免 file:// 安全策略）
	@cd "$(PROJECT_DIR)" && \
	if [ ! -d "tests/allure-report" ] || [ -z "$$(ls tests/allure-report/*.html 2>/dev/null)" ]; then \
		echo "✖ 未找到 HTML 报告，请先运行：\033[36mmake test-allure && make allure-report\033[0m"; exit 1; \
	fi && \
	LATEST=$$(ls -t tests/allure-report/allure-report_*.html 2>/dev/null | head -1) && \
	echo "▶ 预览最新报告：$$LATEST" && \
	echo "  访问 URL：\033[36mhttp://127.0.0.1:19999/$$(basename $$LATEST)\033[0m" && \
	$(VENV_PY) -m http.server 19999 --directory tests/allure-report --bind 127.0.0.1

lint: ensure-venv ## 使用 ruff 进行代码检查
	@cd "$(PROJECT_DIR)" && $(VENV_RUFF) check app/ tests/

format: ensure-venv ## 使用 ruff 自动格式化代码
	@cd "$(PROJECT_DIR)" && $(VENV_RUFF) format app/ tests/

type-check: ensure-venv ## 使用 mypy 类型检查
	@cd "$(PROJECT_DIR)" && $(VENV_MYPY) app/ --ignore-missing-imports

check: lint type-check test ## 代码质量检查（lint + type + test）

##@ 服务运行 ——————————————————————————————————

dev: ensure-venv ## 启动开发服务（使用 MockJudge，离线联调 + reload）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 启动开发服务（MockJudge + reload）: http://localhost:8000" && \
	export JUDGE_MOCK=1 && \
	$(VENV_UVICORN) app.main:app --reload --host 0.0.0.0 --port 8000 --app-dir "$(PROJECT_DIR)"

start: ensure-venv ## 启动生产模式服务（真实 LLM Judge + 2 workers）
	@cd "$(PROJECT_DIR)" && \
	echo "▶ 启动生产服务（真实 Judge · 2 workers）: http://localhost:8000" && \
	$(VENV_UVICORN) app.main:app --host 0.0.0.0 --port 8000 --workers 2 --app-dir "$(PROJECT_DIR)"

health: ensure-venv ## 健康检查：调用 /health 接口并格式化
	@curl -s http://localhost:8000/health | $(VENV_PY) -m json.tool

##@ 清理 ——————————————————————————————————————

clean: ## 清理构建缓存、__pycache__、日志
	@cd "$(PROJECT_DIR)" && \
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null; \
	find . -type f -name "*.pyc" -delete 2>/dev/null; \
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null; \
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null; \
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null; \
	rm -rf logs/*.log 2>/dev/null; \
	echo "✔ 清理完成"

distclean: clean ## 深度清理：删除虚拟环境 + .env
	@cd "$(PROJECT_DIR)" && \
	rm -rf $(VENV) && \
	rm -f .env && \
	echo "✔ 深度清理完成（已删除 $(VENV) 和 .env）"

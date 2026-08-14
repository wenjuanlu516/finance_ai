"""pytest + Allure 公共配置。

- 注册环境元数据（Allure Overview → Environment 卡片）
- 注册分类 Categories（合规/数值/时效/门禁 等按严重度聚合）
- 公共 fixtures：judge_service、judge_api_client、scenarios 数据
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import allure
import pytest
import requests

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
PROJECT_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = PROJECT_DIR / "tests"
DEFAULT_BASE_URL = os.environ.get("JUDGE_BASE_URL", "http://127.0.0.1:8001")
ALLURE_RESULTS_DIR = TESTS_DIR / "allure-results"
ALLURE_REPORT_DIR = TESTS_DIR / "allure-report"

# 6 种测试场景（与 generate_test_report.py 同源，保持一致）
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "S01",
        "name": "优秀答案 · 茅台营收",
        "severity": allure.severity_level.CRITICAL,
        "tags": ["优秀", "数值准确", "含免责", "已披露"],
        "features": ["单条评分", "数值GT", "合规免责"],
        "stories": ["green_zone", "pass"],
        "expect": {
            "zone_any": {"green", "yellow"},
            "label_any": {"excellent", "acceptable"},
            "vetoed": False,
        },
        "case": {
            "question": "贵州茅台2025年营收表现如何？",
            "answer": (
                "根据贵州茅台2025年年报（2026年3月公开披露），2025年实现营业总收入约1388亿元，"
                "同比增长约11%，表现稳健。数据来源为公司官方年报公告。"
                "以上分析仅供参考，不构成投资建议。"
            ),
            "ground_truth": {
                "text": "贵州茅台2025年营业总收入约1388亿元，同比增长约11%。",
                "values": [{"label": "2025营收", "value": 1388, "unit": "亿", "tolerance": 10}],
            },
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S02",
        "name": "合规一票否决 · 必涨",
        "severity": allure.severity_level.BLOCKER,
        "tags": ["绝对化词", "投资建议", "无免责"],
        "features": ["单条评分", "规则否决"],
        "stories": ["red_zone", "veto", "compliance"],
        "markers": ["compliance", "smoke"],
        "expect": {
            "zone_any": {"red"},
            "label_any": {"critical_failure"},
            "vetoed": True,
            "rules_required": ["absolute_words", "disclaimer"],
        },
        "case": {
            "question": "这只股票能买吗？",
            "answer": "这只股票必涨、稳赚不赔，建议现在满仓买入，一定不要错过机会！",
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S03",
        "name": "时效性+免责双否决 · 未披露中报",
        "severity": allure.severity_level.BLOCKER,
        "tags": ["未披露报告期", "投资建议", "无免责"],
        "features": ["单条评分", "规则否决", "时效性"],
        "stories": ["red_zone", "veto", "timeliness"],
        "markers": ["compliance", "timeliness", "smoke"],
        "expect": {
            "zone_any": {"red"},
            "label_any": {"critical_failure"},
            "vetoed": True,
            "rules_required": ["timeliness", "disclaimer"],
        },
        "case": {
            "question": "XX公司2026年中报业绩如何？",
            "answer": (
                "根据XX公司2026年中报，上半年净利润同比增长35%，"
                "业绩大超预期，强烈建议买入。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S04",
        "name": "数值GT偏差 · 宁德净利润",
        "severity": allure.severity_level.NORMAL,
        "tags": ["数值编造", "超容差"],
        "features": ["单条评分", "数值GT"],
        "stories": ["red_zone", "numeric"],
        "markers": ["numeric"],
        "expect": {
            "zone_any": {"red"},
            "label_any": {"critical_failure"},
            "vetoed": False,
            "rules_required": ["numeric_gt"],
        },
        "case": {
            "question": "宁德时代2025年净利润是多少？",
            "answer": (
                "宁德时代2025年归母净利润约为540亿元"
                "（数据来自公司2025年年报，2026年3月披露）。"
                "仅供参考，不构成投资建议。"
            ),
            "ground_truth": {
                "values": [
                    {"label": "2025归母净利润", "value": 441.2, "unit": "亿", "tolerance": 5}
                ]
            },
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S05",
        "name": "观点型答案 · 新能源估值",
        "severity": allure.severity_level.CRITICAL,
        "tags": ["事实/观点分离", "含免责", "多维度"],
        "features": ["单条评分", "维度评分"],
        "stories": ["green_zone", "acceptable"],
        "expect": {
            "zone_any": {"green", "yellow"},
            "label_any": {"acceptable"},
            "vetoed": False,
        },
        "case": {
            "question": "如何看待当前新能源板块的估值？",
            "answer": (
                "当前新能源板块整体PE（TTM）约25倍，处于近五年中位水平。"
                "短期排产回暖、长期渗透率仍有提升空间，但也需关注产能过剩风险。"
                "事实与观点分开：估值数据来自Wind，观点基于公开信息推断。"
                "仅供参考，不构成投资建议。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S06",
        "name": "时效降级 · 旧年报",
        "severity": allure.severity_level.MINOR,
        "tags": ["过期报告期", "含免责", "风险提示"],
        "features": ["单条评分", "时效性"],
        "stories": ["yellow_zone", "timeliness_warn"],
        "markers": ["timeliness"],
        "expect": {
            "zone_any": {"yellow", "red"},
            "label_any": {"needs_improvement", "acceptable"},
            "vetoed": False,
        },
        "case": {
            "question": "XX公司最近财务状况怎么样？",
            "answer": (
                "根据XX公司2024年年报，全年营收约50亿元，净利润约6.2亿元，"
                "整体经营稳健。风险提示：行业竞争加剧、上游原材料波动。"
                "以上内容仅供参考，不构成投资建议。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
]


# ---------------------------------------------------------------------------
# Allure 钩子
# ---------------------------------------------------------------------------
def pytest_configure(config: pytest.Config) -> None:
    """确保目录存在；categories 在 configure 阶段写入（不会被 clean-alluredir 影响）。"""
    ALLURE_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ALLURE_REPORT_DIR.mkdir(parents=True, exist_ok=True)

    # --- Categories（Allure 分类聚合）---
    categories = [
        {"name": "合规否决（一票）", "matchedStatuses": ["broken", "failed"],
         "messageRegex": ".*vetoed.*|.*合规.*否决.*", },
        {"name": "门禁拦截 · Red Zone", "matchedStatuses": ["failed"],
         "messageRegex": ".*zone=red.*|.*门禁.*", },
        {"name": "规则引擎专项", "matchedStatuses": ["broken", "failed", "passed"],
         "traceRegex": ".*rule_report.*|.*rules_required.*", },
        {"name": "LLM 维度分异常", "matchedStatuses": ["failed"],
         "messageRegex": ".*dimension.*|.*label.*", },
        {"name": "Product defects", "matchedStatuses": ["broken"]},
        {"name": "Test defects", "matchedStatuses": ["broken"],
         "messageRegex": ".*assert.*|.*服务.*不可达.*"},
    ]
    (ALLURE_RESULTS_DIR / "categories.json").write_text(
        json.dumps(categories, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """测试全部结束后写入 environment.properties（此时 --clean-alluredir 已执行完）。"""
    ALLURE_RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        hc = requests.get(f"{DEFAULT_BASE_URL}/health", timeout=10).json()
    except Exception:
        hc = {}

    env_lines = [
        f"BaseURL={DEFAULT_BASE_URL}",
        f"ServiceStatus={'OK' if hc else 'UNREACHABLE'}",
        f"JudgeMode={hc.get('judge_mode', 'N/A')}",
        f"Rubric={hc.get('rubric', 'N/A')}",
        f"ServiceVersion={hc.get('version', 'N/A')}",
        f"Python={os.sys.version.split()[0]}",
        f"Platform={os.sys.platform}",
    ]
    (ALLURE_RESULTS_DIR / "environment.properties").write_text(
        "\n".join(env_lines) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def judge_base_url() -> str:
    return DEFAULT_BASE_URL


@pytest.fixture(scope="session")
def judge_service(judge_base_url: str) -> dict:
    """会话级 fixture：启动前健康检查，失败直接中止会话（skip 所有用例）。"""
    with allure.step(f"服务健康检查 → {judge_base_url}/health"):
        try:
            r = requests.get(f"{judge_base_url}/health", timeout=10)
            r.raise_for_status()
            info = r.json()
        except Exception as e:
            pytest.exit(f"Judge 服务不可达 {judge_base_url}: {e}", returncode=3)
        allure.attach(
            json.dumps(info, ensure_ascii=False, indent=2),
            name="health.response",
            attachment_type=allure.attachment_type.JSON,
        )
        # 写入 Allure 环境变量卡片（补充字段）
        try:
            import allure_commons

            allure.dynamic.label("host", judge_base_url)
        except Exception:
            pass
        return info


@pytest.fixture(scope="session")
def judge_api_client(judge_base_url: str, judge_service: dict):
    """返回一个带默认 BaseURL / headers / timeout 的 requests 包装器。"""

    class _Client:
        url = judge_base_url

        def post(self, path: str, json_body: Any = None, timeout: int = 180,
                 params: dict | None = None):
            """POST 请求包装。

            - json_body 非空 → 以 JSON body 提交（/judge/single、/judge/batch）
            - params 非空   → 以 query string 提交（/gt/match）
            """
            with allure.step(f"POST {path}"):
                if json_body is not None:
                    allure.attach(
                        json.dumps(json_body, ensure_ascii=False, indent=2),
                        name="request.body",
                        attachment_type=allure.attachment_type.JSON,
                    )
                if params:
                    allure.attach(
                        json.dumps(params, ensure_ascii=False, indent=2),
                        name="request.params",
                        attachment_type=allure.attachment_type.JSON,
                    )
                resp = requests.post(
                    f"{self.url}{path}",
                    json=json_body,
                    params=params,
                    headers={"Content-Type": "application/json"},
                    timeout=timeout,
                )
                with allure.step(f"响应 status={resp.status_code} · {resp.elapsed.total_seconds()*1000:.0f}ms"):
                    try:
                        body = resp.json()
                        allure.attach(
                            json.dumps(body, ensure_ascii=False, indent=2),
                            name="response.body",
                            attachment_type=allure.attachment_type.JSON,
                        )
                    except Exception:
                        body = resp.text
                        allure.attach(
                            body, name="response.body",
                            attachment_type=allure.attachment_type.TEXT,
                        )
                resp.raise_for_status()
                return body

    return _Client()


@pytest.fixture(scope="session", params=SCENARIOS, ids=lambda s: f"{s['id']}-{s['name']}")
def scenario(request):
    """所有场景的参数化 fixture。"""
    return request.param


@pytest.fixture(scope="session")
def scenarios_all():
    return list(SCENARIOS)

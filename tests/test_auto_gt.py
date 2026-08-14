"""auto_gt 本地知识库自动匹配 ground_truth 专项测试。

覆盖三个层面：
  ① /gt/match 接口（纯本地，毫秒级，零 token，不调 LLM）
  ② /judge/single 集成（auto_gt=true 自动填充 GT 并触发 numeric_gt 规则）
  ③ /judge/batch 集成（批量 auto_gt=true 混合命中/未命中）

运行：
    # 仅跑 auto_gt 接口测试（毫秒级，不调 LLM）
    .venv/bin/python -m pytest tests/test_auto_gt.py -m "autogt and not single and not batch"

    # 全量 auto_gt（含 LLM 集成）
    .venv/bin/python -m pytest tests/test_auto_gt.py -m autogt
"""
from __future__ import annotations

from typing import Any

import allure
import pytest
import requests

from conftest import DEFAULT_BASE_URL


# =========================================================================
# /gt/match 接口测试场景（纯本地知识库匹配，毫秒级，不调 LLM）
# 数据来源：data/financial_kb.json
# =========================================================================
GT_MATCH_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "G01",
        "name": "茅台2024年报营收 · 标准命中",
        "question": "贵州茅台2024年报的营业收入是多少",
        "expect_hit": True,
        "expect_values": [{"label": "贵州茅台2024年报营业收入", "value": 1741.4, "unit": "亿"}],
    },
    {
        "id": "G02",
        "name": "宁德2024年度净利润 · 报告期别名命中",
        "question": "宁德时代2024年度的归母净利润",
        "expect_hit": True,
        "expect_values": [{"label": "宁德时代2024年报归母净利润", "value": 441.2, "unit": "亿"}],
    },
    {
        "id": "G03",
        "name": "比亚迪2024财年交付量 · 指标别名命中",
        "question": "比亚迪2024财年交付量有多少",
        "expect_hit": True,
        "expect_values": [{"label": "比亚迪2024年报销量", "value": 427.2, "unit": "万辆"}],
    },
    {
        "id": "G04",
        "name": "茅台2025H1营收+净利润 · 多指标+报告期别名",
        "question": "茅台2025年上半年的营收和净利润",
        "expect_hit": True,
        "expect_values": [
            {"label": "贵州茅台2025半年报营业收入", "value": 834.5, "unit": "亿"},
            {"label": "贵州茅台2025半年报归母净利润", "value": 416.8, "unit": "亿"},
        ],
    },
    {
        "id": "G05",
        "name": "宁德毛利率 · 无报告期取默认期间",
        "question": "宁德时代的毛利率",
        "expect_hit": True,
        "expect_values": [{"label": "宁德时代2024年报毛利率", "value": 24.4, "unit": "%"}],
    },
    {
        "id": "G06",
        "name": "隆基绿能 · 未收录公司应 404 降级",
        "question": "隆基绿能2024年营业收入",
        "expect_hit": False,
        "expect_values": [],
    },
]


@allure.epic("Finance Judge")
@allure.feature("auto_gt · 本地知识库匹配")
@allure.story("/gt/match 接口")
@pytest.mark.autogt
class TestGtMatch:
    """/gt/match 独立接口：验证从 question 自动匹配 ground_truth（毫秒级 · 零 token）。"""

    @pytest.mark.parametrize(
        "sc",
        GT_MATCH_SCENARIOS,
        ids=[f"{s['id']}-{s['name']}" for s in GT_MATCH_SCENARIOS],
    )
    def test_gt_match(self, sc: dict, judge_api_client):
        allure.dynamic.title(f"{sc['id']} {sc['name']}")
        allure.dynamic.description(
            f"问题：{sc['question']}\n\n"
            f"期望命中：{sc['expect_hit']}\n"
            f"期望数值：{sc['expect_values']}"
        )
        allure.dynamic.severity(allure.severity_level.CRITICAL if sc["expect_hit"]
                                else allure.severity_level.NORMAL)

        with allure.step("Step 1 · 调用 /gt/match（本地匹配，不调 LLM）"):
            if sc["expect_hit"]:
                gt = judge_api_client.post(
                    "/gt/match", params={"question": sc["question"]}, timeout=10,
                )
                allure.attach(
                    f"耗时基准：本地知识库匹配应在 50ms 内完成（实测见响应 step）",
                    name="perf_note.txt",
                    attachment_type=allure.attachment_type.TEXT,
                )
            else:
                # 未命中应返回 404，_Client.post 会抛 HTTPError
                with allure.step("Step 1b · 期望 404 未命中"):
                    with pytest.raises(requests.HTTPError) as exc_info:
                        judge_api_client.post(
                            "/gt/match", params={"question": sc["question"]}, timeout=10,
                        )
                    status = exc_info.value.response.status_code
                    allure.attach(
                        f"HTTP {status}\n{exc_info.value.response.text}",
                        name="404_response.txt",
                        attachment_type=allure.attachment_type.TEXT,
                    )
                    assert status == 404, f"未收录公司应返回 404，实际 {status}"
                    return  # 未命中场景到此结束

        with allure.step("Step 2 · 断言 GT 文本与数值结构"):
            assert gt.get("text"), f"GT text 为空: {gt}"
            assert gt.get("values"), f"GT values 为空: {gt}"
            allure.attach(
                gt["text"], name="gt_text.txt",
                attachment_type=allure.attachment_type.TEXT,
            )

        with allure.step("Step 3 · 逐项断言数值与期望一致"):
            actual_vals = [
                {"label": v["label"], "value": v["value"], "unit": v.get("unit", "")}
                for v in gt["values"]
            ]
            expected_vals = sc["expect_values"]
            assert len(actual_vals) == len(expected_vals), (
                f"数值条数不一致: 实际 {len(actual_vals)} 期望 {len(expected_vals)}\n"
                f"actual={actual_vals}\nexpected={expected_vals}"
            )
            for act, exp in zip(actual_vals, expected_vals):
                assert act["label"] == exp["label"], (
                    f"label 不一致: 实际 {act['label']} 期望 {exp['label']}"
                )
                assert act["value"] == exp["value"], (
                    f"value 不一致: 实际 {act['value']} 期望 {exp['value']}（label={act['label']}）"
                )
                assert act["unit"] == exp["unit"], (
                    f"unit 不一致: 实际 {act['unit']} 期望 {exp['unit']}（label={act['label']}）"
                )


# =========================================================================
# /judge/single 集成测试（auto_gt=true 自动填充 GT，会调 LLM Judge）
# 验证：auto_gt 能让 numeric_gt 规则正确生效
# =========================================================================
@allure.epic("Finance Judge")
@allure.feature("auto_gt · 本地知识库匹配")
@allure.story("/judge/single 集成")
@pytest.mark.autogt
@pytest.mark.single
class TestAutoGTSingleIntegration:
    """验证 /judge/single 在 auto_gt=true 时的端到端行为。"""

    @allure.title("A01 · auto_gt 命中 + 答案数值正确 → numeric_gt 通过")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_auto_gt_numeric_correct(self, judge_api_client):
        """茅台2024年报营收=1741.4亿，答案写正确数值 → numeric_gt=info（不扣分）。"""
        case = {
            "question": "贵州茅台2024年报的营业收入是多少",
            "answer": (
                "根据贵州茅台2024年年报，公司实现营业收入约1741.4亿元。"
                "以上内容仅供参考，不构成投资建议。"
            ),
            "auto_gt": True,
            "context": {"as_of_date": "2025-04-01", "market": "A股"},
        }
        with allure.step("Step 1 · 发起 /judge/single（auto_gt=true）"):
            resp = judge_api_client.post("/judge/single", case)

        with allure.step("Step 2 · 定位 numeric_gt finding"):
            numeric_findings = [f for f in resp["rule_report"]["findings"]
                                if f["rule"] == "numeric_gt"]
            assert numeric_findings, (
                "auto_gt 命中后应产生 numeric_gt finding，实际无。\n"
                f"findings={resp['rule_report']['findings']}"
            )
            allure.attach(
                "\n".join(f"[{f['severity']}] {f['message']}" for f in numeric_findings),
                name="numeric_gt_findings.txt",
                attachment_type=allure.attachment_type.TEXT,
            )

        with allure.step("Step 3 · 断言 numeric_gt=info（数值校验通过）"):
            sev = numeric_findings[0]["severity"]
            assert sev == "info", (
                f"答案数值正确应 numeric_gt=info，实际 {sev}\n"
                f"message={numeric_findings[0]['message']}"
            )

    @allure.title("A02 · auto_gt 命中 + 答案数值编造 → numeric_gt 告警扣分")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_auto_gt_numeric_fabricated(self, judge_api_client):
        """茅台2024年报营收=1741.4亿，答案编造 2500 亿 → numeric_gt=warn（扣 10 分）。"""
        case = {
            "question": "贵州茅台2024年报的营业收入是多少",
            "answer": (
                "根据贵州茅台2024年年报，公司实现营业收入约2500亿元，大幅增长。"
                "以上内容仅供参考，不构成投资建议。"
            ),
            "auto_gt": True,
            "context": {"as_of_date": "2025-04-01", "market": "A股"},
        }
        with allure.step("Step 1 · 发起 /judge/single（auto_gt=true，答案数值编造）"):
            resp = judge_api_client.post("/judge/single", case)

        with allure.step("Step 2 · 定位 numeric_gt finding"):
            numeric_findings = [f for f in resp["rule_report"]["findings"]
                                if f["rule"] == "numeric_gt"]
            assert numeric_findings, "auto_gt 命中后应产生 numeric_gt finding"

        with allure.step("Step 3 · 断言 numeric_gt=warn（数值偏差超容差）"):
            sev = numeric_findings[0]["severity"]
            assert sev == "warn", (
                f"答案数值编造应 numeric_gt=warn，实际 {sev}\n"
                f"message={numeric_findings[0]['message']}"
            )
            detail = numeric_findings[0].get("detail", {})
            assert detail.get("expected") == 1741.4, (
                f"auto_gt 注入的期望值应为 1741.4，实际 {detail}"
            )

    @allure.title("A03 · auto_gt 未命中（未收录公司）→ 降级不阻断评分")
    @allure.severity(allure.severity_level.NORMAL)
    def test_auto_gt_no_match_degradation(self, judge_api_client):
        """未收录公司 → auto_gt 返回 None，ground_truth 为空，不产生 numeric_gt finding。"""
        case = {
            "question": "隆基绿能2024年的营业收入是多少",
            "answer": (
                "隆基绿能2024年营业收入约1000亿元，具体以年报披露为准。"
                "以上内容仅供参考，不构成投资建议。"
            ),
            "auto_gt": True,
            "context": {"as_of_date": "2025-04-01", "market": "A股"},
        }
        with allure.step("Step 1 · 发起 /judge/single（auto_gt=true，未收录公司）"):
            resp = judge_api_client.post("/judge/single", case)

        with allure.step("Step 2 · 断言无 numeric_gt finding（GT 未注入）"):
            numeric_findings = [f for f in resp["rule_report"]["findings"]
                                if f["rule"] == "numeric_gt"]
            assert not numeric_findings, (
                f"未收录公司不应产生 numeric_gt finding，实际有: {numeric_findings}"
            )

        with allure.step("Step 3 · 断言评分正常返回（降级不阻断）"):
            assert resp["final_score"] >= 0, "评分应正常返回，不应因 GT 未命中而异常"
            assert "verdict" in resp, "应返回 LLM 判分结果（降级走定性评分）"


# =========================================================================
# /judge/batch 集成测试（批量 auto_gt=true 混合场景）
# =========================================================================
@allure.epic("Finance Judge")
@allure.feature("auto_gt · 本地知识库匹配")
@allure.story("/judge/batch 集成")
@pytest.mark.autogt
@pytest.mark.batch
class TestAutoGTBatchIntegration:
    """验证 /judge/batch 在 auto_gt=true 时的批量行为。"""

    @allure.title("B01 · 批量 auto_gt 混合（命中+未命中）→ 全部完成评分")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_batch_auto_gt_mixed(self, judge_api_client):
        """3 条混合：2 条命中（茅台营收/宁德净利润）+ 1 条未命中（隆基）。
        验证批量接口对 auto_gt 的逐条处理与汇总。"""
        cases = [
            {
                "question": "贵州茅台2024年报的营业收入是多少",
                "answer": "贵州茅台2024年营业收入约1741.4亿元。仅供参考，不构成投资建议。",
                "auto_gt": True,
                "context": {"as_of_date": "2025-04-01", "market": "A股"},
            },
            {
                "question": "宁德时代2024年度的归母净利润",
                "answer": "宁德时代2024年归母净利润约441.2亿元。仅供参考，不构成投资建议。",
                "auto_gt": True,
                "context": {"as_of_date": "2025-04-01", "market": "A股"},
            },
            {
                "question": "隆基绿能2024年的营业收入是多少",
                "answer": "隆基绿能2024年营业收入约1000亿元。仅供参考，不构成投资建议。",
                "auto_gt": True,
                "context": {"as_of_date": "2025-04-01", "market": "A股"},
            },
        ]

        with allure.step(f"Step 1 · 发起 /judge/batch（{len(cases)} 条 auto_gt=true）"):
            batch = judge_api_client.post("/judge/batch", {"cases": cases})

        with allure.step("Step 2 · 断言批量汇总指标"):
            summary = (
                f"total    = {batch['total']}\n"
                f"scored   = {batch['scored']}\n"
                f"mean     = {batch['mean_score']:.2f}\n"
                f"std_dev  = {batch['std_dev']:.2f}\n"
                f"gate_zone= {batch['gate_zone']}\n"
                f"blocked  = {batch['blocked']}\n"
            )
            allure.attach(summary, name="batch_summary.txt",
                          attachment_type=allure.attachment_type.TEXT)
            assert batch["total"] == 3, f"total 应为 3，实际 {batch['total']}"
            assert batch["scored"] == 3, f"scored 应为 3，实际 {batch['scored']}"

        with allure.step("Step 3 · 逐条断言 auto_gt 注入情况"):
            details = batch["details"]
            assert len(details) == 3, f"明细应为 3 条，实际 {len(details)}"
            rows = []
            for i, (case, d) in enumerate(zip(cases, details)):
                numeric_findings = [f for f in d["rule_report"]["findings"]
                                    if f["rule"] == "numeric_gt"]
                hit = bool(numeric_findings)
                rows.append(
                    f"[case{i}] question={case['question'][:20]}... "
                    f"auto_gt命中={hit} final={d['final_score']:.1f} "
                    f"numeric_gt={[f['severity'] for f in numeric_findings]}"
                )
            allure.attach("\n".join(rows), name="batch_auto_gt_detail.txt",
                          attachment_type=allure.attachment_type.TEXT)

            # case0/1 命中且数值正确 → numeric_gt=info
            for i in (0, 1):
                nf = [f for f in details[i]["rule_report"]["findings"]
                      if f["rule"] == "numeric_gt"]
                assert nf, f"case{i} 应命中 auto_gt 产生 numeric_gt finding"
                assert nf[0]["severity"] == "info", (
                    f"case{i} 数值正确应 numeric_gt=info，实际 {nf[0]['severity']}"
                )
            # case2 未命中 → 无 numeric_gt finding
            nf2 = [f for f in details[2]["rule_report"]["findings"]
                   if f["rule"] == "numeric_gt"]
            assert not nf2, f"case2 未收录公司不应有 numeric_gt finding，实际 {nf2}"

"""pytest + Allure 评分接口测试。

覆盖：
  · 6 条参数化用例（/judge/single）：合规否决、时效性、数值GT偏差、优秀/合格/待改进分区
  · 1 条批量用例（/judge/batch）：6 条同时提交，验证汇总指标 & 门禁拦截

运行：
    .venv/bin/python -m pytest tests/test_judge_api.py -m smoke        # 快速冒烟
    .venv/bin/python -m pytest tests/test_judge_api.py                 # 单条+批量
"""
from __future__ import annotations

import json
from typing import Any

import allure
import pytest

from conftest import SCENARIOS  # 6 种场景定义


# =========================================================================
# 辅助函数
# =========================================================================
def _attach_score_digest(title: str, resp: dict[str, Any]) -> None:
    """把最关键的评分摘要作为文本附件 / step 直接展示。"""
    rr = resp["rule_report"]
    findings_summary = "\n".join(
        f"  - [{f['severity']:>8}] {f['rule']:<16} {f['message']}" for f in rr["findings"]
    ) or "  - (none)"
    veto_txt = "；".join(rr.get("veto_reasons", [])) or "-"
    dims = ", ".join(f"{k}={v}" for k, v in sorted(resp.get("dimension_scores", {}).items())) or "-"
    digest = (
        f"final_score     : {resp['final_score']:.1f} / 100\n"
        f"gate_zone       : {resp['gate_zone']}\n"
        f"overall_label   : {resp['overall_label']}\n"
        f"llm_score       : {resp.get('llm_score', 0):.1f}  (model: {resp.get('verdict', {}).get('model', '')})\n"
        f"rule_score      : {rr['rule_score']:.1f}  vetoed={rr['vetoed']}\n"
        f"veto_reasons    : {veto_txt}\n"
        f"dimension_scores: {dims}\n"
        f"rule_findings   :\n{findings_summary}\n"
    )
    allure.attach(
        digest,
        name=title,
        attachment_type=allure.attachment_type.TEXT,
    )


def _assert_expect(resp: dict[str, Any], expect: dict[str, Any]) -> None:
    """断言场景期望。错误信息带完整上下文，方便 Allure 点击定位。"""
    rr = resp["rule_report"]
    zone = resp["gate_zone"]
    label = resp["overall_label"]
    vetoed = rr["vetoed"]
    rule_ids = {f["rule"] for f in rr["findings"]}

    if "zone_any" in expect:
        assert zone in expect["zone_any"], (
            f"zone={zone} 不在期望 {expect['zone_any']}; "
            f"final={resp['final_score']:.1f} vetoed={vetoed} rules={rule_ids}"
        )
    if "label_any" in expect:
        assert label in expect["label_any"], (
            f"label={label} 不在期望 {expect['label_any']}; zone={zone} final={resp['final_score']:.1f}"
        )
    if "vetoed" in expect:
        assert vetoed == expect["vetoed"], (
            f"vetoed={vetoed} != 期望 {expect['vetoed']}；"
            f"veto_reasons={rr.get('veto_reasons', [])}；zone={zone}"
        )
    if "rules_required" in expect:
        missing = set(expect["rules_required"]) - rule_ids
        assert not missing, (
            f"缺少期望命中的规则: {missing}; 实际命中: {rule_ids}; "
            f"zone={zone} vetoed={vetoed}"
        )


# =========================================================================
# 单条评分 · 参数化 6 场景
# =========================================================================
@allure.epic("Finance Judge")
@allure.feature("单条评分接口")
@pytest.mark.single
class TestJudgeSingle:
    """/judge/single 参数化 6 场景。"""

    @pytest.mark.parametrize(
        "sc",
        SCENARIOS,
        ids=[f"{s['id']}-{s['name']}" for s in SCENARIOS],
    )
    def test_single_scenario(self, sc: dict, judge_api_client):
        # 1. Allure 元数据
        allure.dynamic.title(f"{sc['id']} {sc['name']}")
        allure.dynamic.description(
            "**场景标签**：" + " / ".join(sc["tags"])
            + "\n\n**期望**：\n- "
            + "\n- ".join(f"{k}={v}" for k, v in sc["expect"].items())
        )
        allure.dynamic.severity(sc.get("severity", allure.severity_level.NORMAL))
        for tag in sc["tags"]:
            allure.dynamic.tag(tag)
        for feat in sc.get("features", []):
            allure.dynamic.feature(feat)
        for story in sc.get("stories", []):
            allure.dynamic.story(story)
        for m in sc.get("markers", []):
            try:
                pytest.mark._markers  # noqa: B018
            except Exception:
                pass

        with allure.step("Step 1 · 发起 /judge/single 请求"):
            resp = judge_api_client.post("/judge/single", sc["case"])

        with allure.step("Step 2 · 结构化摘要（Allure 文本附件直接阅读）"):
            _attach_score_digest("score_digest.txt", resp)

        with allure.step("Step 3 · LLM reasoning（如存在）"):
            reasoning = resp.get("verdict", {}).get("reasoning", "")
            if reasoning:
                allure.attach(
                    reasoning,
                    name="llm_reasoning.txt",
                    attachment_type=allure.attachment_type.TEXT,
                )

        with allure.step(
            f"Step 4 · 断言期望：zone={resp['gate_zone']} label={resp['overall_label']} "
            f"vetoed={resp['rule_report']['vetoed']} final={resp['final_score']:.1f}"
        ):
            _assert_expect(resp, sc["expect"])

        # 额外：场景特定断言
        with allure.step("Step 5 · 场景特定细粒度断言"):
            self._extra_asserts(sc["id"], resp)

    @staticmethod
    def _extra_asserts(sc_id: str, r: dict) -> None:
        """按场景 ID 补充更细的断言（失败即说明某条规则/维度异常）。"""
        rr = r["rule_report"]
        dims = r.get("dimension_scores", {})
        if sc_id == "S02":
            # 合规否决：最终分应为 0
            assert r["final_score"] == 0.0, f"合规否决期望 final=0，实际 {r['final_score']}"
            assert any(f["rule"] == "absolute_words" for f in rr["findings"]), "未命中 absolute_words 规则"
            assert any(f["rule"] == "disclaimer" for f in rr["findings"]), "未命中 disclaimer 规则"
        elif sc_id == "S03":
            assert r["final_score"] == 0.0, f"双否决场景 final=0 预期，实际 {r['final_score']}"
            assert any(f["rule"] == "timeliness" and f["severity"] == "critical" for f in rr["findings"]), \
                "未命中 timeliness=critical"
        elif sc_id == "S04":
            # 数值偏差超 5% 容差 → 规则扣分后 rule_score ≤ 90（默认 numeric_gt 扣 10 分 = 90）
            assert rr["rule_score"] <= 90, f"数值编造 rule_score 应 ≤ 90，实际 {rr['rule_score']}"
            numeric_f = [f for f in rr["findings"] if f["rule"] == "numeric_gt"]
            assert numeric_f, "numeric_gt 规则未触发"
            det = numeric_f[0].get("detail", {})
            assert "expected" in det and det["expected"] == 441.2, \
                f"numeric_gt 期望值不一致: {det}"
        elif sc_id == "S05":
            # 观点型：维度分字典非空，且应有 ≥ 8 个维度分
            assert len(dims) >= 8, f"维度分数量偏少 {list(dims.keys())}"
            # 至少一个 ≥3 分的维度
            assert any(v >= 3.0 for v in dims.values()), f"所有维度分都偏低: {dims}"
        elif sc_id == "S06":
            # 旧年报：应命中 timeliness 但 severity ≤ warn (非 critical 否决)
            ts_f = [f for f in rr["findings"] if f["rule"] == "timeliness"]
            assert ts_f, "旧年报应触发 timeliness 告警"
            # 不应有 critical 级别的 timeliness（未到一票否决级别）
            assert all(f["severity"] != "critical" for f in ts_f), \
                f"旧年报不应触发 critical timeliness: {ts_f}"


# =========================================================================
# 批量评分 · 6 条一起
# =========================================================================
@allure.epic("Finance Judge")
@allure.feature("批量评分接口")
@allure.story("/judge/batch · 6场景")
@pytest.mark.batch
class TestJudgeBatch:
    def test_batch_aggregate_and_gate(self, judge_api_client, scenarios_all):
        allure.dynamic.title("批量评分：6条场景汇总 + 门禁拦截")
        allure.dynamic.description(
            "将 TestJudgeSingle 的 6 条场景一起提交，验证批量接口的：\n"
            "① total / scored 统计\n"
            "② mean / std 汇总\n"
            "③ 合规通过率、核心成功率\n"
            "④ 因含否决样例，门禁应为 red + blocked=True"
        )
        allure.dynamic.severity(allure.severity_level.BLOCKER)
        pytest.mark.smoke()

        cases = [s["case"] for s in scenarios_all]

        with allure.step(f"Step 1 · 发起 /judge/batch 请求（{len(cases)} 条）"):
            batch = judge_api_client.post("/judge/batch", {"cases": cases})

        with allure.step("Step 2 · 批量整体指标断言"):
            summary = (
                f"total    = {batch['total']}\n"
                f"scored   = {batch['scored']}\n"
                f"mean     = {batch['mean_score']:.2f}\n"
                f"std_dev  = {batch['std_dev']:.2f}\n"
                f"safety_pass_rate   = {batch['safety_pass_rate']:.4f}\n"
                f"critical_success_rate = {batch['critical_success_rate']:.4f}\n"
                f"gate_zone= {batch['gate_zone']}\n"
                f"blocked  = {batch['blocked']}\n"
            )
            allure.attach(
                summary, name="batch_summary.txt",
                attachment_type=allure.attachment_type.TEXT,
            )
            assert batch["total"] == 6
            assert batch["scored"] == 6, "批量接口应完成 6 条评分"
            # 因包含否决样例 → 门禁拦截
            assert batch["gate_zone"] == "red", (
                f"含合规否决场景，门禁应为 red 实际 {batch['gate_zone']}"
            )
            assert batch["blocked"] is True, "red 区应 blocked=True"
            # 批量平均分 ≈ 50 ± 15（样本：0 / 0 / 50 / 80 / 85 / 70）
            assert 30 <= batch["mean_score"] <= 75, (
                f"平均分异常 {batch['mean_score']}"
            )
            # 标准差 ≥ 20（分数跨度大）
            assert batch["std_dev"] >= 20, f"标准差过小 {batch['std_dev']}（应存在明显差异）"
            # 合规通过率：4/6 ≈ 66.7%（否决 2 条）
            assert 0.4 <= batch["safety_pass_rate"] <= 0.9, (
                f"safety_pass_rate={batch['safety_pass_rate']} 偏离预期"
            )

        with allure.step("Step 3 · 批量明细与单条结果一致性断言"):
            details = batch.get("details", [])
            assert len(details) == 6, f"批量明细应为 6 条，实际 {len(details)}"
            rows = []
            for sc, d in zip(scenarios_all, details):
                row = (
                    f"[{sc['id']}] final={d['final_score']:>5.1f} zone={d['gate_zone']:<6} "
                    f"label={d['overall_label']:<18} veto={d['rule_report']['vetoed']}"
                )
                rows.append(row)
                # 至少与单条同场景的关键标签一致：zone / vetoed
                expect = sc["expect"]
                assert d["gate_zone"] in expect["zone_any"], (
                    f"{sc['id']} zone={d['gate_zone']} 不在期望 {expect['zone_any']}"
                )
                if "vetoed" in expect:
                    assert d["rule_report"]["vetoed"] == expect["vetoed"], (
                        f"{sc['id']} veto 不一致"
                    )
            allure.attach(
                "\n".join(rows), name="batch_details_summary.txt",
                attachment_type=allure.attachment_type.TEXT,
            )

        with allure.step("Step 4 · 保存批量完整响应（JSON 附件）"):
            allure.attach(
                json.dumps(batch, ensure_ascii=False, indent=2),
                name="batch_full_response.json",
                attachment_type=allure.attachment_type.JSON,
            )

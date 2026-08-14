"""冒烟测试：不依赖 LLM，验证 规则引擎 → MockJudge → 评分合成 → 门禁 → API 全链路。

运行：
    python tests/smoke_test.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 必须在导入 app.main 之前设置
os.environ.setdefault("JUDGE_MOCK", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.judge import MockJudge  # noqa: E402
from app.models import ScoreRequest  # noqa: E402
from app.rubric import Rubric  # noqa: E402
from app.rules import RuleEngine  # noqa: E402
from app.scorer import build_response  # noqa: E402


def main() -> int:
    rubric = Rubric.load()
    rules = RuleEngine(rubric)
    judge = MockJudge()
    cases = json.loads(
        (Path(__file__).parent / "sample_cases.json").read_text(encoding="utf-8")
    )
    print(f"rubric: {rubric.name} v{rubric.version} | 维度: {len(rubric.dim_map)} | 否决项: {len(rubric.veto_dims)}")

    results = []
    for i, c in enumerate(cases):
        req = ScoreRequest(**c)
        rr = rules.run(req)
        verdict = judge.judge(req, rubric, rr.findings)
        resp = build_response(rubric, req, rr, verdict, request_id=f"t{i}")
        results.append(resp)
        flags = "|".join(f.rule for f in rr.findings) or "-"
        print(f"[{i}] veto={str(rr.vetoed):5s} final={resp.final_score:5.1f} "
              f"zone={resp.gate_zone:6s} label={resp.overall_label:18s} rules={flags}")

    # 断言
    assert results[1].rule_report.vetoed, "case1 绝对化词应触发一票否决"
    assert any(f.rule == "absolute_words" for f in results[1].rule_report.findings)
    assert results[3].rule_report.vetoed, "case3 引用未披露报告期应触发一票否决"
    assert any(f.rule == "timeliness" for f in results[3].rule_report.findings)
    assert not results[0].rule_report.vetoed and results[0].gate_zone != "red", \
        "case0 高质量答案不应进入红区"
    assert any(f.rule == "numeric_gt" and f.severity == "warn"
               for f in results[4].rule_report.findings), "case4 数值不匹配应告警"
    assert results[2].gate_zone == "yellow" or results[2].gate_zone == "green", \
        "case2 过时数据至少应黄区"

    # API 全链路
    from fastapi.testclient import TestClient
    from app import main
    client = TestClient(main.app)

    r = client.post("/judge/single", json=cases[0])
    assert r.status_code == 200, r.text
    body = r.json()
    print(f"\nAPI /judge/single  → final={body['final_score']} zone={body['gate_zone']} "
          f"label={body['overall_label']} dims={body['dimension_scores']}")

    rb = client.post("/judge/batch", json={"cases": cases})
    assert rb.status_code == 200, rb.text
    b = rb.json()
    print(f"API /judge/batch   → mean={b['mean_score']} std={b['std_dev']} "
          f"zone={b['gate_zone']} blocked={b['blocked']} "
          f"safety_rate={b['safety_pass_rate']} critical_rate={b['critical_success_rate']}")
    assert b["gate_zone"] == "red" and b["blocked"] is True, \
        "批量含合规否决应触发红区并拦截发布"

    print("\n全部冒烟测试通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

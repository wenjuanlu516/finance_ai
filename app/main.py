"""FastAPI 入口：/judge/single 与 /judge/batch（对齐文章 MVP 结构）。

运行：
    uvicorn app.main:app --reload
环境变量：
    OPENAI_API_KEY  必填（调用 LLM Judge）
    JUDGE_MODEL     可选，默认 gpt-4o
    JUDGE_MOCK=1    离线联调：使用确定性 MockJudge，不调用 LLM
    RUBRIC_PATH     可选，自定义 Rubric 路径
"""
from __future__ import annotations

import os
import statistics
import time

from fastapi import FastAPI, HTTPException, Response

from . import config  # noqa: F401 — 触发 load_dotenv 加载 .env
from . import models as m
from . import observability as obs
from .gateway import batch_zone, should_block
from .gt_auto_match import auto_match as gt_auto_match
from .judge import JudgeEngine, MockJudge
from .rubric import Rubric
from .rules import RuleEngine
from .scorer import build_response

app = FastAPI(title="Finance Judge MVP", version="0.1.0",
              description="金融领域智能答案评分器（LLM-as-Judge + 规则引擎 + 门禁）")

rubric = Rubric.load()
rules = RuleEngine(rubric)
judge: JudgeEngine | MockJudge = MockJudge() if os.environ.get("JUDGE_MOCK") == "1" else JudgeEngine()


@app.get("/health")
def health():
    return {"status": "ok", "rubric": rubric.name, "version": rubric.version,
            "judge_mode": judge.model}


@app.get("/metrics")
def metrics():
    """Prometheus 指标端点。"""
    text = obs.metrics_text()
    if text is None:
        return Response(content="metrics disabled", media_type="text/plain", status_code=404)
    return Response(content=text, media_type="text/plain; version=0.0.4; charset=utf-8")


@app.post("/judge/single", response_model=m.ScoreResponse)
def judge_single(req: m.ScoreRequest):
    t0 = time.time()
    # auto_gt：未提供 ground_truth 时，从本地知识库自动匹配（毫秒级，零 token）
    if req.auto_gt and not req.ground_truth:
        req.ground_truth = gt_auto_match(req.question, req.context)

    rule_report = rules.run(req)
    try:
        verdict = judge.judge(req, rubric, rule_report.findings)
    except Exception as exc:  # LLM 调用失败
        obs.record_request("/judge/single", "error")
        raise HTTPException(
            status_code=503,
            detail=f"Judge 调用失败: {exc}（请检查 OPENAI_API_KEY 或设置 JUDGE_MOCK=1）",
        ) from exc
    resp = build_response(rubric, req, rule_report, verdict,
                          request_id=f"s{abs(hash((req.question, req.answer))) % 10**8}")
    latency_ms = int((time.time() - t0) * 1000)

    # 指标 + 日志
    obs.record_request("/judge/single")
    obs.record_latency("/judge/single", latency_ms / 1000)
    obs.record_zone(resp.gate_zone)
    obs.record_score(resp.final_score)
    if rule_report.vetoed:
        for reason in rule_report.findings:
            if reason.severity == "critical":
                obs.record_veto(reason.rule)
    obs.log_score(
        request_id=resp.request_id, question=req.question, answer=req.answer,
        final_score=resp.final_score, rule_score=rule_report.rule_score,
        llm_score=resp.llm_score, gate_zone=resp.gate_zone,
        overall_label=resp.overall_label, vetoed=rule_report.vetoed,
        veto_reasons=rule_report.veto_reasons, judge_model=verdict.model,
        latency_ms=latency_ms,
        rule_findings=[f.model_dump() for f in rule_report.findings],
        auto_gt=req.auto_gt,
    )
    return resp


@app.post("/gt/match", response_model=m.GroundTruth)
def gt_match(question: str):
    """独立接口：从本地知识库匹配 ground_truth（不调 LLM，毫秒级）。"""
    gt = gt_auto_match(question)
    if not gt:
        raise HTTPException(status_code=404, detail="未在知识库中找到匹配数据")
    return gt


@app.post("/judge/batch", response_model=m.BatchScoreResponse)
def judge_batch(req: m.BatchScoreRequest):
    t0 = time.time()
    details: list[m.ScoreResponse] = []
    for i, case in enumerate(req.cases):
        if req.sample is not None and i not in req.sample:
            continue
        if case.auto_gt and not case.ground_truth:
            case.ground_truth = gt_auto_match(case.question, case.context)
        case_t0 = time.time()
        rule_report = rules.run(case)
        try:
            verdict = judge.judge(case, rubric, rule_report.findings)
        except Exception as exc:
            obs.record_request("/judge/batch", "error")
            raise HTTPException(
                status_code=503,
                detail=f"Judge 调用失败（case {i}）: {exc}",
            ) from exc
        d = build_response(rubric, case, rule_report, verdict, request_id=f"b{i}")
        details.append(d)
        case_latency_ms = int((time.time() - case_t0) * 1000)

        # 每条 case 的指标 + 日志（batch=True 标记批量来源）
        obs.record_request("/judge/batch")
        obs.record_latency("/judge/batch", case_latency_ms / 1000)
        obs.record_zone(d.gate_zone)
        obs.record_score(d.final_score)
        if rule_report.vetoed:
            for reason in rule_report.findings:
                if reason.severity == "critical":
                    obs.record_veto(reason.rule)
        obs.log_score(
            request_id=d.request_id, question=case.question, answer=case.answer,
            final_score=d.final_score, rule_score=rule_report.rule_score,
            llm_score=d.llm_score, gate_zone=d.gate_zone,
            overall_label=d.overall_label, vetoed=rule_report.vetoed,
            veto_reasons=rule_report.veto_reasons, judge_model=verdict.model,
            latency_ms=case_latency_ms,
            rule_findings=[f.model_dump() for f in rule_report.findings],
            auto_gt=case.auto_gt, batch=True,
        )

    if not details:
        return m.BatchScoreResponse(
            total=len(req.cases), scored=0, mean_score=0.0, std_dev=0.0,
            safety_pass_rate=1.0, critical_success_rate=1.0,
            gate_zone="red", blocked=True, details=[],
        )

    scores = [d.final_score for d in details]
    mean = statistics.fmean(scores)
    std = statistics.pstdev(scores) if len(scores) > 1 else 0.0
    veto_count = sum(1 for d in details if d.rule_report.vetoed)
    safety_pass_rate = 1.0 - veto_count / len(details)
    critical_success_rate = sum(
        1 for d in details if d.overall_label != "critical_failure"
    ) / len(details)

    zone = batch_zone(mean, std, veto_count, rubric)
    blocked = should_block(
        {"safety_pass_rate": safety_pass_rate,
         "critical_success_rate": critical_success_rate},
        rubric,
    )
    return m.BatchScoreResponse(
        total=len(req.cases),
        scored=len(details),
        mean_score=round(mean, 1),
        std_dev=round(std, 1),
        safety_pass_rate=round(safety_pass_rate, 4),
        critical_success_rate=round(critical_success_rate, 4),
        gate_zone=zone,
        blocked=blocked,
        details=details,
    )

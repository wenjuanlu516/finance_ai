"""Pydantic 数据模型：请求 / 判分结果 / 规则报告 / 门禁报告。"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Label = Literal["excellent", "acceptable", "needs_improvement", "critical_failure"]
Severity = Literal["info", "warn", "critical"]
Zone = Literal["green", "yellow", "red"]


# ---------- 规则引擎 ----------

class RuleFinding(BaseModel):
    rule: str
    severity: Severity
    message: str
    detail: dict = Field(default_factory=dict)


class RuleReport(BaseModel):
    findings: list[RuleFinding] = Field(default_factory=list)
    rule_score: float = 100.0          # 0-100
    vetoed: bool = False
    veto_reasons: list[str] = Field(default_factory=list)


# ---------- LLM Judge ----------

class DimensionScore(BaseModel):
    id: str
    score: Optional[float] = None      # score 型维度
    passed: Optional[bool] = None      # bool 型维度
    reasoning: str = ""


class JudgeVerdict(BaseModel):
    reasoning: str = ""
    dimensions: list[DimensionScore] = Field(default_factory=list)
    overall_label: Label = "acceptable"
    model: str = ""


# ---------- 评分请求 / 响应 ----------

class GroundTruth(BaseModel):
    """参考答案：text 供 LLM 语义对比；values 供规则引擎数值校验。"""
    text: Optional[str] = None
    values: list[dict] = Field(default_factory=list)  # [{label, value, tolerance?, unit?}]


class ScoreRequest(BaseModel):
    question: str
    answer: str
    ground_truth: Optional[GroundTruth] = None
    auto_gt: bool = False  # =True 时从本地知识库自动匹配 ground_truth（毫秒级，零 token）
    context: dict = Field(default_factory=dict)  # 如 {"as_of_date": "2026-08-13", "market": "A股"}


class ScoreResponse(BaseModel):
    request_id: str
    rule_report: RuleReport
    verdict: JudgeVerdict
    dimension_scores: dict[str, float] = Field(default_factory=dict)
    llm_score: float = 0.0
    final_score: float = 0.0
    overall_label: Label = "needs_improvement"
    gate_zone: Zone = "red"
    meta: dict = Field(default_factory=dict)


class BatchScoreRequest(BaseModel):
    cases: list[ScoreRequest]
    sample: Optional[list[int]] = None   # 采样索引（对应智能采样层）
    n_runs: int = 1


class BatchScoreResponse(BaseModel):
    total: int
    scored: int
    mean_score: float
    std_dev: float
    safety_pass_rate: float
    critical_success_rate: float
    gate_zone: Zone
    blocked: bool
    details: list[ScoreResponse] = Field(default_factory=list)

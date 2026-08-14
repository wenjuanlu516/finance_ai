"""可观测性：评分日志落库（SQLite）+ Prometheus 指标暴露。

日志层（SQLite）：
  - 全链路评分记录持久化，支持按 request_id 追溯
  - 自动建表、WAL 模式提升并发写
  - 落库失败不阻断主流程（只记日志）

指标层（Prometheus）：
  - judge_requests_total       评分请求总数
  - judge_latency_seconds      评分延迟直方图
  - judge_veto_total           一票否决次数
  - judge_gate_zone_total      门禁分区计数（green/yellow/red）
  - judge_score_distribution   最终分分布直方图
  - judge_cache_hits_total     缓存命中数
  - judge_cache_misses_total   缓存未命中数

配置（环境变量）：
  JUDGE_DB_PATH  SQLite 路径，默认 data/judge_log.db
  METRICS_OFF    =1 关闭指标采集（调试用）
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from .config import PROJECT_ROOT

# ---------- 配置 ----------
_DB_PATH = Path(os.environ.get("JUDGE_DB_PATH") or PROJECT_ROOT / "data" / "judge_log.db")
_METRICS_OFF = os.environ.get("METRICS_OFF") == "1"

# ---------- SQLite ----------
_db_lock = threading.Lock()
_db_initialized = False


def _get_conn() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _init_db() -> None:
    global _db_initialized
    if _db_initialized:
        return
    with _db_lock:
        if _db_initialized:
            return
        with _get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS score_log (
                    request_id   TEXT PRIMARY KEY,
                    ts           TEXT NOT NULL,
                    question     TEXT,
                    answer       TEXT,
                    final_score  REAL,
                    rule_score   REAL,
                    llm_score    REAL,
                    gate_zone    TEXT,
                    overall_label TEXT,
                    vetoed       INTEGER,
                    veto_reasons TEXT,
                    judge_model  TEXT,
                    latency_ms   INTEGER,
                    rule_findings TEXT,
                    auto_gt      INTEGER,
                    batch        INTEGER DEFAULT 0
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ts ON score_log(ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_zone ON score_log(gate_zone)")
        _db_initialized = True


def log_score(
    request_id: str,
    question: str,
    answer: str,
    final_score: float,
    rule_score: float,
    llm_score: float,
    gate_zone: str,
    overall_label: str,
    vetoed: bool,
    veto_reasons: list[str],
    judge_model: str,
    latency_ms: int,
    rule_findings: list[dict],
    auto_gt: bool = False,
    batch: bool = False,
) -> None:
    """落库一条评分记录。失败不阻断主流程。"""
    try:
        _init_db()
        with _db_lock, _get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO score_log
                (request_id, ts, question, answer, final_score, rule_score, llm_score,
                 gate_zone, overall_label, vetoed, veto_reasons, judge_model,
                 latency_ms, rule_findings, auto_gt, batch)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                request_id,
                time.strftime("%Y-%m-%d %H:%M:%S"),
                question[:2000],
                answer[:4000],
                final_score,
                rule_score,
                llm_score,
                gate_zone,
                overall_label,
                int(vetoed),
                json.dumps(veto_reasons, ensure_ascii=False),
                judge_model,
                latency_ms,
                json.dumps(rule_findings, ensure_ascii=False),
                int(auto_gt),
                int(batch),
            ))
    except Exception as e:  # noqa: BLE001
        # 落库失败不影响评分主流程
        import sys
        print(f"[observability] log_score failed: {e}", file=sys.stderr)


@contextmanager
def query_db():
    """查询上下文：供运维/排查使用。"""
    _init_db()
    with _db_lock, _get_conn() as conn:
        yield conn


# ---------- Prometheus 指标 ----------
_metrics: dict[str, Any] = {}
_metrics_initialized = False


def _init_metrics() -> None:
    global _metrics_initialized
    if _metrics_initialized or _METRICS_OFF:
        return
    try:
        from prometheus_client import Counter, Histogram
    except ImportError:
        return
    _metrics["requests"] = Counter(
        "judge_requests_total", "评分请求总数", ["endpoint", "result"],
    )
    _metrics["latency"] = Histogram(
        "judge_latency_seconds", "评分延迟（秒）", ["endpoint"],
        buckets=(0.05, 0.1, 0.5, 1, 2, 5, 10, 30, 60, 120),
    )
    _metrics["veto"] = Counter(
        "judge_veto_total", "一票否决次数", ["rule"],
    )
    _metrics["zone"] = Counter(
        "judge_gate_zone_total", "门禁分区计数", ["zone"],
    )
    _metrics["score"] = Histogram(
        "judge_score_distribution", "最终分分布",
        buckets=(0, 30, 50, 60, 70, 80, 85, 90, 95, 100),
    )
    _metrics["cache_hits"] = Counter(
        "judge_cache_hits_total", "评分缓存命中数",
    )
    _metrics["cache_misses"] = Counter(
        "judge_cache_misses_total", "评分缓存未命中数",
    )
    _metrics_initialized = True


def record_request(endpoint: str, result: str = "success") -> None:
    if _metrics:
        _metrics["requests"].labels(endpoint=endpoint, result=result).inc()


def record_latency(endpoint: str, seconds: float) -> None:
    if _metrics:
        _metrics["latency"].labels(endpoint=endpoint).observe(seconds)


def record_veto(rule: str) -> None:
    if _metrics:
        _metrics["veto"].labels(rule=rule).inc()


def record_zone(zone: str) -> None:
    if _metrics:
        _metrics["zone"].labels(zone=zone).inc()


def record_score(score: float) -> None:
    if _metrics:
        _metrics["score"].observe(score)


def record_cache_hit() -> None:
    if _metrics:
        _metrics["cache_hits"].inc()


def record_cache_miss() -> None:
    if _metrics:
        _metrics["cache_misses"].inc()


def metrics_text() -> Optional[str]:
    """供 /metrics 端点导出。"""
    if _METRICS_OFF:
        return None
    _init_metrics()
    if not _metrics:
        return None
    from prometheus_client import generate_latest
    return generate_latest().decode("utf-8")


# 初始化
_init_db()
_init_metrics()

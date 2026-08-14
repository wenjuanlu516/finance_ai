"""评分缓存：LRU + TTL，避免相同输入重复调用 LLM。

缓存粒度：JudgeVerdict（LLM 评分结果）
缓存键：hash(question + answer + ground_truth + rubric_version + judge_model)
缓存策略：
  - LRU 淘汰最近最少使用
  - TTL 过期自动失效（默认 1 小时，rubric 改版后旧缓存自然过期）
  - 命中率统计（暴露给 Prometheus）

配置（环境变量）：
  JUDGE_CACHE_SIZE  缓存容量，默认 512
  JUDGE_CACHE_TTL   缓存有效期（秒），默认 3600
  JUDGE_CACHE_OFF   =1 关闭缓存（调试用）
"""
from __future__ import annotations

import hashlib
import os
import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Optional


class JudgeCache:
    """线程安全的 LRU + TTL 缓存。"""

    def __init__(self, max_size: int = 512, ttl: int = 3600):
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = Lock()
        self.max_size = max_size
        self.ttl = ttl
        # 统计
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(question: str, answer: str, gt_values: list[dict],
                 rubric_version: str, judge_model: str) -> str:
        """生成缓存键：对评分影响因子做 hash。"""
        # gt_values 排序后序列化，保证顺序无关
        gt_sorted = sorted(gt_values, key=lambda v: v.get("label", ""))
        raw = f"{question}|{answer}|{gt_sorted}|{rubric_version}|{judge_model}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[Any]:
        if self.max_size <= 0:
            return None
        # 延迟导入避免循环依赖
        from .observability import record_cache_hit, record_cache_miss
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                record_cache_miss()
                return None
            ts, val = entry
            if time.time() - ts > self.ttl:
                # TTL 过期
                self._store.pop(key, None)
                self.misses += 1
                record_cache_miss()
                return None
            # LRU：移到末尾（最近使用）
            self._store.move_to_end(key)
            self.hits += 1
            record_cache_hit()
            return val

    def put(self, key: str, value: Any) -> None:
        if self.max_size <= 0:
            return
        with self._lock:
            self._store[key] = (time.time(), value)
            self._store.move_to_end(key)
            # LRU 淘汰
            while len(self._store) > self.max_size:
                self._store.popitem(last=False)

    def stats(self) -> dict:
        """返回命中率统计（供 Prometheus 采集）。"""
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self._store),
            "hit_rate": (self.hits / total) if total > 0 else 0.0,
        }

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0


# 单例（按环境变量配置）
_cache_enabled = os.environ.get("JUDGE_CACHE_OFF") != "1"
_cache_size = int(os.environ.get("JUDGE_CACHE_SIZE", "512"))
_cache_ttl = int(os.environ.get("JUDGE_CACHE_TTL", "3600"))

judge_cache = JudgeCache(max_size=_cache_size if _cache_enabled else 0,
                        ttl=_cache_ttl if _cache_enabled else 0)

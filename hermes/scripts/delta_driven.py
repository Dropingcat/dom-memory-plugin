"""Delta-Driven Development (ΔDD) — методология управляемой дельты.

Dataclasses, вычисление дельты, определение статуса, rollback.
Совместимо с DOM (claim type=data, purpose=delta_result) и CHECK-EIGHT.

Использование::

    from scripts.delta_driven import DeltaEngine, InputArtifact, Intent
    engine = DeltaEngine()
    delta = engine.compute_delta(input_artifact, output_artifact, intent)
    status = engine.determine_status(delta, intent, ...)
"""
from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

# ─── Критерии и намерения ───────────────────────────────────────────────────


@dataclass(frozen=True)
class Criterion:
    """Формальный критерий успеха."""
    metric_name: str
    operator: Literal["gt", "lt", "eq", "ge", "le"]
    threshold: float
    description: str = ""


@dataclass(frozen=True)
class Intent:
    """Намерение — что хотим получить."""
    goal: str
    success_criteria: list[Criterion]
    anti_goals: list[str] = field(default_factory=list)
    priority: Literal["critical", "high", "medium", "low"] = "medium"


@dataclass(frozen=True)
class Constraints:
    """Ограничения."""
    invariants: list[str] = field(default_factory=list)
    max_tokens: int = 100_000
    max_iterations: int = 10


# ─── Артефакты ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class InputArtifact:
    """Снимок состояния ДО."""
    artifact_id: str
    content: str
    metrics: dict[str, float] = field(default_factory=dict)
    source_claims: list[str] = field(default_factory=list)
    snapshot_hash: str = ""
    timestamp: str = ""

    def __post_init__(self):
        if not self.snapshot_hash:
            object.__setattr__(self, "snapshot_hash",
                                hashlib.sha256(self.content.encode()).hexdigest())
        if not self.timestamp:
            object.__setattr__(self, "timestamp",
                                datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class DataRequest:
    """Запрос недостающих данных."""
    data_type: str
    source: str = ""
    priority: Literal["must", "should", "nice"] = "should"
    estimated_effort: str = ""


@dataclass(frozen=True)
class Gap:
    """Нерешённая часть."""
    description: str
    blocker: Literal["data", "logic", "resources", "time"] = "data"
    suggested_next: str = ""


@dataclass(frozen=True)
class Delta:
    """Измеримое изменение."""
    metrics_before: dict[str, float] = field(default_factory=dict)
    metrics_after: dict[str, float] = field(default_factory=dict)
    metric_deltas: dict[str, float] = field(default_factory=dict)
    overall_score: float = 0.0


OutputStatus = Literal["RESOLVED", "PARTIAL", "INSUFFICIENT", "REGRESSED"]


@dataclass
class OutputArtifact:
    """Результат работы."""
    status: OutputStatus = "INSUFFICIENT"
    content: str | None = None
    snapshot_hash: str | None = None
    delta: Delta | None = None
    rationale: str = ""
    evidence: list[str] = field(default_factory=list)
    needed_data: list[DataRequest] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    tokens_spent: int = 0
    iterations: int = 0
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()


# ─── Движок ─────────────────────────────────────────────────────────────────


class DeltaEngine:
    """Вычисление дельты и определение статуса."""

    REGRESSION_THRESHOLD = -0.1

    def _check_operator(self, value: float, op: str, threshold: float) -> bool:
        ops = {
            "gt": lambda v, t: v > t,
            "lt": lambda v, t: v < t,
            "eq": lambda v, t: abs(v - t) < 1e-6,
            "ge": lambda v, t: v >= t,
            "le": lambda v, t: v <= t,
        }
        return ops[op](value, threshold)

    def compute_delta(
        self,
        input_artifact: InputArtifact,
        output_artifact: OutputArtifact,
        intent: Intent,
    ) -> Delta:
        """Вычислить дельту между input и output по критериям intent."""
        before = input_artifact.metrics
        after = output_artifact.metrics if hasattr(output_artifact, 'metrics') else {}

        criterion_results = []
        for criterion in intent.success_criteria:
            before_val = before.get(criterion.metric_name, 0.0)
            after_val = after.get(criterion.metric_name, 0.0)
            passed = self._check_operator(after_val, criterion.operator, criterion.threshold)
            improvement = after_val - before_val
            criterion_results.append({
                "metric": criterion.metric_name, "before": before_val,
                "after": after_val, "improvement": improvement, "passed": passed,
            })

        n = len(criterion_results) or 1
        pass_rate = sum(1 for c in criterion_results if c["passed"]) / n
        avg_improvement = sum(c["improvement"] for c in criterion_results) / n
        overall_score = pass_rate * avg_improvement

        all_metrics = set(before) | set(after)
        metric_deltas = {k: after.get(k, 0.0) - before.get(k, 0.0) for k in all_metrics}

        return Delta(
            metrics_before=before, metrics_after=after,
            metric_deltas=metric_deltas, overall_score=overall_score,
        )

    def determine_status(
        self,
        delta: Delta,
        intent: Intent,
        output_content: str | None = None,
        gaps: list[Gap] | None = None,
        needed_data: list[DataRequest] | None = None,
    ) -> OutputStatus:
        """Определить статус output."""
        gaps = gaps or []
        needed_data = needed_data or []

        if delta.overall_score < self.REGRESSION_THRESHOLD:
            return "REGRESSED"

        if needed_data and any(d.priority == "must" for d in needed_data):
            return "INSUFFICIENT"

        all_passed = all(
            self._check_operator(
                delta.metrics_after.get(c.metric_name, 0.0),
                c.operator, c.threshold,
            )
            for c in intent.success_criteria
        )
        if all_passed and output_content:
            return "RESOLVED"

        if gaps or delta.overall_score > 0:
            return "PARTIAL"

        return "INSUFFICIENT"

    def evaluate(
        self,
        input_artifact: InputArtifact,
        intent: Intent,
        output_artifact: OutputArtifact,
    ) -> OutputArtifact:
        """Полный цикл: вычислить дельту, определить статус, вернуть output."""
        delta = self.compute_delta(input_artifact, output_artifact, intent)
        status = self.determine_status(
            delta, intent, output_artifact.content,
            output_artifact.gaps, output_artifact.needed_data,
        )
        output_artifact.delta = delta
        output_artifact.status = status
        return output_artifact
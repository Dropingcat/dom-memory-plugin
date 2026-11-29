#!/usr/bin/env python3
"""scripts/rga_cycles.py — RGA cycle: extract → question → answer → branch → metric → decide.

Цикл рефлексии: принимает утверждение, строит граф вопросов-ответов,
вычисляет метрики, выдаёт решение ADOPT/DEFER/REJECT.

Feedback:
  После каждого шага → checkpoint событие в watcher.log
  latency_ms, nodes_created, convergence_rate — каждые 5 циклов
  Если convergence_rate не растёт 3 цикла подряд → WARN + degrade depth
"""
from __future__ import annotations
import json
import time
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from rga_schema import (
    RGA, Grain, Question, Answer, Hypothesis, RGADecision, Edge, EdgeType,
    NodeType, Verdict, GraphMetrics, Tier, classify_value, get_profile,
)

MAX_DEPTH = 5
MAX_ITERATIONS = 10
CONVERGENCE_TARGET = 0.9
STALL_LIMIT = 3  # если convergence не растёт N циклов → WARN


@dataclass
class CycleFeedback:
    """Feedback после каждого цикла."""
    iteration: int
    elapsed_ms: float
    nodes_before: int
    nodes_after: int
    convergence_before: float
    convergence_after: float
    decision: Optional[Verdict] = None
    stalling: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class CycleResult:
    assertion: str
    iterations: int
    graph: RGA
    metrics: GraphMetrics
    decision: Optional[Verdict]
    feedbacks: list[CycleFeedback] = field(default_factory=list)
    tier: Tier = Tier.T2


class ReflectionEngine:
    """Ядро цикла рефлексии.

    Вход: assertion (утверждение из сессии/спеки/DOM)
    Выход: CycleResult с графом, метриками и решением.
    """

    def __init__(self, assertion: str, tier: Optional[Tier] = None,
                 log_dir: Optional[Path] = None):
        self.assertion = assertion
        self.graph = RGA()
        self.feedbacks: list[CycleFeedback] = []
        self._iteration = 0
        self._prev_convergence = 0.0
        self._stall_count = 0
        self._log_dir = log_dir

        # Определяем tier
        if tier:
            self.tier = tier
        else:
            self.tier, _ = classify_value(assertion, "concept")
        self.profile = get_profile(self.tier)
        self.max_depth = min(self.profile["why_depth"], MAX_DEPTH)

    def run(self) -> CycleResult:
        """Запустить полный цикл рефлексии."""
        t0 = time.monotonic()

        # Шаг 1: Создаём корневой grain из assertion
        root = self._create_assertion(self.assertion)
        self.graph.grains.append(root)

        # Шаг 2-4: Итеративный цикл генерации вопросов/ответов
        main_decision = None
        for i in range(MAX_ITERATIONS):
            fb = self._iterate(i)
            self.feedbacks.append(fb)

            # Лог feedback
            self._log_feedback(fb)

            if fb.stalling:
                fb.warnings.append(f"STALL: convergence не растёт {self._stall_count} циклов")
                if self._stall_count >= STALL_LIMIT:
                    fb.warnings.append(f"DEGRADE: снижаем глубину с {self.max_depth} до {max(1, self.max_depth-1)}")
                    self.max_depth = max(1, self.max_depth - 1)

            # Шаг 5: Проверка метрик — достаточно ли?
            metrics = self.graph.metrics()
            if metrics.convergence_rate >= CONVERGENCE_TARGET:
                fb.warnings.append(f"CONVERGED: {metrics.convergence_rate:.0%} >= {CONVERGENCE_TARGET:.0%}")

            # Шаг 6: Decision
            if i >= MAX_ITERATIONS - 1 or metrics.convergence_rate >= CONVERGENCE_TARGET:
                main_decision = self._decide(metrics)
                break

        elapsed = (time.monotonic() - t0) * 1000
        metrics = self.graph.metrics()

        return CycleResult(
            assertion=self.assertion,
            iterations=self._iteration,
            graph=self.graph,
            metrics=metrics,
            decision=main_decision,
            feedbacks=self.feedbacks,
            tier=self.tier,
        )

    def _create_assertion(self, text: str) -> Grain:
        gid = "GRN_" + hashlib.md5(text.encode()).hexdigest()[:12]
        return Grain(grain_id=gid, text=text, source="assertion",
                     grain_type="assertion", confidence=0.5)

    def _iterate(self, iteration: int) -> CycleFeedback:
        """Одна итерация: generate questions → find answers → branch."""
        self._iteration += 1
        nodes_before = len(self.graph.questions) + len(self.graph.answers)
        metrics_before = self.graph.metrics()
        t0 = time.monotonic()

        warnings = []

        # 2a: Generate questions для grains без вопросов
        for grain in self.graph.grains:
            has_questions = any(
                q.parent_grain_id == grain.grain_id
                for q in self.graph.questions
            )
            if not has_questions and grain.grain_id:
                q = self._generate_questions(grain)
                if q:
                    self.graph.questions.extend(q)

        # 2b: Generate questions для answers без follow-up
        for answer in self.graph.answers:
            has_followup = any(
                q.parent_question_id == answer.question_id
                for q in self.graph.questions
            )
            if not has_followup and answer.confidence < 0.7:
                # Низкая confidence → ещё один уровень вопросов
                parent_q = next(
                    (q for q in self.graph.questions
                     if q.question_id == answer.question_id), None
                )
                if parent_q and parent_q.depth < self.max_depth:
                    followup = Question(
                        question_id=f"Q_{hashlib.md5((answer.answer_id + str(iteration)).encode()).hexdigest()[:12]}",
                        text=f"Уточнение к ответу: {answer.text[:50]}",
                        level="recursive",
                        parent_question_id=answer.question_id,
                        depth=parent_q.depth + 1,
                    )
                    self.graph.questions.append(followup)
                    self.graph.edges.append(Edge(
                        source_id=followup.question_id,
                        target_id=answer.question_id,
                        edge_type=EdgeType.GENERATES,
                    ))

        # 3: Найти ответы на вопросы без ответов
        for question in self.graph.questions:
            if question.status == "open":
                has_answer = any(
                    a.question_id == question.question_id
                    for a in self.graph.answers
                )
                if not has_answer:
                    answer = self._answer(question)
                    if answer:
                        self.graph.answers.append(answer)
                        question.status = "closed"
                        self.graph.edges.append(Edge(
                            source_id=answer.answer_id,
                            target_id=question.question_id,
                            edge_type=EdgeType.GENERATES,
                        ))

        # 4: Branch — новые вопросы от ответов с глубиной < max
        for answer in self.graph.answers:
            parent_q = next(
                (q for q in self.graph.questions
                 if q.question_id == answer.question_id), None
            )
            if parent_q and parent_q.depth < self.max_depth:
                branch_q = Question(
                    question_id=f"Q_{hashlib.md5((answer.answer_id + 'b' + str(iteration)).encode()).hexdigest()[:12]}",
                    text=f"Что из этого следует? ({answer.text[:40]})",
                    level="recursive",
                    parent_question_id=answer.question_id,
                    depth=parent_q.depth + 1,
                )
                self.graph.questions.append(branch_q)
                self.graph.edges.append(Edge(
                    source_id=branch_q.question_id,
                    target_id=answer.answer_id,
                    edge_type=EdgeType.REINFORCES,
                ))

        metrics_after = self.graph.metrics()
        nodes_after = len(self.graph.questions) + len(self.graph.answers)
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)

        # Проверка на stall
        conv_before = metrics_before.convergence_rate
        conv_after = metrics_after.convergence_rate
        stalling = conv_after <= conv_before
        if stalling:
            self._stall_count += 1
        else:
            self._stall_count = 0

        return CycleFeedback(
            iteration=iteration,
            elapsed_ms=elapsed_ms,
            nodes_before=nodes_before,
            nodes_after=nodes_after,
            convergence_before=conv_before,
            convergence_after=conv_after,
            stalling=stalling,
            warnings=warnings,
        )

    def _generate_questions(self, grain: Grain) -> list[Question]:
        """Генерирует вопросы к зерну на основе tier и heuristics."""
        questions = []
        if not grain.grain_id:
            return questions
        base_id = grain.grain_id[:8]

        # E14: Overkill check (всегда)
        questions.extend([
            Question(
                question_id=f"Q_{base_id}_e14a",
                text=f"Какие задачи концепт '{grain.text[:40]}' обслуживает?",
                level="E14", parent_grain_id=grain.grain_id, depth=1,
            ),
            Question(
                question_id=f"Q_{base_id}_e14b",
                text=f"Есть ли более лёгкая альтернатива?",
                level="E14", parent_grain_id=grain.grain_id, depth=1,
            ),
        ])

        # E21: Value-tier (если profile позволяет)
        if self.profile.get("check_eight"):
            questions.append(Question(
                question_id=f"Q_{base_id}_e21",
                text=f"Какой tier у этого объекта? (сейчас {self.tier.value})",
                level="E21", parent_grain_id=grain.grain_id, depth=1,
            ))

        # L5: Strategic value (если глубина >= 2)
        if self.max_depth >= 2:
            questions.append(Question(
                question_id=f"Q_{base_id}_l5",
                text=f"Как это влияет на рост качества системы?",
                level="L5", parent_grain_id=grain.grain_id, depth=2,
            ))

        for q in questions:
            self.graph.edges.append(Edge(
                source_id=q.question_id,
                target_id=grain.grain_id,
                edge_type=EdgeType.GENERATES,
            ))
        return questions

    def _answer(self, question: Question) -> Optional[Answer]:
        """Генерирует ответ на вопрос (детерминированный, без LLM)."""
        aid = f"A_{question.question_id[-12:]}"
        level = question.level

        if level == "E14":
            return Answer(
                answer_id=aid, question_id=question.question_id,
                text="Требуется анализ контекста. Fallback: принять с пониженной confidence.",
                source="fallback", confidence=0.5, relevance=0.5, urgency=1,
            )
        elif level == "E21":
            return Answer(
                answer_id=aid, question_id=question.question_id,
                text=f"Tier определён как {self.tier.value}",
                source="rga_schema", confidence=0.8, relevance=0.7, urgency=0,
            )
        elif level == "L5":
            return Answer(
                answer_id=aid, question_id=question.question_id,
                text="Это улучшает долгосрочное качество системы через цикл рефлексии.",
                source="rga_cycles", confidence=0.6, relevance=0.5, urgency=1,
            )
        else:
            return Answer(
                answer_id=aid, question_id=question.question_id,
                text="Требуется дополнительный анализ.",
                source="fallback", confidence=0.3, relevance=0.3, urgency=2,
            )

    def _decide(self, metrics: GraphMetrics) -> Verdict:
        """Decision на основе метрик графа."""
        if metrics.convergence_rate >= CONVERGENCE_TARGET and metrics.answer_quality > 0.7:
            return Verdict.ADOPT
        elif metrics.leaf_ratio > 0.7:
            return Verdict.DEFER
        elif metrics.convergence_rate < 0.3:
            return Verdict.REJECT
        else:
            return Verdict.SIMPLIFY

    def _log_feedback(self, fb: CycleFeedback) -> None:
        """Пишет feedback в watcher.log (если log_dir указан)."""
        if not self._log_dir:
            return
        log_path = self._log_dir / "watcher.log"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "event": "rga_cycle",
                    "iteration": fb.iteration,
                    "latency_ms": fb.elapsed_ms,
                    "nodes_delta": fb.nodes_after - fb.nodes_before,
                    "convergence_rate": fb.convergence_after,
                    "stalling": fb.stalling,
                    "warnings": fb.warnings,
                }) + "\n")
        except Exception:
            pass  # fail-open


# ============================================================================
# CLI
# ============================================================================
def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="RGA cycle runner")
    p.add_argument("assertion", help="Assertion to reflect on")
    p.add_argument("--tier", choices=["T0", "T1", "T2", "T3", "T4"], default=None)
    p.add_argument("--json", action="store_true")
    p.add_argument("--log-dir", type=Path, default=None)
    args = p.parse_args(argv)

    engine = ReflectionEngine(assertion=args.assertion, tier=args.tier, log_dir=args.log_dir)
    result = engine.run()

    if args.json:
        import json as j
        print(j.dumps({
            "assertion": result.assertion,
            "iterations": result.iterations,
            "tier": result.tier.value,
            "decision": result.decision.value if result.decision else None,
            "metrics": {
                "convergence_rate": result.metrics.convergence_rate,
                "leaf_ratio": result.metrics.leaf_ratio,
                "answer_quality": result.metrics.answer_quality,
                "depth_max": result.metrics.depth_max,
                "total_nodes": result.metrics.total_nodes,
            },
            "feedbacks": [
                {"iteration": f.iteration, "latency_ms": f.elapsed_ms,
                 "convergence_after": f.convergence_after,
                 "stalling": f.stalling, "warnings": f.warnings}
                for f in result.feedbacks
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"Assertion: {result.assertion[:60]}")
        print(f"Tier:      {result.tier.value}")
        print(f"Iter:      {result.iterations}/{MAX_ITERATIONS}")
        print(f"Decision:  {result.decision.value if result.decision else 'N/A'}")
        print(f"Metrics:   convergence={result.metrics.convergence_rate:.0%} "
              f"leaf={result.metrics.leaf_ratio:.0%} "
              f"quality={result.metrics.answer_quality:.2f}")
        print(f"Feedbacks: {len(result.feedbacks)}")
        for fb in result.feedbacks[:3]:
            stall = " STALL" if fb.stalling else ""
            warn = f" WARN: {fb.warnings[0][:40]}" if fb.warnings else ""
            print(f"  [{fb.elapsed_ms:6.1f}ms] iter={fb.iteration} "
                  f"conv={fb.convergence_after:.0%}{stall}{warn}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
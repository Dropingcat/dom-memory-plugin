---
name: rga-analyst
description: >
  Reflexive Graph Architecture analyst. Принимает утверждение,
  строит граф вопросов-ответов, вычисляет метрики, выдаёт решение.
  Использует методологии: CHECK-EIGHT, почему-посему, GOOD/BAD,
  E14-E20 (overkill, provenance, landscape), E21 (value-tier).
category: meta
tags: [rga, reflection, graph, heuristic, analysis, decision]
metadata:
    provides: [rga, reflection, analysis, graph]
---

# RGA Analyst — Reflexive Graph Architecture

## Overview

RGA — надсущность управления и размышления. Не часть плана и не часть исполнения.
Работает ДО планирования (что стоит планировать?), ВО ВРЕМЯ (правильно ли идём?),
ПОСЛЕ (достигли ли ожидаемого?).

## Workflow

```
1. ASSERTION поступает (из спеки/сессии/DOM claim)
2. ANALYST генерирует N вопросов по методологии CHECK-EINT
3. Каждый вопрос -> ANSWER (от LLM / из DOM / из кода)
4. Каждый ответ порождает M новых вопросов (рекурсивно)
5. На фоне каждого узла строятся МЕТРИКИ
6. Агрегация метрик -> DECISION на нужном уровне
```

## Question templates

### E14: Overkill Check
- Какие задачи концепт обслуживает исходно?
- Какие задачи У НАС сейчас?
- Есть ли более лёгкий способ?

### E21: Value-Tier
- К какому tier относится объект? (T0-T4)
- Какой профиль эвристик применить? (глубина, gates, budget)

### L1-L5 (ЦНУ)
- L1: Что получим? (конкретный артефакт)
- L5: Для чего глобально? (рост качества)

## Termination criteria

- convergence_rate >= 0.9 (вопросов закрыто)
- max iterations = 10
- depth > 5

## Output format

```json
{
  "assertion": "...",
  "tier": "T2",
  "questions": [
    {"question_id": "Q_...", "text": "...", "level": "E14", "status": "closed"}
  ],
  "answers": [...],
  "decisions": [{"verdict": "ADOPT", "rationale": "..."}],
  "metrics": {"convergence_rate": 0.8, "depth_max": 3, "leaf_ratio": 0.2}
}
```

## Integration

- `scripts/rga_schema.py` — data structures
- `scripts/linkage_analyzer.py` — gap analysis
- `scripts/rga_cycles.py` — growth cycles
- `scripts/value_tier.py` — E21 classification
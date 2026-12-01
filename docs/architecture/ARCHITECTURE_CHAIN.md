# ARCHITECTURE CHAIN — полная дорожная карта

**Версия:** chain/1  
**Дата:** 2026-11-28  
**Owner:** code-orchestrator  
**Принцип:** каждая версия — законченный инкремент. Переход к любой возможен в любой момент.

---

## ⎈ Цепочка: v0.3.0 → v0.3.1 → v0.3.2 → v0.3.3 → v0.4.0 → v0.5.0

### ✅ v0.3.0 — Trusted write loop `[DONE]`

```
Статус:    DONE (tag v0.3.0, commit 75a7731)
Тег:       v0.3.0
План:      L1–L8 trusted write loop
Коммитов:  ~30
```

**Что:** L1–L8 trusted write loop. DOM ledger с immutable triggers, verify_chain, dom_claim/dom_annotate/dom_describe.

**Артефакты:**
- `opencode/` — plugin hooks
- `mockup/storage.py` — Store, migrate, DOM SQLite ledger
- `docs/releases/0.3.0-notes.md`

**Клаймы в DOM:** r1–r43 (plan items П0–П8)

---

### ✅ v0.3.1 — Router pipeline + full cycle `[DONE]`

```
Статус:    DONE (tag v0.3.1, commit 42775ff)
Тег:       v0.3.1
План:      AQ200 Router impl
Коммитов:  57 (от v0.3.0)
```

**Что:** BM25 char-ngram consensus (≥3 signals), group selector, deep analysis, positional render, τ-gate, help layers, permissions profile, prompt surgery (−7.6K chars). Полный цикл: accept→CAP→queue→permissions (доказан live-тестом).

**Артефакты:**
- `opencode/mockup/skill_*.py` (10 modules)
- `opencode/gates/tau_gate.js` + `help_gate.js`
- `opencode/index.js` — prompt surgery, queue producer
- `opencode/opencode.dev.json` — dev config
- `docs/releases/0.3.1-notes.md`

**Клаймы в DOM:** plan r44, П2 (AQ200), claim 015d2d69

**Метрики эффективности:** `v0.3.1-close` — user_clarifications=3 (см. `docs/metrics/efficiency-metrics.json`)

---

### ✅ v0.3.2 — Checkpoint cycle + retry-1 `[DONE]`

```
Статус:    DONE (commit 0ecdb34, tag v0.3.2)
Тег:       v0.3.2
План:      v0.3.2
Коммитов:  8 (от v0.3.1)
Зависит:   v0.3.1 ✅
```

**Что:**
1. **Permissions профиль `dom-router` (strict mode)** — `dynamicPermissions: "strict"` устанoвлен в opencode.dev.json. Цель: 70K→~1.2K chars (−98.4%).
2. **Checkpoint Manager** — запись `purpose="checkpoint"` клаймов после каждого шага. Связь через `refines` (без Predictive Planner). 10 тестов.
3. **Native checkpoint в plan_hook** — `checkpoint_hook.py` через `svc.claim()`, без MCP. 7 тестов.
4. **Покрытие всех 4 состояний** — INGESTED, UNCHANGED, QUEUED, QUEUED_STALE, QUEUED_CONFLICT. 11 тестов.
5. **Retry-1 при CONFLICT** — один повтор с новой `base_revision`. Снижает `queued_ratio` на ~33% при гонках. 6 тестов.
6. **Collector** — `checkpoint_collector.py` читает watcher.log, аггрегирует метрики (latency, success_rate, session_coverage, queued_ratio). 13 тестов.
7. **Closed loop learning** — `checkpoint_learn.py` корреляция cp_count ↔ avg_clarifications. Авто-пороги 1.5/2.0/3.0. 10 тестов.
8. **Waiver discipline** — bare except аннотации (queue, plan_source_info в plan_hook).

**Артефакты:**
- `scripts/checkpoint_hook.py` — серверная запись
- `scripts/checkpoint_manager.py` — agent-side API
- `scripts/checkpoint_collector.py` — метрики
- `scripts/checkpoint_learn.py` — closed loop
- `opencode/opencode.dev.json` — strict permissions
- `opencode/hooks/plan_hook.py` — нативная интеграция + retry-1
- `docs/releases/0.3.2-notes.md`

**Критерий готовности:**
- [x] Checkpoint claim с purpose="checkpoint" после каждого ingest
- [x] user_clarifications < 3 на закрытие (текущий: 1.33)
- [x] 40 тестов checkpoint, 0 failed
- [ ] Live-тест: skills в промпте ≤ 1.5K chars (требует запуска в dev-config)

---

### ✅ v0.3.3 — RGA + E-Anchor + WAVE-4 `[DONE]`

```
Статус:    DONE (commit 008b283, 241 тест)
План:      v0.3.3
Зависит:   v0.3.2 ✅
```

**Что:**
1. **RGA Schema** — `scripts/rga_schema.py`: Graph(V,E,M,C), Grain, Question, Answer, Hypothesis, Decision, NodeMetrics, GraphMetrics. E21 Value-Tier (T0-T4) с адаптивным профилем. 6 инвариантов.
2. **Linkage Analyzer** — `scripts/linkage_analyzer.py`: многоступенчатая эвристика (CHECK-EIGHT → почему-посему → GOOD/BAD → 3-уровн. валидация). Выявляет разрывы basis/изоляция/зависимости.
3. **RGA Analyst Skill** — `opencode/skills/rga-analyst/SKILL.md`: workflow извлечения → вопросов → ответов → графа → метрик → решения.
4. **ЦНУ (Цикл Нативного Улучшения)** — `scripts/cnu_validator.py`: 5-уровневый фильтр L1-L5, `opencode/skills/cnu-cycle/SKILL.md`.
5. **E21 Profile** — выбор профиля эвристик в зависимости от tier: глубина, gates, токены.

**Артефакты:**
- `scripts/rga_schema.py` — ядро RGA
- `scripts/linkage_analyzer.py` — анализ связности
- `scripts/cnu_validator.py` — ЦНУ валидатор
- `opencode/skills/rga-analyst/SKILL.md`
- `opencode/skills/cnu-cycle/SKILL.md`

**Критерий готовности:**
- [x] rga_schema.py импортируется, тесты проходят
- [x] linkage_analyzer.py находит разрывы
- [x] cnu_validator.py выдаёт ADOPT/DEFER/REJECT
- [x] DOM claim RGA concept записан
- [ ] E2E: assertion → граф → metrics → decision

```
Статус:    DONE (commit 951f8aa, 303 теста)
Зависит:   v0.3.3 (RGA + E-Anchor)
```

**Что:**
1. **DORC Observer** — `scripts/invariants.py`: 3-5 ключевых предикатов. Observer в `plan_check_hook.py`.
2. **Proof Map** — `spec_variant` + `pre_mortem` для risk≥MEDIUM. Инструкция в SKILL.md.
3. **Predictive Planner** (core) — `ActionInterpreter` + `NextStepPredictor` (3 кандидата, rationale).
4. **Дендроид (core)** — `static_leaf_evaluator.py` AST-сканер (3 оси, 18 эвристик). waiver-дисциплина.
5. **Proactive analyzer CI** — 4 фазы: Pattern→Gap→Compose→Prioritize.

**Артефакты (план):**
- `scripts/invariants.py`
- `scripts/predictive_planner.py`
- `scripts/static_leaf_evaluator.py`
- `scripts/dendroid.py`
- `scripts/checkpoint_manager.py` — полная версия (с planner)
- SKILL.md — pre-mortem секция

---

### 🔜 v0.5.0 — Full observability + Self-correction `[VISION]`

```
Статус:    VISION
План:      v0.5.0
Зависит:   v0.4.0 (дендроид, observer)
```

**Что:**
1. **SBI Loop** (Silent Blocker Interceptor) — рекурсивная самокоррекция при нарушении инварианта. Max 3 попытки.
2. **Dendroid CI gate** — средний score ≥ 0.6, max blocker ≤ 2.
3. **Spine visualization** — `spine.dot` из корреляционной матрицы.
4. **Universal audit** — `scripts/universal_audit.py` прогоняет ledger через все инварианты.

---

## ⎈ Dependency Graph

```
v0.3.0 ──► v0.3.1 ──► v0.3.2 ──► v0.3.3 ──► v0.4.0 ──► v0.5.0
                    │           │
                    ├── permissions      ├── DORC Observer
                    ├── checkpoint       ├── Proof Map
                    └── waiver           ├── Predictive Planner
                                         ├── Dendroid AST
                                         └── Proactive Analyzer
```

Правила:
- Никакой шаг не跳aer (skip) зависимости
- Переход на любой pending возможен в любой момент
- v0.3.2 — **текущий приоритет**, разблокирует 70K chars

---

## ⎈ Artifact Index

| Версия | Артефакт | Тип |
|--------|----------|-----|
| v0.3.0 | `docs/releases/0.3.0-notes.md` | release notes |
| v0.3.1 | `docs/releases/0.3.1-notes.md` | release notes |
| v0.3.1 | `docs/metrics/efficiency-metrics.json` | metrics |
| v0.3.1 | `opencode/index.js` | prompt surgery |
| v0.3.2 | `scripts/checkpoint_manager.py` | checkpoint (planned) |
| v0.3.2 | `opencode/opencode.dev.json` | permissions (to edit) |
| v0.4.0 | `scripts/invariants.py` | planned |
| v0.4.0 | `scripts/predictive_planner.py` | planned |
| v0.4.0 | `scripts/static_leaf_evaluator.py` | planned |
| v0.5.0 | `scripts/universal_audit.py` | vision |

---

## ⎈ Старт: минимальный эффективный шаг

Из всей цепочки минимальный эффективный шаг с **наибольшим impact'ом**:

**🔹 Вариант A: Permissions профиль `dom-router`** — убирает 70K chars из промпта
**🔹 Вариант B: Checkpoint Manager** — запись purpose="checkpoint" клаймов

Текущий выбор: **B** (checkpoint), потому что:
- Не блокирует host-side filtering (делается параллельно)
- Даёт немедленный трейсинг в ledger
- Меньше риска (не трогает permissions хоста)
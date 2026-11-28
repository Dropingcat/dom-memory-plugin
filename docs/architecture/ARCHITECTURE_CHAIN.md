# ARCHITECTURE CHAIN — полная дорожная карта

**Версия:** chain/1  
**Дата:** 2026-11-28  
**Owner:** code-orchestrator  
**Принцип:** каждая версия — законченный инкремент. Переход к любой возможен в любой момент.

---

## ⎈ Цепочка: v0.3.0 → v0.3.1 → v0.3.2 → v0.4.0 → v0.5.0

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

### 🔜 v0.3.2 — Host-side filtering + Checkpoint claims `[NEXT]`

```
Статус:    PENDING
План:      v0.3.2
Приоритет: P1
Зависит:   v0.3.1 ✅
```

**Что:**
1. **Permissions профиль `dom-router` (strict mode)** — `dynamicPermissions: "strict"` устанoвлен в opencode.dev.json. Цель: 70K→~1.2K chars (−98.4%).
2. **Checkpoint Manager** — запись `purpose="checkpoint"` клаймов после каждого шага. Связь через `refines` (без Predictive Planner). 10 тестов, 0 failed.
3. **Waiver discipline** — bare except аннотации (уже частично: queue, plan_source_info в plan_hook).

**Артефакты (план):**
- `opencode/opencode.dev.json` — permissions profile (edit existing)
- `scripts/checkpoint_manager.py` — ~80 LOC
- `opencode/hooks/plan_hook.py` — checkpoint trigger after ingest

**Критерий готовности:**
- [ ] Live-тест: skills в промпте ≤ 1.5K chars
- [ ] Checkpoint claim с purpose="checkpoint" после каждого ingest
- [ ] user_clarifications < 3 на закрытие

---

### 🔜 v0.4.0 — DORC Observer + Proof Map `[NEXT + 1]`

```
Статус:    PENDING
План:      v0.4.0
Зависит:   v0.3.2 (permissions профиль)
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
v0.3.0 ──► v0.3.1 ──► v0.3.2 ──► v0.4.0 ──► v0.5.0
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
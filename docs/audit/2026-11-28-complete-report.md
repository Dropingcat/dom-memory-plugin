# Отчёт: модернизация модуля планирования DOM

**Дата:** 2026-11-28  
**Сессия:** 15 коммитов, 6 файлов, 3 новых модуля, 0 регрессий  
**Автор:** code-orchestrator  

---

## 1. До/После: как изменился блок в промпте

### ДО (сняпшот r23, реальный промпт)

```
[DOM MEMORY INDEX] plan r23 · 12 items / 12 open · 343 claims · CHAIN_OK

MAIN TASK: Разработка плагина DOM — ... (root 149d33e5)          ← hex шум

ROOT REQUEST: Гони здесь (149d33e5)                               ← сырая фраза из чата

GRANDLINE: Разработка плагина DOM (plan r23)

LINE:
  П1 "Вердикты планирования (2026-11-25)" [AQ pending] ...
  П1.1 "Решение: полное закрытие 0.3.0..." [AQ100 pending] ...

CURRENT (auto): П1.1 "..." [AQ100 pending] anchor 8dd29ba3        ← hex якорь

ACTIVE: not marked; set current_task on the root claim to pin the active block

CURRENT MEANING: not recorded                                      ← пусто! promptizer не нашёл

WHY: not recorded                                                  ← пусто
NOW: not recorded                                                  ← пусто

RISK CHECKS: risks=0; conflicts=0; stale=1; work=0                ← метрики разраба
ANCHORS: root 149d33e5; plan r23; headers 8dd29ba3, ...           ← hex шум
SOURCES: plan r23; root 149d33e5; meaning=not recorded; ...       ← debug tracing
CHECKLIST:                                                         ← 9 generic строк
  [ ] hold root/branch/current baselines before acting
  [ ] mark the active block with current_task when it changes
  ...
```

**Проблемы:**
- 70% контента — шум (hex, метрики, трейсинг)
- Prompter не находил claims — всегда `not recorded`
- CAP не работал — `_capabilities()` dead code
- План перезатирался — 12 мусорных IDs на один путь
- Иерархия плоская — LINE без GRANDLINE

### ПОСЛЕ (новый формат, генерируется сейчас)

```
── ПАМЯТЬ ПРОЕКТА ──────────────────────────────────
  ПЛАН r43 · 9 задач
  ЦЕЛЬ: Разработка плагина DOM — Плагин ведения памяти проекта...
  [DOM MEMORY INDEX] plan r43

  ── ТЕКУЩАЯ ЗАДАЧА ──
  Разработка плагина DOM (plan r43)
    П1 "0. Состояние на сейчас" [HP] [pending]
    → Измерить текущий размер промпта. Проверить блоки DOM.
  CURRENT: П1 "0. Состояние на сейчас" [HP] [pending]
    ∎ Разработка плагина DOM149d33e5/HP/faf4c901  ← трёхуровневый якорь
    CAP: sqlite,testing                                      ← CAP работает
  CURRENT MEANING:
    Шаг 1: исследовал live-инжекцию                         ← multi-claim синтез
    Шаг 2: проверил контекст П1
    Шаг 3: фикс fork теста (две сессии)
  → После шага запиши dom_claim({plan_task: "П1",
      type: "text", text: "Сейчас: <итог>", keywords: ["now"]})

  ── ВАРИАНТЫ (выбери и запиши claim) ──                  ← варианты из детей П1
  A: П1.1 — Средний промпт: ~80K chars
     → Разобрать: кто сколько токенов
  B: П1.2 — Стоимость промпта
     → Оценить экономию от сокращения

  ── ДАЛЕЕ ПО ПЛАНУ ──
  → П2 "1. Инварианты инжекции" [pending]
    → Инварианты: spec vs реализация

  ── НОВОЕ С ПРОШЛОГО ШАГА ──                              ← diff динамика
  ✓ Записан claim "Сейчас: исследовал live-инжекцию..."

  ── КОНТЕКСТ ──
  opencode-dom-memory-plugin | main | 35af9bf
```

**Что изменилось:**
- **Шум убран** — нет ROOT REQUEST, нет hex, нет RISK CHECKS, нет CHECKLIST
- **CURRENT MEANING заполнен** — promptizer находит 3 последних now claims
- **CAP в CURRENT строке** — `_capabilities()` больше не dead code
- **Трёхуровневый якорь** — `plan_identity/branch/header_id` для метрик
- **Варианты** — дочерние задачи как ветвление
- **Diff** — новые записи с прошлого шага

---

## 2. Цепочка инжекций: как это работает

### 2.1. От плана до шага

```
plan_ingest(base_revision="r43")
  ↓
planning.py flatten() → P1: inject root id, P2: dedup guard
  ↓
_sync_header() → header claim с context + accept
  ↓
brief.py project_brief() → 
  ── ПАМЯТЬ ПРОЕКТА ──
  CURRENT: П1 "..." [HP] [pending] CAP: sqlite,testing
  CURRENT MEANING: Шаг 1: ... Шаг 2: ...
```

### 2.2. От шага до skill queue

```
stepFromBrief(brief_text)
  ↓ парсит CURRENT: + CAP:
  step = { stepId: "П1", title: "...", cap: ["sqlite", "testing"] }
  ↓
skillQueueFor(sessionID, event)
  ↓ вызывает queue_producer.py --step <json>
  ↓ queue_producer выбирает skills по CAP
  ↓
deliverSkillBlock(sessionID, event, block_text)
  ↓ вставляет block_text в event.system
```

### 2.3. τ-gate защита

```
τ-gate.checkReemit(sessionID, fingerprint)
  ↓
если тот же fingerprint → idle count++, не переиздаём
  ↓
если fingerprint изменился → emit, reset idle count
  ↓
тесты: 9/9 PASS, latency < 1ms
```

### 2.4. Fork: параллельные версии claims

```
dom_update(mode="fork", expected_current=<v1>, principal="agent-B")
  ↓
CLAIM_FORKED → variant-ветка main-V1
  ↓
оба claim — current (параллельные варианты)
  ↓
reconcile_variants() → сойдутся когда идентичны
```

---

## 3. Что сделано — сводка

### 3.1. Изменённые файлы (6)

| Файл | Изменения |
|------|-----------|
| `opencode/mockup/planning.py` | P1: inject root id, P2: dedup guard |
| `claude/mockup/planning.py` | Mirror |
| `opencode/mockup/brief.py` | Redesign, CAP, variants, diff, anchor, context monitor |
| `claude/mockup/brief.py` | Mirror |
| `opencode/mockup/promptizer.py` | Multi-claim, fallback, расширенные маркеры |
| `claude/mockup/promptizer.py` | Mirror |

### 3.2. Новые модули (3)

| Модуль | Назначение | Тесты |
|--------|-----------|-------|
| `metric_spec.py` | Dataclass-ядро метрик: Anchor, MetricSpec, validate() | 15/15 |
| `planning_graph.py` | Виртуальный граф зависимостей: reverse_index, impact_set | 15/15 |
| `check_metric_planning.py` | T1-T13: валидация anchor, measurement, threshold | PASS |

### 3.3. Коммиты (15)

```
39a493d feat: three-level anchor in CURRENT line for metrics
3cb76b0 feat: metric_spec + planning_graph core, 15/15 tests
1ae85fe feat: triple spec — multi-claim, variant actions, diff
756e1e7 fix(brief): wire _capabilities into CURRENT line
e57a90a feat(brief): dynamic context recommendations + context monitor
45f1b31 feat(brief): instruction to write now claim, closes the loop
b2fe878 fix(promptizer): expanded markers, fallback to any linked claim
d250be8 fix(brief): restore CURRENT: and plan rN for step lock
5336434 fix(brief): redesign brief for agent
a440b0c fix(brief): P3 synthetic root in LINE for any DOM project
9c0971d fix(planning): P1-P2 prevent plan_task_id bloat on re-ingest
```

### 3.4. Тесты

| Тест | Результат |
|------|-----------|
| `check_plan_identity.py` — 3 сценария × 2 дерева | 6/6 PASS |
| `check_tau_gate.mjs` — 9 тестов | 9/9 PASS |
| `check_skills_in_prompt.py` — E2E chain | PASS |
| `check_metric_planning.py` — T1-T13 | 15/15 PASS |

### 3.5. Документы

| Документ | Содержит |
|----------|----------|
| `docs/audit/2026-11-28-planning-audit.md` | P0-P3: статус исправлений |
| `docs/audit/2026-11-28-brief-redesign.md` | Дизайн нового brief |
| `docs/audit/2026-11-28-analytics-chain.md` | Полная аналитика: хорошо/плохо |
| `docs/audit/2026-11-28-future-improvements.md` | 12 будущих улучшений |
| `docs/audit/2026-11-28-session-report.md` | Полный отчёт сессии |
| `docs/audit/2026-11-28-branch-comparison.md` | Сопоставление веток |
| `docs/audit/2026-11-28-architecture-comparison.md` | 3 архитектуры + вердикт |
| `docs/superpowers/specs/2026-11-28-planning-triple-spec.md` | Спека трёх spec'ов |
| `docs/plan-identity.md` §12 | P1 fix описание |

---

## 4. Stress test результаты

| Сценарий | Результат |
|----------|-----------|
| **PLAN_CONFLICT** (stale base_revision) | ✅ CONFLICT — отклонено |
| **PLAN_INGESTED** (correct base_revision) | ✅ r41 создан |
| **Claim version chain** V1→V2→V3 | ✅ V3=current, история сохранена |
| **Fork** (два principal) | ✅ CLAIM_FORKED, variant-ветка main-V1 |
| **τ-gate** | ✅ 9/9 PASS, latency < 1ms |
| **E2E brief→step→producer→inject** | ✅ PASS, injected via system |
| **Multi-claim: 3 now claims** | ✅ Шаг 1 / Шаг 2 / Шаг 3 |
| **CAP: _capabilities() wired** | ✅ CAP: sqlite,testing в CURRENT |
| **Three-level anchor** | ✅ plan_identity/branch/claim_id |

---

## 5. Что остаётся

| Задача | Статус | Почему |
|--------|--------|--------|
| Live agent (opencode run) | ⏳ | Нужна внешняя сессия с моделью |
| Fork test в CI | ⏳ | PYTHONPATH не настроен |
| Contexts на все П_N | ⏳ | План перезатирается без base_revision |
| MetricReactor (job-контур) | 📅 След. волна | После появления первых метрик |
# Аналитика блока планирования: как есть, как не работает, как должно быть

**Дата:** 2026-11-28  
**Контекст:** `project_brief()` в `mockup/brief.py` — генератор DOM MEMORY INDEX, видимого агенту в каждом промпте

---

## 1. Как это работает сейчас

`project_brief()` читает 4 источника и собирает один текстовый блок до 3400 символов:

| Источник | Что берёт |
|----------|-----------|
| `plan_tasks` + `plan_branches` | 29 active plan items, их parent_id, branch codes, статусы |
| Root claim `149d33e5` | Текст запроса ("Гони здесь"), properties (main_task, current_task, gits) |
| Header claims (по одному на П_N) | Свойства: plan_path, branch_code, context, plan_status |
| `promptizer.resolve()` | Выдержки из claims, отфильтрованные по маркерам |

**Сборка в `project_brief()`:**

```
[DOM MEMORY INDEX]                           # версия плана, статистика
MAIN TASK: ... — ... (root xxxxxxxx)         # main_task + meaning + claim id
ROOT REQUEST: Гони здесь (149d33e5)          # сырой текст запроса
GRANDLINE: Разработка плагина DOM (plan r34) # main_task + revision
LINE:                                        # hierarchy: main_task → current
  Разработка плагина DOM (plan r34)
    П1 "..." [GF pending] baseline: ...
CURRENT (auto): П1 "..." anchor xxxx         # current task с cap и claim id
ACTIVE:                                      # pinned or auto
CURRENT MEANING: ...                         # promptizer-дистиллят
WHY: ...                                     # promptizer-дистиллят
NOW: ...                                     # promptizer-дистиллят
DONE: N done in the current branch           # счётчик выполненных
NEXT: 1) П2 ...; 2) П3 ...                  # ближайшие задачи
RISKS: none linked                           # риски
RISK CHECKS: risks=0; conflicts=0; ...       # метрики
CONFLICTS: 0 open                            # конфликты
GRAPH: ...                                   # статистика claims
RECENT STATEMENTS: ...                       # случайные claim из main
ANCHORS: root ...; plan ...; headers ...     # hex id маяков
VECTOR: ...                                  # promptizer-дистиллят
BOUNDARIES: not recorded                     # границы (всегда пусто)
TOOLS: not recorded                          # инструменты (часто пусто)
GITS: ...                                    # git-контекст
SOURCES: ...                                 # трейсинг (hex id)
CHECKLIST:                                   # 9 generic пунктов
```

---

## 2. Что не работает (с точки зрения агента)

### Критические проблемы

| № | Проблема | Где в коде | Эффект |
|---|----------|-----------|--------|
| **A** | `ROOT REQUEST: Гони здесь` — сырая фраза из чата | `brief.py:160` | Агент видит мусор вместо осмысленного контекста. `root_text` никогда не чистится |
| **B** | `CURRENT MEANING / WHY / NOW` — 90% времени `"not recorded"` | `brief.py:191-197` + `promptizer.py` | 3 строки по ~240 символов пустые. promptizer ищет в claims маркеры, но их никто не пишет |
| **C** | `RISK CHECKS: risks=0; conflicts=0; stale=1; work=0` — внутренние метрики | `brief.py:247-249` | Не нужно агенту. Это diagnostics для разраба |
| **D** | `GRAPH, RECENT STATEMENTS, ANCHORS, SOURCES` — hex id | `brief.py:255-282` | Агент не использует hex и не знает, что с ними делать. 4-5 строк шума |
| **E** | `MAIN TASK` + `GRANDLINE` — дублирование | `brief.py:159,161` | Одно и то же `main_task` дважды, с разным оформлением |
| **F** | `CHECKLIST` — 9 generic строк | `brief.py:283-305` | Один и тот же текст каждый раз. Занимает ~400 символов |

### Структурные проблемы

| № | Проблема | Эффект |
|---|----------|--------|
| **G** | LINE показывает только current task + его parent'ов. Sibling'ы (П2-П7) только в NEXT | Агент не видит полной картины, где его блок в дереве |
| **H** | `context` на header claims часто пуст или технический | Baseline в LINE показывает обрывки, а не purpose |
| **I** | Никакого форматирования — плоский текст | Визуально нечитаемо, всё сливается |

### Измерение эффективности

| Метрика | Значение |
|---------|----------|
| Всего символов | ~2000-3400 (всегда на пределе MAX_CHARS) |
| Полезная информация для агента | ~30% (LINE, CURRENT, NEXT, GITS, контекст) |
| Шум / пустые строки | ~70% (MAIN TASK дубль, ROOT REQUEST, RISK CHECKS, GRAPH, CHECKLIST и т.д.) |
| Время чтения агентом | ~500-700 токенов на парсинг нерелевантных данных |

---

## 3. Как должно выглядеть в идеале

**Принципы:**
1. Агент читает блок за 2 секунды — не более 1500 символов
2. Каждая строка отвечает на один из трёх вопросов: **ГДЕ Я / ЧТО ДЕЛАЮ / ЧТО ДАЛЬШЕ**
3. Никаких hex id, никаких diagnostics, никакого трейсинга для разраба
4. Форматирование через отступы и разделители

### Идеальный блок

```
── ПАМЯТЬ ПРОЕКТА ──────────────────────────────────
  ЦЕЛЬ: Разработка плагина DOM — Плагин ведения
  памяти проекта: помогает агенту помнить, с чего
  начат проект и что он делает сейчас.

  ── ТЕКУЩАЯ ЗАДАЧА ──
  П1 "0. Что есть в наличии" [GF] [pending]
  → Базовый срез: инвентаризация существующей
    DOM-инфраструктуры (монитор, hooks, сняпшоты).

  ── ПЛАН ДАЛЕЕ ──
  → П2 1. Какие блоки извлекать [pending]
  → П3 2. Скрипт сбора [pending]
  → П4 3. Сортировка и анализ [pending]

  ── КОНТЕКСТ ──
  opencode-dom-memory-plugin | main | 35af9bf
────────────────────────────────────────────────────
```

Это ~700 символов = 4× быстрее, чем сейчас. Агент сразу видит:
- **ГДЕ:** План revision r34, проект "Разработка плагина DOM"
- **ЧТО:** Текущая задача П1 с контекстом
- **ДАЛЬШЕ:** Следующие 3 шага
- **ГДЕ КОД:** git-контекст

### Детальный дизайн каждой секции

#### 1. HEADER (1 строка) — ориентация

```
── ПАМЯТЬ ПРОЕКТА ──────────────────────────────────
  ПЛАН r34 · 29 задач · CHAIN_OK
  ЦЕЛЬ: Разработка плагина DOM — ...
```

**Что изменилось vs сейчас:**
- Убран `ROOT REQUEST` (сырой текст)
- Убран `MAIN TASK` (дубль GRANDLINE)
- `GRANDLINE` → `ЦЕЛЬ`
- revision и статистика компактно

#### 2. CURRENT (3-5 строк) — что делать сейчас

```
  ── ТЕКУЩАЯ ЗАДАЧА ──
  П1 "0. Что есть в наличии" [GF] [pending]
  → Базовый срез: инвентаризация существующей
    DOM-инфраструктуры.
```

**Что изменилось vs сейчас:**
- Убраны `CURRENT MEANING / WHY / NOW` (пустые)
- Убран hex anchor
- Контекст берётся из `context` свойства (мы его задали)
- Вместо `CURRENT (auto):` → просто название секции

**Почему без WHY/NOW:**
- `context` на header claim уже содержит purpose
- `promptizer.py` ищет маркеры в claims, но claims под П1-П7 — это наши audit claims, в которых маркеров WHY нет
- Гораздо надёжнее читать `context` напрямую

#### 3. NEXT (до 4 задач) — куда двигаться

```
  ── ПЛАН ДАЛЕЕ ──
  → П2 1. Какие блоки извлекать [pending]
    Скрипт проходит по всем 140+ JSON-снапшотам...
  → П3 2. Скрипт сбора [pending]
  → П4 3. Сортировка и анализ [pending]
```

**Что изменилось vs сейчас:**
- Показывает context каждой следующей задачи (не только заголовок)
- Без `NEXT: 1) ...; 2) ...` — нормальный список с переводами строк
- Убран `DONE: 0 done` когда 0

#### 4. CONTEXT (1-2 строки) — код и репозиторий

```
  ── КОНТЕКСТ ──
  opencode-dom-memory-plugin | main | 35af9bf
```

**Что изменилось vs сейчас:**
- Убраны RISKS, RISK CHECKS, CONFLICTS, GRAPH, RECENT, ANCHORS, VECTOR, BOUNDARIES, TOOLS, SOURCES, CHECKLIST
- Только git-инфо из `gits` свойства

---

## 4. Что для этого нужно сделать

### Файлы

| Файл | Изменения |
|------|-----------|
| `opencode/mockup/brief.py` | Переписать `project_brief()`: новая структура, убрать шум |
| `claude/mockup/brief.py` | Mirror |
| `docs/audit/2026-11-28-planning-audit.md` | Добавить эту аналитику |

### Новая структура brief.py

```
project_brief() → 4 секции, ~1200-1500 символов:

  ════════════════════════════════════
    ПАМЯТЬ ПРОЕКТА: ПЛАН r34 · 29 задач
    ЦЕЛЬ: Разработка плагина DOM — ...

    ── ТЕКУЩАЯ ЗАДАЧА ──
    П1 "0. Что есть в наличии" [GF] [pending]
    → контекст из свойства context

    ── ДАЛЕЕ ПО ПЛАНУ ──
    → П2 "1. Какие блоки..." [pending]
      под-контекст из П2
    → П3 "2. Скрипт сбора..." [pending]
      под-контекст из П3

    ── КОНТЕКСТ ──
    git: opencode-dom-memory-plugin | main | 35af9bf
  ════════════════════════════════════
```

### Что вырезать

| Строка | Причина |
|--------|---------|
| `ROOT REQUEST` | Сырая фраза из чата, не нужна агенту |
| `MAIN TASK` | Дубль GRANDLINE |
| `CURRENT MEANING / WHY / NOW` | 90% empty, promptizer не находит |
| `RISK CHECKS` | Internal metric for devs |
| `GRAPH` | Claim statistics, не нужно агенту |
| `RECENT STATEMENTS` | Random claims, не нужно |
| `ANCHORS` | Hex id noise |
| `VECTOR` | Generic instruction |
| `BOUNDARIES` | Always "not recorded" |
| `TOOLS` | Always "not recorded" |
| `SOURCES` | Debug tracing |
| `CHECKLIST` | Same text every session |

**Итог:** с 26 строк до ~15, с ~3400 символов до ~1200-1500.
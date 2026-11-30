# Meta-Analyst Report: 3 незакрытые задачи модуля планирования

**MODE:** full  
**scope:** all  
**depth:** 3  
**Дата:** 2026-11-30

---

## context

Проведён полный цикл модернизации модуля планирования DOM-memory-plugin: аудит P0-P3, V4 property inheritance, brief redesign (handoff/breadcrumb/CAP/variants/diff), promptizer multi-claim, metric_spec + planning_graph, card coverage pipeline, stress test (fork/PLAN_CONFLICT/τ-gate/E2E), sync dist → baseline. 39/39 тестов PASS. 3 задачи открыты: (1) skill_select import молча падает в dist, (2) план r1 пуст — breadcrumb/diff без данных, (3) контексты П2-П9 не заданы после рестарта.

---

## knowledge_boundary

### known_facts
1. `brief.py` в dist теперь с относительным импортом (`from .skill_select import`) — synced 30.11
2. `capabilities.json` synced в dist — CAP больше не падает с ModuleNotFoundError
3. E2E `check_skills_in_prompt.py` PASS в source-контексте (queue=3 items)
4. Live сняпшот r63 показывает старый формат — dist код новый, данные старые
5. План в baseline DB: r63, 32 задачи. План в dev DB: r1, 18 задач (после рестарта)
6. 786 claims в baseline DB привязаны к r63 plan_task_ids
7. Контекст-монитор работает — показывает 7 аномалий (П2-П9 без context)
8. `plan_ingest(mode="partial", contexts={...})` — механизм установки контекстов существует
9. `dom_claim` с `keywords:["now"]` — механизм записи шагов существует
10. `base_revision` в `plan_ingest` — механизм сохранения plan_task_id существует

### unknown_assumptions
1. Неизвестно, запускался ли `sync_from_upstream.py` + `build_zip.py` после наших ручных копирований
2. Неизвестно, какой именно DB path используют хуки в live сессии (baseline или dev)
3. Неизвестно, перезапускалась ли сессия после sync dist
4. Неизвестно, подхватывает ли hook новый brief.py при перезапуске или кеширует старый
5. Неизвестно, работает ли относительный импорт `from .skill_select` в dist-контексте (не тестировалось после sync)

### critical_gap
**Главный пробел:** нет smoke-теста, который запускает `project_brief()` против dist-кода с dist-БД. Все тесты — source-контекст. Dist-контекст (где реально работают хуки) не покрыт ни одним тестом. Это значит: "код synced" ≠ "хуки подхватили".

---

## check_eight

### Задача 1: skill_select import

| Q | Ответ |
|---|-------|
| q1_what_done | Относительный импорт (`from .skill_select`) в обоих зеркалах + synced в dist |
| q2_why_good | Fail-open не крашит brief. CAP работает (skill_router — уже относительный). 1 строка — минимальный фикс |
| q3_why_bad | Advisory/queue невидимы в dist до фикса. Целая подсистема (card coverage) мертва в production-контексте |
| q4_blocker | **MINOR** — не блокирует основной цикл (brief работает, CAP работает). Подсистема улучшения, не критический путь |
| q5_helps | Да — после фикса агент видит карточки и очередь скилов в brief |
| q6_strengthen | Добавить smoke test: `python -c "from mockup.brief import project_brief"` против dist-кода с dist-БД |
| q7_change | Импорт — менять не нужно (фикс уже сделан). Нужно добавить тест dist-контекста |
| q8_new_entities | `dist_smoke_test.py` — новый тест (1 файл, ~20 строк) |

### Задача 2: план r1 пустой

| Q | Ответ |
|---|-------|
| q1_what_done | `dom_start` → `plan_ingest(mode="full")` → r1, 18 задач. `dom_claim` с now для П1 написан |
| q2_why_good | Чистый старт без конфликтов с r63. Изоляция проектов. Breadcrumb заработает после следующего brief |
| q3_why_bad | 786 claims из r63 не видны в r1. Breadcrumb/diff пусты до первого now claim. История шагов потеряна при рестарте |
| q4_blocker | **MAJOR** — breadcrumb/diff = обратная связь шагов. Без данных агент не видит цепочку. Угрожает грандлайну |
| q5_helps | Частично — claim для П1 написан, но нужен для КАЖДОГО шага, не только первого |
| q6_strengthen | Инструкция в brief уже есть («После шага запиши dom_claim»). Нужно: автоматическая запись claim через hook после каждого tool call |
| q7_change | Не менять механизм — он работает. Изменить: `dom_start` должен принимать `base_revision` для миграции claims |
| q8_new_entities | `claim_auto_hook` — хук после tool call, пишет now claim автоматически |

### Задача 3: контексты П2-П9

| Q | Ответ |
|---|-------|
| q1_what_done | План переинжектирован без contexts. Контекст-монитор показывает 7 аномалий |
| q2_why_good | Монитор работает — аномалии видимы, не молчаливая потеря. Механизм `plan_ingest(contexts=...)` существует |
| q3_why_bad | 7 аномалий = шум в brief. Агент не знает «как» для 7 из 9 задач. П1 получил context вручную, остальные — нет |
| q4_blocker | **MINOR** — не блокирует цикл (П1 работает), но 7 задач без guidance = агент гадает |
| q5_helps | Да — после `plan_ingest(contexts={...})` brief покажет «Как: ...» для каждой задачи |
| q6_strengthen | Авто-генерация context из task title при ingest (если contexts не задан явно) |
| q7_change | `planning.py _sync_header`: если `context is None` и `title` есть — `context = title` как fallback |
| q8_new_entities | Нет — fallback контекст из title, 5 строк в planning.py |

---

## why_chains

### W-001: Почему dist-контекст не тестируется?

- **level_1_surface:** Тесты запускаются из source (`opencode/mockup/`), хуки — из dist (`dist/claude/dom-memory/mockup/`)
- **level_2_logic:** Тесты `check_*` добавляют source в `sys.path`. Dist-контекст имеет другой `sys.path` (без `mockup` как пакета) и другую БД (baseline vs dev)
- **level_3_architecture:** Билд-система (`sync_from_upstream` + `build_zip`) — единственный путь source→dist. Мы копировали вручную, минуя билд. Билд не запускался → dist никогда не валидировался
- **conclusion:** Нужен `dist_smoke_test.py` + запуск `sync_from_upstream.py` перед каждым деплоем

### W-002: Почему claims теряются при рестарте?

- **level_1_surface:** `dom_start` создаёт новый проект → `plan_ingest(mode="full")` без `base_revision` → `flatten()` генерирует новые plan_task_id
- **level_2_logic:** task_claims привязаны к plan_task_id. Новый id = старые claims не резолвятся. `base_revision` сохраняет id, но его не передали
- **level_3_architecture:** `dom_start` — точка входа для нового проекта, не предназначена для продолжения существующего. Нет команды "продолжить проект" — только "начать новый"
- **conclusion:** Нужен `dom_resume` или `dom_start(base_revision=...)` для продолжения, не перезапуска

### W-003: Почему контексты не заданы?

- **level_1_surface:** `plan_ingest` вызван без `contexts` параметра → `_sync_header` получает `context=None`
- **level_2_logic:** `planning.py` не генерирует fallback context из title — только явный `contexts` параметр. Скрипт рестарта был минимальным (через MCP, не наш скрипт)
- **level_3_architecture:** Контекст — server field, устанавливается только через `plan_ingest(contexts=...)` или `dom_annotate` (но `dom_annotate` отклоняет server fields). Единственный путь — явный параметр
- **conclusion:** Fallback в `_sync_header` (context = title при None) + `plan_ingest` всегда с `contexts` из title map

---

## good_bad_matrix

| alternative | good | bad | score | verdict |
|-------------|------|-----|-------|---------|
| **A: dist_smoke_test + sync_from_upstream** | 1 тест покрывает реальный контекст. Билд-система — канонический путь | Нужен запуск билда (1 команда). Не защищает от ручных копирований в будущем | 0.85 | **Принять** |
| **B: Оставить ручной sync** | Быстро (5 файлов за 1 команду) | Не верифицируется. Нет smoke test. Следующий sync — снова вручную | 0.30 | Отклонить |
| **C: Авто-sync при git commit (hook)** | Всегда синхронизировано. 0 ручных шагов | Сложность: git hook + path mapping. Может конфликтовать с parallel branch | 0.70 | **Принять как WAVE-2** |
| **A2: dom_start(base_revision=...)** | Сохраняет plan_task_id + claims. Нет потери истории | Требует изменения dom_start контракта. Parallel branch может не использовать | 0.80 | **Принять** |
| **B2: Миграция claims после старта** | Не меняет dom_start. Можно сделать скриптом | Post-hoc — claims в другой БД. Нужен cross-DB перенос | 0.40 | Отклонить |
| **A3: Fallback context = title в _sync_header** | 5 строк. Не требует явного contexts. Работает всегда | Контекст = заголовок (короткий), не полноценное описание | 0.75 | **Принять** |
| **B3: Явный contexts в dom_start** | Полноценные описания. Уже механизм есть | Кто-то должен написать 9 контекстов. Ручной шаг | 0.55 | Дополнение к A3 |

---

## wave_plan

### WAVE-1: dist smoke test + sync (сегодня, 30 мин)

| step | action | duration |
|------|--------|----------|
| 1 | `python tools/sync_from_upstream.py` — канонический билд | 5 мин |
| 2 | `python tools/build_zip.py` — собрать dist | 5 мин |
| 3 | Написать `dist_smoke_test.py`: `sys.path.insert(0, dist_mockup); from mockup.brief import project_brief; text = project_brief(svc); assert 'ПАМЯТЬ' in text` | 15 мин |
| 4 | Запустить против dist-БД | 5 мин |

**success_metric:** `dist_smoke_test.py` PASS — brief генерируется из dist-кода с dist-БД без ImportError

### WAVE-2: Авто-sync git hook (1 час)

| step | action | duration |
|------|--------|----------|
| 1 | Git hook: post-commit → `sync_from_upstream.py` для changed файлов в `opencode/mockup/` | 30 мин |
| 2 | Тест: изменение brief.py → auto-sync → dist_smoke_test PASS | 15 мин |
| 3 | Документировать в `docs/development.md` | 15 мин |

**success_metric:** изменение source → dist обновляется без ручного шага

### WAVE-3: dom_resume + context fallback (2 часа)

| step | action | duration |
|------|--------|----------|
| 1 | `dom_start(base_revision=...)` — продолжение проекта, не перезапуск | 30 мин |
| 2 | `_sync_header`: `if context is None: context = title` — fallback | 5 мин |
| 3 | `plan_ingest(mode="partial", contexts={titles})` для П2-П9 | 10 мин |
| 4 | Тест: рестарт → claims сохранены, контексты на всех задачах | 15 мин |

**success_metric:** после рестарта: breadcrumb показывает 3+ now claims, brief без аномалий контекста

### WAVE-4: claim auto-hook (1 день)

| step | action | duration |
|------|--------|----------|
| 1 | Hook: после каждого tool call → `dom_claim(keywords=["now"])` с текстом результата | 4 часа |
| 2 | Brief: breadcrumb автоматически заполняется | 0 (уже реализовано) |
| 3 | Тест: 3 tool calls → brief показывает 3 breadcrumb items | 1 час |

**success_metric:** после 3 шагов агент видит «ПУТЬ АГЕНТА: ✓ шаг1 ✓ шаг2 → шаг3»

---

## final_recommendation

**Делать прямо сейчас (WAVE-1, 30 мин):**
1. `sync_from_upstream.py` + `build_zip.py` — канонический билд, не ручное копирование
2. `dist_smoke_test.py` — единственный тест, который доказывает что dist работает
3. `_sync_header` fallback: `context = title` при None — 5 строк, убирает 7 аномалий

**blocked_until:** WAVE-1 должна завершиться до WAVE-2 (авто-sync зависит от работающего билда)

---

## do_not

1. НЕ копировать файлы вручную в dist — только через `sync_from_upstream.py`
2. НЕ вызывать `plan_ingest(mode="full")` без `base_revision` на существующем проекте — теряются claims
3. НЕ добавлять Pydantic — не в зависимостях (stdlib dataclasses)
4. НЕ менять fail-open контракт хуков — ошибка не должна блокировать сессию
5. НЕ удалять `try: from .skill_select` — ImportError должен ловиться, не крашить brief
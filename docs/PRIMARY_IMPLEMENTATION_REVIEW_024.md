# DOM Memory Plugin 0.2.4
## Ревью первостепенной реализации, аналитика и карты вариантов развития

**Дата анализа:** 20.11.2026  
**Объект:** загруженный `opencode-dom-memory-plugin.zip`  
**Базовая версия:** 0.2.4  
**Git baseline:** `f60cd845ebe930df2cb9ae56f24d68546e03eca2` (`f60cd84`)  
**Статус документа:** техническое ревью по исходному дереву; не является изменением архитектуры или разрешением на реализацию.

---

## 0. Резюме

DOM 0.2.4 уже содержит существенно больше, чем простое хранилище заметок: append-only claims и events, hash-chained ledger, процедуру submit/review/admit, версии утверждений, плановую проекцию, ветви, привязку claims к задачам, контекстные запросы, distillate pipeline, delivery outbox и read-side projections. Поэтому предложенная ранее архитектура «с нуля» не нужна и создала бы дублирование.

Главный вывод ревью: **первостепенная задача сейчас не добавление новых доменных сущностей, а закрепление надёжности и проверяемости уже существующих сквозных процедур**. Особенно важны согласованность ledger → projection → retrieval → host injection, корректная обработка отказов, изоляция проекта, тестируемость и честное обозначение границ доверия.

### Приоритетные результаты

| Приоритет | Область | Вывод | Рекомендуемое действие |
|---|---|---|---|
| P0 | Baseline и воспроизводимость | В архиве есть dirty working tree и незавершённые документы 0.2.5; фактическая граница релиза должна быть зафиксирована | Зафиксировать release baseline, отделить committed 0.2.4 от незакоммиченных материалов |
| P0 | Ledger и admission | Это центральный инвариант системы; уже реализованы immutable tables, reviews, transactions, events и hash chain | Добавить/закрепить сквозные тесты атомарности, replay, corruption и concurrent writers |
| P1 | Host ↔ Engine | Два host-порта используют общую модель, но интеграционные гарантии неодинаковы | Общий host contract suite + отдельные live smoke tests для каждого host |
| P1 | Plan identity / ingest | Сложная и уже развитая область: версии, root identity, stale protection, contexts, inbox | Усилить негативные E2E-тесты и проверку восстановления после частичного отказа |
| P1 | Retrieval / context | Есть `dom_context`, `dom_task_graph`, `dom_task_claims`, `dom_find`, `dom_plan_tree`, `dom_recall`; это основа будущего DCP | Не строить новый retrieval-модуль до аудита достаточности и полноты существующих views |
| P1 | Security / authority | Сам README и NOT_DONE признают отсутствие production auth; `by=user` не аутентифицирован | Явно закрепить single-owner/local trust boundary; не выдавать fixture identity за auth |
| P2 | Semantic distillation | Stage 3 имеет детерминированные V1–V8 gates, но семантическую эквивалентность не проверяет | Сохранить runtime как hard gate; LLM refinement держать на уровне агента с warrant/evidence и review |
| P2 | Capability state / tool injection | Полноценного реестра возможностей инструмента в 0.2.4 не подтверждено | Проектировать как отдельное расширение после стабилизации context contract |

**Рекомендация по порядку:** сначала P0, затем P1 в порядке ledger/admission → host integration → plan lifecycle → retrieval. Только после этого принимать RFC на новые модули.

---

## 1. Границы и метод ревью

### 1.1. Что исследовано

- Исходники OpenCode и Claude, включая общий Python engine в `mockup/`.
- `README.md`, `GET_STARTED.md`, `NOT_DONE.md`, `docs/plan-identity.md`, `docs/claim-brief.md`.
- `docs/superpowers/specs/2026-11-19-semantic-bridge-0.2.5.md` и соответствующий план реализации.
- Git metadata и незакоммиченные изменения в архиве.
- Схема SQLite и immutability triggers без анализа содержимого пользовательской базы.
- Часть host-free self-checks.

### 1.2. Что не делалось

- Код не изменялся.
- Не проводилось live-тестирование OpenCode или Claude Code в пользовательской среде.
- Не проверялись Linux/macOS.
- Не выполнялось production security assessment или penetration testing.
- Не исследовалось содержимое `.dom-memory/main/dom.sqlite3`; проверялись только структура и триггеры.
- Не подтверждалась фактическая работа внешнего OMH/Git/provider: соответствующие порты в коде описаны как fixture/simulation.

### 1.3. Уровни подтверждения

- **Код подтверждает** — обнаружено непосредственно в исходниках/DDL.
- **Тест подтверждает** — есть выполненный тестовый сценарий.
- **Документация заявляет** — указано в README/NOT_DONE/spec, но не проверено live.
- **Гипотеза/рекомендация** — вывод ревью, требует отдельной проверки или решения.

---

## 2. Фактическая карта 0.2.4

### 2.1. Основной поток записи Claim

```text
Host hook / MCP tool
        |
        v
server.py: dispatch + strict/lite tool surface
        |
        v
admission.Service
        |
        +--> claim_entry.py: claim / update / annotate / capture
        |          |
        |          v
        |      submit -> review -> admit
        |          |
        |          v
        |      immutable claims + reviews + transactions + events
        |
        +--> planning.py: plan ingest / plan identity / task links
        |
        +--> distillate.py: source -> v1 -> propose -> validate -> accept
        |
        +--> projections.py / read APIs
                   |
                   v
             context / task graph / find / recall / plan tree
```

Это не новая схема: она описывает фактическое распределение обязанностей в коде. `admission.Service` выступает координирующим сервисным слоем, `claim_entry` обслуживает claim lifecycle, `planning` — проекцию плана, `storage` — локальную SQLite authority, а `server` — публичную MCP поверхность.

### 2.2. Host-адаптеры

```text
Claude Code hooks -------------------+
                                     |
OpenCode plugin index.js + hooks ----+--> Python hook programs
                                     |          |
                                     |          v
                                     +----> shared mockup engine
                                                |
                                                v
                                          SQLite project DOM
```

Общий engine скопирован в `claude/mockup/` и `opencode/mockup/`. Следовательно, синхронность двух копий — отдельный release-инвариант. В репозитории есть `tools/sync_from_upstream.py`, но сам факт наличия скрипта не гарантирует, что каждый релиз действительно прошёл byte-equality проверку всех файлов.

### 2.3. Что уже существует и не нужно проектировать заново

| Функциональная область | Реализация в 0.2.4 | Архитектурный статус |
|---|---|---|
| Immutable Claim storage | `storage.py`: immutable tables и SQL triggers | Существующая основа |
| Append-only history | `events`, `reviews`, `transactions`, `claim_snapshots` | Существующая основа |
| Admission | `admission.py`: submit/review/admit, capabilities, integrity checks | Существующая основа |
| Claim versioning | `claim_entry.py`, `Service.update`, replacement/fork logic | Существующая основа |
| Plan tree | `planning.py`, `plan_tasks`, `plan_task_versions`, `plan_branches`, `task_claims` | Существующая основа |
| Context retrieval | `context_pack`, `task_graph`, `task_claims`, `find`, `plan_tree`, `recall` | Существующая основа |
| Statement capture/distillate | `distillate.py`, capture pack, V1–V8 validation | Существующая основа stage 3 |
| Delivery boundary | `delivery.py`, outbox/attempt/observation/ack tables | Существующая simulation-grade boundary |
| Host integration | OpenCode plugin + Claude hooks | Существующая, с разной степенью live validation |

**Следствие:** кандидаты `Claim Lifecycle`, `Planning Identity`, `Retrieval`, `Provenance` нельзя сразу создавать как отдельные параллельные модули. Сначала нужно определить, какие из их обязанностей уже закрыты текущими таблицами, событиями, процедурами и read APIs.

---

## 3. Ревью первостепенной реализации

### 3.1. Ledger, immutability и admission

**Подтверждено кодом:** `storage.py` определяет immutable таблицы и триггеры `BEFORE UPDATE` / `BEFORE DELETE`; для ряда таблиц защищены повторные вставки по primary и secondary unique keys. В схеме присутствуют `claims`, `events`, `reviews`, `transactions`, `claim_snapshots`, `idempotency`, `outbox`, `project_root`, `adoptions`, плановые таблицы и delivery evidence.

**Подтверждено кодом:** `admission.py` содержит `verify_chain`, digest-функции для claim/review rows, integrity gates, branch heads, idempotency и последовательность submit → review → admit.

**Оценка:** это наиболее важная часть DOM. Она должна считаться ядром базовой версии. Развитие должно усиливать гарантии, а не заменять append-only модель CRUD-слоем.

**Что требуется проверить следующими тестами:**
1. Любой отказ до commit не оставляет частичных claim/event/review/transaction записей.
2. Повтор одного запроса с тем же idempotency key возвращает тот же результат без дублирования.
3. Повтор с тем же ключом, но другим payload/scope корректно отклоняется.
4. Обрыв процесса на границах submit/review/admit восстанавливается без ложного принятия.
5. Повреждение event hash, predecessor hash, claim digest и review digest диагностируется раздельно.
6. Параллельные процессы не создают две противоречивые версии одного логического изменения.
7. Read-side projections не принимают неподтверждённые или частично записанные данные.

**Приоритет:** P0.

### 3.2. Claims: immutable и versioned

Claim не редактируется на месте. `dom_update` создаёт новую запись через штатную процедуру и фиксирует связь с предыдущей версией; annotations/events добавляют контекст отдельно. Это согласуется с пользовательской базовой линией и должно быть сохранено.

**Критическая оговорка:** immutable Claim не делает автоматически неизменяемыми все проекции, индексы и derived state. Следует отдельно тестировать соответствие:

```text
Claim vN --replacement/fork--> Claim vN+1
      |                            |
      +------ event lineage -------+
                   |
                   v
           current projection
```

**Не создавать:** mutable `Claim CRUD`, собственную таблицу `claim_versions` поверх уже существующей цепочки без доказанной необходимости, второй механизм annotation/property или альтернативную admission-процедуру.

**Приоритет:** P0 для тестирования инварианта; не отдельная новая функция.

### 3.3. Plan identity и plan ingest

В коде уже есть `plan_tasks`, `plan_task_versions`, `plan_branches`, `task_claims`, `plan_projection_state`, а `planning.py` реализует parsing, flattening, stable branch allocation и обновление проекции. `docs/plan-identity.md` документирует решение «root item is the plan»: переименование root означает новую идентичность, сохранение root title — ревизию того же плана.

В hook path добавлены ограничения на свежесть plan file, base revision, consumption stamp и передачу discussion context. Это значимая реализация, не просто будущая идея.

**Риск/ограничение:** идентичность плана зависит от root item. Новый смысловой план с тем же root title нельзя выразить однозначно без дополнительного явного сигнала. Это документировано как ограничение, а не обязательно дефект.

**Первоочередные тесты:**
- stale plan не перезаписывает более новую ревизию;
- два session одновременно пытаются ingest одну и ту же ревизию;
- одинаковый root, но иной плановый смысл — поведение явно определено;
- rename root → fresh plan IDs, прежние claims остаются в истории;
- partial ingest не архивирует не затронутые элементы;
- context-only change не создаёт ложную content revision;
- ошибка записи inbox job не теряет исходный job и даёт повторяемый результат.

**Приоритет:** P1.

### 3.4. Host integration и hook execution

`opencode/index.js` запускает Python hook programs через `spawnSync`, имеет timeout, выбирает свежий plan file из `~/.opencode/plan`, передаёт ограниченный хвост user/assistant discussion и инжектирует результат hook в модельный контекст. `plan_hook.py` и `plan_check_hook.py` — общие hook programs для обоих host-путей.

**Архитектурное замечание:** `spawnSync` блокирует event loop OpenCode plugin на время исполнения дочернего процесса. Это не обязательно немедленный функциональный дефект при текущем hook workload, но создаёт latency/availability риск, особенно при таймаутах или медленной SQLite/FS.

**Варианты:**
- A: оставить синхронный вызов, но сделать строгий короткий timeout, измерения latency, ограничение payload и graceful fallback;
- B: перейти на `spawn`/Promise с управляемым timeout, отменой и защитой от двойного запуска;
- C: вынести watcher/ingest в отдельный локальный процесс/daemon.

**Рекомендация:** A как минимальная стабилизация 0.2.4; B как предпочтительное развитие, если измерения показывают заметные задержки. C преждевременен: добавляет lifecycle процесса, health checks и IPC, а NOT_DONE прямо отмечает отсутствие daemon.

**Приоритет:** P1.

### 3.5. Retrieval и контекстная проекция

В 0.2.4 уже существуют `context_pack`, `task_graph`, `task_claims`, `find`, `plan_tree`, `recall`, `trace`, `diff`, `export`. Это функциональная основа для будущей задачи DOM — отдавать агенту нужную часть истории, а не заставлять его заново восстанавливать проект.

Однако текущая архитектура не доказывает автоматически, что получаемый пакет контекста достаточен для произвольной задачи. Нужно оценить не только поиск, но и полноту проекции: goal/plan position, relevant claims, dependencies, constraints, unresolved conflicts, prior work, tool capabilities и ссылки для расширения.

**Не делать сейчас:** новый универсальный RAG/graph retrieval слой. Он продублирует существующие query surfaces до того, как будет измерено их покрытие.

**Рекомендуемый следующий шаг:** провести retrieval audit на фиксированном наборе реальных сценариев: новая задача в ветви, повторная задача, продолжение частично выполненной операции, устаревший источник, конфликт claims, зависимость между ветвями, смена версии инструмента.

**Приоритет:** P1.

### 3.6. Distillate / semantic validation

`NOT_DONE.md` и `docs/claim-brief.md` задают важные границы: deterministic capture stem-based; extractive v1 — baseline; V1–V8 проверяют grounding/anchors/facts/negation и другие структурные признаки; runtime не умеет судить semantic equivalence. Это правильная граница ответственности: детерминированный runtime gate не должен притворяться семантическим экспертом.

Спецификация `semantic-bridge-0.2.5.md` вводит warrant и read-only audit. В загруженном дереве она помечена как approved design brief, но версия остаётся 0.2.4; исходники `distillate.py` не содержат эту новую функциональность. Следовательно, это **проект 0.2.5, не реализованная часть 0.2.4**.

**Рекомендация:** сохранить схему:

```text
source quote (immutable)
       |
       v
extractive v1
       |
       v
agent proposal + warrant + anchors
       |
       v
existing deterministic V1-V8 validation
       |
       v
review -> accept -> effective projection
```

LLM refinement остаётся исполнением агента; DOM хранит исходник, warrant, anchors, review и решение. Warrant сам по себе не доказывает истинность: он фиксирует объяснение агента и связывает его с версией/ревью.

**Приоритет:** P2 после P0/P1; спецификацию можно принять как RFC, но не смешивать с baseline 0.2.4.

### 3.7. Security и authority boundary

Документация прямо признаёт:
- `mockup/` — simulation-grade, не hardened service;
- нет production authentication;
- `by='user'` — атрибут, а не аутентификация;
- fixture identities и OMH/Git targets не являются внешним trust anchor;
- prompt-injection surface существует, поскольку hook output передаётся модели;
- `independent` review policy присутствует, но реальная независимая reviewer integration недостаточно проверена.

Это не повод переписывать ядро, но повод чётко ограничить заявляемые гарантии и определить локальную модель угроз.

**Минимальный пакет:**
1. Уточнить trust boundary: локальный single-owner / доверенная машина / доверенный проектный каталог.
2. Не трактовать `principal`, `role`, `by=user` как доказанную личность.
3. В hook injection помечать содержимое памяти как untrusted data; не превращать текст Claim в инструкции более высокого приоритета.
4. Разделить право чтения, предложения, review, admit и изменения project baseline.
5. Добавить тесты на вредоносные инструкции внутри claim/plan/source и на утечку между проектами.

**Приоритет:** P0 для формулировки границ доверия; P1 для тестов и укрепления.

---

## 4. Матрица первостепенных работ

| ID | Работа | Тип | Зависимости | Результат | Приёмка |
|---|---|---|---|---|---|
| R0-01 | Зафиксировать чистую базу 0.2.4 и отделить uncommitted artifacts | Baseline hygiene | Нет | Ясный commit/tag и release manifest | Версия, commit, hashes, diff и список незавершённых материалов зафиксированы |
| R0-02 | Сквозные ledger atomicity/replay tests | Core verification | R0-01 | Доказанные транзакционные гарантии | Fault injection на каждом write boundary; нет частичных admissions |
| R0-03 | Проверка hash-chain corruption и projection integrity | Core verification | R0-02 | Диагностируемая целостность | Раздельные коды повреждения; projection не выдаёт corrupt state как valid |
| R1-01 | Unified host contract tests | Integration | R0-01 | Один набор сценариев для Claude/OpenCode | Сравнение нормализованных результатов, byte equality engine |
| R1-02 | Plan ingest concurrency/recovery | Core extension tests | R0-02 | Надёжное восстановление плана | stale/base revision/inbox failure/retry покрыты E2E |
| R1-03 | Hook latency/failure budget | Host reliability | R1-01 | Измеренные latency и graceful fallback | p50/p95, timeout, child process cleanup, no duplicate ingest |
| R1-04 | Retrieval adequacy benchmark | Capability audit | R1-02 | Карта того, что контекст уже покрывает | Фиксированные задачи, recall/precision/trace completeness review |
| R1-05 | Threat model + injection tests | Security | R0-01 | Ясная локальная trust boundary | Untrusted claim не меняет policy/authority; project isolation tests |
| R2-01 | Semantic bridge 0.2.5 | Extension | R0/R1 stable | Warrant + read-only audit | Тесты review binding, legacy compatibility, read-only guarantee |
| R2-02 | Capability state / tool inventory | New module candidate | R1-04 | Актуальная карта доступных инструментов | Stale trigger, provider/version binding, provenance, capability freshness |
| R2-03 | DCP / Prior Work Resolution | Extension candidate | R1-04, R2-02 | Контракт контекста для агента | Задача не dispatch'ится при missing/stale required context |

---

## 5. Карты вариантов реализации

### 5.1. Ledger reliability

```text
Нужно усилить гарантии записи?
          |
          +--> A. Только тесты и инварианты
          |       + минимальное вмешательство
          |       - не закрывает обнаруженные race/transaction gaps
          |
          +--> B. Точечные исправления в storage/admission
          |       + сохраняет текущую архитектуру
          |       + адресно закрывает подтверждённые дефекты
          |       - требует migration/compatibility review при изменении схемы
          |
          +--> C. Новый event-store / storage backend
                  + потенциально другие гарантии
                  - замена ядра, миграция данных, новый failure surface
                  - не обосновано текущими данными
```

**Выбор ревью:** B после тестового подтверждения; A — обязательная первая подзадача. C отклонить на текущем цикле как непропорциональную замену базы.

### 5.2. Hook execution

```text
Hook latency / blocking
        |
        +--> A. spawnSync + timeout + metrics
        |       Минимальный hotfix, без смены модели
        |
        +--> B. spawn + Promise + timeout/cancel
        |       Неблокирующий host adapter, рекомендуемая цель
        |
        +--> C. отдельный daemon/watcher
                Долгоживущий процесс и IPC; только при подтверждённой потребности
```

**Выбор ревью:** A немедленно, B после замера или при фиксации event-loop latency; C не брать без эксплуатационного требования.

### 5.3. Plan identity

```text
План пришёл в DOM
      |
      +--> root identity + current guards (сейчас)
      |       + просто и детерминированно
      |       - новый смысл с тем же root неразличим
      |
      +--> явный plan_id / new_plan signal
      |       + различает новую работу и revision
      |       - требует источника сигнала и backward-compatible contract
      |
      +--> semantic identity classifier
              + может распознавать смысловые изменения
              - вероятностность, спорные решения, дополнительный review
```

**Выбор ревью:** сохранить root identity как baseline; исследовать explicit `new_plan` signal как узкое расширение. Semantic classifier не вводить в identity gate.

### 5.4. Retrieval / Development Context Projection

```text
Агенту нужен контекст задачи
       |
       +--> A. расширить существующие dom_context/task_graph/plan_tree
       |       + использует текущие API и graph
       |       + минимальная архитектурная стоимость
       |
       +--> B. DCP assembler поверх существующих read APIs
       |       + единый контракт: baseline, position, history, issues, tools
       |       + можно версионировать и тестировать отдельно
       |       - требует resolver и completeness checks
       |
       +--> C. новый независимый RAG/graph memory
               + гибкая индексация
               - дублирует данные/индексы и рискует рассогласованием
```

**Выбор ревью:** B как расширение/адаптер над существующими API; A — промежуточный этап. C отклонить до доказательства недостаточности текущего графа.

### 5.5. Semantic distillation

```text
Сохранить смысл source при сокращении
       |
       +--> A. Только deterministic gates V1-V8
       |       + воспроизводимо
       |       - не понимает смысл и warrant
       |
       +--> B. Agent-side candidate + warrant, DOM hard validation
       |       + отделяет семантическую работу от детерминированной проверки
       |       + audit trail сохраняется
       |       - warrant остаётся заявлением агента, не доказательством
       |
       +--> C. LLM внутри runtime validator
               + автоматическая семантическая оценка
               - недетерминизм, provider dependency, новые trust/latency costs
```

**Выбор ревью:** B; соответствует проекту `semantic-bridge-0.2.5`. C не рекомендуется.

### 5.6. Capability state / инструменты

```text
Как агент узнаёт доступные инструменты?
       |
       +--> A. Prompt text / ручная инструкция
       |       + просто
       |       - устаревает, не проверяет реальную доступность
       |
       +--> B. Capability Registry module
       |       + version/status/probe/docs/constraints/provenance
       |       + можно связывать с affected claims и revalidation triggers
       |       - нужен источник фактов о capability и freshness policy
       |
       +--> C. Перенести tool discovery в core
               + централизованно
               - смешивает память проекта и host/provider-specific runtime
```

**Выбор ревью:** B как модуль. Ядру оставить стабильный контракт хранения/ссылок/событий; адаптеры host/provider собирают фактическое состояние инструментов. Не записывать самоописание агента как проверенную capability.

---

## 6. Кандидатный контракт DCP без замены ядра

Будущая Development Context Projection должна собираться поверх существующих claims, plans, events и read APIs. Это не новая база памяти.

```text
DCP Request
  project_ref
  task_ref / branch_ref
  requested_scope
  required_context_classes
  max_context_budget
        |
        v
Existing DOM Read APIs
  dom_plan_status / dom_plan_tree
  dom_task_graph / dom_task_claims
  dom_context / dom_find / dom_recall
  dom_claim_versions / dom_diff
        |
        v
DCP Resolver (new adapter/module)
  current_position
  baseline_refs
  already_done
  active_decisions
  constraints_and_dependencies
  open_conflicts_and_gaps
  prior_work_resolution
  available_capabilities
  revalidation_triggers
  expand_by_reference
        |
        v
Completeness / Freshness Gate
        |
        +--> sufficient -> Execution Package
        |
        +--> insufficient/stale -> expand, investigate or request authority
```

### Обязательные свойства

- Краткая проекция не уничтожает полную историю: каждый элемент имеет устойчивый ref на исходный Claim/event/plan item.
- Агент расширяет контекст по конкретному ref через DOM, а не повторяет общий поиск.
- `already_done` и `do_not_repeat` должны иметь основания и scope, иначе они опасны.
- Изменение версии инструмента/source должно запускать адресную проверку зависимых выводов, а не полное повторное исследование.
- `context_sufficient` — проверяемое решение по обязательным полям, freshness и scope, а не самооценка агента.
- При недостаточном контексте DOM может не dispatch'ить задачу или отправить её на сбор недостающих данных.

**Статус:** архитектурное предложение; в 0.2.4 не считать реализованным.

---

## 7. Матрица Existing → Gap → Extension → Core Change

| Область | Existing | Возможный gap | Предпочтительное расширение | Когда менять core |
|---|---|---|---|---|
| Claim lifecycle | Immutable claims, update/replacement/fork, annotate | Полнота edge cases и UI/readability | Тесты, report/read adapter | Только если текущая схема не выражает требуемую связь/инвариант |
| Provenance | author/source refs, metadata, event lineage | Не все refs верифицируются как реальные источники | Source qualification adapter + audit | Если невозможно сохранить обязательный provenance через текущие event/property contracts |
| Semantic validation | V1–V8 deterministic gates | Нет semantic equivalence judgment | Agent-side warrant + review binding | Не переносить LLM judgement в ядро без отдельного решения |
| Plan identity | root identity, versions, branches, stamps | same-root new-plan ambiguity | explicit new_plan/plan_id adapter | Если нужен канонический идентификатор на уровне storage |
| Retrieval | existing graph/query APIs | Нет unified task-oriented projection contract | DCP assembler module | Если API не может отдавать необходимые immutable refs/snapshots |
| Capability state | host config/env and provider selection | Нет полной freshness-aware capability inventory | Capability Registry module | Только для универсальных capability records/events, не host probing |
| Security | fixture capabilities, integrity gates, local profiles | no production auth, prompt injection | threat model, host adapter, policy tests | Если требуется новая проверяемая identity/authorization primitive |
| Observability | logs, status, trace, audit-like views | нет общей метрики/health dashboard | observability module | Только если нужны атомарные события health в ledger |

---

## 8. Результаты проверки тестов в этой среде

Проверки запускались непосредственно из извлечённого архива с доступным системным Python. В окружении отсутствует пакет `mcp`; это ограничивает импорт/запуск части MCP server-level tests.

| Проверка | Результат в этой среде | Комментарий |
|---|---|---|
| `tests/smoke_cold_start.py` | PASS | Оба дерева: Claude и OpenCode |
| `tests/check_plan_context.py` | PASS | Оба дерева; 4 contexts, context-only update |
| `tests/check_inbox_status.py` | PASS | Оба дерева; queued/done/failed accounting |
| `tests/check_plan_identity.py` | PASS | Оба дерева; new plan/revision/partial mode |
| `tests/check_statement_capture.py` | PASS | Оба дерева; capture, anchors, dedupe, show |
| `tests/check_distillate_extract.py` | PASS | Оба дерева; extraction primitives |
| `tests/check_distillate_pipeline.py` | Не завершён | Запуск превысил доступное время; результат не засчитывать как PASS или FAIL |
| `tests/check_distillate_audit.py` | Не завершён | Не получен надёжный результат в рамках текущего запуска |
| `pytest` | Не запускался как полный suite | `mcp` отсутствует; NOT_DONE также указывает на отдельный venv workflow |
| OpenCode/Claude live | Не проверялось | Требуется host runtime |

**Итог тестирования:** 6 self-checks подтверждены PASS в обоих деревьях; 2 проверки stage 3 остаются без результата; полный pytest/live suite не подтверждён. Нельзя писать «все тесты зелёные» по результатам этого ревью.

---

## 9. Состояние репозитория и release hygiene

Архив содержит Git baseline `f60cd84`, но также показывает изменённые и untracked файлы:

- 10 engine-файлов в `claude/mockup/` и `opencode/mockup/` отмечены как modified;
- `git diff --ignore-cr-at-eol --stat` не показывает содержательных изменений: наблюдаемая разница в tracked файлах соответствует line-ending/CRLF представлению;
- присутствуют незакоммиченные `.opencode/` и документы `docs/superpowers/...`;
- есть spec/plan `semantic-bridge-0.2.5`, хотя VERSION остаётся 0.2.4;
- `pyproject.toml`, VERSION и package metadata относятся к 0.2.4.

Это не доказывает дефект приложения. Но для воспроизводимого ревью необходимо однозначно различать:

1. committed 0.2.4;
2. local working tree state;
3. approved design для 0.2.5;
4. реализованный и протестированный release artifact.

**Рекомендация:** перед следующей реализацией создать чистый baseline snapshot (tag/commit + hashes), а документы 0.2.5 хранить как RFC/planned change до реализации и тестирования.

---

## 10. Предлагаемая последовательность реализации

### Фаза 0 — Baseline freeze и test reproducibility

1. Зафиксировать commit/version и hash manifest для исходников и dist archives.
2. Разделить committed source, local config, generated files и RFC 0.2.5.
3. Восстановить maintainer Python venv по точным зависимостям.
4. Запустить полный список self-checks и pytest; записать версии Python/Node/OS.
5. Проверить byte equality общих engine-файлов Claude/OpenCode.

**Exit criteria:** baseline воспроизводим; каждый тест имеет PASS/FAIL/BLOCKED, а не неопределённый статус.

### Фаза 1 — Core integrity

1. Transaction fault-injection tests.
2. Idempotency/replay tests.
3. Hash-chain corruption tests.
4. Projection consistency tests.
5. Concurrency tests для конкурирующих update/plan ingest.

**Exit criteria:** нет частичного admission, повторяемость определена, corrupt state не маскируется как valid.

### Фаза 2 — Host and plan reliability

1. Единый contract suite для обоих host adapters.
2. Plan file freshness, stamp, base revision и cross-session cases.
3. Inbox retry/recovery и job idempotency.
4. Hook latency budget; после измерений решение spawnSync → async spawn.
5. Live smoke OpenCode и Claude отдельно.

**Exit criteria:** одинаковая семантика engine и предсказуемое host поведение.

### Фаза 3 — Retrieval adequacy

1. Подготовить corpus из типовых проектных сценариев.
2. Для каждого определить обязательные claims, plan items, dependencies, decisions и open issues.
3. Проверить `dom_context`, `task_graph`, `task_claims`, `find`, `plan_tree`, `recall`.
4. Измерить missing context, irrelevant context, stale refs и trace completeness.
5. Только по результатам определить минимальный DCP adapter.

**Exit criteria:** известны точные пробелы существующего retrieval, а не предполагаемые.

### Фаза 4 — Модули расширения

Порядок кандидатов:
1. DCP / Prior Work Resolution;
2. Capability Registry;
3. Semantic bridge 0.2.5;
4. Source qualification/provenance audit;
5. Independent review integration;
6. Security hardening extensions.

Порядок может измениться по результатам фаз 1–3. Он не является утверждённым roadmap релиза.

---

## 11. Архитектурные решения, предлагаемые к фиксации

| ID | Решение | Статус в этом ревью | Основание |
|---|---|---|---|
| ADR-R01 | 0.2.4 сохраняется как базовая архитектура; без замены ядра | Подтверждает пользовательскую базовую линию | Уже есть значимые механизмы и контракты |
| ADR-R02 | Claims остаются immutable; исправление/изменение — новый Claim через штатную процедуру | Подтверждено кодом и пользовательским требованием | Существующая event/replacement/fork модель |
| ADR-R03 | Сначала audit существующих API, потом новые retrieval/lifecycle modules | Рекомендация | Снижение дублирования |
| ADR-R04 | DCP строить поверх существующих read APIs как adapter/module | Кандидат | Минимальное воздействие на ядро |
| ADR-R05 | Capability Registry держать модулем; host adapters подтверждают runtime availability | Кандидат | Не смешивать проектную память с host-specific probing |
| ADR-R06 | LLM не является детерминированным runtime validator | Рекомендация | Соответствует ограничениям stage 3 |
| ADR-R07 | Fixture identity / `by=user` не считать production authentication | Уже заявленное ограничение | NOT_DONE.md и `ports.py` |
| ADR-R08 | До релиза обязательны reproducible test suite и byte-equality checks двух host trees | Рекомендация | Общий engine физически дублируется |

---

## 12. Открытые вопросы перед реализацией

1. Какая ветка/commit является фактическим рабочим baseline для следующего цикла: только `f60cd84` или также local uncommitted files?
2. Есть ли у пользователя maintainer venv и полный лог запуска двух stage-3 тестов? В текущем окружении они не подтверждены.
3. Какие источники/среды должны считаться авторитетными для Capability Registry: host MCP list, plugin manifest, executable probe, provider API, ручная декларация?
4. Должен ли DCP собираться только для текущего plan task или поддерживать произвольную исследовательскую/интеллектуальную операцию без plan item?
5. Какая граница доверия предполагается на ближайшем этапе: local single-owner, multi-agent on one machine, или shared project across users?
6. Нужно ли `new_plan` вводить как явный сигнал уже в следующем minor release, или root identity достаточно для текущих сценариев?

---

## 13. Итоговая рекомендация

Не начинать с новых модулей Claim Lifecycle, Planning Identity или отдельного Graph/RAG. Эти функции частично или существенно уже присутствуют в 0.2.4. Начать с трёх вещей:

1. **Доказать целостность текущего ядра:** immutable ledger, admission, idempotency, replay, concurrency и projections.
2. **Доказать непрерывность host-потока:** plan ingest, identity, hook reliability, cross-host parity и восстановление после отказов.
3. **Измерить качество текущего retrieval:** установить, какой контекст DOM уже умеет выдавать, чего не хватает и какие данные можно запросить адресно.

После этого DCP и Capability Registry можно вводить как модули, опирающиеся на реальные контракты 0.2.4. Semantic bridge 0.2.5 выглядит логичным отдельным расширением, но не должен незаметно попадать в baseline 0.2.4.

**Основное правило ревью:** сохранять существующее ядро; расширять только по выявленному пробелу; менять core только при доказанной невозможности закрыть пробел через существующие публичные контракты.

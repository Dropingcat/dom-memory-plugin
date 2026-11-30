# Карта веток и реестр замкнутости процессов Hermes-порта DOM-памяти (v0.3.2)

Назначение: не искать ветки и подветки заново. Вся документация порта живёт (1) здесь и (2) **ветвящимися подклаймами в базе** (см. конец), привязанными к плановым задачам (plan_task), а не к несуществующим «подветкам»-директориям.

## 0. Версии
- `VERSION` (корень) 0.3.2 — источник правды.
- `opencode/VERSION` 0.3.1 — дрейф (зафиксирован; runtime не читает VERSION).
- `hermes/VERSION` создан 0.3.2 в этом проходе.

## 1. Раскладка (что где)
| путь | что это |
|---|---|
| `hermes/hooks/llm_context.py` | pre_llm_call: сборка контекста (план-дискавери + duty + gates) |
| `hermes/hooks/gate_router.py` | tau/L7/permission + skill-queue + snapshot (пишет feedback/observability) |
| `hermes/hooks/skill_queue_producer.py` | CURRENT + ДАЛЕЕ(→next/then/future) + fallback контекста; делегирует engine/skill_select |
| `hermes/hooks/feedback_record.py` | JSONL-события + AQ500 мини-learner (inject→load/invoke → веса) |
| `hermes/hooks/metrics.py` | read-only агрегаты (AQ400) поверх observability+feedback JSONL |
| `hermes/hooks/observability.py` | per-turn снапшот (есть `predicted_next`, `user_phase`) |
| `hermes/engine/skill_select.py` | `select_step(step, queue=, next_steps=)` — консенсус + prefetch + рендер уровней |
| `hermes/engine/skill_consensus.py` | сигналы (group/bm25/marker/cap/card), уровни 3/2/gap |
| `hermes/engine/skill_group.py` | уровень 1 (0.4/0.3/0.2/0.1), персистные веса `hermes/config/group_weights.json` (+`HERMES_GROUP_WEIGHTS`) |
| `hermes/engine/skill_markers.py` | категории, multi_marker (≥2 сигналов), ACTION_TYPES |
| `hermes/engine/promptizer.py` | дистилляция уровня 1: SPECS 8 переменных, клауза (минимальный детект), linked_claim |
| `hermes/engine/brief.py` | бриф: CURRENT-строка (step-lock), CAP из accept, WHY/NOW/VECTOR, «ДАЛЕЕ ПО ПЛАНУ», «ПУТЬ АГЕНТА», «ВАРИАНТЫ» |
| `hermes/engine/distillate.py` | изъятие заявлений из промтов → клаймы (quote+v1), ветка project_root |
| `hermes/hooks/plan_hook.py` / `plan_check_hook.py` | план→память (stamp/digest), duty-цикл, autostart, capture |
| `opencode/…` (mirror) | те же стадии под opencode: `mockup/*`, `scripts/queue_producer.py`, `scripts/tau_gate.js`, `hooks/plan_check_hook.py`, `monitor/metrics.py`+`server.py` |

Веток-поддиректорий НЕТ: план-порт — один пакет `hermes/` + общий движок `opencode/mockup` (используется обоими хостами; `hermes/engine` — копия, избегайте двух расходящихся копий — см. gap G7).

## 2. Как искать ветку/клайм (не гадать)
1. `dom_describe` → review_policy/профиль; `dom_plan_status` → revision, stale (если stale — `dom_plan_ingest`).
2. `dom_find(plan_task="П4.2")` / `dom_task_claims(task="П4.2")` → клаймы ветви AG200; `dom_claim_versions` история.
3. Новая запись: `dom_claim(branch=<код ветви>, plan_task="П4.2", refines=<id предыдущего документационного клайма>, basis=[<заголовок-заявка плана>, <спека>])` — refines даёт ветвление подклаймов без «подветок»-директорий.

## 3. Реестр замкнутости (писатель → артефакт → читатель). «Висячий конец» = запись без читателя.
| # | писатель | артефакт | читатель | статус |
|---|---|---|---|---|
| 1 | plan_check_hook (distillate.capture) | клайм statement (quote+v1) | dom_find/агент/реестр | ✔ |
| 2 | plan_hook --now | задачи+header-клаймы (plan_ingest) + stamp | llm_context (read_stamp/newest_plan_file; digest-дедуп) | ✔ |
| 3 | gate_router run_gates (tau skip / l7 / per-skill inject) | hermes/config/feedback.jsonl | metrics._tau_counts/_queue_counts; learner._injects_for | ✔ |
| 4 | learner hit/miss lines | feedback.jsonl | metrics (prefer) + query скрывает по умолчанию (include_internal) | ✔ (hide был дефект: stats их считал — исправлено) |
| 5 | GroupSelector.record_outcome | hermes/config/group_weights.json | skill_select (env-путь передан, было: дефолт None → веса никогда не читались — исправлено) | ✔ (был висячий конец) |
| 6 | observability.capture_snapshot | obs-*.jsonl | metrics.get_metrics/load_events | ✔ (поле predicted_next/user_phase добавлены) |
| 7 | dom_server MCP | ledger | host/плагин/agent | ✔ |
| 8 | factory_server 9 тулов | JSONL-обёртки `"stub": true` | нет (намеренно: порт движка отсутствует) | ✔ осознанный gap |
| 9 | _PLAN_DIGESTS (in-memory) | процесс-память | тот же процесс (след. turn) | ⚠ стирается при рестарте хоста — файловый stamp остаётся защитой от двойного ingest; задокументировано, не дефект |
| 10 | _SESSION_QUEUES (in-memory) | процесс-память | learner + хвост feedback.jsonl (кросс-процесс бридж добавлен) | ✔ (был висячий: рестарт превращал любой load в miss → веса только затухали) |
| 11 | opencode queue_producer `--queue` (докстринг) | никогда не кормится JS | нет | ⚠ висячий замысел A3 в opencode-дереве (не исполнялся); hermes теперь исполняет (ДАЛЕЕ + fallback) |
| 12 | opencode monitor `/api/metrics` | HTTP | дашборд opencode | ✔ opencode-side; hermes — функция get_metrics (нет HTTP монитора, задокументировано) |
| 13 | e22_auditor / compare_schema / advesarial skills | отчёты | ревьюер/человек | ✔ (аудит-фаза; не событийный контур) |
| 14 | энерго-«изъятие из промтов на всех ветвях» (distillate per branch) | клайм в ветке рут/задачи | dom_task_claims по plan_task | ✔ ключ сессии уже в payload; починить: plan_check передаёт session_id (есть) |

## 4. «ДАЛЕЕ строки не появятся → ничего не сработает» — уровни защиты (проверено)
1. ДАЛЕЕ ПО ПЛАНУ есть (plan имеет потомков/братьев текущей задачи) → парсятся до 3 строк.
2. Нет ДАЛЕЕ, есть ВАРИАНТЫ → variant-строки (A: path — title) → window.
3. Нет строк вообще (листовой план) → **контекстный производный шаг** из CURRENT MEANING/WHY/NOW/VECTOR promptizer-клауз (всегда есть, если у задачи объявленный контекст; иначе [] честно) → блок всё равно рендерит next:.
Совпадение «ни одного уровня» = пустой window: рендер показывает только текущий шаг + gaps; это честное состояние, а не тихий провал (на smoke: leaf-brief → `next: migrate the ledger schema...` в блоке и predicted_next в снапшоте).

## 5. Сбор в клаймы, а не метрики (граница)
- клаймы пишут: distillate.capture (statements), plan_ingest (header-properties: context/accept→CAP), dom_claim руками. Всё.
- события (не клаймы): feedback inject/skip/hit/miss (веса/метрики), observability снапшоты, tau-отпечаток (в снапшоте). В ledger не пишутся — намеренно (AQ500 был «наблюдать, а не каждое событие-клайм»).
- карта единиц: промт → заявление (claim) → header-свойство задачи (claim) → бриф-клауза (promptizer-уровень, не клайм) → CURRENT-строка (рендер, не клайм) → очередь скиллов (рендер+события). Метрики читают только события; решения консенсуса и гейт — читают карточки/header-клаймы.

## 6. Открытые gaps (не «сделано»)
- G1 opencode-дерево не получило паритет: learner, next-steps, card provides fallback, factory stubs (намеренная фантомная правка — делать при синхронизации `opencode/mockup`).
- G2 AQ600.5 валидация фазы (unknown ≤20%) — теста нет; фаза не клайм.
- G3 AQ700 WU — не портировано.
- G4 hermes HTTP /api/metrics нет (только функция).
- G5 `opencode/VERSION` 0.3.1 дрейф.
- G6 две расходящиеся копии движка (hermes/engine vs opencode/mockup): `linked_claim`/card fallback есть в hermes, в opencode-копии fallback уже был (consensus `_provides_tokens`), linked_claim в opencode/mockup/promptizer есть — ФС-сверку при следующей синхронизации.
- G7 5 строк аудита упёрлись в `TASK_NOT_FOUND` (omh-baseline ledger перенумеровал плановые id в r63) — переклэймить с текущими `plan_task` id (`dom_plan_status` → реальные П1.2…), документ-клайм ниже — первая запись цепочки refines.
- G8 pytest только hermes/tests; прогон всего репо не делался.

## 7. Подклаймы (в базе, ветвящиеся через refines)
Зафиксированы ранее (8 ADMITTED): p41-skill-queue, p41-gate-router, p42-llm-context, p43-schema-gate, p44-card-provides, p45-factory-stubs, p46-plugin-delegation, p4-audit-47passed. Этот проход: prefetch-fallback + env-веса + closure-registry + VERSION — новые подклаймы (записать с refines=cb92675c…/6259c5ef…, branch AG200, plan_task П4.2).

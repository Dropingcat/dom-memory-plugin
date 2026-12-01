# v0.3.0 → v0.5.0: почему каждая версия, как влияет, критерии успеха

**Дата:** 2026-12-01
**Статус:** chain зафиксирована (commit 1d12daa)

---

## v0.3.0 — Trusted write loop

**Почему существует:** Без immutable ledger нет основания ни для чего. Все последующие версии (router, checkpoint, RGA, DORC) пишут claims в DOM. Если ledger не защищён (append-only, hash-chained), любой агент может переписать историю — и все вышестоящие инварианты (I1-I6) теряют смысл.

**Как влияет на работу:** Каждая последующая версия вызывает `dom_claim` / `dom_annotate` / `dom_update`. Без v0.3.0 эти вызовы либо не существуют, либо не защищены. v0.3.0 — фундамент, не опция.

**Хорошо:** Минимальный законченный инкремент. 30 коммитов, один тег, один критерий (trusted write).
**Плохо:** Не даёт маршрутизации — claim'ы пишутся, но не отбираются. Это осознанный отложенный долг: v0.3.1 закрывает.

**Ветви взаимодействия:**
- v0.3.1 (router): читает claims из ledger → без v0.3.0 нечего читать.
- v0.3.2 (checkpoint): пишет checkpoint claims → без v0.3.0 некуда писать.
- v0.3.3 (RGA): spec_variant detection читает `purpose='spec_variant'` из claim_anatomy → schema создана в v0.3.0.
- v0.4.0 (DORC): invariants проверяют ledger целостность → без v0.3.0 нет chain для проверки.

**Критерий успеха (глобальный):** `verify_chain()` проходит на любом claim. Fail: 0 нарушений append-only.
**Критерий работы блока:** `dom_claim` пишет, `dom_update` создаёт новую версию (не редактирует), `dom_describe` перечисляет типы.
**Замкнутость:** claim → event → chain hash. Обратная связь: `verify_chain` при каждом `plan_status` (QA004 F-26).
**Фидбек в следующую версию:** v0.3.1 добавил `purpose` field в anatomy — потребовалось v0.3.0 schema extension point.

---

## v0.3.1 — Router pipeline + full cycle

**Почему существует:** v0.3.0 пишет всё, но ничего не отбирает. Без router'а каждый prompt несёт полный ledger (70K chars). Агент не может найти нужный skill/claim. Prompt surgery (-7.6K) невозможна без BM25-отбора.

**Как влияет на работу:** Каждый model call проходит `select_step` (BM25 char-ngram + 3 signals consensus). Только отобранные skills инжектируются в prompt. τ-gate отсекает слабые кандидаты.

**Хорошо:** Доказан live-тестом: accept→CAP→queue→permissions работает end-to-end. Prompt −7.6K chars.
**Плохо:** Router не сохраняет, что он отобрал — нет feedback loop. v0.3.2 (checkpoint) закрывает: каждый отбор фиксируется как checkpoint claim.

**Ветви взаимодействия:**
- v0.3.0: читает claims (ledger).
- v0.3.2: checkpoint фиксирует, какой skill был отобран на каждом шаге → v0.3.1 без v0.3.2 слеп (не знает что сработало).
- v0.3.3: RGA queue_producer — тот же `select_step`, расширенный `--step` JSON. v0.3.1 router — ядро, v0.3.3 queue_producer — обёртка.
- v0.4.0: DORC observer проверяет I3 (dom < 5% prompt) — router делает это возможным.

**Критерий успеха:** live-тест: accept→CAP→queue→permissions без ручного вмешательства. `user_clarifications=3` (метрика v0.3.1-close).
**Критерий работы блока:** `select_step` возвращает ≥1 skill при ≥3 сигналах; τ-gate отсекает <τ.
**Замкнутость:** router → queue → permissions → agent load → execute.after (hook добавляет skill loads в ledger).
**Фидбек в v0.3.2:** checkpoint фиксирует, какой шаг router'а сработал → learn коррелирует с clarifications.

---

## v0.3.2 — Checkpoint cycle + retry-1

**Почему существует:** v0.3.1 маршрутизирует, но не запоминает. После 10 промптов агент не знает, что уже проверял план. QUEUED_CONFLICT повторяется бесконечно. Без checkpoint нет closed loop.

**Как влияет на работу:** После каждого plan_ingest — checkpoint claim (`purpose='checkpoint'`). Collector читает watcher.log → метрики (latency, success_rate, queued_ratio). Learn коррелирует cp_count ↔ avg_clarifications → авто-пороги. Retry-1 при CONFLICT снижает queued_ratio на ~33%.

**Хорошо:** 4 состояния (INGESTED/UNCHANGED/QUEUED/QUEUED_STALE/QUEUED_CONFLICT) покрыты 11 тестами. Retry доказан.
**Плохо:** Checkpoint не различает "план изменился" и "агент уже ответил на request". Plan check request повторяется 11x (live-тест). WAVE-4 (v0.3.3) закрывает dedup.

**Ветви взаимодействия:**
- v0.3.1: checkpoint после каждого router-шага фиксирует отбор.
- v0.3.3: plan_check_hook dedup (11x→1x) — прямое исправление v0.3.2 noise.
- v0.3.3: eanchor_worker async inbox — checkpoint_create в hook после verdict.
- v0.4.0: DORC observer читает checkpoint claims как источник "что уже проверено".

**Критерий успеха:** `queued_ratio` < 0.3 после retry-1. 85 тестов checkpoint (5 файлов).
**Критерий работы блока:** `checkpoint_create` пишет claim за <10ms; collector агрегирует 5 метрик; learn возвращает рекомендацию (не пустой dict).
**Замкнутость:** hook → checkpoint → watcher.log → collector → learn → порог → следующий hook.
**Фидбек в v0.3.3:** dedup + async — оба закрытия v0.3.2 noise/gap.

---

## v0.3.3 — RGA + E-Anchor + WAVE-4

**Почему существует:** v0.3.2 фиксирует что произошло, но не оценивает *стоит ли* это делать. spec_variant claims (новые концепты) обрабатываются вручную или никогда. Без эвристического фильтра (E14-E21) каждый концепт получает одинаковую глубину — расточительно и маскирует приоритеты.

**Как влияет на работу:** spec_variant claim → RGA extraction (Subject/Action/Mechanism) → E-Anchor L0-L5 (14-21 эвристик, веса A/B/C, verdict ADOPT/DEFER/REJECT) → async worker → verdict в следующий prompt. WAVE-4 dedup + rate-limit убирают 10x/11x шум.

**Хорошо:** 241 тест. Live E2E: L0 DETECTED → RGA extract → E-Anchor DEFER → inbox → done. Async не блокирует prompt.
**Плохо:** E17 contract (list[str]→list[dict]) — обнаружен адверсариальным аудитом, исправлен на bridge уровне. Дендроид (v0.4.0) не подключён — static_leaf_evaluator CLI only.

**Ветви взаимодействия:**
- v0.3.0: spec_variant claims в ledger (schema v0.3.0).
- v0.3.1: queue_producer `claim` subcommand (WAVE-4) — тот же argparse, расширен.
- v0.3.2: checkpoint_create после verdict (замыкает v0.3.2 loop).
- v0.4.0: invariants.py читает DOM claims (созданные v0.3.3 eanchor) как вход для I1-I6 проверок.

**Критерий успеха:** 241/241 тест. Live: distillate 1x/session, plan-check 1x, claim stderr traceable.
**Критерий работы блока:** L0 detect ≥1 spec_variant за сессию; RGA extract <1ms; E-Anchor verdict за 1 iter (fast) / 9 iter (deep); worker inbox → done за <60s.
**Замкнутость:** hook → inbox → worker → done → следующий prompt видит verdict. 4 фидбека: dedup, rate-limit, stderr, session-scoped set.
**Фидбек в v0.4.0:** DORC invariants (I1-I6) — следующий слой проверки того, что v0.3.3 произвёл.

---

## v0.4.0 — DORC Observer + Proof Map

**Почему существует:** v0.3.3 производит verdict'ы, но никто не проверяет, что сам процесс соблюдает инварианты. Без observer: I3 (dom < 5% prompt) тихо нарушается когда ledger растёт. SBI (v0.5.0) не может работать — нет предикатов для обнаружения нарушения.

**Как влияет на работу:** `invariants.py` (I1-I6) запускается в plan_check_hook после каждого verdict. Нарушение → warning в stderr + checkpoint. Proof Map: spec_variant + pre_mortem для risk≥MEDIUM.

**Хорошо:** 3-5 предикатов, каждый с check_I* функцией (специфицированы в native-metrics-spec). Observer не блокирует prompt (fail-open).
**Плохо:** Не реализован (0 LOC). Спецификация полная, кода нет. 4 из 5 компонентов v0.4.0 с нуля.

**Ветви взаимодействия:**
- v0.3.0: проверяет ledger целостность (chain не сломан).
- v0.3.2: читает checkpoint claims как "что проверено".
- v0.3.3: читает eanchor verdict claims как вход для I5 (has_metrics).
- v0.5.0: SBI loop — observer предикаты = триггеры для самокоррекции.

**Критерий успеха:** I1-I6 все возвращают True на здоровом ledger. I3 нарушение детектируется (dom > 5%).
**Критерий работы блока:** `check_I3(snapshots)` < 5ms; observer в hook не добавляет >2ms latency.
**Замкнутость:** verdict → invariant check → warning → checkpoint → learn.
**Фидбек в v0.5.0:** SBI триггерится на invariant violation.

---

## v0.5.0 — Full observability + Self-correction

**Почему существует:** v0.4.0 детектирует нарушения, но не исправляет. Без SBI агент видит warning и игнорирует. Dendroid CI gate (score ≥ 0.6) не работает без v0.4.0 предикатов.

**Как влияет:** SBI loop — до 3 попыток самокоррекции при нарушении инварианта. Spine visualization (spine.dot). Universal audit прогоняет ledger через все инварианты.

**Хорошо:** Полная автономия: детект → коррекция → verify.
**Плохо:** VISION — ни один компонент не реализован. Зависит от v0.4.0 полностью.

**Ветви взаимодействия:** все v0.3.x + v0.4.0 — потребители.
**Критерий успеха:** SBI корректирует I3 нарушение за ≤3 попытки. spine.dot генерируется.
**Замкнутость:** violation → SBI attempt → re-check → pass/fail → checkpoint.
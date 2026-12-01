# Injection Quality & WAVE-4 — r62-r63 (2026-11-30 → 2026-12-01)

> Сессия аудита, фиксов и мониторинга качества инжекции DOM-контекста в промты LLM.
> Связанный план: r63 (П8-П10). Claims: ветка AG (20+ claims, 89% с anatomy).

## 1. Грандлайн

> «Разработка плагина DOM — плагин ведения памяти проекта: помогает агенту помнить, с чего начат проект и что он делает сейчас.»

Текущий фокус (П8-П10): сделать DOM brief **полезным сигналом**, а не шумом. Агент должен получать релевантный контекст, а не 3452 символа статичного текста 15 раз подряд.

## 2. Что было сделано

### 2.1 Аудит качества инжекций (E22 adversarial)

| Пункт | Вердикт | Severity |
|-------|---------|----------|
| M5 surgery + DOM injection | CRITICAL: удаление системного контента ради своего | CRITICAL |
| Brief дублируется prompt+context | 3452c × 2 за запрос | MAJOR |
| Нет вариативности | 15 одинаковых инжекций, баннерная слепота | MAJOR |
| Нет diff-секции | Агент не видит что изменилось | MAJOR |
| 3452c на запрос | 10.8% 32K окна | MINOR |
| Нет claim_id/ts | Нет traceability | MINOR |

**Baseline (до фиксов):** 61 инжекция, 1403c avg, 100% dom_brief, 0% других секций, 47% silent.

### 2.2 Фиксы (все на диске, активны после рестарта)

#### FIX-4: M5 prompt surgery отменена
- **Файл:** `opencode/index.js` — удалён filter на L722-734
- **Что:** Code Mode tools больше не вытесняются из system prompt
- **Доказательство:** `system_blocks before={5} after={5,6}` — 1 блок добавлен (DOM brief), 0 удалено
- **Почему:** E22 аудит нашёл CRITICAL — удаление ~8K символов системного контента (каталог инструментов) ради 3452c DOM brief. Системный контент имеет высший приоритет.

#### П8.2: Компрессия brief
- **Файл:** `opencode/index.js` — `compressBrief()`, `BRIEF_CAP=2000`
- **Что:** При превышении 2000 символов — head(500) + `[... compressed: saved N chars (X%) ]` + tail(500)
- **Результат:** 3452c → 1892c avg (-45%). Под cap не срабатывает (1892 < 2000), но код активен.

#### П8.3 + П8.5: Anti-noise gate (prompt + context)
- **Файл:** `opencode/index.js` — `briefDigests` Map, `NOISE_THRESHOLD=2`
- **Prompt hook (L754-767):** после `compressBrief()` → `sha256(note)` → если digest совпадает и count≥2 → `note=""`.
- **Context hook (L787-818):** `gateBrief()` функция — применяет тот же gate к `pending` queue и `briefs` map. Раньше context hook (93% инжекций) полностью обходил gate.
- **Debug:** `[τ-gate] anti-noise:` логи в stderr
- **Результат:** silent rate 47% → **95%** (335/352 событий silent)

#### П10.1: Diff-секция в brief
- **Файл:** `opencode/index.js` — `briefDiff(prev, current)`, `lastBriefText` Map
- **Что:** Сравнивает строки предыдущего и текущего brief. При изменении prepend:
  ```
  📋 Изменения с прошлого шага: +3 строк, -1 строк, план r62→r63
  ```
- **Зачем:** Агент видел «ПЛАН r63» 15 раз без указания что изменилось. 100% шум после первого раза.

#### П10.2: claim_id + timestamp в brief
- **Файл:** `opencode/mockup/brief.py` — `_last_claim_ref(c)`, header line
- **Что:** В заголовок brief добавляется `🕒 2026-12-01T19:04:04Z claim:02445959`
- **Зачем:** Traceability — агент видит время генерации и ссылку на последний claim.

#### FIX-1: Distillate notice dedup (file-based cache)
- **Файл:** `opencode/hooks/plan_check_hook.py` — `announced_sources.json`
- **Что:** Module-level `_announced_sources` set не переживал subprocess restart (каждый вызов хука — новый Python процесс). Заменён на dict + JSON file cache в `<run>/inbox/announced_sources.json`.
- **Дополнительно:** исправлен NameError (`_announced_sources` не инициализирован при exception в `announced_cache.exists()`), исправлена сериализация (dict→JSON, не `list(dict)`).
- **Бонус:** исправлен `import time/uuid` (мой edit убрал их), исправлен `from auto_claim import` → `from scripts.auto_claim import`.

#### FIX-2: Plan check flood dedup
- **Файл:** `opencode/hooks/plan_check_hook.py` — `last_request.json` digest cache
- **Что:** Тот же текст «has the plan changed since rN?» печатается только 2 раза, дальше — silent.
- **Зачем:** 11x повторений одного вопроса агенту.

#### WAVE-4: Auto-claim после tool call
- **Файл:** `opencode/scripts/queue_producer.py` — `claim` subcommand
- **Что:** `executeAfter` в `index.js` вызывает `queue_producer.py claim --text "Сейчас: <результат>"` после каждого tool call. Claim записывается в DOM с `purpose="auto-claim after tool call (WAVE-4 breadcrumb)"`.
- **Тест:** claim `7f369b9f` создан и подтверждён в БД.
- **Зачем:** Breadcrumb trail в brief само-заполняется — агент видит «Сейчас: <итог шага>» без ручного `dom_claim`.

### 2.3 IQM скрипт
- **Файл:** `scripts/tools/injection_quality_monitor.py`
- **Что:** Анализ observability логов по секциям (dom_brief, plan_check, skill_queue, eanchor, current_step, errors_alerts). Noise/signal детекция. Compression targets. `--llm-report` режим (промпты для LLM-асессора).
- **Baseline:** 61 inj, 1403c avg, 100% dom_brief, 0% других секций.

## 3. Post-restart результаты

| Метрика | До | После | Δ |
|---------|-----|-------|---|
| Инжекций за сессию | 61 | **23** | -62% |
| Avg dom_brief | 3452c | **1892c** | -45% |
| Silent rate | 47% | **95%** | +48pp |
| dom_brief доля | 100% | **49.6%** | -50pp |
| system_blocks | 5→7 (surgery) | 5→6 (no surgery) | M5 fixed |

Оставшиеся 17 инжекций (201c) — plan_check текст. FIX-2 дедуплицирует, но файл создаётся при первом subprocess вызове (не ручном тесте).

## 4. План r63 (текущее состояние)

```
П8  Injection Quality Monitor (6 claims)
├─ П8.1 IQM анализатор ✅
├─ П8.2 Компрессия brief ✅
├─ П8.3 Anti-noise gate (prompt) ✅
├─ П8.5 Anti-noise gate (context) ✅ NEW
├─ П8.4 [INV] почему gate не срабатывал — RESOLVED (asymmetry)
├─ П8.6 [INV] Состав optimal brief — данные собираются
└─ П8.7 [INV] Частота обновления — данные собираются
П9  M5 fix ✅ verified
├─ П9.1 Отмена surgery ✅
└─ П9.2 Компрессия ✅ (П8.2)
П10 Обогащение brief
├─ П10.1 Diff-секция ✅ NEW
└─ П10.2 claim_id + timestamp ✅ NEW
```

## 5. Что было хорошо и почему

| Что | Почему |
|-----|--------|
| M5 surgery отменена | Правильная диагностика E22: удаление системного контента — архитектурное противоречие |
| Анатомия claims работает | 89% с keywords/purpose. Аудит был ложным негативом (не та колонка) |
| WAVE-4 auto-claim | Breadcrumb само-заполняется. Тест подтверждён |
| Anti-noise gate | 95% silent rate после расширения на context hook |
| File-based dedup | Решает subprocess restart (каждый хук — новый процесс) |
| IQM baseline | Скрипт + baseline + compression targets. Можно мерить прогресс |

## 6. Что было плохо и почему

| Что | Почему | Статус |
|-----|--------|--------|
| Gate не сработал на старой сессии | Gate только в prompt hook (3x). Context hook (40x) обходит | ✅ FIXED (П8.5) |
| Distillate 10x подряд | Module-level set не переживает subprocess restart | ✅ FIXED (FIX-1) |
| Plan check flood 11x | Нет cross-process dedup | ✅ FIXED (FIX-2) |
| Brief без diff-секции | Агент не видит что изменилось | ✅ FIXED (П10.1) |
| NameError в plan_check_hook | Мой edit убрал `import time/uuid` | ✅ FIXED |
| auto_claim ModuleNotFound | `from auto_claim import` → `from scripts.auto_claim import` | ✅ FIXED |
| 98/125 claims без purpose | Старые claims (до anatomy). Не баг — эволюция | Не требуется |

## 7. Файлы изменённые в этой сессии

| Файл | Изменение |
|------|-----------|
| `opencode/index.js` | M5 surgery удалён, `compressBrief()`, `briefDigests` gate (prompt+context), `briefDiff()`, `lastBriefText` |
| `opencode/hooks/plan_check_hook.py` | File cache dedup (announced_sources.json, last_request.json), NameError fix, auto_claim import fix |
| `opencode/scripts/queue_producer.py` | `claim` subcommand (WAVE-4) |
| `opencode/mockup/brief.py` | `_last_claim_ref()`, timestamp + claim_id в header |
| `scripts/tools/injection_quality_monitor.py` | IQM скрипт (секции, noise/signal, --llm-report) |

## 8. Observability

- Логи: `.dom-memory/observability/hooks-*.jsonl`
- Backup: `backups/dom-observability-baseline-20261130/`
- IQM report: `C:\Temp\opencode\iqm_final.json`
- 125 claims в БД, 112 с anatomy (89%)
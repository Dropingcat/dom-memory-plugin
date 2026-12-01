# Plan: роутинг статических host-блоков через карточную систему

**Дата:** 2026-12-01  
**Проблема:** 3 host-блока (96.6% промпта) инжектятся всегда, не роутятся.
**Цель:** показывать только когда нужно, не всегда.

---

## Что блокирует сейчас

```
OpenCode core → собирает system blocks (Code Mode 79K, Orchestrator 18K, Planning 2K)
              → event.system уже собран ДО нашего hook
              → наш hook (context phase) может ТОЛЬКО push/additionalContext
              → НЕ МОЖЕТ удалять/фильтровать host-блоки
```

**Архитектурное ограничение:** у OpenCode нет pre-system-assembly hook point. `handlers.context` получает `event.system` (уже собранный) и может только добавлять. Фильтрация host-блоков требует изменения:
- (A) `opencode.json` plugin config (harness-level: какие блоки инжектить)
- (B) OpenCode core (system prompt assembly — вне нашего контроля)
- (C) Наш plugin (может только ADD, не DELETE)

## Три блока — три разных пути

| Блок | Размер | Доля | Что содержит | Путь решения | Сложность |
|------|--------|------|-------------|--------------|-----------|
| **Planning skill** | 2 000 | 1.9% | harness-superpowers-planning: общий рабочий цикл | **Дубликат нашего brief.** Наш brief уже содержит CURRENT/ДАЛЕЕ/ПУТЬ АГЕНТА — то же самое, но динамическое. Убрать статик, роутить через card `superpowers-planning` при CAP=planning | 🟢 1 день |
| **Orchestrator role** | 18 147 | 17.6% | Роль Code Orchestrator, фабрики, воркеры | **Сжимаемый до ~2K.** Статичные роли не меняются между промптами. Card `orchestrator-role` при CAP=orchestrator; в остальное время — 1-строчный указатель "ты Code Orchestrator" (уже в DOM brief) | 🟡 3 дня (нужен host-level config) |
| **Code Mode** | 79 709 | 77.1% | Полный tool catalog (45 browser, dom-memory, factory, etc.) | **НЕ убирать полностью** — модель не сможет вызывать инструменты. Вариант: compress-схема (имя + 1 строка вместо полного JSON schema), полный блок только когда CAP=codemode | 🔴 1 неделя + host-level change |

---

## CHECK-EIGHT по трём путям

### Путь 1: Planning skill (2K, 1.9%) — ДУБЛИКАТ

| Q | Ответ |
|---|-------|
| q1_what_done | Наш brief уже заменяет этот блок: CURRENT/ДАЛЕЕ/ПУТЬ АГЕНТА = та же информация, динамическая |
| q2_why_good | Убираем 2K статик из КАЖДОГО промпта. Card `superpowers-planning` показывается только при CAP=planning. Экономия: 2K × N промптов |
| q3_why_bad | Если модель не увидит статик planning skill и наш brief не инжектится (hook упал) — модель теряет рабочий цикл полностью. Fail-open: brief пустой при crash, статик был гарантией |
| q4_blocker | **MINOR** — дубликат, но статик был страховкой |
| q5_helps | Да — 2K × 366 промптов = ~732K токенов за сессию |
| q6_strengthen | Оставить статик как fallback: если brief < 500 chars (crash), не убирать. Card показывается ПОВЕРХ статика, не вместо |
| q7_change | Не менять (оставить статик). Card добавляет динамический слой ПОВЕРХ |
| q8_new_entities | Card `superpowers-planning` в skills.card.json (provides: ["planning","workflow"]) |

**Вердикт:** не удалять статик. Card `superpowers-planning` уже существует в skills.card.json (`provides: ["docs","prompt","planning"]`). queue_producer уже матчить её по CAP=planning. Ничего делать не нужно — уже работает. **Единственное:** убедиться что CAP включает "planning" когда шаг planning-related.

### Путь 2: Orchestrator role (18K, 17.6%) — СЖИМАЕМЫЙ

| Q | Ответ |
|---|-------|
| q1_what_done | Статик 18K. Не меняется между промптами. Наш brief уже содержит "ЦЕЛЬ: Разработка плагина DOM" (1 строка) |
| q2_why_good | 18K × 366 = ~6.6M токенов за сессию. Сжатие до 2K (суть роли) = 89% экономия |
| q3_why_bad | Если сжать неправильно — модель потеряет контекст фабрики/воркеров/контроля качества. Полная роль нужна при orchestrator-CAP шагах (диспатч воркеров) |
| q4_blocker | **MAJOR** — требует host-level config (opencode.json plugins[] не поддерживает filter) |
| q5_helps | Да — 15K × промпт |
| q6_strengthen | 2-фазный rollout: Phase 1 — card + advisory (показывает "orchestrator-role available" без инжекта). Phase 2 — host-level toggle (когда harness добавит filter support) |
| q7_change | Не менять сейчас. Card уже есть (dom-memory provides ["ledger","sqlite","planning"]). Нужно добавить `orchestrator-role` card |
| q8_new_entities | Card `orchestrator-core` (provides: ["orchestrator","factory","review"]) |

**Вердикт:** Phase 1 (card + advisory) — сегодня. Phase 2 (host-level filter) — когда harness добавит `system_block_filter` в opencode.json. **Не блокирует — card работает как advisory уже сейчас.**

### Путь 3: Code Mode (79K, 77.1%) — НЕ УБИРАТЬ, КОМПРЕССИТЬ

| Q | Ответ |
|---|-------|
| q1_what_done | 45 browser tools + dom-memory + factory + core — полный tool catalog с JSON schemas |
| q2_why_good | 79K × 366 = ~29M токенов. Компрессия до 5K (имена + 1 строка) = 94% экономия |
| q3_why_bad | **Модель не вызовет инструменты без schemas.** JSON schema в блоке — единственный способ для модели узнать параметры. Убрать = сломать tool calling |
| q4_blocker | **CRITICAL** — без tool catalog модель не работает |
| q5_helps | Да — 74K × промпт |
| q6_strengthen | Компресс-схема: имена инструментов + 1-строчное описание ВСЕГДА (5K). Полный JSON schema ТОЛЬКО при CAP=codemode или когда step.tool в списке. Модель знает ЧТО доступно всегда, КАК вызывать — когда нужно |
| q7_change | Нужен host-level compress (OpenCode core). НАШ plugin не может модифицировать host-блок |
| q8_new_entities | Card `codemode-tools` (provides: ["codemode","router","prompt","tool"]) + host-level compress hook |

**Вердикт:** Не трогать сейчас. Требует host-level изменения (OpenCode core compress). **Наш plugin не может фильтровать host-блоки.** Card `codemode-tools` добавит advisory ("codemode-tools available") но не уберёт 79K.

---

## Почему host-level change нужен для 2 из 3

Наш hook (`handlers.context`, index.js) получает `event.system` — УЖЕ СОБРАННЫЙ массив. Он может:
- ✅ `event.system.push(...)` — добавить наш DOM блок
- ❌ НЕ может удалить/модифицировать существующие entries

Host-блоки (Code Mode, Orchestrator, Planning) инжектятся OpenCode core ДО hook. Единственный способ их фильтровать — `opencode.json` `plugins[].options.systemBlockFilter` (не существует в текущей версии) или изменение core.

**Что МОЖНО сделать сегодня (без host-level):**
1. Card `codemode-tools` + `orchestrator-core` в skills.card.json → advisory в brief показывает "эти скилы доступны"
2. queue_producer: CAP=codemode → card в queue (уже работает для CAP-системы)
3. Модель видит в brief "КАРТОЧКИ: → codemode-tools, → orchestrator-core" — знает что они есть, без 79K+18K в system

**Что НЕЛЬЗЯ без host-level:**
- Убрать 79K Code Mode из system prompt
- Убрать 18K Orchestrator из system prompt  
- Убрать 2K Planning из system prompt (можно было бы, но риск fail-open)

---

## Wave-план

| Wave | Что | Экономия | Сложность | Host-level? |
|------|-----|----------|-----------|-------------|
| **1** | Card `codemode-tools` + `orchestrator-core` в skills.card.json | 0 токенов, но advisory виден | 🟢 1 час | Нет |
| **2** | queue_producer: CAP=codemode → card в queue (не advisory) | 0 токенов, но queue≥1 | 🟢 уже работает (accept-first) | Нет |
| **3** | Планирование skill: убрать статик 2K, fallback если brief<500 | 2K × промпт = ~732K/ сессия | 🟡 1 день | Нет (наш статик, не host) |
| **4** | Host-level: `systemBlockFilter` в opencode.json (фича-реквест) | 94K × промпт = ~34M/ сессия | 🔴 1 неделя | **Да** |
| **5** | Host-level: compress Code Mode → имена+1строка (5K) вместо JSON schema (79K) | 74K × промпт | 🔴 2 недели | **Да** |

---

## Риски

| Риск | Severity | Митигация |
|------|----------|-----------|
| Модель не видит полный tool catalog → не может вызвать инструменты | 🔴 CRITICAL | Wave 5 НЕ убирает catalog полностью — компрессит. Имена всегда, schemas при CAP=codemode |
| Убрать Planning статик → модель теряет рабочий цикл при hook crash | 🟡 | Fallback: если brief < 500 chars, статик остаётся |
| Host-level change требует PR в OpenCode core | 🔴 | Wave 4-5 — отдельные PR, не блокируют Wave 1-3 |
| Card advisory без реального эффекта (79K всё равно в system) | 🟡 | Advisory не убирает токены, но даёт модели сигнал какие скилы активны. Полный эффект — только Wave 4-5 |

---

## Рекомендация: делать Wave 1-3 сейчас, Wave 4-5 — отдельный трек

**Сегодня (Wave 1-2, 1 час):**
1. Card `codemode-tools` в skills.card.json (provides: ["codemode","router","prompt","tool"])
2. Card `orchestrator-core` (provides: ["orchestrator","factory","review"])
3. CAP в brief: добавить "codemode" и "orchestrator" к шагам где они нужны

**Завтра (Wave 3, 1 день):**
4. Убрать Planning статик 2K, fallback при brief<500
5. E2E: промпт без Planning статик, brief содержит "planning" card → модель работает

**Отдельный трек (Wave 4-5, 1-2 недели):**
6. PR в OpenCode: `systemBlockFilter` в plugin options
7. PR: compress Code Mode to names+1line when CAP≠codemode
8. После merge — 94K экономия на каждом промпте

**Что НЕ делать:**
- НЕ пытаться фильтровать host-блоки из plugin (невозможно, event.system read-only для удаления)
- НЕ убирать Code Mode статик без host-level compress (сломает tool calling)
- НЕ делать Wave 4-5 в этой ветке (отдельный PR, не блокирует)
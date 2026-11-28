# Сопоставление веток: code-orchestrator vs dom-router

**Дата:** 2026-11-28

---

## 1. Две ветки — два фокуса

### Моя ветка (code-orchestrator)

```
Цель: починить модуль планирования изнутри
Фокус: planning.py, brief.py, promptizer.py — код плагина
Метод: аудит → P0-P3 → stress test → три spec'а
```

### Параллельная ветка (dom-router / host-filter)

```
Цель: настроить доставку скилов в промпт
Фокус: index.js, opencode.dev.json, permissions — хост и маршрутизация
Метод: E2E тесты → правила инжекции I1-I6 → permissions profile
```

### Пересечение: brief.py

**Оба изменяли одни и те же файлы.** Мои коммиты и коммиты параллельной ветки перемешаны в git log:

```
45f1b31  feat(brief): instruction to write now claim           ← мой
b2fe878  fix(promptizer): expanded markers, fallback          ← мой
a518fb9  v0.3.1 host-filter: dynamic permissions + E2E test   ← параллельная
d250be8  fix(brief): restore CURRENT: and plan rN             ← мой
5336434  fix(brief): redesign brief for agent                  ← мой
54b7f57  0.3.1 hotfix: dom-router permissions profile          ← параллельная
```

---

## 2. Что сделала параллельная ветка

### 2.1. dom-router permissions profile

Создала профиль `dom-router` — агент с permissions для работы со скилами:

```json
{
  "agents": {
    "dom-router": {
      "permissions": {
        "deny": ["*"],
        "allow": ["dom.skill-queue", "dom.skill-routing", "dom.skill-select"]
      }
    }
  }
}
```

**Смысл:** агент может видеть только очереди скилов, ничего больше. Это безопасность — модель не может читать произвольные claims.

### 2.2. Host-filter (динамические permissions)

Механизм, который решает, что inject'ить в промпт, а что фильтровать на стороне хоста (OpenCode). Правила I1-I6:

| Правило | Суть |
|---------|------|
| I1 | DOM inject — только свои блоки |
| I2 | Host фильтрует свои блоки сам |
| I3 | skill-queue inject'ится, остальное фильтруется |
| I4 | CAP согласуется между plan → producer → host |
| I5 | τ-gate не пускает дубликаты |
| I6 | Всё падает в stderr для observability |

### 2.3. E2E тест `check_skills_in_prompt.py`

Полный цикл: brief → stepFromBrief → queue_producer → hook → inject.  
**Я использовал этот тест** для верификации своей E2E цепочки.

---

## 3. Сопоставление: что дала каждая ветка

| Аспект | code-orchestrator (я) | dom-router (параллельная) | Синергия |
|--------|----------------------|--------------------------|----------|
| **План** | Починил identity (P1), dedup (P2), hierarchy (P3) | — | План стабилен, можно inject'ить |
| **Brief** | Убрал шум, добавил CAP, variants, diff, context monitor | — | Brief готов к показу скилов |
| **Promptizer** | Multi-claim, fallback, расширенные маркеры | — | Контекст заполнен |
| **CAP** | Сменил dead code на живой `_capabilities()` | — | CAP: теперь в CURRENT строке |
| **accept** | Установил на П1 через `dom_annotate` | — | Очередь знает, какие скилы нужны |
| **Permissions** | — | dom-router profile | Безопасность: модель не читает лишнего |
| **Host-filter** | — | I1-I6 правила инжекции | Хост не дублирует DOM |
| **E2E test** | Использовал для верификации | Написал `check_skills_in_prompt.py` | PASS |
| **τ-gate** | 9/9 PASS | — | Не переиздаёт блоки |
| **Fork** | `CLAIM_FORKED` + variant-ветка | — | Конфликты не теряют данные |

---

## 4. Конфликты и рассогласования

### 4.1. План перезатирался

**Моя ветка:** установила контексты на П1-П9 через `plan_ingest(mode='partial')` на r37.

**Параллельная ветка:** `plan_ingest` без `base_revision` (hotfix 54b7f57) → создала новый план на r35. Мои контексты пропали.

**Итог:** оба правы, но не синхронизированы. Нужен общий `base_revision`.

### 4.2. Разные приоритеты

**Я:** чинил ядро (планирование, память, контекст).
**Параллельная:** чинила периферию (доставка, безопасность, тесты).

**Проблема:** без моего fix'а (promptizer fallback) контекст остаётся `not recorded`. Без её fix'а (host-filter) скилы не доставляются. Оба нужны.

### 4.3. MCP-сервера

**Я:** не подключал coder_router — не нужен для brief/promptizer.
**Параллельная:** не подключала — фокус на index.js и permissions.

**Итог:** coder_router остался не у дел. Но он может понадобиться для следующей волны (live agent).

---

## 5. Общая картина

```
Моя ветка (ядро):                           Параллельная ветка (периферия):
planning.py  ──────────────────────────────  index.js
  P1: plan identity                            dom-router permissions
  P2: dedup guard                              I1-I6 injection rules
  P3: hierarchy                                host-filter

brief.py  ────────────────────────────────  brief.py
  redesign (шум убран)                         (конфликт: parallel edits)
  CAP: wired _capabilities()
  variants, diff, context monitor

promptizer.py
  multi-claim synthesis
  fallback + expanded markers
                                            check_skills_in_prompt.py
  τ-gate 9/9 PASS                             E2E тест
  Fork CLAIM_FORKED
```

**Итог:** две ветки сделали разную работу на одних и тех же файлах. Моя — ядро, параллельная — доставку. Без обеих цепочка не замкнётся. Нужна синхронизация `base_revision` и мёрж brief.py.

---

## 6. Моя позиция относительно параллельной ветки

| Критерий | Моя ветка | Параллельная ветка |
|----------|-----------|-------------------|
| **Глубина** | Ядро: планирование, память, контекст | Периферия: доставка, безопасность, тесты |
| **Риск** | Меняет core-логику (planning.py) | Меняет хост (index.js) |
| **Тесты** | τ-gate 9/9, fork, stress | E2E check_skills_in_prompt |
| **Зависимости** | promptizer требует claims | brief требует promptizer |
| **Результат** | 8 замкнутых цепочек | 1 E2E тест, правила инжекции |

**Мы дополняем друг друга.** Без моих fix'ов brief показывал бы `not recorded`. Без её fix'ов скилы не доставлялись бы в промпт. Конфликт в brief.py — технический, решается мёржем.
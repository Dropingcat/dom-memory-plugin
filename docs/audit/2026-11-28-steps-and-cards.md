# Шаги и карточки: текущее состояние

**Дата:** 2026-11-28

---

## 1. Как работает сейчас

### 1.1. Шаг (CURRENT)

Извлекается из brief:

```
CURRENT: П1 "0. Аксиома" [HP] [pending] CAP: sqlite,testing
```

Парсится `stepFromBrief()` в:

```javascript
step = {
  step_id: "П1",
  title: "0. Аксиома",
  cap: ["sqlite", "testing"]     // ← из CAP: в CURRENT строке
}
```

### 1.2. Карточка (skill queue)

Вызывается `queue_producer.py --step <json>`:

```json
{
  "step_id": "П1",
  "title": "0. Аксиома",
  "cap": ["sqlite"]
}
```

Продюсер возвращает карточку:

```
step: 0. Аксиома [sqlite | no-category]
use: skill_search — no consensus queue for this step
how: use skill_search with the step context
gap: sqlite -> skill_search
```

### 1.3. Инжекция

τ-gate проверяет fingerprint → если не переиздаётся → inject в event.system:

```
[dom-memory] skill-queue injected via system: skill_search (220 chars, idle 0)
```

---

## 2. Что работает

| Звено | Статус | Проверка |
|-------|--------|----------|
| **CURRENT: П1 CAP: sqlite** | ✅ | `stepFromBrief()` парсит в step.cap = ["sqlite"] |
| **queue_producer.py** | ✅ | Возвращает block_text с queue, gaps, fingerprint |
| **τ-gate** | ✅ | 9/9 PASS. Не переиздаёт тот же блок |
| **inject via system** | ✅ | `check_skills_in_prompt.py` — PASS |

### 2.1. Тест producer вживую

```bash
$ echo '{"step_id":"П1","title":"0. Аксиома","cap":["sqlite"]}' \
  | python queue_producer.py --step -
```

```json
{
  "status": "OK",
  "step_id": "П1",
  "queue": ["skill_search"],
  "block_text": "step: 0. Аксиома [sqlite]\nuse: skill_search...",
  "fingerprint": "f466a356635ca2aba4570cb95074bd8932d1993111a27afe37a556794753cf74"
}
```

### 2.2. Тест E2E (check_skills_in_prompt.py)

```
PASS check_skills_in_prompt: queue=['sqlite-migration', 'dom-memory'],
  block=220 chars, injected via system
```

---

## 3. Что НЕ работает (и почему)

| Проблема | Причина | Статус |
|----------|---------|--------|
| **Queue пуст** | CAP="sqlite" не маппится в конкретный skill в текущем index | ⚠️ Нужно обновить `skills.card.json` |
| **Нет live сессии** | Не запущен `opencode run` с dom-router | ⏳ Нужен терминал |
| **Variant actions не подключены к producer** | Spec 2 реализован в brief, но queue_producer не видит варианты | 📅 След. шаг |
| **Multi-claim не в producer контексте** | producer видит только step.cap, не видит chain шагов | 📅 След. шаг |

---

## 4. Что нужно для полного цикла

### 4.1. Обновить skills.card.json

Добавить маппинг для CAP:

```json
{
  "cap": "sqlite",
  "verified_provides": ["sqlite", "migration"],
  "card": {"name": "sqlite-manager", "group": "storage"}
}
```

Сейчас `sqlite` не маппится → queue пуст → блок падает в "no consensus queue".

### 4.2. Подключить variant actions к producer

Spec 2 добавил `ВАРИАНТЫ A: П1.1, B: П1.2` в brief. Нужно, чтобы producer видел `step.variants` и мог выбирать skills под конкретный вариант.

### 4.3. Запустить live агента

```bash
opencode run --agent dom-router --plan r43
```

Тогда цепочка замкнётся в реальном времени:
1. Модель получает brief с CURRENT + VARIANTS
2. Выбирает вариант A
3. Пишет claim "Выбран A: ..."
4. Следующий prompt → producer видит новый шаг
5. inject → модель продолжает
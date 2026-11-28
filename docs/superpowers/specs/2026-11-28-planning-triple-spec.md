# Spec: Улучшение блока планирования — три точки роста

**Дата:** 2026-11-28  
**Автор:** Code Orchestrator  
**Статус:** Draft

---

## Базовые принципы (канон)

1. **LLM свидетельствует, код решает** — факты жёстко, стиль свободно
2. **Contract-first:** нет валидатора/автотеста — нет контракта
3. **Разделение ролей:** coder/result reviewer/process auditor не смешиваются
4. **Deterministic control plane:** state, budget, retry, stop criteria решает код
5. **Guard-first:** недоверенный контекст проверяется перед использованием
6. **Fail closed:** нет схемы/guard/sandbox/test/budget — блок
7. **Cohesion > coupling, single responsibility, stateless workers**

---

## Spec 1: Multi-claim синтез в promptizer

### Что сейчас

`promptizer.resolve('now', ...)` возвращает **один** claim — последний по времени с указанной ролью и маркером:

```python
def linked_claim(c, task_id, roles, limit):
    return db.execute('... ORDER BY cl.rowid DESC LIMIT 1')
```

В brief попадает: `CURRENT MEANING: Сейчас: исследую инжекцию...`

### Что должно быть

Показывать **3 последних** `now` claim как хронологию шагов:

```
CURRENT MEANING:
  Шаг 1: исследовал live-инжекцию (system_blocks 5→6)
  Шаг 2: проверил контекст П1 (promptizer fallback)
  Шаг 3: фикс fork теста (две сессии)
```

### Acceptance criteria

| # | Критерий | Проверка |
|---|----------|----------|
| 1 | resolve('now', ...) возвращает до 3 claims, а не 1 | `len(result) <= 3` |
| 2 | Claims отсортированы по времени (старый → новый) | `ORDER BY cl.rowid ASC` |
| 3 | Каждый claim обрезан до 240 символов | `_clip(text, 240)` |
| 4 | Если claims < 3 — показывает сколько есть | Без падений |
| 5 | Если claims = 0 — fallback на context/header | Как сейчас |

### Реализация

**Файл:** `opencode/mockup/promptizer.py`, `claude/mockup/promptizer.py`

```python
def linked_claims_multi(c, task_id, roles, limit, max_count=3):
    """Latest N linked work claims as a list of (text, claim_id)."""
    if not roles:
        return []
    placeholders = ','.join('?' * len(roles))
    rows = c.execute(
        'SELECT cl.id FROM task_claims tc JOIN claims cl ON cl.id=tc.claim_id '
        'WHERE tc.plan_task_id=? AND tc.role IN (%s) ORDER BY cl.rowid DESC LIMIT ?' % placeholders,
        (task_id,) + tuple(roles) + (max_count,),
    ).fetchall()
    return [(distill(planning._claim_text(c, row['id']) or '', limit), row['id']) for row in rows]
```

В `resolve()` для `name='now'`:

```python
if name == 'now':
    claims = linked_claims_multi(c, task_id, spec.get('roles') or (), limit, 3)
    if claims:
        texts = [t for t, _ in claims if t]
        if texts:
            return {'text': '\n'.join('  Шаг %d: %s' % (i + 1, t) for i, t in enumerate(texts)),
                    'source': 'claim_multi', 'anchor': claims[0][1]}
```

### Влияние на brief

Будет показывать:

```
  ── ТЕКУЩАЯ ЗАДАЧА ──
    П1 "0. Аксиома" [HP] [pending]
    → Измерить размер промпта
  CURRENT: П1 "0. Аксиома" [HP] [pending] CAP: sqlite,testing
  CURRENT MEANING:
    Шаг 1: исследовал live-инжекцию
    Шаг 2: проверил контекст П1
    Шаг 3: фикс fork теста
  → После шага запиши dom_claim(plan_task: "П1", ...)
```

### Анти-цели

- Не больше 3 claims (лимит на длину brief)
- Не смешивать разные типы (only `now` type)
- Не показывать claims из других П_N

---

## Spec 2: Variant actions в CURRENT

### Что сейчас

`CURRENT: П1 "0. Аксиома" [HP] [pending]` — один линейный путь.

### Что должно быть

Показывать дочерние задачи текущего П_N как варианты действий:

```
  ── ТЕКУЩАЯ ЗАДАЧА ──
    П1 "0. Аксиома" [HP] [pending]
    → Измерить размер промпта

  ВАРИАНТЫ (выбери и запиши claim):
    A: П1.1 — Средний промпт: ~80K chars
       → Разобрать: кто сколько токенов
    B: П1.2 — Стоимость промпта
       → Оценить экономию от сокращения
    C: П1.3 — Снапшоты
       → Сколько, объём, частота изменений

  После выбора → dom_claim(plan_task: "П1.1", text: "Выбран A: разбираю средний промпт...", keywords: ["variant"])
```

### Acceptance criteria

| # | Критерий | Проверка |
|---|----------|----------|
| 1 | Показывает дочерние задачи текущего П_N | children = plan_tree(П1).tasks[0].children |
| 2 | Каждый вариант показывает path + title + context | path, title, context из child header |
| 3 | Не больше 4 вариантов (лимит brief) | `children[:4]` |
| 4 | Если children нет — секция не показывается | Как сейчас |
| 5 | Инструкция модели: запиши claim с выбранным вариантом | `"Выбран A: ..."` |

### Реализация

**Файл:** `opencode/mockup/brief.py`, `claude/mockup/brief.py`

После секции `ТЕКУЩАЯ ЗАДАЧА`, перед `ДАЛЕЕ ПО ПЛАНУ`:

```python
# ── VARIANT ACTIONS (children of current task) ──
variants = children.get(current['plan_task_id'], [])
if variants:
    lines.append('')
    lines.append(SEP + 'ВАРИАНТЫ (выбери и запиши claim) ' + SEP)
    labels = 'ABC'
    for idx, child in enumerate(variants[:4]):
        h_v, p_v = _header(c, child)
        ctx_v = p_v.get('context') or ''
        lines.append('  %s: %s — %s' % (labels[idx], child.get('path'), _short(child.get('title'), 80)))
        if ctx_v:
            lines.append('     → ' + _short(ctx_v, 180))
    lines.append('  После выбора → dom_claim(plan_task: "%s", text: "Выбран <буква>: ...", keywords: ["variant"])' % current['path'])
```

### Влияние на promptizer

Добавить маркер `variant` в SPECS для `now`:

```python
'now': {
    'markers': ('сейчас', 'сейчас ', 'now', 'идёт', 'идет', 'делаю', 'планиру', 'текущ', 'шаг', 'этап', 'стадия', 'выбран'),
    'roles': ('implements', 'validates', 'documents'),
},
```

### Анти-цели

- Не добавлять варианты, если у задачи нет детей (пустая секция)
- Не показывать больше 4 вариантов
- Не смешивать с подзадачами других уровней

---

## Spec 3: Diff между шагами

### Что сейчас

Brief статичен — показывает одну структуру каждый промпт. Модель не видит, что изменилось.

### Что должно быть

Показывать дельту между текущим и предыдущим состоянием:

```
  ── НОВОЕ С ПРОШЛОГО ШАГА ──
  ✓ Записан claim "Сейчас: исследовал инжекцию" (П1)
  ✓ Обновлён контекст П2 (был пуст)
  ⚠ П8-П9 не имеют header (созданы, но пусты)
```

### Acceptance criteria

| # | Критерий | Проверка |
|---|----------|----------|
| 1 | Показывает новые claims за последние N шагов | `plan_checks` с `changed=1` |
| 2 | Показывает обновления контекста | property events на header claims |
| 3 | Показывает проблемы (пустые контексты, missing headers) | context monitor |
| 4 | Не больше 5 строк дельты | лимит |

### Реализация

**Файл:** `opencode/mockup/brief.py`, `claude/mockup/brief.py`

```python
# ── DIFF: what changed since last step ──
diffs = []
# New claims in current task since last N plan checks
recent = c.execute(
    'SELECT cl.id, cl.raw, cl.origin_branch FROM claims cl '
    'JOIN plan_checks pc ON 1=1 '
    'WHERE cl.rowid > (SELECT COALESCE(MAX(c2.rowid), 0) - 20 FROM claims c2) '
    'ORDER BY cl.rowid DESC LIMIT 5'
).fetchall()
for row in recent:
    claim_text = planning._claim_text(c, row['id']) or ''
    if 'Сейчас:' in claim_text:
        diffs.append('✓ Записан claim "' + _short(claim_text, 60) + '" (' + row['origin_branch'] + ')')

# Context updates
updated_ctx = c.execute(
    'SELECT e.claim_ref, e.payload FROM events e '
    'WHERE e.kind=\'property\' AND e.payload LIKE \'%context%\' '
    'ORDER BY e.seq DESC LIMIT 3'
).fetchall()
for row in updated_ctx:
    import json
    try:
        p = json.loads(row['payload'])
        if p.get('value', {}).get('value', {}).get('name') == 'context':
            task_path = '?' # could resolve from claim
            diffs.append('✓ Обновлён контекст ' + task_path)
    except: pass

if diffs:
    lines.append('')
    lines.append(SEP + 'НОВОЕ С ПРОШЛОГО ШАГА ' + SEP)
    for d in diffs[:5]:
        lines.append('  ' + d)
```

### Анти-цели

- Не показывать пустую секцию (ничего не изменилось)
- Не дублировать context monitor
- Не показывать технические детали (hex id, revision numbers)

---

## Сводка изменений

| Spec | Файлы | Строк кода | Сложность |
|------|-------|------------|-----------|
| 1. Multi-claim | `promptizer.py` ×2 | ~20 | 🟢 2 часа |
| 2. Variants | `brief.py` ×2 | ~25 | 🟢 3 часа |
| 3. Diff | `brief.py` ×2 | ~30 | 🟡 4 часа |
| **Итого** | **6 файлов** | **~75 строк** | **~1 день** |

### Приоритет

1. **Multi-claim** — самый дешёвый, максимальный эффект (модель видит прогресс)
2. **Variants** — добавляет ветвление, превращает план из линейного в дерево решений
3. **Diff** — добавляет динамику, но требует больше кода для отслеживания изменений
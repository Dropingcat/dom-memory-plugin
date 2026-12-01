# Спека: Skill Routing v2 — accept-first hybrid + auto-pad + learning

**Дата:** 2026-12-01  
**Статус:** DRAFT (ждёт E22 аудит claim-цепочки)  
**Решение:** Вариант C (Meta-Analyst CHECK-EIGHT)

---

## Проблема

`queue_producer` = advisory 5 карт, queue=[] на реальном шаге. Консенсус 3+ не набирается: шаг «0. Аксиома» не имеет контекста → BM25 не срабатывает → 0 сигналов. E2E проходит только с hardcoded brief (большой контекст шага).

## Выбранное решение: C — accept-first hybrid

### Механика

```
Шаг имеет accept: [skill_id, ...]          ← новое обязательное поле в capabilities.json

 Роутинг (skill_router.capabilities_from_accept расширяется):

   accept непустой И accept[skill_id] имеет CAP-матч с step.cap:
       → queue.push(card)                    ← БЕЗ консенсуса, детерминированно
       → advisory НЕ показывается (queue уже есть)

   accept пустой ИЛИ ни один accept-skill не матчится по CAP:
       → advisory-ветка (текущая BM25 + консенсус 3+)
       → Wave 3: автоподкладка топ-3 скилов по CAP-матчу в accept перед роутингом
         (accept становится непустым → первая ветка срабатывает)

   Обучение (Wave 4):
       factory_skill_usage(success=true, skill_id=X, step_id=Y):
         → dom_annotate(header claim шага Y, property "accept", append X)
         → следующий роутинг шага Y уже знает про X без ручного редактирования
```

### Почему C (а не A или B)

| Требование | A (BM25) | B (явный mapping) | C (hybrid) |
|-----------|----------|-------------------|------------|
| queue≥1 на реальном шаге | ❌ пустой контекст | ✅ но ломает консенсус | ✅ accept-first, консенсус сохранён для fallback |
| Обновляется при изменении CAP | ❌ BM25 статичен | ❌ ручное | ✅ CAP матчится каждый роутинг |
| Учится на feedback | ❌ | ❌ | ✅ Wave 4 hook |
| Не ломает E2E | ✅ | ❌ (меняет контракт) | ✅ fallback-ветка нетронута |

## Wave-план

| Wave | Что | Критерий | Статус |
|------|-----|----------|--------|
| **1. Schema** | `accept: [skill_id]` в capabilities.json + валидация (обязательное поле, ошибка если пусто на загрузке) | capabilities.json валидируется; шаг без accept → не падает, но advisory-ветка | ⏳ |
| **2. Router** | `skill_router.py`: accept непустой + CAP матч → `queue.push` без консенсуса. Пустой accept → fallback (текущий BM25+консенсус) | На реальном шаге с accept=[consensus-sqlite] и CAP=sqlite → queue≥1 | ⏳ |
| **3. Auto-pad** | При пустом accept: перед роутингом подкладка топ-3 скилов по CAP-матчу в accept (временный, не в БД) | queue≥1 даже при пустом исходном accept | ⏳ |
| **4. Learning** | Hook на factory_skill_usage: при success → `dom_annotate(property "accept", append skill_id)` на header claim шага | После 3 успешных роута skill_id в accept без ручного редактирования | ⏳ |
| **5. E2E** | Переписать `check_skills_in_prompt.py`: реальный шаг `select_step({"step_id":"П1","title":"...","cap":["sqlite"]})` без hardcoded brief | queue≥1 на реальных данных | ⏳ |

## Связка с claim-цепочкой (E22 аудитор)

Роутинг скилов и breadcrumb — две независимые цепочки, обе сломаны в live:

| Цепочка | Текущий статус | Что нужно |
|---------|---------------|-----------|
| step → skill queue | advisory работает, queue пуста | Wave 1-3 (accept-first + auto-pad) |
| model → claim | hook написан, arg bug починен (441e829), но: step_id «П1» не маппится на plan_task_id «pt-xxxx» | Маппинг path→plan_task_id перед записью claim |
| claim → breadcrumb | query в brief.py ищет task_claims по plan_task_id — если claim записан с неправильным id, не найдёт | Починить маппинг (тот же фикс) |

### Маппинг step_id → plan_task_id (нужен для обеих цепочек)

```python
# brief.py / queue_producer.py — добавить helper
def resolve_plan_task_id(c, step_id: str) -> str | None:
    """'П1' → 'pt-2b58ca75d1e931a3' (current_plan_tasks.path → plan_task_id)."""
    row = c.execute(
        'SELECT plan_task_id FROM current_plan_tasks WHERE path=? AND archived=0 '
        'ORDER BY source_revision DESC LIMIT 1', (step_id,)
    ).fetchone()
    return row[0] if row else None
```

В `autoClaimAfterTool`: перед `run(queueProducer, ["--step", ...])` резолвить `step.step_id` → реальный `plan_task_id` и подставить в step JSON.

В brief.py breadcrumb: уже фильтрует по `plan_task_id IN (active tasks)` — после фикса маппинга найдёт claims.

## Файлы для изменения

| Файл | Wave | Изменение |
|------|------|-----------|
| `opencode/mockup/capabilities.json` | 1 | добавить `accept` в каждую card |
| `opencode/mockup/skill_router.py` | 2 | accept-first ветка в `capabilities_from_accept` / `select_step` |
| `opencode/scripts/queue_producer.py` | 3 | auto-pad топ-3 по CAP при пустом accept |
| `opencode/index.js` | 4 | hook на factory_skill_usage → dom_annotate accept |
| `opencode/index.js` | claim | `resolvePlanTaskId` перед autoClaimAfterTool |
| `opencode/mockup/brief.py` | claim | breadcrumb: резолвить step_id → plan_task_id |
| `tests/check_skills_in_prompt.py` | 5 | реальный шаг вместо hardcoded brief |
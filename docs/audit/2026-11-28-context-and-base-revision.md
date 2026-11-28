# Аналитика: контекст на П1 + base_revision

**Дата:** 2026-11-28

---

## Проблема 1: context на П1 (server field)

### Почему это проблема

| Факт | Следствие |
|------|-----------|
| `context` = server field в `dom_annotate` | Нельзя установить через `dom_annotate(kind="property", name="context")` |
| `plan_ingest(contexts={"П1": "..."})` — единственный способ | Работает, но только с правильным `base_revision` |
| Без `base_revision` — создаётся новый header | context теряется (V4 фикс наследует accept, но context может не унаследоваться если его вообще не было) |
| `brief.py` читает `props.get('context')` | Если context пуст — в brief попадает fallback на title |

### Варианты решения

#### A1: Установить через plan_ingest с base_revision

```python
plan_ingest(mode="partial", base_revision="r47",
            plan="1. 0. Состояние на сейчас",
            contexts={"П1": "Измерить размер промпта..."})
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Единственный канонический способ | ❌ Требует точного base_revision |
| ✅ context — server field, всё честно | ❌ Если base_revision устарел — PLAN_CONFLICT |
| ✅ V4 фикс сохранит accept | ⚠️ Нужно знать текущую ревизию |
| **Сложность:** 🟢 1 строка | **Риск:** низкий |

#### A2: `user_context` — не-server field

Добавить в `brief.py` чтение `user_context` как fallback к `context`:

```python
baseline = props.get('context') or props.get('user_context') or task.get('title') or ''
```

И устанавливать через:

```python
dom_annotate(kind="property", name="user_context", value="Измерить размер промпта...")
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Работает через dom_annotate (не server field) | ❌ Два источника истины (context + user_context) |
| ✅ V4 фикс наследует user_context при update | ❌ Нужно менять brief.py (2 файла) |
| ✅ Не требует plan_ingest | ⚠️ Путаница: какой context приоритетнее? |
| **Сложность:** 🟢 10 строк | **Риск:** низкий, но дублирование |

#### A3: Разрешить `context` в dom_annotate

Изменить `claim_entry.py` — убрать `context` из server fields whitelist.

| Хорошо | Плохо |
|--------|-------|
| ✅ Прямое решение | ❌ Нарушает контракт server field |
| ✅ Ничего не менять в brief.py | ❌ Может сломать plan_ingest (context перетрёт?) |
| **Сложность:** 🟢 1 строка | **Риск:** 🔴 высокий — server fields защищают целостность данных |

#### A4: `note_context` — явный user property

Аналог A2, но с явным именем `note_context`:

```python
dom_annotate(kind="property", name="note_context", value="...")
```

brief.py:

```python
baseline = props.get('context') or props.get('note_context') or task.get('title') or ''
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Явное имя, не конфликтует с server field | ❌ Новое имя — нужно документировать |
| ✅ V4 наследует | ❌ Всё равно менять brief.py |
| **Сложность:** 🟢 10 строк | **Риск:** низкий |

---

## Проблема 2: base_revision / перезапись плана

### Почему это проблема

| Факт | Следствие |
|------|-----------|
| `plan_ingest(force=True)` без base_revision | Создаёт новый plan_task_id |
| Две параллельные ветки | Перезаписывают план друг друга |
| Нет сигнала о конфликте | Потеря изменений молча |

### Варианты решения

#### B1: Принудительный base_revision

В `ingest()` — если `base_revision is None` и план существует — отклонять:

```python
if base_revision is None and state is not None:
    raise Denied('BASE_REVISION_REQUIRED', hint='Send base_revision to continue the existing plan.')
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Всегда явный контракт | ❌ Ломает все hotfix'ы (54b7f57) |
| ✅ Никаких молчаливых перезаписей | ❌ Новый разработчик не сможет сделать первый ingest |
| **Сложность:** 🟢 3 строки | **Риск:** 🔴 высокий — breaking change |

#### B2: Plan identity по path, не по title

В `flatten()` — убрать проверку `old_root != root_id`:

```python
# Убрать: if old_root is not None and old_root != root_id: previous = None
# Всегда: previous сохраняется
```

| Хорошо | Плохо |
|--------|-------|
| ✅ План никогда не теряет identity при смене заголовка | ❌ Нарушает plan-identity.md (r11 fix) |
| ✅ V4 inheritance работает (тот же plan_task_id) | ❌ Невозможно создать "новый план" с новым заголовком |
| **Сложность:** 🟢 1 строка | **Риск:** 🟡 средний — потеря разграничения планов |

#### B3: WARNING при перезаписи

В `_ingest_result()` — если `action='created'` и был предыдущий план — добавить `warnings`:

```python
if forced_over:
    warnings.append('Plan was overwritten (forced over %s). Properties may have been lost.' % forced_over)
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Сигнал есть — не молча | ❌ Не предотвращает — только пост-фактум |
| ✅ Легко реализовать | ⚠️ WARNING можно проигнорировать |
| **Сложность:** 🟢 5 строк | **Риск:** низкий |

#### B4: Plan merge (трёхсторонний мёрж)

При конфликте base_revision — не отклонять, а пытаться смержить properties из обеих версий:

```python
if base_revision != state['source_revision']:
    old_props = load_properties_from_revision(base_revision)
    new_props = load_properties_from_current_revision()
    merged = merge_properties(old_props, new_props, current_props_from_ingest)
    # merged содержит accept из старой + context из новой
```

| Хорошо | Плохо |
|--------|-------|
| ✅ Не теряет данные | ❌ Сложность O(n²) по числу properties |
| ✅ Автоматически | ❌ Не всегда возможно (accept vs reject) |
| **Сложность:** 🔴 100+ строк | **Риск:** 🟡 средний — неверный мёрж |

---

## Рекомендация: комбинация

| Проблема | Вариант | Почему |
|----------|---------|--------|
| **Context на П1** | **A2: `user_context`** | Самый безопасный. Не ломает контракты, V4 наследует |
| **base_revision** | **B3: WARNING** | Не ломает существующий код, даёт сигнал |
| **+** | **A1: plan_ingest с base_revision** | Для первого раза — установить context через канонический способ |

### Что делаем

1. **Сейчас:** `plan_ingest(mode="partial", base_revision=r47, contexts={"П1": "..."})` — поставит context
2. **В brief.py:** добавить fallback `user_context` — чтобы можно было править через `dom_annotate`
3. **В planning.py:** добавить WARNING при перезаписи — сигнал разработчику
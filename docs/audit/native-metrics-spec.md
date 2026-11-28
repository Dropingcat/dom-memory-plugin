# Нативная метрическая система — глубокая интеграция с окружением

**Дата:** 2026-11-28
**Ветка:** AQ400 (метрики)
**Принцип:** метрики не выдумываются — они извлекаются из того, что уже есть.

---

## 0. Проблема искусственных метрик

Сейчас мы делаем: придумали I1–I6, вручную замерили промпты, написали скрипт для CSV.

Проблема: метрики живут отдельно от системы. Их нужно пересчитывать, они устаревают, их никто не обновляет.

**Нативный подход:** метрики — свойства самого окружения. Не скрипт считает «токены в промпте», а монитор **уже** знает размер каждого снапшота. Не мы придумываем «blocker_severity» — он выводится из `denied` и `error` в hooks.

---

## 1. Источники метрик (уже есть)

| Источник | Что даёт | Формат | Обновление |
|----------|----------|--------|------------|
| **DOM ledger** | claims, branches, plan, chain, review | SQLite (`.dom-memory/main/dom.sqlite3`) | real-time |
| **Monitor hooks** | prompt/context/τ events, duration, error | JSONL (`.dom-memory/observability/hooks-*.jsonl`) | per-event |
| **Monitor snapshots** | system prompt size, blocks, tools | JSON (`.dom-memory/observability/prompts/`) | per-prompt |
| **Git** | commits, files, LOC, branches | `git log`, `git diff` | per-commit |
| **Pipeline** | queue, confidence, gaps, signals | JSON (producer output) | per-step |
| **OpenCode** | skills count, tools count, permissions | System prompt (from snapshots) | per-session |

**Каждый источник уже содержит метрики. Их не нужно выдумывать — нужно извлечь.**

---

## 2. Типы метрик

### 2.1 Операционные (автоматические, per-event)

Извлекаются из монитора без дополнительных вычислений:

| Метрика | Источник | Тип | Формула |
|---------|----------|-----|---------|
| hook_duration_ms | hooks.jsonl | число | `duration_ms` |
| hook_status | hooks.jsonl | enum | `status ∈ {ok, injected, silent, error}` |
| snapshot_total_chars | snapshot.json | число | `len(system_text)` |
| notes_present | snapshot.json | bool | `'[DOM MEMORY INDEX]' in text` |
| skill_queue_present | snapshot.json | bool | `'step:' in text` |
| tau_gate_idle | snapshot.json | bool | `'[τ-gate] idle' in text` |
| tau_gate_emit | snapshot.json | bool | `'[τ-gate] emit' in text` |
| error_help_present | snapshot.json | bool | `'⚠️ dom_' in text` |
| chain_status | dom.sqlite3 | enum | `CHAIN_OK | CHAIN_BROKEN` |
| claim_count | dom.sqlite3 | число | `SELECT count(*) FROM claims` |
| event_count | dom.sqlite3 | число | `SELECT count(*) FROM events` |
| plan_revision | dom.sqlite3 | число | `source_revision` |
| plan_open_items | dom.sqlite3 | число | `SELECT count(*) FROM plan_tasks WHERE status='pending'` |

### 2.2 Вычислительные (агрегаты)

Требуют простых вычислений над операционными:

| Метрика | Формула | Что показывает |
|---------|---------|----------------|
| skills_in_prompt_chars | `sum(len(skills_block))` за N сессий | Эффективность permissions |
| avg_hook_duration | `avg(duration_ms)` за день | Производительность хуков |
| tau_gate_efficiency | `idle_count / (idle_count + emit_count)` | % сэкономленных инжекций |
| skills_reduction_pct | `(1 - skills_chars_after / skills_chars_before) * 100` | Насколько permissions сократили промпт |
| cap_coverage | `snapshots_with_cap / snapshots_with_notes` | % шагов с CAP |
| injection_overhead_pct | `dom_chars / total_system_chars * 100` | I3: ≤5% |
| queue_hit_rate | `queue_matches_cap / queue_total` | Точность роутера |

### 2.3 Стратегические (тренды)

Изменение вычислительных метрик во времени:

| Метрика | Тип | Цель |
|---------|-----|------|
| skills_reduction_pct (тренд) | должен расти | permissions работают |
| queue_hit_rate (тренд) | должен расти → 1.0 | роутер учится |
| cap_coverage (тренд) | должен расти → 1.0 | accept добавляются |
| tau_gate_efficiency (тренд) | должен расти → 0.8 | τ-гейт экономит |

---

## 3. Сборка метрик в дашборд

Вместо отдельного скрипта — **расширение монитора**. Новый endpoint `/api/metrics`:

```python
# monitor/server.py — новый эндпоинт
def get_metrics(project_dir):
    hooks = read_hooks(project_dir, limit=1000)
    snapshots = read_snapshots(project_dir, limit=100)
    db = sqlite3.connect(f'{project_dir}/.dom-memory/main/dom.sqlite3')
    
    return {
        'operational': {
            'claim_count': db.execute('SELECT count(*) FROM claims').fetchone()[0],
            'event_count': db.execute('SELECT count(*) FROM events').fetchone()[0],
            'chain_status': get_chain_status(db),
            'plan_revision': get_plan_revision(project_dir),
        },
        'computational': {
            'avg_hook_duration_ms': avg([h['duration_ms'] for h in hooks]),
            'tau_gate_efficiency': compute_tau_efficiency(hooks),
            'skills_reduction_pct': compute_skills_reduction(snapshots),
            'cap_coverage': compute_cap_coverage(snapshots),
            'injection_overhead_pct': compute_overhead(snapshots),
            'queue_hit_rate': compute_queue_hit_rate(snapshots),
        },
        'strategic': {
            'skills_reduction_trend': compute_trend(history, 'skills_reduction'),
            'queue_hit_rate_trend': compute_trend(history, 'queue_hit_rate'),
            'tau_efficiency_trend': compute_trend(history, 'tau_efficiency'),
            'cap_coverage_trend': compute_trend(history, 'cap_coverage'),
        },
        'i_invariants': {
            'I1_single_purpose': check_I1(snapshots),
            'I2_no_duplication': check_I2(snapshots),
            'I3_under_5pct': check_I3(snapshots),  # dom_chars / total < 0.05
            'I4_no_extra_skills': check_I4(snapshots),
            'I5_has_metrics': check_I5(snapshots),
            'I6_fail_open': check_I6(hooks),
        },
        'updated_at': datetime.utcnow().isoformat(),
    }
```

### Dashboard UI

Вкладка "Metrics" в мониторе:

```
┌─────────────────────────────────────────────────────┐
│ METRICS                    ⚡ live   📈 7d   📊 30d  │
├─────────────────────────────────────────────────────┤
│ I1-I6 compliance      │ 5/6 ✅  │ 83%  │ 75% │
│ Skills reduction       │ 98.4%   │ ⬆️ +12% │ +45% │
│ Queue hit rate         │ 1.0     │ ⬆️ +0.3 │ +0.5 │
│ CAP coverage           │ 0%      │ ➡️ 0% │ 0% │ ← need accept │
│ τ-gate efficiency      │ 0.65    │ ⬆️ +0.1 │ +0.2 │
│ Injection overhead     │ 3.3%    │ ➡️ -0.5% │ -1% │ ← target ≤5% │
│ Avg hook duration      │ 245ms   │ ⬇️ -10ms │ -30ms │
│ Chain status           │ CHAIN_OK│ ⬆️ stable │ stable │
├─────────────────────────────────────────────────────┤
│ TOP BLOCKERS                                          │
│ M1: accept в план — CAP=0 → queue=skill_search       │
│ M5: tool signatures — 9K chars, no permissions fix    │
└─────────────────────────────────────────────────────┘
```

---

## 4. План реализации

| Шаг | Что | Файлы | LOC | Зависимость |
|-----|-----|-------|-----|-------------|
| **M1** | Новый endpoint `/api/metrics` в monitor | `opencode/monitor/server.py` | ~80 | — |
| **M2** | Парсер: извлекает I1-I6 из снапшотов | `opencode/monitor/metrics.py` | ~100 | M1 |
| **M3** | Парсер: извлекает тренды из hooks | `opencode/monitor/metrics.py` | ~60 | M1 |
| **M4** | Dashboard UI: вкладка Metrics | `opencode/monitor/static/index.html` | ~100 | M2–M3 |
| **M5** | Claim: метрики в DOM | `dom_claim(branch=AQ400, type=decision, ...)` | — | M1–M4 |

### Принципы (нативные)

1. **Метрики не пишутся специально** — они извлекаются из существующих данных
2. **Монитор — единая точка сбора** — он уже читает hooks и snapshots
3. **I1–I6 проверяются автоматически** — не скриптом раз в день, а каждым запросом к /api/metrics
4. **Тренды строятся из истории** — старые снапшоты не удаляются, metrics суммирует их

---

## 5. Критерий готовности

```python
def metrics_ready():
    # M1
    response = requests.get('http://127.0.0.1:8777/api/metrics')
    assert response.status_code == 200
    
    # M2–M3
    data = response.json()
    assert 'operational' in data
    assert 'computational' in data
    assert 'strategic' in data
    assert 'i_invariants' in data
    
    # M4
    assert data['i_invariants']['I3_under_5pct']  # dom < 5% of prompt
    assert isinstance(data['computational']['tau_gate_efficiency'], float)
    
    return "METRICS READY"
```
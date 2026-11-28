# 5 Whys: почему live сняпшот показывает старый формат

---

## Почему 1: Live сняпшот показывает старый формат

```
[DOM MEMORY INDEX] plan r23 · 12 items
MAIN TASK: ... (root 149d33e5)
ROOT REQUEST: Гони здесь (149d33e5)
```

вместо:

```
── ПАМЯТЬ ПРОЕКТА ──────────────────────────────────
  ПЛАН r44 · 9 задач
  ЦЕЛЬ: Разработка плагина DOM
```

**Ответ:** Потому что этот сняпшот был сделан **до** наших коммитов. Время сняпшота: `13:08:43`. Наш первый коммит (`9c0971d`): `14:33`.

---

## Почему 2: Сняпшот сделан до коммитов

**Ответ:** Потому что live сессия (`ses_dde2750e1ffe`) не перезапускалась после наших изменений. Хуки продолжают inject'ить результат `project_brief()` из того же процесса.

---

## Почему 3: Хуки не перезапускались

**Ответ:** Потому что `opencode run` (который запускает live сессию) не был вызван повторно. Хуки живут в процессе сессии. Пока сессия не перезапущена — используются старые данные.

---

## Почему 4: Сессию не перезапускали

**Ответ:** Потому что план в `baseline DB` не синхронизирован с `dev DB`.

| База | Размер | Revision | Наши изменения |
|------|--------|----------|----------------|
| **baseline** (live) | 15 MB | r23 | ❌ нет |
| **dev** (plugin project) | 4 MB | r43 | ✅ есть |

Хуки запускаются с `projectDir = omh-baseline-dom-mcp` → читают `.dom-memory/main/dom.sqlite3` из baseline.

---

## Почему 5: Две БД не синхронизированы

**Коренная причина.**

| Факт | Детали |
|------|--------|
| `plan_ingest` делался в dev БД | `opencode-dom-memory-plugin/.dom-memory/main/dom.sqlite3` |
| `plan_ingest` НЕ делался в baseline БД | `omh-baseline-dom-mcp/.dom-memory/main/dom.sqlite3` |
| Хуки читают из baseline | `index.js строка 241: `OPENCODE_PROJECT_DIR = omh-baseline-dom-mcp` |
| Наши изменения есть в коде (`brief.py`) | ✅ Коммиты `9c0971d`...`8b296d8` |
| Но код читает старые данные | ❌ План r23 без context, без accept, без claims |

---

## Схема: кто что читает

```
                 Plugin project (dev)                 Baseline (live)
                    │                                      │
                    │ opencode/mockup/                      │ omh-baseline-dom-mcp/
                    │ brief.py ← НОВЫЙ КОД                 │ .dom-memory/main/
                    │                                      │ dom.sqlite3 ← СТАРЫЕ ДАННЫЕ
                    │                                      │
index.js ───────────┤                                      ├─── читает БД
(хуки)              │ hooks/                               │
  plan_hook.py ─────┤                                      │
  plan_check_hook.py┤                                      │
                    │                                      │
                    │ run из opencode/                       │
                    │ (наш код)                             │
                    │                                      │
                    ↓ читает                                ↓
              dev DB (r43, 4 MB)                   live DB (r23, 15 MB)
              наши plan_ingest тут                  НИ ОДНОГО plan_ingest
```

---

## Что нужно сделать

| Шаг | Действие | Результат |
|-----|----------|-----------|
| **1** | `plan_ingest(mode="full")` в baseline DB | План обновится до r44 с нашими контекстами |
| **2** | Перезапустить live сессию | Новый сняпшот покажет новый формат |
| **3** | Проверить brief в мониторе | Увидим `── ПАМЯТЬ ПРОЕКТА ──`, CAP, variants |

**Но:** baseline DB содержит 589 claims, 343 в r23. `mode="full"` архивирует r23 и создаёт r44. Все claims r23 останутся в истории (append-only), но в новом плане будут новые header claims. Claims, привязанные к старым plan_task_id, не потеряются — они будут в `task_claims` с `linked_at_plan_version` старой версии.

**Готов сделать?** Один `plan_ingest` в baseline DB + один `dom_annotate` для accept = новый формат в live.
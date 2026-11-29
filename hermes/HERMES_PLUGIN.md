# Установка DOM Memory Plugin в Hermes

## Быстрый старт

```bash
# 1. Добавить MCP-сервер (один раз, в профиль default или writer)
hermes mcp add dom-memory --command "E:/opencode_harness_portable/.venv/Scripts/python.exe" \
  --env PYTHONPATH="E:/opencode_harness_portable/projects/omh-baseline-dom-mcp" \
  --args -I -B -m hermes.scripts.dom_server --directory "E:/<project>/runtime/hermes" --profile lite --role owner

# 2. Перезапустить сессию или /reload-mcp
# 3. Первым делом: dom_describe -> dom_start -> dom_claim -> dom_find
```

## Структура hermes/

```
hermes/
├── hooks/
│   ├── plan_hook.py          # Приём плана (stdin: план) -> DOM план-память
│   ├── plan_check_hook.py    # Duty cycle (stdin: промпт) -> autostart + plan_status
│   └── llm_context.py        # Hermes pre_llm_call: запускает plan_hook + plan_check
├── gates/
│   └── help_gate.py          # Подсказки при ошибках DOM-инструментов
├── scripts/
│   └── dom_server.py         # Лаунчер MCP-сервера (--profile lite)
├── skills/
│   └── dom-memory/SKILL.md   # Скилл для модели (как пользоваться памятью)
└── observability.js          # JSONL-логирование (портировано из opencode)
```

## Хук pre_llm_call

Для автоподтягивания контекста используйте `llm_context.py`:

```python
from hermes.hooks.llm_context import build_context
ctx = build_context(user_message=msg, session_id=sid, is_first_turn=bool)
# ctx["dom_context"] -> вставить в промпт
```

Хук сам вызывает `plan_check_hook.py` на каждый ход и `plan_hook.py --now` на первый ход.

## Переменные окружения

| Переменная | Значение | Смысл |
|---|---|---|
| `HERMES_PROJECT_DIR` | путь | Проект DOM-памяти (fallback: cwd) |
| `DOM_ROLE` | owner / author / reviewer | Роль сессии |
| `DOM_PRINCIPAL` | имя | Идентификатор сессии |
| `DOM_REVIEW` | auto / manual / independent | Политика ревью |
| `DOM_PYTHON` | путь | Интерпретатор для хуков (замена python) |

## Отладка

- `dom_describe` -> state: READY | NOT_STARTED | CHAIN_BROKEN
- `runtime/<project>/dom.log` — лог MCP-сервера
- `runtime/<project>/hermes/plan_hook_errors.log`
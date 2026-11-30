# Бэклог несрочных задач — GigaChat/Cloud.ru + DOM-среда (2026-11-30)

Статус: несрочно (ни один пункт не блокирует провайдеры OpenCode; модели работают).
Владелец: agent (исполнение) / пользователь (решения). Канонический лиджер: `<plugin>/.dom-memory/main`.

## NU1 · Автозапуск прокси после перезагрузки Windows
- Что: после ребута ОС проверить `Get-ScheduledTask 'OpenCode GigaChat Proxy'` = Running + порт 8090.
- Зачем: задача AtLogOn зарегистрирована, но ребута Windows не было (ребутили только OpenCode).
- Критерий: после ребута ОС порт слушается, чат отвечает.
- Отложено по запросу пользователя.

## NU2 · 422 curl.exe vs 200 SDK у Cloud.ru gateway
- Что: выяснить, почему Windows curl.exe всегда 422 (с любым ключом, даже мусорным), а Python SDK/Node fetch/httpx — 200.
- Гипотеза: TLS-отпечаток/HTTP-клиент отбрасывается их gateway (read-only impact для curl).
- Не блокирует: OpenCode (Node) и скрипт пользователя (SDK) работают.
- Критерий: документированный ответ (почему 422) + при желании обход (SDK/fetch), не «починить gateway».

## NU3 · Write-путь DOM MCP плагина (STORAGE_UNAVAILABLE)
- Что: после респавна сервера (патч v2 в `opencode/scripts/dom_server.py` — безусловная привязка к каноническому проекту) проверить:
  1. `dom_describe` → OK;
  2. `dom_find query "Cloud.ru Foundation" branch main` → >0 (видит 124 клайма);
  3. `dom_claim` минимальный (idempotency_key свежий) → CLAIM_ADMITTED (не STORAGE_UNAVAILABLE).
- Если 2/3 всё ещё падают → тикет плагину с `docs/bugs/2026-11-30-dom-write-storage-unavailable.md`.
- Критерий: запись с MCP-поверхности попадает в `<plugin>/.dom-memory/main` (проверка python COUNT после).

## NU4 · Верификация 8 клаймов после стабилизации
- Что: `dom_find` по idempotency-ключам и ветке main; сверить 8 (gigachat-proxy-20261130-01, cloudru-provider-20261130-01, fact-*, concept-diagnose, fact-dom-write-diag).
- Файл-источник до DOM-приёма: `tidy-panda/claims-ledger-gigachat-cloudru.md` (8 пунктов, admit уже in-process, idempotency защищает дубли).
- Критерий: все 8 находятся в `dom_find` по тексту/ветке.

## NU5 · Ротация ключей (по желанию, когда ключ станет боевым)
- Сейчас ключи тестовые (решение пользователя 2026-11-30 «не страшно»).
- При переходе на боевой: GigaChat (`gigachat/.env` GIGACHAT_CREDENTIALS + перезапуск задачи), Cloud.ru (`cloudru.key` + файл заменить, перезапуск не нужен).

## NU6 · Чистка hermes-хвостов после ребута ОС
- Что: повторная инвентаризация `dom_server.py` от omh-baseline/тихих ворктри (shiny-planet, silent-falcon, neon-meadow...); повторно убить при появлении.
- Леджер уже синхронизирован во все копии dom.sqlite3 (124 клайма), seed-фантом tidy-panda удалён.

## NU7 · (опц.) tool calling + reasoning Cloud.ru/GigaChat-4-37B-A3
- Что: агент-цикл test (не только smoke `cloudru-ok`): function_call у 37B подтверждён метаданными каталога, глубокий прогон не делался.

## NU8 · (опц.) Актуализация гайда
- `~/.config/opencode/GigaChat-Cloudru-Guide.md` держать в синхроне с фактом (путь записи лиджера, патч v2, NU-статус).
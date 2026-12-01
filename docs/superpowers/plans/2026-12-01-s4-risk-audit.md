# S4 — одна трансмутация (extract/distill receipt, T1–T4) + generalize-гейт: отчёт по рискам (шаг 4/4)

## 1. Минимальный объект (не граф превращений)

`transmute(TransmutationRequest(dict)) → receipt` — **одна операция** (extract: candidate→claim; distill: claims→distillate с target_purpose обязателен; generalize: ≥N → pattern только при counterexamples.searched=true и ≥3 независимых эпизодах — вручную). §6.1: TransmutationRequest → CausalDecision(operation:transmute, subtype) → ExecutionReceipt. 0 LLM, 0 хранилищ (I4).

Отказы: `CONSERVATION_VIOLATION`/`EMPTY_CONTENT`/`REJECT_DUPLICATE`/`T2`/`T3`/`T4` — reason_code (P2: «почему не другой»), не «не подошло». T1: derived_from ко ВСЕМ источникам (сироты → отказ). T2: evidence_quality — «medium», causal_status «observed» без нового evidence (не «evidence_quality продукта > min»). T3: scope продукта каждым ключом ⊆ scope источников (лишний ключ = эскалация; promote — отдельное решение, не молча). T4: нет self-support (продукт не evidence собственных источников).

**Не делаем:** граф превращений, PolicyAssessment (governance-контур), «качество дистилляции», автоматический generalize (только ручной гейт).

## 2. Почему хорошо (1 трансмутация)

| Свойство | Почему хорошо (проверяемо) | Порог | Анти-метрика |
|---|---|---|---|
| Receipt, не переиндексация | produced_objects = unit_id (строка), modified_objects: superseded_by на источнике; текст вместо id запрещён (§6.5). 0 новых хранилищ (I4: дельта `.dom-memory` = 0, тест) | receipt.operation == "transmute", subtype ∈ {extract, distill, generalize} | Не «скорость трансмутации» |
| reason_code (P2) | 12 отказов §6.3 → конкретные коды; «почему не другой» — основание для следующего решения | EMPTY_CONTENT/REJECT_DUPLICATE/T2/T3/T4 | Не «качество извлечения» |
| T1 неинфляция (T2) | без нового evidence профиль ≤ medium/observed (T2 gate гейтит инфляцию) | receipt.evidence_profile ≤ medium | Не «истинность claim» |
| T3 — каждый ключ, не сигнатура | «scope продукта ⊆ scope источников» — лишний ключ (plan_item P9.9) = эскалация; первая версия сравнивала только grandline/line/pipeline (scope_key) и пропускала эскалацию (RED-тест поймал: DID NOT RAISE) | `T3: scope продукта ⊄ ...` | Не «гибкость scope» |
| generalize — гейт, не авто | без counterexamples.searched → CONSERVATION_VIOLATION (H5); <3 эпизодов → отказ (единичное наблюдение не pattern, T4/§6.3) | 0 pattern без поиска контрпримеров | Не «автоматическая генерализация» (ручной гейт) |
| 0 LLM / 0 хранилищ | compile-подход: CDE-конверт не обходится — receipt.decision_id ссылается на решение (I4: receipt ведёт к decision_id, «не заменяет CDE») | тест тела функции: 0 LLM-маркеров вызова; дельта хранилищ 0 | Не «семантика extract» |

## 3. Почему плохо (1 трансмутация; 3 риска найдены RED-тестами)

| Риск (найден RED-тестом, если отмечено) | Почему плохо (конкретно) | Что не делаем (не «потом») |
|---|---|---|
| `source_scopes: []` по умолчанию глушил T3 (найден RED-тестом: `test_s4_t3_scope_not_escalated` — DID NOT RAISE) | `setdefault("source_scopes", [])` → `request.get("source_scopes")` возвращает [] (не None) → ветка «derived from store_ref» не срабатывает → T3 молча пропускается → extract с scope шире источников принят. И самовосстановление: `_scope_within` сравнивал только сигнатуру (grandline/line/pipeline) — лишний ключ plan_item не блокировался. | Не «проверять scope по сигнатуре» (эскалация ключом — это и есть §3.4.3/§6.3). Не «сессия с объявленным scope» (S2 — property, не сессия). Исправлено: default source_scopes=None (докрутка из store_ref единицы) + посимвольное ⊆ каждым ключом |
| T2 dict-значение evidence_quality (найден RED-тестом: TypeError `dict <= str`) | source_evidence мог передать `{"evidence_quality": {"src","val"}}` (вложенный) → eq=dict → гейт `_evidence_not_inflated` падает/проходит неверно, а receipt.evidence_quality=dict → `receipt["evidence_quality"] <= "medium"` → TypeError. | Не «строгая схема source_evidence» (контракт на входе — не в срезе; каталог §6.3 в срезе как reason_code). Нормализация `_evidence_quality_str` (dict→val) |
| `req.allowed_moves` внутри extract (S2-просачивание в S4) (найден RED-тестом: AttributeError) | extract-путь читал `req.allowed_moves` (S2-конструкцию) внутри transmute → AttributeError на тесте без allowed_moves → S4-гейт не выполнялся. S2-кран — в validate_scale_move, не в трансмутации. | Не «S2 внутри transmute» (S2 — отдельная функция). Кран §5.4.3 — отдельный гейт `raise_rung_within_session`, не в rung_step/transmute |

## 4. Для проекта (относительно грандлайна исходного)

**Почему хорошо:**
1. Не второй источник истины: receipt — dict над UnitRef (I4/I6), ничего не пишет; extract/distill не «копирование claim в distillate без изменения типа» (§6.1: изменённый тип доказательности/жизненный цикл — ISRL §3), не переименование/переиндексация.
2. T1–T4 = детерминированные гейты (обход графа происхождения — вручную в срезе, T5–T7 receipt — не граф; §6.4 — «нарушение любого закона → reject CONSERVATION_VIOLATION и эскалация если предложил LLM» — LLM-предложений нет).
3. generalize-гейт — блок §6.3/§2.5: дубликат отклонён как Claim → остаётся доступен как свидетельство повторяемости (CQF §2.4[3]); pattern требует независимые эпизоды + поиск контрпримеров (T4: «самоподдержка запрещена»; «единичное наблюдение — defer until repeated»).
4. Контракт §6.5: текстовые описания вместо id запрещены (receipt id-строки, не текст).

**Почему плохо (риски, не «потом»):**

| Риск | Почему плохо | Грандлайн |
|---|---|---|
| S4 без S1 — нет кандидата на вход (§5 Шаг 4) | extract требует UnitRef-адрес источника; без S1 — «текст» вместо адреса (переиндексация, I4) | S1 в срезе (уже). Порядок: S4 после S1 |
| S4 без S7 — receipt некуда положить (§4) | receipt ведёт к decision_id (I4); без S7 RouteDecision в тот же ledger-ключ → второй источник истины | S7 в том же срезе (уже) |
| distill без S5 — target_purpose без RoutingHeader | ISRL §3: «хорошо дистиллированное знание может быть неуместно в текущем контексте»; target_purpose без header-поля не «доставка», но приёмка дистилляции требует представления (S5 — header над UnitRef: unit_ref/revision/content_hash + derived_from) | S5 в срезе (уже). extract\distill receipt: produced_objects с target_purpose |
| generalize без S2 — «масштаб» pattern не объявлен | pattern scope: {pipeline: P-DIST} — без S2 scope не одна координата (§3.2: полнота проверки масштаба) | S2 в срезе (уже) |

## 5. Сводка рисков (пороги аудита)

| Риск | Проходы | Порог | Не «потом» |
|---|---|---|---|
| source_scopes=[] глушит T3 (RED) | 2 | default None → derived из store_ref; посимвольное ⊆ каждым ключом | Не «сигнатура scope» |
| dict-val evidence_quality (RED) | 2 | `_evidence_quality_str` нормализует dict→val | Не «строгий входной контракт» (не в срезе) |
| allowed_moves внутри extract (RED) | 2 | extract не читает allowed_moves (S2 — validate_scale_move) | Не «S2 в трансмутации» |
| S4 без S1/S4 без S7 (§4) | 1 | receipt.decision_id с UnitRef-адресом; 0 отдельных хранилищ receipt (I4) | не «потом S1/S7» (в срезе) |

## 6. Одна строка для ревью

> **S4 даёт одну трансмутацию extract/distill + receipt (T1–T4 как гейты, CONSERVATION_VIOLATION как reason_code, 0 LLM, 0 хранилищ); generalize — гейт (counterexamples.searched + ≥3 эпизодов), не авто. 3 риска найдены RED-тестами (source_scopes=[] глушил T3; dict-val рвало T2; allowed_moves просачивался в extract) и закрыты в коммите. Без S1 — нет кандидата-адреса; без S7 — receipt некуда положить (I4); distill без S5 — target_purpose без представления; generalize без S2 — scope pattern не координата.**

---
*Отчёт не утверждает, что S4 «существует в коде DOM как контур». Фиксирует минимальный объект (одна операция + receipt), почему хорошо (receipt≠переиндексация, reason_code≠«не подошло», T3 каждым ключом, generalize — гейт не авто, 0 LLM/0 хранилищ), почему плохо (3 риска RED-тестами,闭合), для проекта (не второй источник, T1–T4 детерминированы, контракты §6.5/§2.4[3]), почему не иначе (порядок §5; S4 не «граф», не governance).*

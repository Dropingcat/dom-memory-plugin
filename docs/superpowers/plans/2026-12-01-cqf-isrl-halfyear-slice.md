# CQF/ISRL — полугодовой срез: блоки, реализуемые до ревью

## 1. Критерии (по минимальному объекту — единице, не документу)

| Критерий | «Хорошо» | «Плохо» |
|---|---|---|
| C1. Атомарность | Одна единица = один факт/решение/регулярность; опровержимо отдельно | «Попробовали X → сломалось → не принимаем» = 3 единицы в одной |
| C2. Жизненный цикл | Собственный supersede/retire | Умирает только вместе с документом |
| C3. Доказательность | Свои evidence_refs (или defer до их появления) | «Всем известно» — нет evidence |
| C4. Адресуемость | store_ref + revision + content_hash | Логический ID без версии |
| C5. Отделимость последствий | V(c) = (v_G, v_L, v_P, v_I) оценивается отдельно | Последствия неотделимы от носителя |

Динамическое правило: `defer` — не провал, а исход с reason_code. Отсутствие записи «почему не извлекли» — само по себе нарушение.

## 2. Минимальный объект vs контур (что берём / не берём)

| Блок | Минимальный объект (в срез) | Контур (не в срез) |
|---|---|---|
| CQF §2 UnitRef + тесты | UnitRef (адрес, без содержания) | Конвейер выделения целиком |
| CQF §3 масштаб | Одна координата, один allowed_moves | Полный граф движений |
| CQF §4 CausalQuery | Одна ступень (association) | Итеративная сессия + stopping-политика |
| CQF §6 трансмутация | Одна операция (extract / distill) | Граф превращений + PolicyAssessment |
| ISRL §3 слой | RoutingHeader (observed metadata only) | Три полосы как единый конвейер |
| ISRL §4 контракты | UnitRef + PayloadRef + ContextSnapshot (3 ссылки) | Capsule Assembler + приоритетная функция |
| ISRL §5 полосы | FAST_PATH (exact hash, scope, BM25, reason codes) | SLM_BATCH + FRONTIER_ESCALATION |
| ISRL §8 связь с CDE | CausalDecision vs RouteDecision (два ref) | Полный decision matrix CDE |

## 3. Почему хорошо / почему плохо (на уровне 1 единицы)

### 3.1. UnitRef + тесты
**Хорошо:** без содержания → не второй источник истины. 5 тестов детерминированы, ложатся на dom_claim + dom_annotate.
**Плохо:** границы единицы не очевидны в реальном тексте (сообщение yar 10:47 — «теория поддерживает, но с оговоркой» = 1 или 3?). Без LLM на сегментации (разрешён только при неоднозначных границах) — либо слишком крупные единицы (C1 нарушен), либо каскад defer (C5 нарушен).

### 3.2. Масштаб
**Хорошо:** «ответ действителен только на объявленном масштабе» (§3.4.3) — единственное против «масштабного расползания». Проверяемо: scale_at_answer обязан совпасть с CausalQuery.scale.
**Плохо:** abstraction_shift (claim ↔ pattern) требует трансмутации, не агрегации. Внутри сессии без отдельного решения — молчаливый прыжок через ступень (T7 нарушен).

### 3.3. CausalQuery
**Хорошо:** «нельзя ответить на intervention ассоциативными данными молча» — единственное, что не даёт выдумать уверенность. rung_downgrade_reason — обязательный артефакт.
**Плохо:** counterfactual требует replay — в DOM нет. На 1 единице = missing_evidence + gap_proposal. На Pipeline — исследовательская задача. Повышение ступени внутри сессии = самообман.

### 3.4. Трансмутация
**Хорошо:** 12 операций с «основание / отказ / промежуточное решение» — единственный способ не дать merge/split стать переиндексацией. T1–T7 детерминированы, ложатся на hash-chained ledger.
**Плохо:** policy_revision — двухшаговый путь через governance (не в срезе). generalize без counterexamples.searched: true → pattern из единичного наблюдения (T4 нарушен).

### 3.5. ISRL Header + полосы
**Хорошо:** Header различает observed / derived / claims / policy (§2.2) — не притворяется знанием. causal_status: hypothesis — производное поле с derived_from. FAST_PATH — детерминирован, без LLM, единственная полоса для полугода.
**Плохо:** SLM_BATCH — не бесплатный фильтр (§5.4): latency, токены, ретраи. Если задача решается exact hash — LLM только добавляет стоимость. FRONTIER — только при конфликте с инвариантом / multi-Line / необратимом изменении. Всё в SLM = второй оркестратор (прямой запрет §0).

### 3.6. CausalDecision vs RouteDecision
**Хорошо:** устраняет «не показали сейчас = знание плохое». ACCEPT в память + NOT_SELECTED для контекста — два разных вердикта. На 1 единице тривиально.
**Плохо:** требует Injection Policy как отдельный контур. Если ISRL «помогает» инъекции — подменяет CDE (§1.4). Самый тихий риск.

## 4. Сравнение по масштабу

| Блок | 1 единица | 3–5 единиц | Pipeline/Line |
|---|---|---|---|
| UnitRef + тесты | 5 тестов, детерминированно | Нужна сегментация (LLM при границах) | Граф происхождения — не полгода |
| Масштаб | Одна координата | Два движения → бюджет сессии | Полный граф S/A/T — не полгода |
| CausalQuery | association, rung_downgrade | Повышение → новое evidence | Контрфактический replay — нет данных |
| Трансмутация | Одна операция, T1–T4 | generalize ≥3 эпизодов | PolicyRevision — не полгода |
| ISRL Header | observed only, derived_from | + PayloadRef + ContextSnapshot | Capsule Assembler — не полгода |
| FAST_PATH | exact hash + scope + reason — неделя | + BM25/n-gram (индекс) | + дедуп по графу — не полгода |
| Causal vs Route | Два ref, два reason_code — день | + DeliveryLease | + Outcome Collector — не полгода |

**Правило:** на 1 единице все блоки детерминированы или дают явный defer/reject. На 3–5 — половина требует LLM или новых данных. На Pipeline — ни один не помещается без потери проверяемости.

## 5. Полугодовой срез (берём)

1. **UnitRef как протокол** — без содержания. dom_claim + dom_annotate (property, не сущность).
2. **5 тестов выделения** — детерминированные, reason_code для reject/defer. Отрицательное выделение протоколируется.
3. **Одна координата масштаба** — одна ось, allowed_moves в ContextSnapshot (property).
4. **Одна ступень CausalQuery** — association-only. intervention только при comparative evidence (нет → rung_downgrade_reason). counterfactual — не в срезе.
5. **Одна трансмутация** — extract (candidate → claim) и distill (target_purpose обязателен). generalize — только при counterexamples.searched: true и ≥3 независимых эпизодах (вручную).
6. **Законы T1–T4** — проверка derived_from на всех источниках (вручную в срезе). T5–T7 — только receipt, не граф.
7. **ISRL RoutingHeader** — observed metadata only; каждое производное поле с derived_from + extractor_version. Запрет causal_status без evidence_ref.
8. **FAST_PATH** — exact hash, scope match, BM25/n-gram, reason codes. Без LLM.
9. **CausalDecision vs RouteDecision** — два разных ref. Самый дешёвый и самый важный блок.

## 6. Deliberately не берём (не «потом», а «потеря проверяемости»)

- Итеративная сессия с бюджетом и stopping-политикой (CQF §5) — отдельный контур.
- SLM_BATCH + FRONTIER_ESCALATION (ISRL §5.2–5.3) — LLM в контуре; без baseline/replay — второй оркестратор (§0).
- Capsule Assembler с приоритетной функцией (ISRL §7) — DeliveryLease + token budget; на 1 единице не проверяется.
- PolicyAssessment / policy_revision — governance; без него — self-justifying loop.
- Контрфактический replay — нет данных в DOM.
- VSM / рекурсивное управление — архитектурная линия, не блок. В срезе только governance_context (3 поля: authority_scope, inherited_constraints, escalation_conditions).

## 7. Что уже есть в DOM / что добавить (минимально)

| Нужно | Есть | Добавить |
|---|---|---|
| UnitRef без содержания | dom_claim (byte-for-byte) | store_ref + revision + content_hash в dom_annotate (property) |
| 5 тестов | dom_extract + dom_candidate | reason_code в dom_accept |
| Одна координата | scope в dom_claim | allowed_moves в ContextSnapshot (property) |
| Ступень вопроса | нет | rung в dom_find (association-only) |
| Трансмутация extract/distill | dom_claim + dom_update | transmutation_receipt в dom_annotate (kind: property) |
| T1–T4 | hash-chained ledger | проверка derived_from (вручную) |
| RoutingHeader | нет | представление над dom_claim (не хранилище) |
| FAST_PATH | dom_find (BM25 — кандидатообразующий) | reason codes: SELECT / REJECT_DUPLICATE / DEFER_MISSING_CONTEXT / BLOCK_SCOPE |
| Causal vs Route | CausalDecision в базовой линии | RouteDecision как отдельный ref (не объединять) |

## 8. Проверяемые гипотезы для ревью

1. **H1.** На 1 единице 5 тестов дают детерминированный ответ без LLM. *Проверка:* 20 ручных примеров, 0 LLM-вызовов.
2. **H2.** association-ступень отвечает без повышения; при отсутствии comparative evidence — rung_downgrade_reason обязателен. *Проверка:* 10 запросов, 0 повышений.
3. **H3.** FAST_PATH (exact hash + scope match) даёт reason_code без LLM. *Проверка:* 50 кандидатов, 0 LLM-вызовов, 100% reason_code.
4. **H4.** RouteDecision ≠ CausalDecision на 1 единице — два разных ref, два reason_code. *Проверка:* 20 примеров, 0 объединений.
5. **H5.** generalize без counterexamples.searched → reject с CONSERVATION_VIOLATION. *Проверка:* 10 попыток, 0 успешных pattern без поиска контрпримеров.

## 9. Порядок реализации (6 месяцев, до ревью)

- **М1–М2:** UnitRef + 5 тестов + reason_code (H1). Никакого LLM.
- **М3:** Одна координата масштаба + allowed_moves (H2). association-only.
- **М4:** extract + distill + transmutation_receipt (H5). generalize — только вручную.
- **М5:** RoutingHeader (observed only) + FAST_PATH reason codes (H3).
- **М6:** RouteDecision как отдельный ref (H4). Ревью.

## 10. Что показать на ревью

- 20 примеров H1 (5 тестов, 0 LLM).
- 10 примеров H2 (0 повышений ступени).
- 50 примеров H3 (0 LLM, 100% reason_code).
- 20 примеров H4 (0 объединений Causal/Route).
- 10 примеров H5 (0 pattern без контрпримеров).
- Список «не в срезе» с явной причиной (потеря проверяемости, не «потом»).

---
*Срез не утверждает, что блоки CQF/ISRL «существуют в коде DOM». Он фиксирует: какие минимальные объекты ложатся на существующий dom_* слой без новых хранилищ, какие требуют LLM (и потому не в срезе), и какие дают детерминированный проверяемый результат на 1 единице.*

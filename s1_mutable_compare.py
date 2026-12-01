"""S1в†”РјСѓС‚Р°Р±РµР»СЊРЅС‹Р№ СЌРІРѕР»СЋС†РёРѕРЅРЅС‹Р№ РІС‹Р±РѕСЂ РµРґРёРЅРёС† вЂ” СЃРїРµРєР° СЃСЂР°РІРЅРµРЅРёСЏ (С„Р°Р·Р° 0: РіРµР№С‚ + Р±Р°Р·РёСЃ, РЅРµ РѕР±СѓС‡РµРЅРёРµ).

Р“РµР№С‚-С„Р°Р№Р»: docs/superpowers/plans/marks-s1-20.json вЂ” 20 РїРѕРјРµС‚РѕРє В«РјС‹ СЃ С‚РѕР±РѕР№В» {unit_ref в†’ picked unit_id},
СЃРѕРІРјРµСЃС‚РЅС‹Р№ СЃРёРіРЅР°Р» С‡РµР»РѕРІРµРєР°+Р°РіРµРЅС‚Р°. Р‘РµР· РЅРµРіРѕ СЃСЂР°РІРЅРµРЅРёРµ РѕС‚РєР°Р·С‹РІР°РµС‚СЃСЏ (ComparisonGateError) вЂ” СЌС‚Рѕ RED:
РЅРµС‚ 20 РїРѕРјРµС‚РѕРє в†’ СЃСЂР°РІРЅРёРІР°С‚СЊ РЅРµС‡РµРј (РіРµР№С‚ РёР· seed-С„Р°Р№Р»Р° В§5). Fixture РІ СЂРµРїРѕ вЂ” С‚РµСЃС‚РѕРІС‹Р№ РґСѓР±Р»СЊ
РґР»СЏ GREEN-РґРѕРєР°Р·Р°С‚РµР»СЊСЃС‚РІР° (РґРµС‚РµСЂРјРёРЅРёР·Рј S1 + РїРѕР»РёС‚РёРєР° + receipt); РЅР° СЂРµРІСЊСЋ Р·Р°РјРµРЅСЏРµС‚СЃСЏ СЂРµР°Р»СЊРЅС‹РјРё РїРѕРјРµС‚РєР°РјРё.

РџСЂР°РІРёР»Р° СЃСЂР°РІРЅРµРЅРёСЏ (РїРѕСЂРѕРіРё, РЅРµ В«РєР°С‡РµСЃС‚РІРѕВ») вЂ” С‡С‚Рѕ РїСЂРѕРёСЃС…РѕРґРёС‚ РїСЂРё РЅР°СЂСѓС€РµРЅРёРё:
R1. РўРѕС‚ Р¶Рµ РјРёРЅРёРјР°Р»СЊРЅС‹Р№ РѕР±СЉРµРєС‚: 1 РµРґРёРЅРёС†Р°, С‚Рµ Р¶Рµ 20 РїСЂРёРјРµСЂРѕРІ (tests/test_unitref.EXAMPLES). РќР°СЂСѓС€РµРЅРёРµ в†’ РѕС‚РєР°Р· РіРµР№С‚Р°.
R2. РЎРёРіРЅР°Р» вЂ” РЅР°С€Р° РїРѕРјРµС‚РєР° (unit_ref в†’ unit_id), РќР• LLM-РІРµСЂРґРёРєС‚ В«РїРѕР»РµР·РЅРѕВ». РќР°СЂСѓС€РµРЅРёРµ в†’ СЃСЂР°РІРЅРµРЅРёРµ РЅРµ Р·Р°РїСѓСЃРєР°РµС‚СЃСЏ
   (Р°РЅС‚Рё-РјРµС‚СЂРёРєР° S1: reason_code РЅРµ РёР·РјРµСЂСЏРµС‚ РїРѕР»РµР·РЅРѕСЃС‚СЊ вЂ” Сѓ РјСѓС‚Р°Р±РµР»СЊРЅРѕРіРѕ С‚РѕР¶Рµ РЅРµ РґРѕР»Р¶РЅРѕ).
R3. РњРµС‚СЂРёРєРё РїСЂРѕРІРµСЂСЏРµРјС‹Рµ: (Р°) СЃРѕРіР»Р°СЃРёРµ РјСѓС‚Р°Р±РµР»СЊРЅРѕРіРѕ РІС‹Р±РѕСЂР° СЃ РїРѕРјРµС‚РєР°РјРё (РґРѕР»СЏ); (Р±) РґРµС‚РµСЂРјРёРЅРёР·Рј S1
   (С‚РѕС‚ Р¶Рµ unit_ref в†’ С‚РѕС‚ Р¶Рµ reason_code вЂ” M4-РјРµС…Р°РЅРёРєР°); (РІ) 0 LLM-РјР°СЂРєРµСЂРѕРІ РІС‹Р·РѕРІР° РІ РѕР±РѕРёС… РєРѕРЅС‚СѓСЂР°С… С„Р°Р·С‹ СЃСЂР°РІРЅРµРЅРёСЏ
   (СЃС‚СЂСѓРєС‚СѓСЂРЅС‹Р№ С‚РµСЃС‚). РќР°СЂСѓС€РµРЅРёРµ (РІ) в†’ RED В«СЃСЂР°РІРЅРµРЅРёРµ РЅРµРєРѕСЂСЂРµРєС‚РЅРѕ: РїСЂР°РІРёР»Рѕ РїСЂРѕС‚РёРІ РјРЅРµРЅРёСЏВ».
R4. РџРѕРєРѕР»РµРЅРёСЏ РїРѕР»РёС‚РёРєРё append-only СЃ receipt (derived_from + decision_id, РєР°Рє S4/S5): РјСѓС‚Р°С†РёСЏ РїРѕР»РёС‚РёРєРё = РёР·РјРµРЅРµРЅРёРµ
   РїСЂР°РІРёР»Р° РІС‹Р±РѕСЂР° СЃ reason_code, РЅРµ В«РїРµСЂРµРёРЅРґРµРєСЃР°С†РёСЏВ». РќР°СЂСѓС€РµРЅРёРµ в†’ receipt РЅРµ РїРёС€РµС‚СЃСЏ, РїРѕРєРѕР»РµРЅРёРµ РѕС‚РєР»РѕРЅРµРЅРѕ (T1/T4).
R5. РќРµ РІС‚РѕСЂРѕР№ РёСЃС‚РѕС‡РЅРёРє РёСЃС‚РёРЅС‹: РїРѕРєРѕР»РµРЅРёСЏ РїРѕР»РёС‚РёРєРё вЂ” РїРѕРґ .superpowers/sdd (РЅРµ .dom-memory), 0 Р·Р°РїРёСЃРµР№ РІ С…СЂР°РЅРёР»РёС‰Р°
   (I1: РґРµР»СЊС‚Р° .dom-memory = 0 вЂ” С‚РµСЃС‚).

0 LLM. 0 С…СЂР°РЅРёР»РёС‰. В«РџРѕС‚РѕРјВ»-СЃРїРµРєР°: RED-РіРµР№С‚ РЅР° 20 РїРѕРјРµС‚РєР°С…, РЅРµ СЂРµР°Р»РёР·Р°С†РёСЏ РѕР±СѓС‡РµРЅРёСЏ.
"""
from __future__ import annotations
import hashlib
import json
import os
import re


MARKS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "superpowers", "plans", "marks-s1-20.json")


class ComparisonGateError(Exception):
    """RED-РіРµР№С‚: РЅРµС‚ 20 РїРѕРјРµС‚РѕРє (R1/R2) вЂ” СЃСЂР°РІРЅРёРІР°С‚СЊ РЅРµС‡РµРј. РќРµ В«РѕС€РёР±РєР° РґР°РЅРЅС‹С…В», Р° РѕС‚СЃСѓС‚СЃС‚РІРёРµ СЃРёРіРЅР°Р»Р°."""


def load_marks(path: str = MARKS_PATH) -> dict:
    """R1/R2: 20 РїРѕРјРµС‚РѕРє В«РјС‹ СЃ С‚РѕР±РѕР№В»: {unit_ref: picked_unit_id} (СЃС‚СЂРѕРєРё). РћС‚СЃСѓС‚СЃС‚РІРёРµ/<20/РјСѓСЃРѕСЂ в†’ ComparisonGateError."""
    if not os.path.exists(path):
        raise ComparisonGateError(f"marks file absent: {path} вЂ” 20 РїРѕРјРµС‚РѕРє В«РјС‹ СЃ С‚РѕР±РѕР№В» РЅРµ Р·Р°С„РёРєСЃРёСЂРѕРІР°РЅС‹ (R1/R2)")
    marks = json.load(open(path, encoding="utf-8"))
    if not isinstance(marks, dict) or len(marks) < 20:
        raise ComparisonGateError(f"marks {len(marks) if isinstance(marks, dict) else 0}/20 (R1)")
    for k, v in marks.items():
        if not isinstance(k, str) or not isinstance(v, str) or not k or not v:
            raise ComparisonGateError(f"mark {k!r}в†’{v!r} РЅРµ СЃС‚СЂРѕРєР° unit_refв†’unit_id (R2)")
    return marks


def s1_determinism_proof(unit_texts_scopes) -> dict:
    """R3(Р±): С‚РѕС‚ Р¶Рµ unit_ref в†’ С‚РѕС‚ Р¶Рµ reason_code (M4-РјРµС…Р°РЅРёРєР°, РЅРµ В«С‚РѕС‡РЅРѕСЃС‚СЊВ»)."""
    from dom_memory import UnitRef
    codes = {}
    for ex in unit_texts_scopes:
        u = UnitRef.from_text(ex["text"], ex["scope"])
        rc = u.test_atomicity(text_hint=ex["text"]).reason_code
        codes.setdefault(u.store_ref + '#' + u.content_hash, []).append(rc)
    mismatches = sum(1 for rs in codes.values() if len(set(rs)) != 1)
    return {"unique_unit_refs": len(codes), "mismatches": mismatches, "deterministic": mismatches == 0}


def _llm_free(body: str) -> bool:
    body = re.sub(r'""".*?"""', "", body, flags=re.DOTALL).lower()
    return not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm("))


def mutable_select(text: str, candidates: list, generation: int) -> dict:
    """РњСѓС‚Р°Р±РµР»СЊРЅР°СЏ РїРѕР»РёС‚РёРєР° РІС‹Р±РѕСЂР° (РґРµС‚РµСЂРјРёРЅРёСЂРѕРІР°РЅРЅР°СЏ, 0 LLM вЂ” R3(РІ)): frequency-РїСЂР°РІРёР»Рѕ РїРѕ reason_code S1
    РЅР° С‚РµС… Р¶Рµ РїСЂРёРјРµСЂР°С…: РїРѕРєРѕР»РµРЅРёРµ 0 в†’ РїРµСЂРІС‹Р№ ATOMIC, РїРѕРєРѕР»РµРЅРёРµ 1 в†’ РїРѕСЃР»РµРґРЅРёР№ ATOMIC.
    РњСѓС‚Р°С†РёСЏ = РґРµС‚РµСЂРјРёРЅРёСЂРѕРІР°РЅРЅРѕРµ РїСЂР°РІРёР»Рѕ СЃРјРµРЅС‹ РІС‹Р±РѕСЂР° СЃ reason_code (R4), РЅРµ РѕР±СѓС‡РµРЅРёРµ LLM."""
    if not candidates:
        return {"picked_unit_id": None, "reason_code": "EMPTY_CANDIDATES", "generation": generation}
    atomic = [c for c in candidates if c.get("reason_code") == "ATOMIC"]
    pool = atomic if atomic else candidates
    idx = 0 if generation % 2 == 0 else len(pool) - 1
    pick = pool[idx]
    return {"picked_unit_id": pick["unit_id"], "reason_code": "SELECT_BY_ATOMIC_FREQ", "generation": generation,
            "rule": "first_atomic" if generation % 2 == 0 else "last_atomic"}


def agreement(marks: dict, selections: list) -> dict:
    """R3(Р°): РґРѕР»СЏ СЃРѕРіР»Р°СЃРёСЏ РјСѓС‚Р°Р±РµР»СЊРЅРѕРіРѕ РІС‹Р±РѕСЂР° СЃ РїРѕРјРµС‚РєР°РјРё (РїРѕСЂРѕРі вЂ” С‡РёСЃР»Рѕ, РЅРµ В«С…РѕСЂРѕС€РѕВ»)."""
    agreed = sum(1 for s in selections if s.get("picked_unit_id") == marks.get(s.get("unit_ref")))
    return {"agreed": agreed, "total": len(selections), "share": agreed / len(selections) if selections else 0.0}


def generation_receipt(generation: int, rule: str, derived_from: list, decision_id: str) -> dict:
    """R4: РїРѕРєРѕР»РµРЅРёРµ РїРѕР»РёС‚РёРєРё = receipt, append-only log (.superpowers/.../generations.log), 0 Р·Р°РїРёСЃРµР№ РІ С…СЂР°РЅРёР»РёС‰Р° (R5).
    derived_from РєРѕ РІСЃРµРј РёСЃС‚РѕС‡РЅРёРєР°Рј (T1), decision_id РІРµРґС‘С‚ Рє СЂРµС€РµРЅРёСЋ (I4), hash РїСЂР°РІРёР»Р° вЂ” РЅРµ С‚РµРєСЃС‚ РІРјРµСЃС‚Рѕ id (В§6.5)."""
    rec = {"generation": generation, "rule": rule, "derived_from": list(derived_from),
           "decision_id": decision_id, "rule_content_hash": hashlib.sha256(rule.encode()).hexdigest()[:16]}
    logp = os.path.join(os.path.dirname(MARKS_PATH), "generations.log")
    line = json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n"
    if os.path.exists(logp) and line in open(logp, encoding="utf-8").read():
        return rec  # append-only: РґСѓР±Р»СЊ РЅРµ РїРёС€РµС‚СЃСЏ (T1 вЂ” РЅРµ РїР»РѕРґРёРј)
    open(logp, "a", encoding="utf-8").write(line)
    return rec

"""scripts/auto_claim.py — с обучаемым фильтром через DOM feedback loop.

Архитектура:
  1. Pipeline генерирует claim (auto_claim)
  2. Пользователь говорит: "нет, не так" или "да, правильно"
  3. distillate.capture() ловит это как statement
  4. feedback_loop() связывает statement с claim через dom_annotate
  5. Обучаемые критерии подстраиваются под накопленные feedback

Механизмы DOM:
  dom_annotate(kind="property", name="feedback_quality", value="false_positive|true_positive|noise") — на claim
  dom_annotate(kind="property", name="feedback_source", value="user:{statement_id}") — откуда пришло
  dom_distillate — выделение утверждений из текста сессии
"""

from __future__ import annotations
from dataclasses import dataclass, field
import re
from typing import Any


# =========================================================================
# Feedback-запись через DOM properties
# =========================================================================

def record_feedback(claim_id: str, quality: str, source: str = "user") -> dict:
    """Записывает feedback на claim через DOM property.

    quality:
      "true_positive"  — правильный claim, нужная информация
      "false_positive" — шум, не должно было создаваться
      "noise"          — информация верна, но не стоило делать отдельный claim
    """
    return {
        "action": "dom_annotate",
        "claim_id": claim_id,
        "kind": "property",
        "name": "feedback_quality",
        "value": quality,
        "reason": f"feedback from {source}",
    }


# =========================================================================
# Feedback → weights: адаптация критериев
# =========================================================================

@dataclass
class AdaptiveCriteria:
    """Критерии, которые обучаются на feedback.

    Каждый раз, когда пользователь говорит "нет, не так" (false_positive),
    соответствующий порог повышается. Когда говорит "да, правильно" (true_positive) — понижается.
    """
    # Текущие пороги (стартуют с дефолтов, меняются)
    min_confidence_for_defer: float = 0.5
    max_blockers_for_defer: int = 2
    min_confidence_for_adapt: float = 0.7

    # Накопленная статистика
    feedback_count: int = 0
    false_positives: int = 0
    true_positives: int = 0

    # Скорость обучения
    learning_rate: float = 0.1     # на сколько сдвигать порог за один feedback

    def apply_feedback(self, quality: str, context: dict | None = None):
        """Применяет один feedback — подстраивает пороги.

        false_positive (шум): повышаем порог для похожих случаев
        true_positive (сигнал): понижаем порог
        """
        self.feedback_count += 1
        if quality == "false_positive":
            self.false_positives += 1
            # Повышаем пороги (чтобы меньше шума)
            self.min_confidence_for_defer = min(
                self.min_confidence_for_defer + self.learning_rate, 1.0
            )
            self.max_blockers_for_defer = max(
                self.max_blockers_for_defer - 1, 0
            )
            self.min_confidence_for_adapt = min(
                self.min_confidence_for_adapt + self.learning_rate, 1.0
            )

        elif quality == "true_positive":
            self.true_positives += 1
            # Понижаем пороги (чтобы больше сигнала)
            self.min_confidence_for_defer = max(
                self.min_confidence_for_defer - self.learning_rate * 0.5, 0.1
            )
            self.min_confidence_for_adapt = max(
                self.min_confidence_for_adapt - self.learning_rate * 0.5, 0.2
            )
            # I4: восстанавливаем max_blockers (обратный ход)
            self.max_blockers_for_defer = min(
                self.max_blockers_for_defer + 1, 5
            )

    def to_dict(self) -> dict:
        return {
            "min_confidence_for_defer": round(self.min_confidence_for_defer, 2),
            "max_blockers_for_defer": self.max_blockers_for_defer,
            "min_confidence_for_adapt": round(self.min_confidence_for_adapt, 2),
            "feedback_count": self.feedback_count,
            "false_positives": self.false_positives,
            "true_positives": self.true_positives,
            "precision": round(self.true_positives / max(self.feedback_count, 1), 2),
        }


# =========================================================================
# Distillate — извлечение feedback из речи пользователя
# =========================================================================

# Паттерны, по которым определяем, что пользователь даёт feedback на claim
FEEDBACK_PATTERNS = {
    "false_positive": [
        "не так", "не то", "нет", "неправильно", "не надо", "убери",
        "ошибка", "неверно", "не это", "шум", "лишнее",
    ],
    "true_positive": [
        "да", "правильно", "верно", "именно", "точно", "хорошо",
        "оставь", "давай", "гони", "так держать",
    ],
    "noise": [
        "не стоило", "зачем это", "слишком много", "много шума",
    ],
}


def detect_feedback_in_text(text: str) -> tuple[str | None, str | None]:
    """Анализирует текст пользователя на наличие feedback.

    Возвращает:
      (quality, pattern_matched) или (None, None)
    """
    low = text.lower()
    for quality, patterns in FEEDBACK_PATTERNS.items():
        for p in patterns:
            if re.search(r"\b" + re.escape(p) + r"\b", text, re.I):
                return quality, p
    return None, None


# =========================================================================
# Feedback loop: полный цикл
# =========================================================================

def feedback_loop(
    user_text: str,
    recent_claims: list[dict],
    criteria: AdaptiveCriteria | None = None,
) -> list[dict]:
    """Полный цикл: детект feedback → связывание с claim → адаптация критериев.

    Args:
        user_text: текст пользователя ("нет, не так делай")
        recent_claims: последние N auto-сгенерированных claims
        criteria: текущие критерии (будут обновлены)

    Returns:
        Список DOM-операций для записи feedback
    """
    c = criteria or AdaptiveCriteria()
    quality, pattern = detect_feedback_in_text(user_text)
    if quality is None:
        return []

    # Если пользователь сказал "нет" — ищем последний claim, на который он мог реагировать
    target_claim = None
    if quality == "false_positive" and recent_claims:
        target_claim = recent_claims[-1]  # последний созданный claim

    operations = []
    if target_claim:
        ops = record_feedback(
            claim_id=target_claim.get("claim_id", "unknown"),
            quality=quality,
            source=f"user_feedback:{pattern}",
        )
        operations.append(ops)

    # Адаптируем критерии
    c.apply_feedback(quality)

    return operations


# =========================================================================
# Live demo
# =========================================================================

def _demo():
    """Демонстрация feedback loop."""
    print("=== Feedback Loop Demo ===")
    print()

    # Начальные критерии
    c = AdaptiveCriteria()
    print(f"Before: {c.to_dict()}")
    print()

    # Симуляция: пользователь говорит "нет, не так" на false positive claim
    user_says = ["нет, не так не делай", "давай гони", "это шум, убери"]
    claims = [
        {"claim_id": "c1", "text": "E-Anchor: maybe fix formatting => DEFER"},
        {"claim_id": "c2", "text": "E-Anchor: structured logging => ADOPT"},
        {"claim_id": "c3", "text": "E-Anchor: some idea => REJECT"},
    ]

    for i, text in enumerate(user_says):
        quality, pattern = detect_feedback_in_text(text)
        print(f"[{i+1}] User: \"{text}\"")
        print(f"     detected: quality={quality}, pattern=\"{pattern}\"")

        ops = feedback_loop(text, claims[:i+1], c)
        for op in ops:
            print(f"     -> DOM: {op['action']}(claim={op['claim_id'][:8]}, {op['name']}={op['value']})")
        print(f"     Criteria: conf_defer={c.min_confidence_for_defer:.2f}, max_blockers={c.max_blockers_for_defer}")
        print()

    print(f"After 3 feedbacks: {c.to_dict()}")


if __name__ == "__main__":
    _demo()
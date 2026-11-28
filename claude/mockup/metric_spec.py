"""Dataclass-ядро метрик. Без внешних зависимостей.

Три уровня валидации:
  1. validate() — структура, типы, allowlist команд
  2. anchor.validate() — branch_code, task_path, resolved_claim_id
  3. measurement / threshold — запрещённые операторы, неизвестные имена
"""
from __future__ import annotations
import re
import shlex
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


STATUSES = ("DRAFT", "ACTIVE", "ACHIEVED", "REQUIRES_REEVAL", "OBSOLETE", "ORPHANED", "DISPUTED")

ALLOWED_MEASUREMENT_HEADS = {"python", "python3", "pytest", "node", "grep", "wc", "ls", "git", "dom_"}
FORBIDDEN_MEASUREMENT_OPS = (";", "&&", "||", "|", "`", "$(", ">", ">>", "rm ", "del ", "sudo ")


@dataclass(frozen=True)
class Anchor:
    """Трёхуровневый якорь метрики (plan_identity, branch_code, resolved_claim_id)."""

    plan_identity: str = ""
    branch_code: str = ""
    task_path: str = ""
    resolved_claim_id: str = ""

    def validate(self) -> List[str]:
        errs = []
        if not re.fullmatch(r"[A-Z]{2}\d*", self.branch_code):
            errs.append("branch_code: ожидался код ветки (AA, AA100, AA110)")
        if not re.fullmatch(r"П\d+(\.\d+)*", self.task_path):
            errs.append("task_path: ожидался путь Пn[.m...]")
        if self.task_path.count(".") > 3:
            errs.append("task_path: глубина >4 — эскалация вместо дробления")
        if not self.resolved_claim_id.startswith(self.branch_code):
            errs.append("resolved_claim_id: должен начинаться с branch_code")
        return errs


@dataclass
class MetricSpec:
    """Спецификация метрики — привязана к цели через anchor, а не к шагу плана."""

    metric_id: str
    anchor: Anchor
    definition: str                # что измеряем
    measurement: str               # исполняемая команда или dom_* вызов
    threshold: str                 # машиночитаемое условие достижения
    units: Dict[str, str]          # символ → величина (контракт data)
    rationale: str                 # почему эта метрика важна
    status: str = "DRAFT"
    reeval_attempts: int = 0
    depends_on: List[str] = field(default_factory=list)

    def validate(self) -> List[str]:
        errs = list(self.anchor.validate())
        if self.status not in STATUSES:
            errs.append("status вне enum %s" % str(STATUSES))
        if len(self.definition.strip()) < 10:
            errs.append("definition: слишком короткая (мин. 10 симв.)")
        if len(self.rationale.strip()) < 10:
            errs.append("rationale: обязателен для type=decision")
        if not self.units or any(not str(v).strip() for v in self.units.values()):
            errs.append("units: пустые значения запрещены")
        errs += self._validate_measurement()
        errs += self._validate_threshold()
        return errs

    def _validate_measurement(self) -> List[str]:
        m = self.measurement.strip()
        if m.startswith("dom_"):
            if not re.match(r"dom_[a-z_]+\(.*\)", m):
                return ["measurement: dom_* вызов без аргументов"]
            return []
        for tok in FORBIDDEN_MEASUREMENT_OPS:
            if tok in m:
                return ["measurement: запрещённый оператор %r" % tok]
        try:
            parts = shlex.split(m, posix=True)
        except ValueError as e:
            return ["measurement: нераспарсиваемая команда (%s)" % e]
        if not parts or parts[0] not in ALLOWED_MEASUREMENT_HEADS:
            return ["measurement: голова %r вне allowlist" % (parts[0] if parts else None)]
        return []

    def _validate_threshold(self) -> List[str]:
        allowed = set(self.units) | {"exit", "duration_s", "count", "passed", "failed"}
        ids = set(re.findall(r"[A-Za-z_]\w*", self.threshold))
        unknown = ids - allowed - {"and", "or", "not", "True", "False", ">", "<", ">=", "<=", "==", "!="}
        return ["threshold: неизвестные имена %s" % sorted(unknown)] if unknown else []

    def to_dict(self) -> dict:
        return asdict(self)
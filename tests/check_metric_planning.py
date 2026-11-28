"""Tests for metric_spec.py and planning_graph.py.

python -B tests/check_metric_planning.py
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'opencode', 'mockup'))

from metric_spec import Anchor, MetricSpec, STATUSES
from planning_graph import build_reverse_index, find_cycles, impact_set

passed = 0
failed = 0

def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL: %s %s" % (label, detail))

# ======================== metric_spec.py tests ========================

# T1: measurement with forbidden operator
spec = MetricSpec(
    metric_id="M-T1", anchor=Anchor(branch_code="AA", task_path="П1", resolved_claim_id="AA100"),
    definition="Test metric", measurement="python x.py; rm -rf /", threshold="exit==0",
    units={"x": "units"}, rationale="Test rationale"
)
errs = spec.validate()
has_forbidden = any("запрещённый оператор" in e for e in errs)
check("T1 forbidden op in measurement", has_forbidden)

# T2: threshold with unknown names, empty units
spec2 = MetricSpec(
    metric_id="M-T2", anchor=Anchor(branch_code="AA", task_path="П1", resolved_claim_id="AA100"),
    definition="Test metric two", measurement="python test.py", threshold="x>3 and unknown>5",
    units={}, rationale="Test"
)
errs2 = spec2.validate()
has_unknown = any("неизвестные имена" in e for e in errs2)
has_empty_units = any("units" in e for e in errs2)
check("T2 unknown threshold names", has_unknown)
check("T2 empty units", has_empty_units)

# T3: anchor bad branch format
spec3 = MetricSpec(
    metric_id="M-T3", anchor=Anchor(branch_code="П1.1", task_path="П1", resolved_claim_id="П1.1"),
    definition="Test metric three", measurement="pytest test.py", threshold="passed>=1",
    units={"passed": "шт"}, rationale="Test"
)
errs3 = spec3.validate()
has_bad_branch = any("branch_code" in e for e in errs3)
check("T3 bad branch format", has_bad_branch)

# T4: depth >4
spec4 = MetricSpec(
    metric_id="M-T4", anchor=Anchor(branch_code="AA", task_path="П1.2.3.4.5", resolved_claim_id="AA"),
    definition="Test metric four", measurement="ls", threshold="exit==0",
    units={"exit": "code"}, rationale="Test"
)
errs4 = spec4.validate()
has_depth = any("глубина >4" in e for e in errs4)
check("T4 depth >4", has_depth)

# T5: valid metric
spec5 = MetricSpec(
    metric_id="M-T5", anchor=Anchor(branch_code="AA", task_path="П1", resolved_claim_id="AA100"),
    definition="Test metric five with enough text", measurement="pytest test.py",
    threshold="passed>=1", units={"passed": "шт"}, rationale="Need to validate pipeline"
)
errs5 = spec5.validate()
check("T5 valid metric has no errors", len(errs5) == 0, str(errs5))

# T6: dom_* measurement
spec6 = MetricSpec(
    metric_id="M-T6", anchor=Anchor(branch_code="AA", task_path="П1", resolved_claim_id="AA100"),
    definition="Test metric six dom call", measurement="dom_task_claims({task:'П1'})",
    threshold="count>=1", units={"count": "claims"}, rationale="Verify claims exist"
)
errs6 = spec6.validate()
check("T6 dom_* measurement valid", len(errs6) == 0, str(errs6))

# T7: status outside enum
spec7 = MetricSpec(
    metric_id="M-T7", anchor=Anchor(branch_code="AA", task_path="П1", resolved_claim_id="AA100"),
    definition="Test metric seven bad status", measurement="ls", threshold="exit==0",
    units={"exit": "code"}, rationale="Test", status="UNKNOWN"
)
errs7 = spec7.validate()
has_bad_status = any("status вне enum" in e for e in errs7)
check("T7 bad status", has_bad_status)

# ======================== planning_graph.py tests ========================

# T8: build_reverse_index
edges = [{"src": "A", "dst": "B", "kind": "basis"}, {"src": "B", "dst": "C", "kind": "refines"}]
rev = build_reverse_index(edges)
check("T8 reverse index B depends on A", rev.get("B") == ["A"])
check("T8 reverse index C depends on B", rev.get("C") == ["B"])

# T9: invalid edges are dropped
edges2 = [{"src": "A", "dst": "B", "kind": "unknown"}, {"src": None, "dst": "C", "kind": "basis"}]
rev2 = build_reverse_index(edges2)
check("T9 invalid edges dropped", len(rev2) == 0)

# T10: impact_set
edges3 = [{"src": "B", "dst": "A", "kind": "basis"}, {"src": "C", "dst": "B", "kind": "refines"}]
rev3 = build_reverse_index(edges3)
imp3 = impact_set(rev3, ["A"])
check("T10 impact of A -> [B, C]", imp3 == ["B", "C"], str(imp3))

# T11: impact_set depth limited
edges4 = [{"src": chr(66 + i), "dst": chr(65 + i), "kind": "basis"} for i in range(10)]
rev4 = build_reverse_index(edges4)
imp4 = impact_set(rev4, ["A"])
check("T11 impact depth limited to 6", len(imp4) == 6, str(len(imp4)))

# T12: cycle detection
edges5 = [{"src": "A", "dst": "B", "kind": "basis"}, {"src": "B", "dst": "C", "kind": "refines"},
          {"src": "C", "dst": "A", "kind": "variant_of"}]
rev5 = build_reverse_index(edges5)
cyc = find_cycles(rev5)
check("T12 cycle detected", len(cyc) > 0, str(cyc))

# T13: impact_set with cycle does not hang
imp5 = impact_set(rev5, ["A"])
check("T13 impact with cycle is finite", len(imp5) <= 6, str(imp5))

# ======================== summary ========================
print("\n%d passed, %d failed" % (passed, failed))
if failed:
    sys.exit(1)
print("ALL PASS")
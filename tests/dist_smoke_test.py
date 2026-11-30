"""Dist smoke test: verify brief.py works in dist context with dist DB.

This is the ONLY test that proves the dist (hook) code actually works.
All other tests run against source code with source DB.

Usage: python dist_smoke_test.py
"""
import sys, os, json

DIST_MOCKUP = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\dist\claude\dom-memory\mockup'
DIST_DB_DIR = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.dom-memory\main'

DIST_MOCKUP_PARENT = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\dist\claude\dom-memory'
DIST_DB_DIR = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.dom-memory\main'

sys.path.insert(0, DIST_MOCKUP_PARENT)
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
os.environ['OPENCODE_PROJECT_DIR'] = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp'
os.environ['DOM_RUNTIME_ROOT'] = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.dom-memory'

passed = 0
failed = 0

def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  [OK] " + label)
    else:
        failed += 1
        print("  [FAIL] " + label + " " + detail)

print("=== dist_smoke_test ===")
print("DIST_MOCKUP:", os.path.isdir(DIST_MOCKUP))
print("DIST_DB:", os.path.isdir(DIST_DB_DIR))

# T1: imports work from dist path
try:
    from mockup.paths import plugin_directory
    from mockup.admission import Service
    from mockup.brief import project_brief
    check("T1 dist imports (paths/admission/brief)", True)
except Exception as e:
    check("T1 dist imports", False, str(e)[:120])

# T2: skill_select import (the bug we fixed)
try:
    from mockup.skill_select import select_step
    check("T2 skill_select import (relative fix)", True)
except ImportError as e:
    check("T2 skill_select import", False, str(e)[:120])
except Exception as e:
    check("T2 skill_select import (other)", False, str(e)[:120])

# T3: project_brief runs without crashing
try:
    svc = Service(plugin_directory(), profile='lite')
    svc.start(request='dist smoke test')
    text = project_brief(svc)
    check("T3 project_brief runs (no crash)", len(text) > 100, f"len={len(text)}")
except Exception as e:
    check("T3 project_brief runs", False, str(e)[:200])

# T4: brief contains new format markers
if 'text' in dir() and len(text) > 100:
    checks = {
        'ПАМЯТЬ (new header)': 'ПАМЯТЬ' in text or 'ПАМЯТЬ ПРОЕКТА' in text,
        'ДАЛЕЕ ПО ПЛАНУ': 'ДАЛЕЕ ПО ПЛАНУ' in text,
        'ДАЛЕЕ: ПЕРВЫМ ДЕЛОМ (handoff)': 'ПЕРВЫМ ДЕЛОМ' in text or 'ДАЛЕЕ' in text,
        'CAP: in CURRENT line': 'CAP:' in text,
        'КОНТРОЛЬ КОНТЕКСТА': 'КОНТРОЛЬ КОНТЕКСТА' in text or 'КОНТРОЛЬ' in text,
    }
    for name, ok in checks.items():
        check("T4 " + name, ok)
else:
    check("T4 format markers (skipped — T3 failed)", False)

# T5: brief length is reasonable (not 79 chars "no active plan")
if 'text' in dir():
    check("T5 brief > 500 chars", len(text) > 500, f"len={len(text)}")

print()
print(f"=== {passed} passed, {failed} failed ===")
if failed:
    sys.exit(1)
print("ALL DIST SMOKE TESTS PASS")
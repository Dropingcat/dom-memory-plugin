"""Dist smoke test + hook feedback contract check.

T1-T5: dist code works (brief format, imports)
T6: hook feedback log — .dist-sync.log must exist, be <30 min old, last line SYNC.
    If hook is broken/not installed → log absent → T6 FAIL (not silent).
"""
import sys, os, time

DIST_MOCKUP_PARENT = r'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\dist\claude\dom-memory'
sys.path.insert(0, DIST_MOCKUP_PARENT)
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

passed, failed = 0, 0
def check(label, ok, detail=""):
    global passed, failed
    if ok: passed += 1; print("  [OK] " + label)
    else: failed += 1; print("  [FAIL] " + label + " " + detail)

print("=== dist_smoke_test + hook feedback ===")

# T1: imports
try:
    from mockup.paths import plugin_directory
    from mockup.admission import Service
    from mockup.brief import project_brief
    check("T1 dist imports", True)
except Exception as e:
    check("T1 dist imports", False, str(e)[:120])

# T2: skill_select relative import fix
try:
    from mockup.skill_select import select_step
    check("T2 skill_select import", True)
except Exception as e:
    check("T2 skill_select import", False, str(e)[:120])

# T3: brief runs
try:
    svc = Service(plugin_directory(), profile='lite')
    svc.start(request='dist smoke')
    text = project_brief(svc)
    check("T3 project_brief runs", len(text) > 100, f"len={len(text)}")
except Exception as e:
    check("T3 project_brief runs", False, str(e)[:200])

# T4: direction contract — 4 sections, no debug layers in the prompt
if 'text' in dir() and len(text) > 100:
    for name, marker in [
        ('ПАМЯТЬ', 'ПАМЯТЬ ПРОЕКТА'),
        ('ТЕКУЩАЯ ЗАДАЧА', 'ТЕКУЩАЯ ЗАДАЧА'),
        ('CURRENT', 'CURRENT:'),
        ('claim instruction', 'dom_claim'),
        ('ДАЛЕЕ ПЕРВЫМ ДЕЛОМ', 'ПЕРВЫМ ДЕЛОМ'),
    ]:
        check("T4 " + name, marker in text)
    for name, marker in [
        ('no anchor ∎', '∎'),
        ('no CAP: in prompt', 'CAP:'),
        ('no КОНТРОЛЬ КОНТЕКСТА', 'КОНТРОЛЬ КОНТЕКСТА'),
        ('no КАРТОЧКИ', 'КАРТОЧКИ'),
        ('no ПУТЬ АГЕНТА', 'ПУТЬ АГЕНТА'),
        ('no ВАРИАНТЫ', 'ВАРИАНТЫ'),
        ('no ДАЛЕЕ ПО ПЛАНУ', 'ДАЛЕЕ ПО ПЛАНУ'),
    ]:
        check("T4 " + name, marker not in text)
    check("T5 brief clean size 500..2000", 500 < len(text) <= 2000, f"len={len(text)}")
else:
    check("T4/T5 (skipped — T3 failed)", False)

# T6: hook feedback contract — .dist-sync.log must be real and recent
LOG = r'E:\opencode_harness_portable\projects\opencode-dom-memory-plugin\.dist-sync.log'
try:
    mtime = os.path.getmtime(LOG)
    age_min = (time.time() - mtime) / 60
    with open(LOG, encoding='utf-8') as f:
        lines = f.readlines()
    last = lines[-1] if lines else ''
    is_sync = last.startswith('SYNC')
    check("T6 dist-sync log exists+recent+SYNC", age_min < 30 and is_sync, f"age={age_min:.1f}min last='{last[:50]}'")
except FileNotFoundError:
    check("T6 dist-sync log exists", False, "log absent — hook may not be installed or never ran")
except Exception as e:
    check("T6 log check", False, str(e)[:120])

print(f"\n=== {passed} passed, {failed} failed ===")
if failed: sys.exit(1)
print("ALL PASS")
"""Fix the indentation in overview.py around the plan_projection/plan_tree section."""
import pathlib, py_compile, re

p = pathlib.Path("E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/mockup/overview.py")
text = p.read_text("utf8")

# Find the exact line number of the broken section
lines = text.split("\n")
for i, line in enumerate(lines):
    if "plan_projection" in line and "plan_projection = None" in line:
        print(f"Found plan_projection at line {i+1}: {repr(line)}")
        # The indent should be 4 spaces
        actual = len(line) - len(line.lstrip())
        print(f"  Actual indent: {actual} spaces (expected 4)")
        # This is the problem - the indent is wrong

# Strategy: Find the section starting at "project_root = None" and ending at "if 'adoptions' in tables:"
# Replace it entirely with the correct version
src = text

# Pattern to match: from review_levels section end through adoptions
old_marker = "_section(warnings, 'review_levels', read_levels, None)"
new_marker = "if 'adoptions' in tables:"

# Find the start
start = src.find(old_marker)
if start == -1:
    print("ERROR: cannot find review_levels marker")
    # Show what we have around that area
    for i, line in enumerate(lines):
        if "review_level" in line:
            print(f"  line {i+1}: {repr(line[:80])}")
    sys.exit(1)
start = src.index('\n', src.index(old_marker, start)) + 1

# Find the end
end = src.find(new_marker, start)
if end == -1:
    print("ERROR: cannot find adoptions marker")
    for i, line in enumerate(lines):
        if "adoptions" in line:
            print(f"  line {i+1}: {repr(line[:80])}")
    sys.exit(1)
end = src.rfind('\n', 0, end) + 1

old_section = src[start:end]
print(f"Replacing lines from {start} to {end}")
print(f"Old section lines: {old_section.count(chr(10))}")

new_section = """    project_root = None
    if 'project_root' in tables:
        def read_root():
            row = conn.execute('SELECT request_claim_id, goal_claim_id, goal_confirmed, branch, created_at FROM project_root WHERE id=1').fetchone()
            return ({'request_claim_id': row['request_claim_id'], 'goal_claim_id': row['goal_claim_id'],
                     'goal_confirmed': bool(row['goal_confirmed']), 'branch': row['branch'], 'created_at': row['created_at']}
                    if row else None)
        project_root = _section(warnings, 'project_root', read_root, None)
    # ---- plan_projection_state ----------------------------------------------------
    plan_projection = None
    if 'plan_projection_state' in tables:
        def read_proj():
            row = conn.execute('SELECT source, source_revision, last_checked_at, last_changed_at FROM plan_projection_state WHERE id=1').fetchone()
            return dict(row) if row else None
        plan_projection = _section(warnings, 'plan_projection', read_proj, None)
    # ---- plan_tree ---------------------------------------------------------------
    plan_tree = None
    if 'plan_tasks' in tables and 'plan_branches' in tables:
        def read_ptree():
            tree = []
            seen_branches = set()
            for r in conn.execute('SELECT pb.branch, pt.title, pt.plan_task_id FROM plan_branches pb JOIN plan_tasks pt ON pt.plan_task_id=pb.plan_task_id ORDER BY pb.branch'):
                b = r[0]; seen_branches.add(b)
                tree.append({'branch': b, 'plan_task_id': r[2], 'title': str(r[1])[:120] if r[1] else ''})
            return {'items': tree, 'total': len(tree), 'in_heads': sum(1 for b in seen_branches if any(b == h[0] for h in heads))}
        plan_tree = _section(warnings, 'plan_tree', read_ptree, None)
    adoptions = []
"""

src = src[:start] + new_section + src[end:]
p.write_text(src, "utf8")
try:
    py_compile.compile(str(p), doraise=True)
    print("Syntax OK")
except py_compile.PyCompileError as e:
    print("Syntax ERROR:", e)
    m = re.search(r'line (\d+)', str(e))
    if m:
        ln = int(m.group(1))
        for i in range(ln-3, min(ln+2, len(src.split('\\n')))):
            print(f"  {i+1}: {repr(src.split(chr(10))[i][:80])}")
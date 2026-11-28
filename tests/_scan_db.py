"""Scan DOM databases for project state."""
import sqlite3
from pathlib import Path

# Find all dom.sqlite3 files
root = Path(r'E:\opencode_harness_portable\projects\opencode-dom-memory-plugin')
for db_path in root.rglob('dom.sqlite3'):
    if db_path.stat().st_size == 0:
        print(f'\n=== {db_path.parent.name} (EMPTY) ===')
        continue
    print(f'\n=== {db_path.parent.name} ({db_path.stat().st_size} bytes) ===')
    con = sqlite3.connect(str(db_path))
    tables = [t[0] for t in con.execute('SELECT name FROM sqlite_master WHERE type="table"')]
    print(f'Tables ({len(tables)}): {tables[:20]}')
    
    # Plan state
    for row in con.execute('SELECT source,source_revision FROM plan_projection_state'):
        print(f'  Plan: source={row[0]}, revision={row[1]}')
    
    # Active items
    try:
        items = con.execute('SELECT COUNT(*) FROM current_plan_tasks WHERE archived=0').fetchone()[0]
        print(f'  Active items: {items}')
    except: pass
    
    # Claims per branch
    branch_info = {}
    try:
        for row in con.execute('SELECT branch, content_type, COUNT(*) as cnt FROM claims GROUP BY branch ORDER BY cnt DESC LIMIT 15'):
            print(f'  {row[0]}: {row[2]} {row[1]}')
    except: pass
    
    con.close()
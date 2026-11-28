"""Extract full project analysis from main DOM database."""
import json
import sqlite3
from pathlib import Path

db = Path(r'E:\opencode_harness_portable\projects\opencode-dom-memory-plugin\.dom-memory\main\dom.sqlite3')
con = sqlite3.connect(str(db))

print('=== TABLES ===')
tables = [t[0] for t in con.execute('SELECT name FROM sqlite_master WHERE type="table"')]
for t in tables:
    cols = [c[1] for c in con.execute(f'PRAGMA table_info({t})')]
    cnt = con.execute(f'SELECT COUNT(*) FROM [{t}]').fetchone()[0]
    print(f'  {t}: {cnt} rows, columns={cols[:10]}')

print('\n=== PLAN STRUCTURE ===')
rows = con.execute('''
    SELECT v.path, v.title, b.branch, v.status, v.plan_task_id 
    FROM current_plan_tasks v 
    LEFT JOIN plan_branches b ON b.plan_task_id=v.plan_task_id
    WHERE v.archived=0 ORDER BY v.path
''').fetchall()
print(f'Total active items: {len(rows)}')
for path, title, branch, status, ptid in rows:
    children = con.execute('SELECT COUNT(*) FROM current_plan_tasks WHERE parent_id=? AND archived=0', (ptid,)).fetchone()[0]
    depth = path.count('.')
    prefix = '  ' * depth
    print(f'  {prefix}{path} [{branch}] {title} ({status}) children={children}')

print('\n=== CLAIM STATS ===')
total = con.execute('SELECT COUNT(*) FROM claims').fetchone()[0]
print(f'Total claims: {total}')
for t, c in con.execute('SELECT content_type, COUNT(*) FROM claims GROUP BY content_type'):
    print(f'  {t}: {c}')

print('\n=== RECENT CLAIMS (last 20) ===')
for row in con.execute('SELECT id, branch, content_type, substr(raw,1,80), revision FROM claims ORDER BY rowid DESC LIMIT 20'):
    print(f'  {row[0][:8]} [{row[1]}] {row[2]}: {row[3][:60]} (r{row[4]})')

print('\n=== PLAN REVISIONS ===')
for row in con.execute('SELECT * FROM plan_projection_state'):
    print(f'  source={row[0]}, revision={row[1]}, last_changed={row[3]}')

con.close()
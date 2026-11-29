import sqlite3, sys

old = sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True, timeout=2)
new = sqlite3.connect('file:'+sys.argv[2]+'?mode=ro', uri=True, timeout=2)

overlap = ['binding','branch_heads','claims','transactions','candidates','reviews','project_root',
           'idempotency','outbox','delivery_events','delivery_attempts','delivery_observations','delivery_acks']

for t in overlap:
    try:
        oc = [(r[1],r[2]) for r in old.execute(f'PRAGMA table_info({t})')]
    except:
        oc = []
    try:
        nc = [(r[1],r[2]) for r in new.execute(f'PRAGMA table_info({t})')]
    except:
        nc = []
    ok = set(k for k,v in oc) == set(k for k,v in nc)
    if not ok:
        print(f'{t}: old={set(k for k,v in oc)} new={set(k for k,v in nc)}')
    else:
        print(f'{t}: OK ({len(oc)} cols)')
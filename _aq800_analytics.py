#!/usr/bin/env python3
"""AQ800 analytics: skills.card.json gap analysis."""
import json

with open('opencode/mockup/skills.card.json', encoding='utf-8') as f:
    data = json.load(f)

cards = data['cards']
provides_set = set()
for c in cards:
    provides_set.update(c.get('provides', []))

print('=== AQ800 Аналитика ===')
print(f'Total cards: {len(cards)}')
print(f'Unique provides values: {len(provides_set)} -> {sorted(provides_set)}')
print()

# Group by curation source
auto = [c for c in cards if 'curated from' in c.get('evidence', '')]
owner = [c for c in cards if 'curated from' not in c.get('evidence', '')]

print(f'AI-curated (need owner validation): {len(auto)}')
for c in sorted(auto, key=lambda x: x['id']):
    print(f'  ? {c["id"]:28s} provides={c.get("provides")}')

print(f'\nOwner-curated (presumed correct): {len(owner)}')
for c in sorted(owner, key=lambda x: x['id']):
    print(f'  OK {c["id"]:28s} provides={c.get("provides")}')

# Check for possible gaps
print('\n--- Possible issues ---')
# Cards with single provides
single = [c for c in cards if len(c.get('provides', [])) <= 1]
if single:
    print(f'Cards with <=1 provides (possibly incomplete): {len(single)}')
    for c in single:
        print(f'  {c["id"]:28s} provides={c.get("provides")}')

# Cards sharing identical provides
from collections import Counter
prov_sig = [tuple(sorted(c.get('provides', []))) for c in cards]
dup = {k: v for k, v in Counter(prov_sig).items() if v > 1}
if dup:
    print(f'\nDuplicate provides signatures:')
    for sig, count in dup.items():
        print(f'  x{count} provides={list(sig)}')

print('\nDone.')
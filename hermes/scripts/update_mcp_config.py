#!/usr/bin/env python3
"""Update MCP server configs: add --profile lite, change role to owner."""
import os, re, shutil

cfg = os.path.expanduser("~/AppData/Local/hermes/config.yaml")
bak = cfg + ".bak-dom-20261129"
shutil.copy2(cfg, bak)

with open(cfg, 'r', encoding='utf8') as f:
    text = f.read()

# Replace dom_sim section: add --profile lite after --role author
text = text.replace(
    "  dom_sim:\n    command: E:/opencode_harness_portable/.venv/Scripts/python.exe\n    args:\n      - -m\n      - mockup.server\n      - --directory\n      - E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/runtime/ORIENT/home\n      - --role\n      - author",
    "  dom_sim:\n    command: E:/opencode_harness_portable/.venv/Scripts/python.exe\n    args:\n      - -m\n      - mockup.server\n      - --profile\n      - lite\n      - --directory\n      - E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/runtime/ORIENT/home\n      - --role\n      - owner"
)
# Same for dom_sim_rev: change reviewer to owner
text = text.replace(
    "  dom_sim_rev:\n    command: E:/opencode_harness_portable/.venv/Scripts/python.exe\n    args:\n      - -m\n      - mockup.server\n      - --directory\n      - E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/runtime/ORIENT/home\n      - --role\n      - reviewer",
    "  dom_sim_rev:\n    command: E:/opencode_harness_portable/.venv/Scripts/python.exe\n    args:\n      - -m\n      - mockup.server\n      - --profile\n      - lite\n      - --directory\n      - E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/runtime/ORIENT/home\n      - --role\n      - owner"
)

with open(cfg, 'w', encoding='utf8') as f:
    f.write(text)

print("Done. Backup:", os.path.basename(bak))
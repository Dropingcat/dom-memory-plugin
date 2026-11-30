#!/bin/bash
# post-commit hook: auto-sync source mockup files to dist after commit
# 
# Installed as .git/hooks/post-commit in opencode-dom-memory-plugin repo
# Requires: python on PATH, DIST_MOCKUP env or hardcoded path

# Dist mockup paths (update if worktree changes)
DIST_BASE="E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/.claude/worktrees/mcp-llm-server-054018/dist/claude/dom-memory/mockup"

# Source files that map to dist/mockup/ (strip first directory level)
SOURCE_FILES=(
  "opencode/mockup/brief.py"
  "opencode/mockup/promptizer.py"
  "opencode/mockup/planning.py"
  "opencode/mockup/metric_spec.py"
  "opencode/mockup/planning_graph.py"
  "opencode/mockup/step_registry.py"
  "opencode/mockup/skill_select.py"
  "opencode/mockup/skill_router.py"
  "opencode/mockup/skill_consensus.py"
  "opencode/mockup/skill_deep.py"
  "opencode/mockup/skill_group.py"
  "opencode/mockup/skill_index.py"
  "opencode/mockup/skill_markers.py"
  "opencode/mockup/skill_outcomes.py"
  "opencode/mockup/skill_render.py"
  "opencode/mockup/skill_text.py"
  "opencode/mockup/card_coverage.py"
  "opencode/mockup/capabilities.json"
  "opencode/scripts/card_coverage.py"
  "claude/mockup/brief.py"
  "claude/mockup/promptizer.py"
  "claude/mockup/planning.py"
)

REPO_ROOT=$(git rev-parse --show-toplevel)
CHANGED=$(git diff --name-only HEAD~1 HEAD 2>/dev/null || echo "")

synced=0
for f in "${SOURCE_FILES[@]}"; do
  src="$REPO_ROOT/$f"
  if [ ! -f "$src" ]; then continue; fi
  # Check if this file was changed in the last commit
  if echo "$CHANGED" | grep -qF "$f"; then
    name=$(basename "$f")
    dst="$DIST_BASE/$name"
    if [ -f "$dst" ] || [ -d "$(dirname "$dst")" ]; then
      cp "$src" "$dst"
      echo "[auto-sync] $f -> dist/mockup/$name"
      synced=$((synced + 1))
    fi
  fi
done

if [ $synced -gt 0 ]; then
  echo "[auto-sync] $synced files synced to dist. Run: python tests/dist_smoke_test.py"
fi

exit 0
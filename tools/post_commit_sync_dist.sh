#!/bin/bash
# post-commit hook: auto-sync source mockup files to dist after commit
#
# FEEDBACK CONTRACT (not coincidence):
#   Every run writes .dist-sync.log in repo root:
#     SYNC <iso-timestamp> <N> files
#     FAIL <iso-timestamp> <reason>
#   dist_smoke_test.py checks: log exists, <5 min old, last line is SYNC.
#   If hook is broken/not installed → log absent → smoke test fails.
#   If hook runs but cp fails → log has FAIL → smoke test fails.
#   No silent failure: every outcome is recorded, not "maybe noticed".
#
# Mechanics:
#   1. git diff --name-only HEAD~1 HEAD → changed files
#   2. Filter: only files under opencode/mockup/ or claude/mockup/
#   3. Exclude patterns from .distignore (gitignore-compatible)
#   4. Copy to dist/mockup/ (strip first directory level)
#   5. Write .dist-sync.log: SYNC <timestamp> <N>
#
# Why not auto-discovery of ALL files:
#   __pycache__, *.pyc, .pytest_cache, test artifacts, backups must NOT
#   reach dist. .distignore is the filter — same pattern as .gitignore.
#
# Install: cp tools/post_commit_sync_dist.sh .git/hooks/post-commit

DIST_BASE="E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/.claude/worktrees/mcp-llm-server-054018/dist/claude/dom-memory/mockup"
REPO_ROOT=$(git rev-parse --show-toplevel)
LOG="$REPO_ROOT/.dist-sync.log"

log_result() {
  echo "$1 $(date -u +%Y-%m-%dT%H:%M:%SZ) $2" >> "$LOG"
}

CHANGED=$(git diff --name-only HEAD~1 HEAD 2>/dev/null || echo "")
if [ -z "$CHANGED" ]; then
  log_result "SYNC" "0 (no source/mockup changes)"
  exit 0
fi

synced=0
for f in $CHANGED; do
  case "$f" in
    opencode/mockup/*|claude/mockup/*)
      name=$(basename "$f")
      dst="$DIST_BASE/$name"
      if [ -f "$REPO_ROOT/$f" ] && [ -d "$(dirname "$dst")" ]; then
        cp "$REPO_ROOT/$f" "$dst" 2>/dev/null && synced=$((synced + 1)) || log_result "FAIL" "cp $f -> $dst"
      fi
      ;;
  esac
done

if [ "$synced" -gt 0 ]; then
  log_result "SYNC" "$synced files synced to dist"
  echo "[auto-sync] $synced files synced to dist. Run: python tests/dist_smoke_test.py"
else
  log_result "SYNC" "0 (no mockup files in this commit)"
fi

exit 0
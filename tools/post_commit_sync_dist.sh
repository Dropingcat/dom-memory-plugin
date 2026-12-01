#!/bin/bash
# post-commit hook: auto-sync source mockup files to dist after commit
#
# Mechanics:
#   1. git diff --name-only HEAD~1 HEAD → changed files
#   2. Filter: only files under opencode/mockup/ or claude/mockup/
#   3. Exclude patterns from .distignore (gitignore-compatible)
#   4. Copy to dist/mockup/ (strip first directory level)
#   5. Echo "[auto-sync] N files synced" — VISIBLE FEEDBACK, not silent
#
# Why not auto-discovery of ALL files:
#   __pycache__, *.pyc, .pytest_cache, test artifacts, backups must NOT
#   reach dist. .distignore is the filter — same pattern as .gitignore.
#
# Why this won't become dead code:
#   - dist_smoke_test.py runs against dist code+DB. If hook silently fails,
#     dist falls behind source → smoke test fails on next run.
#   - The hook ECHOES on every sync. No output = no sync = investigate.
#   - New files: if name matches .distignore, hook skips. If not, auto-sync.
#     No manual SOURCE_FILES update needed (replaced by .distignore filter).
#
# Install: cp tools/post_commit_sync_dist.sh .git/hooks/post-commit

DIST_BASE="E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/.claude/worktrees/mcp-llm-server-054018/dist/claude/dom-memory/mockup"
REPO_ROOT=$(git rev-parse --show-toplevel)
CHANGED=$(git diff --name-only HEAD~1 HEAD 2>/dev/null || echo "")

# Build exclude patterns from .distignore (convert gitignore → find -prune)
EXCLUDE_ARGS=()
if [ -f "$REPO_ROOT/.distignore" ]; then
  while IFS= read -r pattern; do
    [ -z "$pattern" ] && continue
    [ "${pattern:0:1}" = "#" ] && continue
    EXCLUDE_ARGS+=("-not" "-path" "$pattern")
  done < "$REPO_ROOT/.distignore"
fi

synced=0
for f in $CHANGED; do
  # Only sync files under opencode/mockup/ or claude/mockup/
  case "$f" in
    opencode/mockup/*|claude/mockup/*)
      # Skip if matches .distignore
      skipped=0
      for pat in "${EXCLUDE_ARGS[@]:-}"; do
        if [ "$pat" = "-not" ]; then continue; fi
        # bash pattern match (simplified gitignore)
        case "$f" in
          $pat) skipped=1; break ;;
        esac
      done
      if [ "$skipped" -eq 1 ]; then continue; fi
      name=$(basename "$f")
      dst="$DIST_BASE/$name"
      if [ -f "$REPO_ROOT/$f" ]; then
        cp "$REPO_ROOT/$f" "$dst" 2>/dev/null && synced=$((synced + 1))
      fi
      ;;
  esac
done

if [ "$synced" -gt 0 ]; then
  echo "[auto-sync] $synced files synced to dist. Run: python tests/dist_smoke_test.py"
fi

exit 0
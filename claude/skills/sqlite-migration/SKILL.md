---
name: sqlite-migration
description: Write and verify SQLite schema migrations for the DOM memory plugin. Handles V4→V5→V6 schema evolution, additive column DDL, immutable triggers, and hash-chain integrity checks.
category: databases
tags: [sqlite, migration, schema, ledger, DDL]
metadata:
    provides: [sqlite, migration]
---

# SQLite Migration

## Overview

Handles schema migrations for the DOM memory SQLite ledger. Each migration is additive: it never drops columns or tables, never breaks the hash chain (`verify_chain` shows CHAIN_OK after migration), and is idempotent (safe to run multiple times).

The migration system supports:
- Additive DDL (CREATE TABLE IF NOT EXISTS, ALTER TABLE ADD COLUMN)
- Version tracking via `PRAGMA user_version` and `schema_migrations` table
- Up/Down transitions (Down restores the previous schema for testing)
- Immutable trigger creation (`_create_triggers` ensures INSERT-only for immutable tables)
- Hash-chain integrity verification after migration

## When to Use This Skill

- Adding new tables to the ledger (e.g., `claim_sessions`, `read_receipts`)
- Adding new columns to existing tables
- Extending the SCHEMA_VERSION constant
- Writing migration tests (`check_migration_v5.py`)
- Testing both Up and Down migration paths

## Example

```bash
# Run all pending migrations (already in dom_server.py startup)
python -B -c "from mockup.storage import Store; s=Store('.'); s.initialize(); s.migrate()"

# Test V5 migration specifically
python -B tests/check_migration_v5.py
```
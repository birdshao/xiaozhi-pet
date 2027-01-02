-- V31 Phase 1: Dual-layer cross-terminal memory, Gemini daily quota guard, and parent NL audit log.

CREATE TABLE IF NOT EXISTS pet_memory_cards (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1.0,
    pinned INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'auto',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pet_memory_cards_order
    ON pet_memory_cards(pinned DESC, weight DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS pet_memory_episodes (
    id TEXT PRIMARY KEY,
    terminal_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    embedding BLOB,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pet_memory_episodes_expires
    ON pet_memory_episodes(expires_at);

CREATE TABLE IF NOT EXISTS gemini_daily_quota (
    day_ymd TEXT NOT NULL,
    bucket TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    limit_val INTEGER NOT NULL,
    PRIMARY KEY(day_ymd, bucket)
);

CREATE TABLE IF NOT EXISTS parent_nl_audit (
    id TEXT PRIMARY KEY,
    instruction TEXT NOT NULL,
    parsed_json TEXT NOT NULL,
    applied_summary TEXT NOT NULL,
    rollback_json TEXT NOT NULL,
    rolled_back INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_parent_nl_audit_created
    ON parent_nl_audit(created_at DESC);

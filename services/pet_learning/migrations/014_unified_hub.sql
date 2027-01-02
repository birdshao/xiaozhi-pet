-- V30.1 Unified Hub ("one pet, two screens") canonical strong master schema.
-- Keeps all legacy tables intact for 3.97" board backward compatibility.

CREATE TABLE IF NOT EXISTS pet_canonical_state (
    pet_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 1,
    child_name TEXT NOT NULL DEFAULT '宝宝',
    birth_year INTEGER NOT NULL DEFAULT 2023,
    birth_month INTEGER NOT NULL DEFAULT 12,
    temperament TEXT NOT NULL DEFAULT 'gentle',
    mood TEXT NOT NULL DEFAULT 'NEUTRAL',
    active_need TEXT NOT NULL DEFAULT 'NONE',
    need_level INTEGER NOT NULL DEFAULT 0,
    stickers_mask INTEGER NOT NULL DEFAULT 0,
    outfit_json TEXT NOT NULL DEFAULT '{"head":0,"neck":0,"face":0,"bed":0,"lamp":0}',
    books_finished INTEGER NOT NULL DEFAULT 0,
    games_completed INTEGER NOT NULL DEFAULT 0,
    total_feeds INTEGER NOT NULL DEFAULT 0,
    total_baths INTEGER NOT NULL DEFAULT 0,
    total_brushes INTEGER NOT NULL DEFAULT 0,
    total_tickles INTEGER NOT NULL DEFAULT 0,
    total_lulls INTEGER NOT NULL DEFAULT 0,
    total_stars INTEGER NOT NULL DEFAULT 0,
    wisdom_fruits INTEGER NOT NULL DEFAULT 0,
    eye_care_stars INTEGER NOT NULL DEFAULT 0,
    active_days INTEGER NOT NULL DEFAULT 0,
    last_active_date TEXT NOT NULL DEFAULT '',
    habit_streak INTEGER NOT NULL DEFAULT 0,
    habit_best INTEGER NOT NULL DEFAULT 0,
    last_habit_date TEXT NOT NULL DEFAULT '',
    legacy_hwm_json TEXT NOT NULL DEFAULT '{}',
    updated_at INTEGER NOT NULL DEFAULT 0,
    updated_by_terminal TEXT NOT NULL DEFAULT ''
);

INSERT OR IGNORE INTO pet_canonical_state(pet_id) VALUES('tuantuan-main');

CREATE TABLE IF NOT EXISTS pet_event_journal (
    event_id TEXT PRIMARY KEY,
    terminal_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    delta_stars INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pet_event_journal_created ON pet_event_journal(created_at DESC);

CREATE TABLE IF NOT EXISTS shared_episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day_ymd TEXT NOT NULL,
    source_terminal TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shared_episodes_day ON shared_episodes(day_ymd, id DESC);

CREATE TABLE IF NOT EXISTS unified_gallery (
    item_id TEXT PRIMARY KEY,
    source_terminal TEXT NOT NULL,
    title TEXT NOT NULL,
    ai_comment TEXT NOT NULL,
    file_relpath TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'image/jpeg',
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_unified_gallery_created ON unified_gallery(created_at DESC);

CREATE TABLE IF NOT EXISTS learning_mastery (
    card_id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT '',
    seen_count INTEGER NOT NULL DEFAULT 0,
    quiz_hits INTEGER NOT NULL DEFAULT 0,
    quiz_misses INTEGER NOT NULL DEFAULT 0,
    mastery_score INTEGER NOT NULL DEFAULT 0,
    last_seen_date TEXT NOT NULL DEFAULT '',
    next_review_date TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_learning_mastery_domain_review
    ON learning_mastery(domain, next_review_date);

CREATE TABLE IF NOT EXISTS book_library_index (
    book_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    sub_category TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT 'IMAGE_FOLDER',
    audio_mode TEXT NOT NULL DEFAULT 'NONE',
    page_count INTEGER NOT NULL DEFAULT 1,
    smb_relpath TEXT NOT NULL DEFAULT '',
    audio_relpath TEXT NOT NULL DEFAULT '',
    kpb2_package_id TEXT NOT NULL DEFAULT '',
    kpb2_status TEXT NOT NULL DEFAULT 'none',
    last_page INTEGER NOT NULL DEFAULT 0,
    last_terminal TEXT NOT NULL DEFAULT '',
    page_timestamps_json TEXT NOT NULL DEFAULT '{}',
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tv_policy (
    policy_id TEXT PRIMARY KEY,
    session_limit_min INTEGER NOT NULL DEFAULT 30,
    today_used_min INTEGER NOT NULL DEFAULT 0,
    today_ymd TEXT NOT NULL DEFAULT '',
    extra_granted_min INTEGER NOT NULL DEFAULT 0,
    quiet_start TEXT NOT NULL DEFAULT '21:00',
    quiet_end TEXT NOT NULL DEFAULT '07:00',
    eye_care_enabled INTEGER NOT NULL DEFAULT 1,
    ai_focus_mode TEXT NOT NULL DEFAULT 'balanced',
    daily_plan_pace TEXT NOT NULL DEFAULT 'standard',
    updated_at INTEGER NOT NULL DEFAULT 0
);

INSERT OR IGNORE INTO tv_policy(policy_id) VALUES('default');

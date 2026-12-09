-- V15 Phase 2: parent-to-child voice mailbox and per-device weather/TTS preferences.
CREATE TABLE IF NOT EXISTS parent_mailbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    sender TEXT NOT NULL DEFAULT '爸爸妈妈',
    message_text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    read_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_parent_mailbox_device ON parent_mailbox(device_id, read_at, id);

CREATE TABLE IF NOT EXISTS device_voice_prefs (
    device_id TEXT PRIMARY KEY REFERENCES devices(device_id) ON DELETE CASCADE,
    weather_city TEXT NOT NULL DEFAULT '上海',
    weather_lat REAL NOT NULL DEFAULT 31.23,
    weather_lon REAL NOT NULL DEFAULT 121.47,
    tts_voice TEXT NOT NULL DEFAULT 'zh-CN-XiaoyiNeural',
    updated_at INTEGER NOT NULL
);

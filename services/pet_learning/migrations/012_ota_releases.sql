-- V17 Phase C Track C1: Safe Wi-Fi OTA release channel metadata (ota_1 only).
CREATE TABLE ota_releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL DEFAULT 'stable',
    version TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0 AND size_bytes <= 4128768),
    target_slot TEXT NOT NULL DEFAULT 'ota_1' CHECK(target_slot = 'ota_1'),
    min_battery_pct INTEGER NOT NULL DEFAULT 40 CHECK(min_battery_pct >= 40 AND min_battery_pct <= 100),
    download_url TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL,
    created_by TEXT
);
CREATE INDEX ota_releases_channel_active ON ota_releases(channel, active, id DESC);

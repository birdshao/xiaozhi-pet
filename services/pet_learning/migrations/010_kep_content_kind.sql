-- fk_off
-- V17 Phase B: extend content_packages.kind to include 'english' (KEP1 flashcard packs).
CREATE TABLE content_packages_v17 (
    package_id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK(kind IN ('book','soundpack','game','english')),
    content_id INTEGER,
    revision INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    header_crc INTEGER NOT NULL,
    bytes INTEGER NOT NULL,
    path TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','approved','retired')),
    created_at INTEGER NOT NULL,
    reviewed_by TEXT,
    reviewed_at INTEGER,
    checklist_json TEXT
);
INSERT INTO content_packages_v17(
    package_id, kind, content_id, revision, sha256, header_crc, bytes,
    path, title, status, created_at, reviewed_by, reviewed_at, checklist_json
)
SELECT
    package_id, kind, content_id, revision, sha256, header_crc, bytes,
    path, title, status, created_at, reviewed_by, reviewed_at, checklist_json
FROM content_packages;
DROP TABLE content_packages;
ALTER TABLE content_packages_v17 RENAME TO content_packages;
CREATE INDEX content_packages_fingerprint ON content_packages(kind, content_id, revision);
CREATE INDEX content_packages_path ON content_packages(kind, path, status);

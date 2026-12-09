-- V17 Phase B: per-device gentle daily habit reminders JSON.
ALTER TABLE device_voice_prefs ADD COLUMN habit_reminders_json TEXT NOT NULL DEFAULT '{}';

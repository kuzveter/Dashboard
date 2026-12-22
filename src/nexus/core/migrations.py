"""Versioned schema migrations (spec 2.0 §24). Applied by core/database.py; the list grows by one
entry per release (schema 3 = Release 2.0 tables, 4 = command_history, 5–6 = NEXUS MEMORY,
7 = extended plugins commands/providers). application_groups of the spec are implemented by
user_groups (scope column) — documented in docs/06_database.md to keep migration history stable."""

MIGRATIONS: list[tuple[int, str]] = [
    (1, """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE application_categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE applications (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT, source TEXT,
  identifier TEXT UNIQUE, category_id INTEGER REFERENCES application_categories(id) ON DELETE SET NULL,
  favorite INTEGER NOT NULL DEFAULT 0, available INTEGER NOT NULL DEFAULT 1, discovered_at TEXT NOT NULL);
CREATE INDEX idx_applications_name ON applications(name);
CREATE TABLE application_launches (
  id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  launched_at TEXT NOT NULL);
CREATE INDEX idx_launches_app_time ON application_launches(application_id, launched_at);
CREATE TABLE projects (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL UNIQUE, type TEXT,
  favorite INTEGER NOT NULL DEFAULT 0, excluded INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'detected', last_modified TEXT);
CREATE TABLE project_metadata (
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  key TEXT NOT NULL, value TEXT, PRIMARY KEY(project_id, key));
CREATE TABLE ai_tools (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, version TEXT, path TEXT, kind TEXT,
  source TEXT, status TEXT NOT NULL DEFAULT 'UNKNOWN', detected_at TEXT);
CREATE TABLE ai_models (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, format TEXT, path TEXT NOT NULL UNIQUE,
  size_bytes INTEGER, file_count INTEGER, quantization TEXT, engine TEXT);
CREATE TABLE ai_projects (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, work_path TEXT,
  model_id INTEGER REFERENCES ai_models(id) ON DELETE SET NULL,
  tool_id INTEGER REFERENCES ai_tools(id) ON DELETE SET NULL,
  notes TEXT, state TEXT);
CREATE TABLE system_metrics (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX idx_metrics_metric_ts ON system_metrics(metric, ts);
CREATE TABLE system_events (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL, details TEXT);
CREATE TABLE notifications (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL,
  body TEXT, action TEXT, dedupe_key TEXT, read INTEGER NOT NULL DEFAULT 0);
CREATE INDEX idx_notifications_dedupe ON notifications(dedupe_key, ts);
CREATE TABLE user_groups (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, scope TEXT NOT NULL DEFAULT 'bookmarks');
CREATE TABLE bookmarks (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, title TEXT,
  group_id INTEGER REFERENCES user_groups(id) ON DELETE SET NULL, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE activity_log (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, action TEXT NOT NULL, result TEXT NOT NULL, source TEXT NOT NULL);
"""),
    (2, """
ALTER TABLE applications ADD COLUMN group_id INTEGER REFERENCES user_groups(id) ON DELETE SET NULL;
ALTER TABLE projects ADD COLUMN note TEXT;
"""),
    (3, """
CREATE TABLE hardware_devices (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, details TEXT);
CREATE INDEX idx_hardware_kind_ts ON hardware_devices(kind, ts);
CREATE TABLE backup_profiles (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, sources TEXT NOT NULL, dest_dir TEXT NOT NULL,
  schedule_kind TEXT NOT NULL DEFAULT 'manual', schedule_value TEXT,
  created_at TEXT NOT NULL);
CREATE TABLE backup_history (
  id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES backup_profiles(id) ON DELETE CASCADE,
  ts TEXT NOT NULL, archive_path TEXT NOT NULL, size_bytes INTEGER, files INTEGER,
  sha256 TEXT, integrity TEXT NOT NULL DEFAULT 'UNKNOWN', restored INTEGER NOT NULL DEFAULT 0);
CREATE INDEX idx_backup_history_profile ON backup_history(profile_id, ts);
CREATE TABLE automation_profiles (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT,
  enabled INTEGER NOT NULL DEFAULT 0, trigger_kind TEXT NOT NULL DEFAULT 'manual', trigger_value TEXT,
  created_at TEXT NOT NULL);
CREATE TABLE automation_actions (
  id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES automation_profiles(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, kind TEXT NOT NULL, params TEXT NOT NULL);
CREATE INDEX idx_automation_actions_profile ON automation_actions(profile_id, position);
CREATE TABLE plugins (
  id INTEGER PRIMARY KEY, plugin_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, version TEXT,
  author TEXT, description TEXT, entry TEXT NOT NULL, path TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'registered', discovered_at TEXT);
CREATE TABLE plugin_permissions (
  plugin_row_id INTEGER NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
  permission TEXT NOT NULL, granted INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(plugin_row_id, permission));
"""),
    (4, """-- Release 3.0: command history for Command Palette and NEXUS CONTROL (plan Task 4).
CREATE TABLE command_history (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, source TEXT NOT NULL, command TEXT NOT NULL,
  status TEXT NOT NULL, detail TEXT DEFAULT '');
CREATE INDEX idx_command_history_ts ON command_history(ts);
"""),
    (5, """-- Release 3.0 increment 2: NEXUS MEMORY knowledge base (spec 3.0 §6.17).
CREATE TABLE knowledge_items (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, detail TEXT DEFAULT '',
  ref TEXT DEFAULT '', path TEXT DEFAULT '', note TEXT DEFAULT '',
  source TEXT NOT NULL DEFAULT 'user', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX idx_knowledge_kind ON knowledge_items(kind);
CREATE INDEX idx_knowledge_ref ON knowledge_items(ref);
CREATE TABLE knowledge_tags (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE knowledge_item_tags (
  item_id INTEGER NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES knowledge_tags(id) ON DELETE CASCADE,
  PRIMARY KEY(item_id, tag_id));
CREATE TABLE knowledge_links (
  id INTEGER PRIMARY KEY, from_item INTEGER NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
  to_item INTEGER NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'related');
CREATE TABLE knowledge_changes (
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
  ts TEXT NOT NULL, what TEXT NOT NULL);
CREATE INDEX idx_knowledge_changes_item ON knowledge_changes(item_id);
CREATE TABLE indexed_locations (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1,
  added_at TEXT NOT NULL, indexed_at TEXT, files INTEGER);
CREATE TABLE knowledge_files (
  id INTEGER PRIMARY KEY, location_id INTEGER NOT NULL REFERENCES indexed_locations(id) ON DELETE CASCADE,
  path TEXT NOT NULL UNIQUE, name TEXT NOT NULL, ext TEXT DEFAULT '',
  size_bytes INTEGER, mtime TEXT DEFAULT '');
CREATE INDEX idx_knowledge_files_name ON knowledge_files(name);
"""),
    (6, """-- Review fix 4: file ownership per location — overlapping directories (parent/sub)
-- must not steal each other's rows via global UNIQUE(path).
CREATE TABLE knowledge_files_new (
  id INTEGER PRIMARY KEY, location_id INTEGER NOT NULL REFERENCES indexed_locations(id) ON DELETE CASCADE,
  path TEXT NOT NULL, name TEXT NOT NULL, ext TEXT DEFAULT '',
  size_bytes INTEGER, mtime TEXT DEFAULT '',
  UNIQUE(location_id, path));
INSERT INTO knowledge_files_new(id, location_id, path, name, ext, size_bytes, mtime)
  SELECT id, location_id, path, name, ext, size_bytes, mtime FROM knowledge_files;
DROP TABLE knowledge_files;
ALTER TABLE knowledge_files_new RENAME TO knowledge_files;
CREATE INDEX idx_knowledge_files_name ON knowledge_files(name);
"""),
    (7, """-- Release 3.0 increment 8: extended plugins — commands/data-sources/widgets metadata.
-- Handlers live in the loaded plugin module (in-memory); the DB stores metadata only.
CREATE TABLE plugin_commands (
  plugin_row_id INTEGER NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
  command_id TEXT NOT NULL, title TEXT NOT NULL, permission TEXT,
  PRIMARY KEY(plugin_row_id, command_id));
CREATE TABLE plugin_providers (
  plugin_row_id INTEGER NOT NULL REFERENCES plugins(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, name TEXT NOT NULL,
  PRIMARY KEY(plugin_row_id, name));
"""),
]

SCHEMA_VERSION = MIGRATIONS[-1][0]

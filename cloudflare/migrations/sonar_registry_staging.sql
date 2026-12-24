-- Additive namespace; does not modify existing WebSub or video tables.
CREATE TABLE IF NOT EXISTS sonar_registry_changes (
 revision INTEGER PRIMARY KEY,
 digest TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sonar_registry_state (
 key TEXT PRIMARY KEY,
 value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sonar_collection_cache (
 namespace TEXT NOT NULL,
 cache_key TEXT NOT NULL,
 payload TEXT NOT NULL,
 digest TEXT NOT NULL,
 expires_at TEXT NOT NULL,
 PRIMARY KEY(namespace,cache_key)
);
CREATE INDEX IF NOT EXISTS sonar_cache_expiry ON sonar_collection_cache(expires_at);

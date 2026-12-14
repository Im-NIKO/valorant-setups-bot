-- Initial schema.

CREATE TABLE setups (
    pk             INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT UNIQUE,                 -- KJ-ASC-B-03, NULL until published
    agent          TEXT NOT NULL,
    map            TEXT NOT NULL,
    site           TEXT NOT NULL,
    side           TEXT NOT NULL,
    purposes       TEXT NOT NULL DEFAULT '[]',  -- JSON array
    utility        TEXT NOT NULL DEFAULT '[]',  -- JSON array
    description    TEXT NOT NULL,
    media          TEXT NOT NULL,               -- JSON array of {kind, file_id}
    author_id      INTEGER NOT NULL,
    author_display TEXT NOT NULL,
    status         TEXT NOT NULL,
    thread_id      INTEGER,
    message_ids    TEXT NOT NULL DEFAULT '[]',  -- JSON array, first = album head
    reject_reason  TEXT,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX ix_setups_map_agent ON setups (map, agent);
CREATE INDEX ix_setups_status ON setups (status);

-- Monotonic counters per series (KJ-ASC-B). Numbers are never reused.
CREATE TABLE counters (
    series TEXT PRIMARY KEY,
    last   INTEGER NOT NULL
);

-- Forum topics created by /setup. key: 'map:ASC', 'service:new', 'service:info', ...
CREATE TABLE topics (
    key       TEXT PRIMARY KEY,
    thread_id INTEGER NOT NULL
);

-- Pinned index messages, one or more pages per (map, agent).
CREATE TABLE index_pages (
    map        TEXT NOT NULL,
    agent      TEXT NOT NULL,
    page       INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    PRIMARY KEY (map, agent, page)
);

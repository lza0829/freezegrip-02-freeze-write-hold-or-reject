from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL,
  name TEXT NOT NULL,
  state TEXT NOT NULL,
  writes_held INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS freeze_state (
  group_id TEXT PRIMARY KEY,
  frozen INTEGER NOT NULL DEFAULT 0,
  since TEXT,
  reason TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pending_signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  sig TEXT NOT NULL,
  status TEXT NOT NULL,
  at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS inflight_writes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  status TEXT NOT NULL,
  at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS policy (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  signal_fate TEXT NOT NULL,
  write_fate TEXT NOT NULL,
  half_freeze_rollback INTEGER NOT NULL,
  cross_group_block INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  kind TEXT NOT NULL,
  detail TEXT NOT NULL
);
-- task-b1：写袋身份与两档账。保留档（write_hold_buffer）
CREATE TABLE IF NOT EXISTS hold_bags (
  bag_id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  fate TEXT NOT NULL DEFAULT 'keep',
  status TEXT NOT NULL,
  inflight_id INTEGER,
  held_at TEXT NOT NULL DEFAULT (datetime('now')),
  flushed_at TEXT,
  note TEXT NOT NULL DEFAULT ''
);
-- task-b1：拒写档（write_reject_gate）。只留拒痕，永不解冻补写。
CREATE TABLE IF NOT EXISTS reject_bags (
  bag_id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  fate TEXT NOT NULL DEFAULT 'reject',
  reject_code TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  inflight_id INTEGER,
  rejected_at TEXT NOT NULL DEFAULT (datetime('now')),
  note TEXT NOT NULL DEFAULT ''
);
"""

# 旧库平滑升级：inflight_writes 增补写袋号/命运/拒码三列。
_INFLIGHT_ADDED_COLUMNS = (
    ("bag_id", "TEXT"),
    ("fate", "TEXT"),
    ("reject_code", "TEXT"),
)


def _migrate(con: sqlite3.Connection) -> None:
    cols = {r["name"] for r in con.execute("PRAGMA table_info(inflight_writes)").fetchall()}
    for name, decl in _INFLIGHT_ADDED_COLUMNS:
        if name not in cols:
            con.execute(f"ALTER TABLE inflight_writes ADD COLUMN {name} {decl}")
    # 写袋号唯一：同一写袋不得落两条在途（NULL 旧行不参与）。
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_inflight_writes_bag_id "
        "ON inflight_writes(bag_id) WHERE bag_id IS NOT NULL"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_hold_bags_group_status "
        "ON hold_bags(group_id, status)"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_reject_bags_group "
        "ON reject_bags(group_id)"
    )


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 15000")
    con.executescript(SCHEMA)
    _migrate(con)
    return con


@contextmanager
def db():
    con = connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))

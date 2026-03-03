from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

@dataclass
class SessionData:
    session_id: str
    provider: str
    model: str
    tier: str

    total_requests: int = 0
    total_input_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_output_tokens: int = 0
    cumulative_cost_usd: float = 0.0

    last_input_tokens: int = 0
    last_cache_read_tokens: int = 0
    last_output_tokens: int = 0
    last_cost_usd: float = 0.0
    last_duration_ms: float = 0.0

    # Sliding-window timestamps used by the rate_limit rule.
    # Persisted so limits survive server restarts.
    rate_limit_timestamps: list[float] = field(default_factory=list)

    first_seen: datetime = field(default_factory=datetime.utcnow)
    last_seen: datetime = field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# SQLite helpers (run in thread pool — no event-loop blocking)
# ---------------------------------------------------------------------------

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id              TEXT PRIMARY KEY,
    provider                TEXT NOT NULL,
    model                   TEXT NOT NULL,
    tier                    TEXT NOT NULL,
    total_requests          INTEGER NOT NULL DEFAULT 0,
    total_input_tokens      INTEGER NOT NULL DEFAULT 0,
    total_cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    total_output_tokens     INTEGER NOT NULL DEFAULT 0,
    cumulative_cost_usd     REAL    NOT NULL DEFAULT 0.0,
    last_input_tokens       INTEGER NOT NULL DEFAULT 0,
    last_cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
    last_output_tokens      INTEGER NOT NULL DEFAULT 0,
    last_cost_usd           REAL    NOT NULL DEFAULT 0.0,
    last_duration_ms        REAL    NOT NULL DEFAULT 0.0,
    rate_limit_timestamps   TEXT    NOT NULL DEFAULT '[]',
    first_seen              TEXT    NOT NULL,
    last_seen               TEXT    NOT NULL
)
"""

# Adds the column to databases created before this field existed.
_MIGRATE_ADD_TIMESTAMPS = (
    "ALTER TABLE sessions ADD COLUMN rate_limit_timestamps TEXT NOT NULL DEFAULT '[]'"
)

_UPSERT = """
INSERT INTO sessions (
    session_id, provider, model, tier,
    total_requests, total_input_tokens, total_cache_read_tokens, total_output_tokens,
    cumulative_cost_usd,
    last_input_tokens, last_cache_read_tokens, last_output_tokens, last_cost_usd,
    last_duration_ms, rate_limit_timestamps, first_seen, last_seen
) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(session_id) DO UPDATE SET
    model                   = excluded.model,
    tier                    = excluded.tier,
    total_requests          = excluded.total_requests,
    total_input_tokens      = excluded.total_input_tokens,
    total_cache_read_tokens = excluded.total_cache_read_tokens,
    total_output_tokens     = excluded.total_output_tokens,
    cumulative_cost_usd     = excluded.cumulative_cost_usd,
    last_input_tokens       = excluded.last_input_tokens,
    last_cache_read_tokens  = excluded.last_cache_read_tokens,
    last_output_tokens      = excluded.last_output_tokens,
    last_cost_usd           = excluded.last_cost_usd,
    last_duration_ms        = excluded.last_duration_ms,
    rate_limit_timestamps   = excluded.rate_limit_timestamps,
    last_seen               = excluded.last_seen
"""


def _row_to_session(row: sqlite3.Row) -> SessionData:
    return SessionData(
        session_id=row["session_id"],
        provider=row["provider"],
        model=row["model"],
        tier=row["tier"],
        total_requests=row["total_requests"],
        total_input_tokens=row["total_input_tokens"],
        total_cache_read_tokens=row["total_cache_read_tokens"],
        total_output_tokens=row["total_output_tokens"],
        cumulative_cost_usd=row["cumulative_cost_usd"],
        last_input_tokens=row["last_input_tokens"],
        last_cache_read_tokens=row["last_cache_read_tokens"],
        last_output_tokens=row["last_output_tokens"],
        last_cost_usd=row["last_cost_usd"],
        last_duration_ms=row["last_duration_ms"],
        rate_limit_timestamps=json.loads(row["rate_limit_timestamps"]),
        first_seen=datetime.fromisoformat(row["first_seen"]),
        last_seen=datetime.fromisoformat(row["last_seen"]),
    )


def _session_to_row(s: SessionData) -> tuple:
    return (
        s.session_id, s.provider, s.model, s.tier,
        s.total_requests, s.total_input_tokens, s.total_cache_read_tokens, s.total_output_tokens,
        s.cumulative_cost_usd,
        s.last_input_tokens, s.last_cache_read_tokens, s.last_output_tokens, s.last_cost_usd,
        s.last_duration_ms,
        json.dumps(s.rate_limit_timestamps),
        s.first_seen.isoformat(), s.last_seen.isoformat(),
    )


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

class SessionStore:
    """
    In-memory session store with optional SQLite persistence.

    When db_path is set:
    - On init()  : creates the table, runs any migrations, loads all rows into memory.
    - On update(): writes through to SQLite via asyncio.to_thread (no blocking).

    When db_path is None: pure in-memory, data lost on restart.
    """

    def __init__(self, db_path: str | None = None) -> None:
        self._store: dict[str, SessionData] = {}
        self._lock = asyncio.Lock()
        self._db_path = db_path

    async def init(self) -> None:
        if self._db_path is None:
            logger.info("Session store: in-memory (no persistence)")
            return
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        loaded = await asyncio.to_thread(self._setup_db)
        async with self._lock:
            self._store.update(loaded)
        logger.info(
            f"Session store: SQLite at {self._db_path!r} "
            f"({len(loaded)} sessions restored)"
        )

    def _setup_db(self) -> dict[str, SessionData]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute(_CREATE_TABLE)
            # migrate existing databases that predate the rate_limit_timestamps column
            try:
                conn.execute(_MIGRATE_ADD_TIMESTAMPS)
            except sqlite3.OperationalError:
                pass  # column already exists
            conn.commit()
            rows = conn.execute("SELECT * FROM sessions").fetchall()
        return {row["session_id"]: _row_to_session(row) for row in rows}

    def _write_to_db(self, session: SessionData) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(_UPSERT, _session_to_row(session))
            conn.commit()

    async def get_or_create(
        self, session_id: str, provider: str, model: str, tier: str
    ) -> SessionData:
        async with self._lock:
            if session_id not in self._store:
                self._store[session_id] = SessionData(
                    session_id=session_id,
                    provider=provider,
                    model=model,
                    tier=tier,
                )
            return self._store[session_id]

    async def all(self) -> dict[str, SessionData]:
        async with self._lock:
            return dict(self._store)

    async def update(self, session: SessionData) -> None:
        async with self._lock:
            session.last_seen = datetime.utcnow()
            self._store[session.session_id] = session
        if self._db_path:
            await asyncio.to_thread(self._write_to_db, session)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_store: SessionStore | None = None


def init_session_store(db_path: str | None = None) -> SessionStore:
    global _store
    _store = SessionStore(db_path=db_path)
    return _store


def get_session_store() -> SessionStore:
    global _store
    if _store is None:
        _store = SessionStore()
    return _store

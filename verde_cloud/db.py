"""Persistent SQLite storage for AETHEL A/B ledger, audit events, and safe prompt cache."""

import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

DEFAULT_DB_PATH = os.environ.get(
    "AETHEL_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "aethel_ledger.db"),
)

_LOCK = threading.Lock()
_UNSAFE_CACHE_PATTERN = re.compile(
    r"\b(my|mine|me|i|today|now|current|latest|yesterday|tomorrow|\d+)\b",
    re.IGNORECASE,
)


def _resolve_db_path(db_path: Optional[str]) -> str:
    return db_path or os.environ.get("AETHEL_DB_PATH", DEFAULT_DB_PATH)


def _connect(db_path: str) -> sqlite3.Connection:
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize SQLite tables and default A/B ledger row if missing."""
    resolved = _resolve_db_path(db_path)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ab_ledger_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    total_requests INTEGER NOT NULL DEFAULT 0,
                    control_group_5pct INTEGER NOT NULL DEFAULT 0,
                    aethel_optimized_95pct INTEGER NOT NULL DEFAULT 0,
                    cumulative_watts_saved REAL NOT NULL DEFAULT 0.0,
                    cumulative_cost_saved_per_1m_usd REAL NOT NULL DEFAULT 0.0,
                    last_cohort TEXT NOT NULL DEFAULT 'AETHEL_95'
                );

                INSERT OR IGNORE INTO ab_ledger_state (id) VALUES (1);

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS prompt_cache (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                """
            )
            conn.commit()
        finally:
            conn.close()


def load_ab_ledger(db_path: Optional[str] = None) -> Dict[str, Any]:
    """Load the persisted A/B ledger state."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            row = conn.execute(
                """
                SELECT total_requests, control_group_5pct, aethel_optimized_95pct,
                       cumulative_watts_saved, cumulative_cost_saved_per_1m_usd, last_cohort
                FROM ab_ledger_state WHERE id = 1
                """
            ).fetchone()
            return dict(row)
        finally:
            conn.close()


def save_ab_ledger(ledger: Dict[str, Any], db_path: Optional[str] = None) -> None:
    """Persist updated A/B ledger counters."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute(
                """
                UPDATE ab_ledger_state
                SET total_requests = ?,
                    control_group_5pct = ?,
                    aethel_optimized_95pct = ?,
                    cumulative_watts_saved = ?,
                    cumulative_cost_saved_per_1m_usd = ?,
                    last_cohort = ?
                WHERE id = 1
                """,
                (
                    ledger["total_requests"],
                    ledger["control_group_5pct"],
                    ledger["aethel_optimized_95pct"],
                    ledger["cumulative_watts_saved"],
                    ledger["cumulative_cost_saved_per_1m_usd"],
                    ledger["last_cohort"],
                ),
            )
            conn.commit()
        finally:
            conn.close()


def record_audit_event(
    event_type: str,
    summary: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> None:
    """Append an immutable audit event to SQLite."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute(
                "INSERT INTO audit_events (event_type, summary, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (event_type, summary, json.dumps(payload), time.time()),
            )
            conn.commit()
        finally:
            conn.close()


def list_audit_events(limit: int = 25, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return recent persisted audit events newest-first."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            rows = conn.execute(
                "SELECT id, event_type, summary, payload_json, created_at FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "event_type": r["event_type"],
                    "summary": r["summary"],
                    "payload": json.loads(r["payload_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()


def is_prompt_cacheable(prompt: str) -> bool:
    """Block caching on personal, temporal, or numeric queries to avoid stale/wrong hits."""
    return not bool(_UNSAFE_CACHE_PATTERN.search(prompt or ""))


def make_cache_key(prompt: str, session_tier: Optional[str], execute_live: bool) -> str:
    normalized = " ".join((prompt or "").strip().lower().split())
    return f"{normalized}||{session_tier or 'auto'}||{int(bool(execute_live))}"


def get_cached_prompt_response(
    cache_key: str,
    ttl_seconds: float = 3600.0,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return cached routing response if present and within TTL."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            row = conn.execute(
                "SELECT response_json, created_at FROM prompt_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if not row:
                return None
            if (time.time() - row["created_at"]) > ttl_seconds:
                conn.execute("DELETE FROM prompt_cache WHERE cache_key = ?", (cache_key,))
                conn.commit()
                return None
            return json.loads(row["response_json"])
        finally:
            conn.close()


def set_cached_prompt_response(
    cache_key: str,
    response: Dict[str, Any],
    db_path: Optional[str] = None,
) -> None:
    """Persist a cacheable routing response."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO prompt_cache (cache_key, response_json, created_at) VALUES (?, ?, ?)",
                (cache_key, json.dumps(response), time.time()),
            )
            conn.commit()
        finally:
            conn.close()

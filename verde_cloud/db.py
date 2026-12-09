"""Persistent storage for AETHEL multi-tenant orgs, API keys, A/B ledger, audit events, and ZDR-safe prompt cache."""

import hashlib
import json
import os
import re
import secrets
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


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256((raw_key or "").encode("utf-8")).hexdigest()


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize SQLite tables, default tenant, and safe schema migrations."""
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

                CREATE TABLE IF NOT EXISTS orgs (
                    tenant_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    zdr_enabled INTEGER NOT NULL DEFAULT 1,
                    monthly_budget_usd REAL NOT NULL DEFAULT 1000.0,
                    created_at REAL NOT NULL
                );

                INSERT OR IGNORE INTO orgs (tenant_id, name, zdr_enabled, monthly_budget_usd, created_at)
                VALUES ('default', 'Default Workspace', 1, 5000.0, 0.0);

                CREATE TABLE IF NOT EXISTS api_keys (
                    key_hash TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    key_prefix TEXT NOT NULL,
                    label TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS ab_ledger_by_tenant (
                    tenant_id TEXT PRIMARY KEY,
                    total_requests INTEGER NOT NULL DEFAULT 0,
                    control_group_5pct INTEGER NOT NULL DEFAULT 0,
                    aethel_optimized_95pct INTEGER NOT NULL DEFAULT 0,
                    cumulative_watts_saved REAL NOT NULL DEFAULT 0.0,
                    cumulative_cost_saved_per_1m_usd REAL NOT NULL DEFAULT 0.0,
                    last_cohort TEXT NOT NULL DEFAULT 'AETHEL_95'
                );

                INSERT OR IGNORE INTO ab_ledger_by_tenant (tenant_id) VALUES ('default');

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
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
            # Safe migration if audit_events pre-existed without tenant_id
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(audit_events)").fetchall()}
            if "tenant_id" not in cols:
                conn.execute("ALTER TABLE audit_events ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
            conn.commit()
        finally:
            conn.close()


def create_org(
    name: str,
    zdr_enabled: bool = True,
    monthly_budget_usd: float = 1000.0,
    key_label: str = "primary",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a tenant organization and issue its initial hashed ak_live_ API key."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    tenant_id = f"org_{secrets.token_hex(6)}"
    raw_key = f"ak_live_{secrets.token_hex(16)}"
    key_hash = hash_api_key(raw_key)
    key_prefix = raw_key[:14]
    now = time.time()

    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute(
                "INSERT INTO orgs (tenant_id, name, zdr_enabled, monthly_budget_usd, created_at) VALUES (?, ?, ?, ?, ?)",
                (tenant_id, name.strip(), int(bool(zdr_enabled)), float(monthly_budget_usd), now),
            )
            conn.execute(
                "INSERT OR IGNORE INTO ab_ledger_by_tenant (tenant_id) VALUES (?)",
                (tenant_id,),
            )
            conn.execute(
                "INSERT INTO api_keys (key_hash, tenant_id, key_prefix, label, created_at, revoked) VALUES (?, ?, ?, ?, ?, 0)",
                (key_hash, tenant_id, key_prefix, key_label, now),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "tenant_id": tenant_id,
        "name": name.strip(),
        "zdr_enabled": bool(zdr_enabled),
        "monthly_budget_usd": float(monthly_budget_usd),
        "api_key": raw_key,
        "key_prefix": key_prefix,
        "created_at": now,
    }


def resolve_api_key(raw_key: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Look up an org from a bearer ak_live_ key; returns None if missing or revoked."""
    if not raw_key:
        return None
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    key_hash = hash_api_key(raw_key.strip())
    with _LOCK:
        conn = _connect(resolved)
        try:
            row = conn.execute(
                """
                SELECT o.tenant_id, o.name, o.zdr_enabled, o.monthly_budget_usd, k.key_prefix, k.label
                FROM api_keys k
                JOIN orgs o ON o.tenant_id = k.tenant_id
                WHERE k.key_hash = ? AND k.revoked = 0
                """,
                (key_hash,),
            ).fetchone()
            if not row:
                return None
            return {
                "tenant_id": row["tenant_id"],
                "name": row["name"],
                "zdr_enabled": bool(row["zdr_enabled"]),
                "monthly_budget_usd": float(row["monthly_budget_usd"]),
                "key_prefix": row["key_prefix"],
                "key_label": row["label"],
            }
        finally:
            conn.close()


def load_ab_ledger(db_path: Optional[str] = None, tenant_id: str = "default") -> Dict[str, Any]:
    """Load persisted A/B ledger state for a tenant (or default workspace)."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute("INSERT OR IGNORE INTO ab_ledger_by_tenant (tenant_id) VALUES (?)", (tenant_id,))
            conn.commit()
            row = conn.execute(
                """
                SELECT total_requests, control_group_5pct, aethel_optimized_95pct,
                       cumulative_watts_saved, cumulative_cost_saved_per_1m_usd, last_cohort
                FROM ab_ledger_by_tenant WHERE tenant_id = ?
                """,
                (tenant_id,),
            ).fetchone()
            return dict(row)
        finally:
            conn.close()


def save_ab_ledger(ledger: Dict[str, Any], db_path: Optional[str] = None, tenant_id: str = "default") -> None:
    """Persist updated A/B ledger counters for a tenant."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute("INSERT OR IGNORE INTO ab_ledger_by_tenant (tenant_id) VALUES (?)", (tenant_id,))
            conn.execute(
                """
                UPDATE ab_ledger_by_tenant
                SET total_requests = ?,
                    control_group_5pct = ?,
                    aethel_optimized_95pct = ?,
                    cumulative_watts_saved = ?,
                    cumulative_cost_saved_per_1m_usd = ?,
                    last_cohort = ?
                WHERE tenant_id = ?
                """,
                (
                    ledger["total_requests"],
                    ledger["control_group_5pct"],
                    ledger["aethel_optimized_95pct"],
                    ledger["cumulative_watts_saved"],
                    ledger["cumulative_cost_saved_per_1m_usd"],
                    ledger["last_cohort"],
                    tenant_id,
                ),
            )
            if tenant_id == "default":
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
    tenant_id: str = "default",
) -> None:
    """Append an immutable tenant-scoped audit event."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            conn.execute(
                "INSERT INTO audit_events (tenant_id, event_type, summary, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (tenant_id, event_type, summary, json.dumps(payload), time.time()),
            )
            conn.commit()
        finally:
            conn.close()


def list_audit_events(
    limit: int = 25,
    db_path: Optional[str] = None,
    tenant_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return recent persisted audit events newest-first (optionally filtered by tenant_id)."""
    resolved = _resolve_db_path(db_path)
    init_db(resolved)
    with _LOCK:
        conn = _connect(resolved)
        try:
            if tenant_id:
                rows = conn.execute(
                    "SELECT id, tenant_id, event_type, summary, payload_json, created_at FROM audit_events WHERE tenant_id = ? ORDER BY id DESC LIMIT ?",
                    (tenant_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, tenant_id, event_type, summary, payload_json, created_at FROM audit_events ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "tenant_id": r["tenant_id"],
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


def make_cache_key(
    prompt: str,
    session_tier: Optional[str],
    execute_live: bool,
    tenant_id: str = "default",
    zdr: bool = True,
) -> str:
    """Create a tenant-isolated cache key; hashes prompt via SHA-256 when ZDR is enabled."""
    normalized = " ".join((prompt or "").strip().lower().split())
    prompt_part = hashlib.sha256(normalized.encode("utf-8")).hexdigest() if zdr else normalized
    return f"{tenant_id}||{prompt_part}||{session_tier or 'auto'}||{int(bool(execute_live))}"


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

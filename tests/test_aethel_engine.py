"""Automated verification tests for AETHEL backend APIs, SQLite persistence, cache safety, and rate limiting."""

import os
from fastapi.testclient import TestClient


def _make_client(tmp_path, monkeypatch, rate_limit: int = 120):
    db_file = str(tmp_path / "test_ledger.db")
    monkeypatch.setenv("AETHEL_DB_PATH", db_file)

    from verde_cloud import db
    from verde_cloud import server

    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_file)
    db.init_db(db_file)
    server.ab_ledger.clear()
    server.ab_ledger.update(db.load_ab_ledger(db_file))
    server._RATE_BUCKETS.clear()
    monkeypatch.setattr(server, "RATE_LIMIT_PER_MIN", rate_limit)
    return TestClient(server.app), db, db_file


def test_spatial_dispatch_geofence_blocks_eu_violation(tmp_path, monkeypatch):
    client, _, _ = _make_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/engine/spatial-dispatch",
        json={
            "workload_kwh": 120,
            "payload_gb": 15,
            "source_region": "ap-south-1",
            "target_region": "us-west-2",
            "is_flexible_batch": True,
            "compliance_boundary": "EU_GDPR_ONLY",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["dispatch_verdict"]["decision"] == "BLOCKED_BY_DATA_RESIDENCY_GEOFENCE"


def test_fleet_optimize_guardrails_and_savings(tmp_path, monkeypatch):
    client, _, _ = _make_client(tmp_path, monkeypatch)

    # Live chat enforces hybrid Spot (-35%) and active speculative decoding when alpha >= 50
    live_resp = client.post(
        "/api/engine/fleet-optimize",
        json={
            "gpu_id": "g5.12xlarge",
            "workload_id": "live_chat",
            "idle_hours_per_day": 10,
            "enable_auto_sleep": True,
            "enable_spot_arb": True,
            "enable_speculative": True,
            "spec_acceptance_rate": 76,
        },
    )
    assert live_resp.status_code == 200
    live = live_resp.json()
    assert live["spot_discount_pct"] == 35
    assert live["speculative_active"] is True
    assert live["optimized_monthly_bill_usd"] < live["baseline_monthly_bill_usd"]
    assert live["optimized_daily_kwh"] < live["baseline_daily_kwh"]

    # Batch RAG unlocks full Spot (-70%), and alpha < 50 auto-bypasses speculative decoding
    batch_resp = client.post(
        "/api/engine/fleet-optimize",
        json={
            "gpu_id": "g5.12xlarge",
            "workload_id": "batch_rag",
            "idle_hours_per_day": 10,
            "enable_auto_sleep": True,
            "enable_spot_arb": True,
            "enable_speculative": True,
            "spec_acceptance_rate": 42,
        },
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["spot_discount_pct"] == 70
    assert batch["speculative_active"] is False
    assert batch["speculative_speedup"] == 1.0

    # Unsupported GPU returns 400
    bad_resp = client.post("/api/engine/fleet-optimize", json={"gpu_id": "unknown_gpu"})
    assert bad_resp.status_code == 400


def test_persistent_sqlite_ledger_and_safe_prompt_cache(tmp_path, monkeypatch):
    client, db, db_file = _make_client(tmp_path, monkeypatch)

    # First call for a safe cacheable prompt -> miss + persisted to SQLite
    r1 = client.post(
        "/api/engine/route-workload",
        json={"prompt": "Classify whether this support ticket is billing or outage."},
    )
    assert r1.status_code == 200
    assert r1.json()["cache_hit"] is False
    assert db.load_ab_ledger(db_file)["total_requests"] == 1

    # Second identical safe prompt -> instant cache hit
    r2 = client.post(
        "/api/engine/route-workload",
        json={"prompt": "Classify whether this support ticket is billing or outage."},
    )
    assert r2.status_code == 200
    assert r2.json()["cache_hit"] is True

    # Unsafe personal/numeric/temporal prompt must bypass cache both times
    unsafe_prompt = "Check my lab report from today with value 120"
    u1 = client.post("/api/engine/route-workload", json={"prompt": unsafe_prompt})
    u2 = client.post("/api/engine/route-workload", json={"prompt": unsafe_prompt})
    assert u1.json()["cache_hit"] is False
    assert u2.json()["cache_hit"] is False

    # Audit events were persisted
    history = client.get("/api/audit/history?limit=10")
    assert history.status_code == 200
    assert len(history.json()["events"]) >= 3


def test_rate_limiter_enforces_429(tmp_path, monkeypatch):
    client, _, _ = _make_client(tmp_path, monkeypatch, rate_limit=2)
    assert client.get("/api/audit/history").status_code == 200
    assert client.get("/api/audit/history").status_code == 200
    blocked = client.get("/api/audit/history")
    assert blocked.status_code == 429
    assert os.path.exists(str(tmp_path / "test_ledger.db"))

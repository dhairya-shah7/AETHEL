"""Automated tests for AETHEL v3 enterprise features: /v1/chat/completions, fail-open, ZDR, multi-tenancy, and Gain-Share."""

from fastapi.testclient import TestClient


def _setup_test_client(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_v3.db")
    monkeypatch.setenv("AETHEL_DB_PATH", db_file)

    from verde_cloud import db
    from verde_cloud import server

    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_file)
    db.init_db(db_file)
    server.ab_ledger.clear()
    server.ab_ledger.update(db.load_ab_ledger(db_file))
    server._RATE_BUCKETS.clear()
    monkeypatch.setattr(server, "RATE_LIMIT_PER_MIN", 120)
    return TestClient(server.app), db, server


def test_multitenant_orgs_api_keys_and_isolation(tmp_path, monkeypatch):
    client, _, _ = _setup_test_client(tmp_path, monkeypatch)

    org_a = client.post("/api/orgs", json={"name": "Acme Health", "zdr_enabled": True, "monthly_budget_usd": 2500}).json()
    org_b = client.post("/api/orgs", json={"name": "Beta FinOps", "zdr_enabled": False, "monthly_budget_usd": 5000}).json()

    assert org_a["api_key"].startswith("ak_live_")
    assert org_a["tenant_id"] != org_b["tenant_id"]

    # Invalid key rejected with 401
    bad = client.get("/api/orgs/me", headers={"Authorization": "Bearer ak_live_invalidkey123"})
    assert bad.status_code == 401

    # Org A sends a gateway request; Org B's ledger must remain 0
    gw = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {org_a['api_key']}"},
        json={"model": "aethel-auto", "messages": [{"role": "user", "content": "Say hello"}]},
    )
    assert gw.status_code == 200
    assert gw.json()["aethel_meta"]["tenant_id"] == org_a["tenant_id"]

    me_a = client.get("/api/orgs/me", headers={"Authorization": f"Bearer {org_a['api_key']}"}).json()
    me_b = client.get("/api/orgs/me", headers={"Authorization": f"Bearer {org_b['api_key']}"}).json()
    assert me_a["ab_ledger"]["total_requests"] == 1
    assert me_b["ab_ledger"]["total_requests"] == 0

    # Audit history for Org B must not leak Org A events
    hist_b = client.get("/api/audit/history", headers={"Authorization": f"Bearer {org_b['api_key']}"}).json()
    assert len(hist_b["events"]) == 0


def test_v1_gateway_openai_schema_zdr_and_fail_open(tmp_path, monkeypatch):
    client, db, server = _setup_test_client(tmp_path, monkeypatch)

    # ZDR cache key never contains raw prompt text
    raw_secret = "sensitive patient triage prompt"
    zdr_key = db.make_cache_key(raw_secret, None, True, tenant_id="default", zdr=True)
    assert raw_secret not in zdr_key

    # Normal /v1/chat/completions response matches OpenAI schema
    res = client.post(
        "/v1/chat/completions",
        json={"model": "aethel-auto", "messages": [{"role": "user", "content": "Classify billing or outage"}]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["object"] == "chat.completion"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert body["aethel_meta"]["routed_tier"] == "small_8b"
    assert body["aethel_meta"]["fail_open_triggered"] is False

    # Fail-open: even if SemanticModelRouter crashes, /v1/chat/completions still returns 200
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated router failure")

    monkeypatch.setattr(server.SemanticModelRouter, "analyze_prompt_complexity", staticmethod(_boom))
    fail_open = client.post(
        "/v1/chat/completions",
        json={"model": "aethel-auto", "messages": [{"role": "user", "content": "Hello"}]},
    )
    assert fail_open.status_code == 200
    assert fail_open.json()["aethel_meta"]["fail_open_triggered"] is True
    assert fail_open.json()["aethel_meta"]["routed_tier"] == "large_70b"


def test_v1_gateway_sse_streaming(tmp_path, monkeypatch):
    client, _, _ = _setup_test_client(tmp_path, monkeypatch)
    stream_resp = client.post(
        "/v1/chat/completions",
        json={
            "model": "aethel-auto",
            "stream": True,
            "messages": [{"role": "user", "content": "Classify billing"}],
        },
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers.get("content-type", "")
    body = stream_resp.text
    assert "chat.completion.chunk" in body
    assert "data: [DONE]" in body


def test_gainshare_aws_reconcile_and_validation(tmp_path, monkeypatch):
    client, _, _ = _setup_test_client(tmp_path, monkeypatch)
    org = client.post("/api/orgs", json={"name": "Gamma AI"}).json()
    headers = {"Authorization": f"Bearer {org['api_key']}"}

    # Invalid IAM Role ARN must be rejected with 400
    bad_arn = client.post(
        "/api/gainshare/reconcile",
        headers=headers,
        json={"actual_bill_usd": 1000.0, "iam_role_arn": "not-an-arn"},
    )
    assert bad_arn.status_code == 400

    # Valid reconciliation after routing a trivial request
    client.post(
        "/v1/chat/completions",
        headers=headers,
        json={"model": "aethel-auto", "messages": [{"role": "user", "content": "Yes or no?"}]},
    )
    rec = client.post(
        "/api/gainshare/reconcile",
        headers=headers,
        json={
            "actual_bill_usd": 1000.0,
            "iam_role_arn": "arn:aws:iam::123456789012:role/AethelReadOnlyBilling",
            "commission_rate": 0.20,
        },
    )
    assert rec.status_code == 200
    stmt = rec.json()
    assert stmt["methodology"] == "AB_LEDGER_EMPIRICAL_COHORT"
    assert stmt["baseline_inferred_usd"] > stmt["actual_bill_usd"]
    assert stmt["verified_savings_usd"] > 0
    assert stmt["aethel_gainshare_fee_usd"] == round(stmt["verified_savings_usd"] * 0.20, 2)

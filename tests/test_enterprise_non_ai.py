from fastapi.testclient import TestClient

from verde_cloud.server import app
from verde_cloud.gainshare.cost_engine import VerdeGainShareEngine
from verde_cloud.gainshare.aws_billing import reconcile_gainshare_statement
from verde_cloud.gainshare.storage_auditor import StorageAuditor
from verde_cloud.thermal.enterprise_optimizer import IdleSleepManager, RightSizingEngine
from verde_cloud.action.pr_commenter import analyze_iac_cost_diff, generate_finops_pr_comment


client = TestClient(app)


def test_non_ai_gainshare_calculator():
    engine = VerdeGainShareEngine(commission_rate=0.20)
    res = engine.calculate_non_ai_savings(
        workload_name="SaaS Core",
        cloud_provider="aws",
        baseline_instance="c5.4xlarge",
        rightsized_instance="c5.xlarge",
        prod_instances_count=5,
        non_prod_instances_count=4,
        non_prod_hours_slept_per_month=400.0,
        unattached_storage_gb=1000.0,
        cross_az_egress_gb_saved=2000.0,
    )
    assert res["mode"] == "non_ai"
    assert res["rightsizing_savings_usd"] > 0
    assert res["auto_sleep_savings_usd"] > 0
    assert res["storage_archive_savings_usd"] > 0
    assert res["gross_savings_monthly_usd"] > res["verde_gainshare_fee_20pct_usd"]


def test_aws_billing_non_ai_reconcile():
    res = reconcile_gainshare_statement(
        tenant_id="acme-saas",
        actual_bill_usd=7000.0,
        ab_ledger={},
        mode="non_ai",
        non_ai_verified_savings_usd=3000.0,
    )
    assert res["mode"] == "non_ai"
    assert res["baseline_inferred_usd"] == 10000.0
    assert res["verified_savings_usd"] == 3000.0
    assert res["aethel_gainshare_fee_usd"] == 600.0
    assert res["client_net_savings_usd"] == 2400.0


def test_storage_auditor_snapshot_before_delete_and_protections():
    auditor = StorageAuditor(cooling_off_days=14, snapshot_retention_days=45)
    protected = auditor.archive_with_snapshot("vol-0c33e1a99f2203")
    assert protected["success"] is False

    cooling = auditor.archive_with_snapshot("vol-0d44a8b12c3304")
    assert cooling["success"] is False

    archived = auditor.archive_with_snapshot("vol-0a91f3e21b8c01")
    assert archived["success"] is True
    assert archived["snapshot_id"].startswith("snap-aethel-")
    assert archived["volume"]["status"] == "ARCHIVED_TO_SNAPSHOT"


def test_idle_sleep_and_rightsizing_engine():
    mgr = IdleSleepManager(default_idle_timeout_min=45)
    wake = mgr.record_activity("staging-checkout-api", user_id="dev1@acme.io")
    assert wake["success"] is True
    assert wake["woke_on_demand"] is True
    assert wake["environment"]["status"] == "AWAKE"

    pin = mgr.keep_awake("qa-portal-preview", hours=2.0)
    assert pin["success"] is True
    assert pin["environment"]["status"] == "AWAKE"

    rs = RightSizingEngine.analyze_workload(
        service_name="orders-api",
        cloud_provider="aws",
        instance_type="c5.4xlarge",
        node_count=4,
        cpu_p95_pct=14.0,
        ram_p95_pct=18.0,
        db_conn_pct=20.0,
    )
    assert rs["status"] == "DOWNSIZE_RECOMMENDED"
    assert rs["recommended_instance"] == "c5.xlarge"
    assert rs["monthly_savings_usd"] > 0

    up = RightSizingEngine.analyze_workload(
        service_name="busy-api",
        cloud_provider="aws",
        instance_type="c5.xlarge",
        node_count=2,
        cpu_p95_pct=84.0,
        ram_p95_pct=70.0,
        db_conn_pct=50.0,
    )
    assert up["status"] == "UPSIZE_RECOMMENDED"
    assert up["recommended_instance"] == "c5.4xlarge"
    assert up["monthly_savings_usd"] == 0.0


def test_pr_cost_guardrail_diff():
    base = 'resource "aws_instance" "web" { instance_type = "c5.xlarge" }'
    pr = '''
    resource "aws_instance" "web" { instance_type = "c5.4xlarge" }
    volume_type = "gp2"
    replicas: 20
    multi_az = true
    Environment = "staging"
    resource "aws_nat_gateway" "gw" {}
    resource "aws_s3_bucket" "logs" {}
    '''
    diff = analyze_iac_cost_diff(base, pr)
    assert diff["delta_monthly_usd"] > 0
    assert len(diff["warnings"]) == 7
    md = generate_finops_pr_comment(base, pr, pr_number=99)
    assert "AETHEL Shift-Left FinOps" in md


def test_enterprise_api_endpoints():
    overview = client.get("/api/enterprise/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["mode"] == "enterprise_non_ai"
    assert body["total_monthly_opportunity_usd"] > 0

    gainshare = client.post("/api/gainshare/non-ai", json={"prod_instances_count": 4, "non_prod_instances_count": 2})
    assert gainshare.status_code == 200
    assert gainshare.json()["gross_savings_monthly_usd"] > 0

    pricing = client.get("/api/gainshare/pricing")
    assert pricing.status_code == 200
    assert "aws" in pricing.json()["compute_catalog"]

    reg = client.post(
        "/api/enterprise/idle/register",
        json={"env_id": "custom-qa-env", "cloud": "aws", "instance_type": "c5.xlarge", "instances_count": 2, "idle_timeout_min": 15},
    )
    assert reg.status_code == 200 and reg.json()["success"] is True

    act = client.post("/api/enterprise/idle/activity", json={"env_id": "custom-qa-env", "user_id": "dev@company.com"})
    assert act.status_code == 200 and act.json()["environment"]["status"] == "AWAKE"

    rel = client.post("/api/enterprise/idle/release", json={"env_id": "custom-qa-env", "user_id": "dev@company.com"})
    assert rel.status_code == 200 and len(rel.json()["environment"]["active_users"]) == 0

    tick = client.post("/api/enterprise/idle/tick?advance_minutes=20")
    assert tick.status_code == 200 and "custom-qa-env" in tick.json()["newly_slept"]

    rs = client.post(
        "/api/enterprise/rightsize/analyze",
        json={"service_name": "custom-billing", "cloud_provider": "aws", "instance_type": "c5.4xlarge", "node_count": 3, "cpu_p95_pct": 12.0, "ram_p95_pct": 18.0, "db_conn_pct": 15.0},
    )
    assert rs.status_code == 200 and rs.json()["recommended_instance"] == "c5.xlarge"

    scan = client.post(
        "/api/enterprise/storage/scan",
        json={"volumes": [{"volume_id": "vol-dyn-1", "name": "dyn-disk", "size_gb": 400, "volume_type": "gp2", "unattached_days": 25, "tags": {"Owner": "ops"}}]},
    )
    assert scan.status_code == 200 and scan.json()["eligible_monthly_savings_usd"] > 0

    pr = client.post(
        "/api/enterprise/pr-audit",
        json={"baseline_text": 'instance_type = "c5.xlarge"', "pr_text": 'instance_type = "c5.4xlarge"'},
    )
    assert pr.status_code == 200 and pr.json()["diff"]["delta_monthly_usd"] > 0

"""Read-only AWS Cost Explorer / CUR Gain-Share reconciliation connector."""

import re
import time
from typing import Any, Dict, Optional

_IAM_ROLE_RE = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@\-/]+$")


def validate_iam_role_arn(role_arn: str) -> bool:
    """Validate AWS Cross-Account Read-Only IAM Role ARN format."""
    return bool(_IAM_ROLE_RE.match((role_arn or "").strip()))


def fetch_aws_cost_explorer_spend(
    role_arn: str,
    start_date: str,
    end_date: str,
    external_id: Optional[str] = None,
) -> float:
    """Assume client's Read-Only IAM Role and query AWS Cost Explorer monthly GPU/compute spend."""
    if not validate_iam_role_arn(role_arn):
        raise ValueError("Invalid AWS IAM Role ARN format.")

    try:
        import boto3  # type: ignore
    except ImportError as exc:
        raise RuntimeError("boto3 is not installed; install boto3 for live AWS Cost Explorer queries.") from exc

    sts = boto3.client("sts")
    assume_kwargs: Dict[str, Any] = {
        "RoleArn": role_arn.strip(),
        "RoleSessionName": "AethelReadOnlyBillingReconcile",
    }
    if external_id:
        assume_kwargs["ExternalId"] = external_id

    creds = sts.assume_role(**assume_kwargs)["Credentials"]
    ce = boto3.client(
        "ce",
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )
    resp = ce.get_cost_and_usage(
        TimePeriod={"Start": start_date, "End": end_date},
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
    )
    results = resp.get("ResultsByTime", [])
    total = 0.0
    for item in results:
        amount = item.get("Total", {}).get("UnblendedCost", {}).get("Amount", "0")
        total += float(amount)
    return round(total, 2)


def reconcile_gainshare_statement(
    tenant_id: str,
    actual_bill_usd: float,
    ab_ledger: Dict[str, Any],
    commission_rate: float = 0.20,
    estimated_reduction_pct: float = 35.0,
    billing_source: str = "CLIENT_BILL_INPUT",
    mode: str = "ai",
    non_ai_verified_savings_usd: float = 0.0,
) -> Dict[str, Any]:
    """
    Reconcile actual monthly cloud/API bill against AETHEL's counterfactual baseline
    (derived from A/B ledger unit savings in AI mode, or verified infrastructure
    savings in Non-AI mode) to produce an auditable Gain-Share invoice breakdown.
    """
    if actual_bill_usd < 0:
        raise ValueError("actual_bill_usd must be non-negative.")

    total_reqs = max(0, int(ab_ledger.get("total_requests", 0)))
    opt_reqs = max(0, int(ab_ledger.get("aethel_optimized_95pct", 0)))
    cost_saved_per_1m = float(ab_ledger.get("cumulative_cost_saved_per_1m_usd", 0.0))

    if mode == "non_ai":
        verified_savings_usd = round(max(0.0, non_ai_verified_savings_usd), 2)
        baseline_inferred_usd = round(actual_bill_usd + verified_savings_usd, 2)
        effective_reduction_pct = round(
            (verified_savings_usd / max(0.01, baseline_inferred_usd)) * 100.0, 1
        )
        methodology = "NON_AI_INFRA_AUTOSLEEP_RIGHTSIZE_ARCHIVE"
    else:
        if opt_reqs > 0 and cost_saved_per_1m > 0:
            avg_saved_per_1m = cost_saved_per_1m / opt_reqs
            # Baseline 70B rate card ($1.80/1M) -> derived empirical reduction fraction
            empirical_pct = min(85.0, max(5.0, (avg_saved_per_1m / 1.80) * 100.0))
            effective_reduction_pct = round(empirical_pct, 1)
            methodology = "AB_LEDGER_EMPIRICAL_COHORT"
        else:
            effective_reduction_pct = round(min(85.0, max(5.0, estimated_reduction_pct)), 1)
            methodology = "BASELINE_BENCHMARK_FACTOR"

        kept_fraction = max(0.05, 1.0 - (effective_reduction_pct / 100.0))
        baseline_inferred_usd = round(actual_bill_usd / kept_fraction, 2)
        verified_savings_usd = round(max(0.0, baseline_inferred_usd - actual_bill_usd), 2)

    aethel_fee_usd = round(verified_savings_usd * commission_rate, 2)
    client_net_savings_usd = round(verified_savings_usd - aethel_fee_usd, 2)

    return {
        "success": True,
        "mode": mode,
        "tenant_id": tenant_id,
        "billing_source": billing_source,
        "methodology": methodology,
        "ab_requests_observed": total_reqs,
        "effective_reduction_pct": effective_reduction_pct,
        "baseline_inferred_usd": baseline_inferred_usd,
        "actual_bill_usd": round(actual_bill_usd, 2),
        "verified_savings_usd": verified_savings_usd,
        "commission_rate": commission_rate,
        "aethel_gainshare_fee_usd": aethel_fee_usd,
        "client_net_savings_usd": client_net_savings_usd,
        "generated_at": time.time(),
    }

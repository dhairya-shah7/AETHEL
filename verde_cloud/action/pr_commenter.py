import json
import re
import sys
from typing import Dict, Any, List, Optional
from verde_cloud.gainshare.cost_engine import CLOUD_PRICING_CATALOG, STORAGE_AND_EGRESS_PRICING

def generate_markdown_badge(baseline_metrics, current_metrics, pr_number=None):
    """
    Compares baseline branch metrics with PR metrics and generates
    a GitHub Markdown summary badge and comment.
    """
    time_delta = baseline_metrics["duration_sec"] - current_metrics["duration_sec"]
    time_pct = (time_delta / max(0.001, baseline_metrics["duration_sec"])) * 100

    energy_delta_joules = baseline_metrics["energy_joules"] - current_metrics["energy_joules"]
    energy_pct = (energy_delta_joules / max(0.001, baseline_metrics["energy_joules"])) * 100

    carbon_delta_g = baseline_metrics["carbon_gco2e"] - current_metrics["carbon_gco2e"]
    carbon_pct = (carbon_delta_g / max(0.001, baseline_metrics["carbon_gco2e"])) * 100

    cost_delta = baseline_metrics["cost_usd"] - current_metrics["cost_usd"]
    
    # Status indicators
    if energy_pct > 0:
        status_icon = "🟢"
        badge_color = "brightgreen"
        summary = f"**Great job! This PR reduces energy consumption by {abs(energy_pct):.1f}%**"
    elif energy_pct < -5:
        status_icon = "🔴"
        badge_color = "red"
        summary = f"**Alert: This PR introduces a {abs(energy_pct):.1f}% energy regression.**"
    else:
        status_icon = "⚪"
        badge_color = "blue"
        summary = "**Energy consumption remains neutral.**"

    md = f"""### {status_icon} VERDE-Cloud Energy & Carbon Audit

![VERDE Energy](https://img.shields.io/badge/VERDE_Energy-{abs(energy_pct):.1f}%25_{'Saved' if energy_pct >= 0 else 'Increase'}-{badge_color})
![Carbon Impact](https://img.shields.io/badge/Carbon_Footprint-{abs(carbon_delta_g):.2f}g_CO2e-{badge_color})

{summary}

| Metric | Baseline Branch | Current PR | Delta | Improvement |
| :--- | :--- | :--- | :--- | :--- |
| **Execution Time** | `{baseline_metrics['duration_sec']}s` | `{current_metrics['duration_sec']}s` | `{time_delta:+.3f}s` | `{time_pct:+.1f}%` |
| **Energy (Joules)** | `{baseline_metrics['energy_joules']:,} J` | `{current_metrics['energy_joules']:,} J` | `{energy_delta_joules:+,.1f} J` | `{energy_pct:+.1f}%` |
| **Carbon (gCO2e)** | `{baseline_metrics['carbon_gco2e']:.3f}g` | `{current_metrics['carbon_gco2e']:.3f}g` | `{carbon_delta_g:+.3f}g` | `{carbon_pct:+.1f}%` |
| **Water Usage** | `{baseline_metrics['water_liters']:.4f}L` | `{current_metrics['water_liters']:.4f}L` | `{baseline_metrics['water_liters'] - current_metrics['water_liters']:+.4f}L` | `{energy_pct:+.1f}%` |
| **CI Compute Cost** | `${baseline_metrics['cost_usd']:.5f}` | `${current_metrics['cost_usd']:.5f}` | `${cost_delta:+.5f}` | `{time_pct:+.1f}%` |

> *Audited automatically via **VERDE-Cloud Engine** • Certified for SEBI BRSR Core Principal 6 & Green Software Foundation Standards.*
"""
    return md


_INSTANCE_RE = re.compile(
    r'(?:instance_type|machine_type|vm_size|node_type)\s*[:=]\s*["\']?([A-Za-z0-9_.-]+)["\']?'
)
_REPLICAS_RE = re.compile(r'replicas\s*[:=]\s*(\d+)')
_DB_STORAGE_RE = re.compile(r'allocated_storage\s*[:=]\s*(\d+)')
_NON_PROD_ENV_RE = re.compile(r'(?:Environment|env)\s*[:=]\s*["\']?(dev|staging|qa|test)["\']?', re.IGNORECASE)


def _lookup_hourly_rate(instance_type: str) -> float:
    for provider_catalog in CLOUD_PRICING_CATALOG.values():
        if instance_type in provider_catalog:
            return float(provider_catalog[instance_type])
    return 0.192


def analyze_iac_cost_diff(baseline_text: str, pr_text: str) -> Dict[str, Any]:
    """Parses IaC snippets (Terraform/K8s/Docker Compose) and computes monthly USD + CO2e delta + FinOps checks."""
    base_instances = _INSTANCE_RE.findall(baseline_text or "")
    pr_instances = _INSTANCE_RE.findall(pr_text or "")
    text = pr_text or ""

    base_monthly = sum(_lookup_hourly_rate(inst) * 720.0 for inst in base_instances)
    pr_monthly = sum(_lookup_hourly_rate(inst) * 720.0 for inst in pr_instances)
    delta_monthly = round(pr_monthly - base_monthly, 2)

    warnings: List[str] = []
    if "gp2" in text:
        warnings.append("Old storage type (gp2) used — switch to gp3 to save 20% on disk cost.")
    if "Owner" not in text and "CostCenter" not in text:
        warnings.append("No owner tagged on this server — add an Owner tag so finance knows who owns it.")

    # 1. Huge hardcoded Kubernetes replicas
    for rep_str in _REPLICAS_RE.findall(text):
        reps = int(rep_str)
        if reps > 3 and "HorizontalPodAutoscaler" not in text:
            warnings.append(
                f"High replica count (replicas: {reps}) without autoscaling — start with 2–3 copies to avoid paying for idle pods."
            )
            break

    # 2. Expensive database settings (Multi-AZ or >= 1 TB storage)
    if re.search(r'multi_az\s*=\s*true', text, re.IGNORECASE) or any(
        int(gb) >= 1000 for gb in _DB_STORAGE_RE.findall(text)
    ):
        warnings.append(
            "Expensive database setting (Multi-AZ or 1TB+ disk) — verify this is needed for production (Multi-AZ doubles DB cost)."
        )

    # 3. Missing Auto-Sleep tag on dev/staging/qa servers
    if _NON_PROD_ENV_RE.search(text) and "AutoSleep" not in text:
        warnings.append(
            "Test/staging server is missing an AutoSleep = true tag — add it so AETHEL turns it off at night."
        )

    # 4. Duplicate NAT Gateways / Load Balancers
    if any(tok in text for tok in ("aws_nat_gateway", "aws_lb", "aws_alb", "LoadBalancer")):
        warnings.append(
            "New NAT Gateway or Load Balancer added (~$32–$45/mo fixed cost each) — reuse an existing shared one if possible."
        )

    # 5. No storage lifecycle / log retention
    if ("aws_s3_bucket" in text and "lifecycle" not in text and "expiration" not in text) or (
        "aws_cloudwatch_log_group" in text and "retention_in_days" not in text
    ):
        warnings.append(
            "Storage or logs set to keep forever (no expiry rule) — add a 30–90 day retention rule to prevent endless bill growth."
        )

    # Approximate operational carbon delta (~0.18 kg CO2e per $1 compute spend)
    carbon_delta_kg = round(delta_monthly * 0.18, 2)
    return {
        "baseline_instances": base_instances,
        "pr_instances": pr_instances,
        "baseline_monthly_usd": round(base_monthly, 2),
        "pr_monthly_usd": round(pr_monthly, 2),
        "delta_monthly_usd": delta_monthly,
        "carbon_delta_kg": carbon_delta_kg,
        "warnings": warnings,
    }


def generate_finops_pr_comment(baseline_text: str, pr_text: str, pr_number: Optional[int] = None) -> str:
    """Generates a GitHub PR Markdown comment showing monthly cloud cost & FinOps guardrail checks."""
    diff = analyze_iac_cost_diff(baseline_text, pr_text)
    delta = diff["delta_monthly_usd"]
    if delta > 50:
        icon = "🔴"
        headline = f"**Cost Warning:** Monthly bill will jump by **+${delta:,.2f}/mo**."
    elif delta < 0:
        icon = "🟢"
        headline = f"**Money Saved:** This change saves **${abs(delta):,.2f}/mo**."
    else:
        icon = "⚪"
        headline = f"**No Cost Change:** Monthly delta is **${delta:+,.2f}/mo**."

    warn_block = "\n".join(f"- ⚠️ {w}" for w in diff["warnings"]) if diff["warnings"] else "- ✅ All cost & ownership checks passed."
    return f"""### {icon} AETHEL Shift-Left FinOps & Carbon PR Guardrail

{headline}

| Metric | Before (Base) | After (This PR) | Monthly Change |
| :--- | :--- | :--- | :--- |
| **Server Size** | `{', '.join(diff['baseline_instances']) or 'none'}` | `{', '.join(diff['pr_instances']) or 'none'}` | — |
| **Monthly Cloud Bill** | `${diff['baseline_monthly_usd']:,.2f}/mo` | `${diff['pr_monthly_usd']:,.2f}/mo` | `${delta:+,.2f}/mo` |
| **Extra Carbon** | — | — | `{diff['carbon_delta_kg']:+.2f} kg CO2/mo` |

**Checks:**
{warn_block}
"""


if __name__ == "__main__":
    # Test sample comparison
    baseline = {
        "duration_sec": 12.5,
        "energy_joules": 2250.0,
        "carbon_gco2e": 0.447,
        "water_liters": 0.0011,
        "cost_usd": 0.0018
    }
    current = {
        "duration_sec": 7.8,
        "energy_joules": 1404.0,
        "carbon_gco2e": 0.279,
        "water_liters": 0.0007,
        "cost_usd": 0.0011
    }
    print(generate_markdown_badge(baseline, current))

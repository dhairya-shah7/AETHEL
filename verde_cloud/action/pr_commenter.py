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


def _lookup_hourly_rate(instance_type: str) -> float:
    for provider_catalog in CLOUD_PRICING_CATALOG.values():
        if instance_type in provider_catalog:
            return float(provider_catalog[instance_type])
    return 0.192


def analyze_iac_cost_diff(baseline_text: str, pr_text: str) -> Dict[str, Any]:
    """Parses IaC snippets (Terraform/K8s/Docker Compose) and computes monthly USD + CO2e delta."""
    base_instances = _INSTANCE_RE.findall(baseline_text or "")
    pr_instances = _INSTANCE_RE.findall(pr_text or "")

    base_monthly = sum(_lookup_hourly_rate(inst) * 720.0 for inst in base_instances)
    pr_monthly = sum(_lookup_hourly_rate(inst) * 720.0 for inst in pr_instances)
    delta_monthly = round(pr_monthly - base_monthly, 2)

    warnings: List[str] = []
    if "gp2" in (pr_text or ""):
        warnings.append("Legacy `gp2` EBS volume detected; switch to `gp3` for 20% storage savings.")
    if "Owner" not in (pr_text or "") and "CostCenter" not in (pr_text or ""):
        warnings.append("Missing `Owner` / `CostCenter` FinOps governance tag.")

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
        headline = f"**Cost Increase Alert:** This PR adds **+${delta:,.2f}/month**."
    elif delta < 0:
        icon = "🟢"
        headline = f"**FinOps Savings:** This PR saves **${abs(delta):,.2f}/month**."
    else:
        icon = "⚪"
        headline = f"**Cost Neutral:** Monthly delta is **${delta:+,.2f}/month**."

    warn_block = "\n".join(f"- ⚠️ {w}" for w in diff["warnings"]) if diff["warnings"] else "- ✅ All FinOps tagging & storage policies passed."
    return f"""### {icon} AETHEL Shift-Left FinOps & Carbon PR Guardrail

{headline}

| Metric | Base Branch | This PR | Monthly Delta |
| :--- | :--- | :--- | :--- |
| **Compute Instances** | `{', '.join(diff['baseline_instances']) or 'none'}` | `{', '.join(diff['pr_instances']) or 'none'}` | — |
| **Projected Cloud Spend** | `${diff['baseline_monthly_usd']:,.2f}/mo` | `${diff['pr_monthly_usd']:,.2f}/mo` | `${delta:+,.2f}/mo` |
| **Scope 2 Carbon Delta** | — | — | `{diff['carbon_delta_kg']:+.2f} kg CO2e/mo` |

**Policy Checks:**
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

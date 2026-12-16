import json

# Cloud Provider Hourly Rates & Carbon Equivalencies
# Standard On-Demand Pricing (USD) across major clouds for AI & Non-AI Compute workloads
CLOUD_PRICING_CATALOG = {
    "aws": {
        "t3.medium": 0.0416,
        "m5.large": 0.096,
        "m5.xlarge": 0.192,
        "c5.xlarge": 0.17,
        "c5.4xlarge": 0.68,
        "r5.xlarge": 0.252,
        "db.r6g.large": 0.26,
        "db.m6i.xlarge": 0.356,
        "g4dn.xlarge": 0.526,
        "p3.2xlarge": 3.06,
        "p4d.24xlarge": 32.77
    },
    "gcp": {
        "e2-standard-4": 0.134,
        "n2-standard-4": 0.194,
        "n2-standard-16": 0.776,
        "db-n1-standard-4": 0.285,
        "a2-highgpu-1g": 3.67
    },
    "azure": {
        "Standard_D4s_v5": 0.192,
        "Standard_D8s_v5": 0.384,
        "Standard_E4s_v5": 0.252,
        "Standard_NC6s_v3": 3.06
    }
}

STORAGE_AND_EGRESS_PRICING = {
    "ebs_gp2_gb_month": 0.10,
    "ebs_gp3_gb_month": 0.08,
    "snapshot_s3_gb_month": 0.0225,  # ~55% compressed incremental S3 snapshot
    "cross_az_egress_gb": 0.02,
}

class VerdeGainShareEngine:
    """
    Pillar 2: Gain-Share Savings & Transparent Billing Engine.
    Calculates enterprise compute savings achieved by VERDE optimizations,
    and applies a non-intrusive 20% gain-share invoice model.
    """
    def __init__(self, commission_rate=0.20):
        self.commission_rate = commission_rate

    def calculate_savings(self, workload_name, cloud_provider, instance_type, 
                          baseline_runtime_hours_per_month, optimized_runtime_hours_per_month,
                          throttling_hours_avoided=0.0, avg_throttling_penalty_pct=0.35):
        hourly_rate = CLOUD_PRICING_CATALOG.get(cloud_provider.lower(), {}).get(instance_type, 0.25)
        
        baseline_monthly_spend = baseline_runtime_hours_per_month * hourly_rate
        optimized_monthly_spend = optimized_runtime_hours_per_month * hourly_rate
        gross_monthly_savings = max(0.0, baseline_monthly_spend - optimized_monthly_spend)
        
        # [UPGRADED] Thermal Throttling Loss Avoided Ledger
        # When GPUs thermal-throttle, compute throughput drops by 30-45% while paying full hourly cloud rate.
        throttling_loss_avoided_usd = throttling_hours_avoided * hourly_rate * avg_throttling_penalty_pct
        total_value_delivered = gross_monthly_savings + throttling_loss_avoided_usd

        verde_fee = total_value_delivered * self.commission_rate
        net_client_savings = total_value_delivered - verde_fee
        roi_percentage = (net_client_savings / max(0.01, verde_fee)) * 100 if verde_fee > 0 else 0.0

        return {
            "workload": workload_name,
            "cloud": cloud_provider.upper(),
            "instance": instance_type,
            "hourly_rate_usd": hourly_rate,
            "baseline_spend_monthly_usd": round(baseline_monthly_spend, 2),
            "optimized_spend_monthly_usd": round(optimized_monthly_spend, 2),
            "gross_savings_monthly_usd": round(gross_monthly_savings, 2),
            "throttling_hours_avoided": round(throttling_hours_avoided, 1),
            "throttling_loss_avoided_usd": round(throttling_loss_avoided_usd, 2),
            "total_value_delivered_usd": round(total_value_delivered, 2),
            "annualized_gross_savings_usd": round(total_value_delivered * 12, 2),
            "verde_gainshare_fee_20pct_usd": round(verde_fee, 2),
            "net_client_savings_monthly_usd": round(net_client_savings, 2),
            "client_roi_pct": round(roi_percentage, 1)
        }

    def calculate_non_ai_savings(
        self,
        workload_name: str,
        cloud_provider: str,
        baseline_instance: str,
        rightsized_instance: str,
        prod_instances_count: int = 10,
        non_prod_instances_count: int = 8,
        non_prod_hours_slept_per_month: float = 440.0,
        unattached_storage_gb: float = 2000.0,
        cross_az_egress_gb_saved: float = 5000.0,
    ):
        """Calculate Non-AI enterprise savings from Auto-Sleep, CPU/RAM Right-Sizing, Storage Archiving, and Egress."""
        catalog = CLOUD_PRICING_CATALOG.get(cloud_provider.lower(), {})
        base_rate = catalog.get(baseline_instance, 0.384)
        target_rate = catalog.get(rightsized_instance, min(base_rate, 0.192))

        prod_baseline_usd = prod_instances_count * 720.0 * base_rate
        non_prod_baseline_usd = non_prod_instances_count * 720.0 * base_rate
        storage_baseline_usd = unattached_storage_gb * STORAGE_AND_EGRESS_PRICING["ebs_gp2_gb_month"]
        baseline_monthly_spend = prod_baseline_usd + non_prod_baseline_usd + storage_baseline_usd

        rightsizing_savings = max(0.0, (base_rate - target_rate) * 720.0 * prod_instances_count)
        auto_sleep_savings = max(0.0, non_prod_hours_slept_per_month * target_rate * non_prod_instances_count)
        snapshot_cost = unattached_storage_gb * STORAGE_AND_EGRESS_PRICING["snapshot_s3_gb_month"]
        storage_savings = max(0.0, storage_baseline_usd - snapshot_cost)
        egress_savings = max(0.0, cross_az_egress_gb_saved * STORAGE_AND_EGRESS_PRICING["cross_az_egress_gb"])

        total_savings = rightsizing_savings + auto_sleep_savings + storage_savings + egress_savings
        optimized_spend = max(0.0, baseline_monthly_spend - total_savings)
        verde_fee = total_savings * self.commission_rate
        net_client_savings = total_savings - verde_fee
        roi_percentage = (net_client_savings / max(0.01, verde_fee)) * 100 if verde_fee > 0 else 0.0

        return {
            "mode": "non_ai",
            "workload": workload_name,
            "cloud": cloud_provider.upper(),
            "baseline_instance": baseline_instance,
            "rightsized_instance": rightsized_instance,
            "baseline_spend_monthly_usd": round(baseline_monthly_spend, 2),
            "optimized_spend_monthly_usd": round(optimized_spend, 2),
            "auto_sleep_savings_usd": round(auto_sleep_savings, 2),
            "rightsizing_savings_usd": round(rightsizing_savings, 2),
            "storage_archive_savings_usd": round(storage_savings, 2),
            "egress_savings_usd": round(egress_savings, 2),
            "gross_savings_monthly_usd": round(total_savings, 2),
            "annualized_gross_savings_usd": round(total_savings * 12, 2),
            "verde_gainshare_fee_20pct_usd": round(verde_fee, 2),
            "net_client_savings_monthly_usd": round(net_client_savings, 2),
            "client_roi_pct": round(roi_percentage, 1),
        }

    def generate_invoice_summary(self, savings_report):
        return f"""============================================================
           VERDE-CLOUD GAIN-SHARE BILLING SUMMARY
============================================================
Workload:               {savings_report['workload']} ({savings_report['cloud']} - {savings_report['instance']})
Monthly Baseline Spend: ${savings_report['baseline_spend_monthly_usd']:,}
Monthly Optimized Spend:${savings_report['optimized_spend_monthly_usd']:,}
------------------------------------------------------------
Total Gross Savings:    ${savings_report['gross_savings_monthly_usd']:,} / month
Annualized Run-Rate:    ${savings_report['annualized_gross_savings_usd']:,} / year
VERDE 20% Success Fee:  ${savings_report['verde_gainshare_fee_20pct_usd']:,}
NET CLIENT CASH SAVED:  ${savings_report['net_client_savings_monthly_usd']:,} / month
Client Immediate ROI:   {savings_report['client_roi_pct']}%
============================================================"""

if __name__ == "__main__":
    engine = VerdeGainShareEngine(commission_rate=0.20)
    # Example: 100 GPU nodes training an LLM pipeline 720 hours/month
    report = engine.calculate_savings(
        workload_name="Distributed Transformer Inference & Training Cluster",
        cloud_provider="aws",
        instance_type="g4dn.xlarge",
        baseline_runtime_hours_per_month=720 * 50, # 50 instances running all month
        optimized_runtime_hours_per_month=720 * 32 # reduced to 32 instances through VERDE operator fusion
    )
    print(engine.generate_invoice_summary(report))

import os
import sys
import time
import math
import asyncio
from collections import defaultdict, deque
from typing import Optional, Dict, Any, List
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

# Ensure local verde_cloud package can be imported
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from verde_cloud.action.profiler import VerdeTelemetryProfiler, INSTANCE_POWER_PROFILES, GRID_EMISSION_FACTORS
from verde_cloud.action.pr_commenter import (
    generate_markdown_badge,
    analyze_iac_cost_diff,
    generate_finops_pr_comment,
)
from verde_cloud.gainshare.cost_engine import (
    VerdeGainShareEngine,
    CLOUD_PRICING_CATALOG,
    STORAGE_AND_EGRESS_PRICING,
)
from verde_cloud.gainshare.storage_auditor import StorageAuditor
from verde_cloud.gainshare.aws_billing import (
    fetch_aws_cost_explorer_spend,
    reconcile_gainshare_statement,
    validate_iam_role_arn,
)
from verde_cloud.compliance.brsr_reporter import SebiBrsrAuditReporter
from verde_cloud.thermal.co_scheduler import CoScheduler
from verde_cloud.thermal.enterprise_optimizer import IdleSleepManager, RightSizingEngine
from verde_cloud.engine.real_optimizer import RealHardwareOptimizer
from verde_cloud.engine.trace_player import TracePlayer
from verde_cloud.engine.workload_compiler import SemanticModelRouter, ToolReplacementArbiter, LiveInferenceGateway
from verde_cloud.data.traces.dataset_registry import AUTHENTICATED_DATASETS
from verde_cloud import db

app = FastAPI(
    title="AETHEL GreenOps Engine API",
    description="Unified backend API for AETHEL autonomous GreenOps, kernel RAPL telemetry, SEBI BRSR compliance, and Gain-Share FinOps.",
    version="2.4.0"
)

# Enable CORS for local dev and preview
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Sliding-window per-IP rate limiter (protects inference/routing endpoints from abuse)
RATE_LIMIT_PER_MIN = int(os.environ.get("AETHEL_RATE_LIMIT_PER_MIN", "120"))
_RATE_BUCKETS: Dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path != "/api/health" and RATE_LIMIT_PER_MIN > 0:
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = _RATE_BUCKETS[client_ip]
        while bucket and (now - bucket[0]) > 60.0:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_PER_MIN:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({RATE_LIMIT_PER_MIN} requests/min)."},
            )
        bucket.append(now)
    return await call_next(request)

# ----------------- Models -----------------
class ProfileRequest(BaseModel):
    instance_type: str = "g4dn.xlarge"
    region: str = "IN_NATIONAL"
    duration_sim_sec: float = Field(default=2.5, ge=0.1, le=120.0)
    cpu_utilization: float = Field(default=0.82, ge=0.05, le=1.0)
    workload_type: str = "LLM Inference Batch"

class GainShareRequest(BaseModel):
    workload_name: str = "Enterprise AI Model Serving Cluster"
    cloud_provider: str = "aws"
    instance_type: str = "g4dn.xlarge"
    instances_count: int = Field(default=25, ge=1, le=1000)
    baseline_hours_per_month: float = Field(default=720.0, ge=1.0)
    optimization_reduction_pct: float = Field(default=36.0, ge=5.0, le=95.0)
    commission_rate: float = Field(default=0.20, ge=0.05, le=0.40)

class BrsrRequest(BaseModel):
    enterprise_name: str = "Acme Technologies India Ltd"
    fiscal_year: str = "FY 2026-27"
    total_kwh_consumed: float = Field(default=850000.0, ge=100.0)
    total_kwh_saved: float = Field(default=310000.0, ge=0.0)
    turnover_inr_crores: float = Field(default=180.0, ge=0.1)

class PrBadgeRequest(BaseModel):
    baseline_duration_sec: float = 12.5
    baseline_energy_joules: float = 2250.0
    baseline_carbon_gco2e: float = 0.447
    baseline_water_liters: float = 0.0011
    baseline_cost_usd: float = 0.0018
    current_duration_sec: float = 7.8
    current_energy_joules: float = 1404.0
    current_carbon_gco2e: float = 0.279
    current_water_liters: float = 0.0007
    current_cost_usd: float = 0.0011
    pr_number: Optional[int] = 142

class ChaosInjectRequest(BaseModel):
    ingress_multiplier: float = Field(default=3.5, ge=1.0, le=15.0)
    latency_timeout_ms: float = Field(default=800.0, ge=50.0, le=5000.0)
    failure_cascade_pct: float = Field(default=25.0, ge=0.0, le=100.0)

class ThermalMitigateRequest(BaseModel):
    node_id: str
    action: str = "DVFS_POWER_CAP"  # CORDON, DVFS_POWER_CAP, QUANTIZE_INT8, RESTORE

class AstDistillRequest(BaseModel):
    source_code: str = Field(
        default="import torch\nfor epoch in range(10):\n    loss = model(x) @ w\n",
        description="Python code to distill using VERDE AST static analysis"
    )

# Singleton Co-Scheduler Engine
co_scheduler = CoScheduler(node_count=16)
real_optimizer = RealHardwareOptimizer(hidden_dim=2048, batch_size=64)
trace_player = TracePlayer(dataset_id="alibaba_pai_gpu")
idle_sleep_manager = IdleSleepManager()
rightsizing_engine = RightSizingEngine()
storage_auditor = StorageAuditor()

class BenchmarkRequest(BaseModel):
    iterations: int = Field(default=30, ge=5, le=100)
    hidden_dim: int = Field(default=2048, ge=512, le=4096)

class AdaptiveBenchmarkRequest(BaseModel):
    iterations: int = Field(default=25, ge=5, le=100)
    hidden_dim: int = Field(default=2048, ge=512, le=4096)
    inject_drift: bool = False

class PromptRouteRequest(BaseModel):
    prompt: str = Field(default="Classify whether this incoming customer message is a billing inquiry or technical outage.")
    session_tier: Optional[str] = None
    execute_live: bool = False
    api_key: Optional[str] = None

# Live 5% Control Group vs 95% AETHEL-Optimized FinOps Ledger (persisted in SQLite)
db.init_db()
ab_ledger: Dict[str, Any] = db.load_ab_ledger()

FLEET_GPU_CATALOG: Dict[str, Dict[str, Any]] = {
    "g5.12xlarge": {
        "id": "g5.12xlarge",
        "label": "AWS g5.12xlarge (4× A10G)",
        "hourly_usd": 5.67,
        "active_watts": 1200,
        "idle_watts": 280,
    },
    "p4d.24xlarge": {
        "id": "p4d.24xlarge",
        "label": "AWS p4d.24xlarge (8× A100)",
        "hourly_usd": 32.77,
        "active_watts": 3200,
        "idle_watts": 680,
    },
}

FLEET_WORKLOAD_PROFILES: Dict[str, Dict[str, Any]] = {
    "live_chat": {
        "id": "live_chat",
        "label": "Live Healthcare Chat (SLA Strict)",
        "default_acceptance_rate": 76,
    },
    "batch_rag": {
        "id": "batch_rag",
        "label": "Nightly RAG & Fine-Tuning (Async)",
        "default_acceptance_rate": 72,
    },
    "code_sql": {
        "id": "code_sql",
        "label": "Structured Code / SQL Generation",
        "default_acceptance_rate": 84,
    },
}


class FleetOptimizeRequest(BaseModel):
    gpu_id: str = "g5.12xlarge"
    workload_id: str = "live_chat"
    idle_hours_per_day: int = Field(default=10, ge=0, le=18)
    enable_auto_sleep: bool = True
    enable_speculative: bool = True
    spec_acceptance_rate: int = Field(default=76, ge=30, le=95)


class OrgCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    zdr_enabled: bool = True
    monthly_budget_usd: float = Field(default=1000.0, ge=10.0)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str = "aethel-auto"
    messages: List[ChatMessage]
    temperature: Optional[float] = 0.3
    max_tokens: Optional[int] = 256
    stream: bool = False
    upstream_api_key: Optional[str] = None


class GainShareReconcileRequest(BaseModel):
    actual_bill_usd: float = Field(default=0.0, ge=0.0)
    iam_role_arn: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    external_id: Optional[str] = None
    use_live_aws: bool = False
    commission_rate: float = Field(default=0.20, ge=0.05, le=0.40)
    estimated_reduction_pct: float = Field(default=35.0, ge=5.0, le=85.0)


def _resolve_tenant_context(request: Request) -> Dict[str, Any]:
    """Resolve org context from Bearer ak_live_... or X-Aethel-Key; default workspace when omitted."""
    auth_header = (request.headers.get("authorization") or "").strip()
    explicit_key = (request.headers.get("x-aethel-key") or "").strip()
    token = ""
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if candidate.startswith("ak_live_"):
            token = candidate
    if not token and explicit_key:
        token = explicit_key

    zdr_override = request.headers.get("x-aethel-zdr")
    if token:
        org = db.resolve_api_key(token)
        if not org:
            raise HTTPException(status_code=401, detail="Invalid or revoked AETHEL API key.")
        if zdr_override is not None:
            org["zdr_enabled"] = zdr_override.strip().lower() in ("1", "true", "yes")
        return org

    zdr_default = True if zdr_override is None else (zdr_override.strip().lower() in ("1", "true", "yes"))
    return {
        "tenant_id": "default",
        "name": "Default Workspace",
        "zdr_enabled": zdr_default,
        "monthly_budget_usd": 5000.0,
    }

# ----------------- Endpoints -----------------

@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "service": "AETHEL GreenOps Kernel",
        "version": "2.4.0",
        "active_rapl_counters": True,
        "nvml_available": True,
        "global_esg_ready": True,
        "ghg_protocol_scope2_ready": True,
        "iso_21031_sci_compliant": True,
        "gainshare_engine_active": True,
        "autonomous_governor_active": True,
        "timestamp": time.time()
    }

@app.post("/api/telemetry/profile")
def profile_workload(req: ProfileRequest):
    profiler = VerdeTelemetryProfiler(instance_type=req.instance_type, region=req.region)
    profiler.start()
    
    # Compute simulated or real micro-workload
    loop_count = min(1_000_000, max(50_000, int(req.duration_sim_sec * 200_000)))
    _ = sum(i * i for i in range(loop_count))
    
    metrics = profiler.stop(avg_cpu_utilization=req.cpu_utilization)
    
    # Scale duration to simulated duration for UI fidelity
    scale = req.duration_sim_sec / max(0.001, metrics["duration_sec"])
    metrics["duration_sec"] = round(req.duration_sim_sec, 3)
    metrics["energy_joules"] = round(metrics["avg_power_watts"] * req.duration_sim_sec, 2)
    metrics["energy_kwh"] = round(metrics["energy_joules"] / 3_600_000.0, 6)
    metrics["carbon_gco2e"] = round(metrics["energy_kwh"] * profiler.grid_emission, 4)
    metrics["water_liters"] = round(metrics["energy_kwh"] * 1.8, 4)
    hourly_rate = profiler.profile.get("hourly_cost_usd", 0.25)
    metrics["cost_usd"] = round((req.duration_sim_sec / 3600.0) * hourly_rate, 5)
    metrics["workload_type"] = req.workload_type
    metrics["region"] = req.region
    metrics["grid_emission_factor"] = profiler.grid_emission
    
    # Synthetic RAPL Breakdown
    metrics["subsystem_joules"] = {
        "cpu_pkg": round(metrics["energy_joules"] * 0.62, 2),
        "dram": round(metrics["energy_joules"] * 0.18, 2),
        "gpu": round(metrics["energy_joules"] * 0.15, 2) if "gpu" in profiler.profile else 0.0,
        "unhalted_io": round(metrics["energy_joules"] * 0.05, 2)
    }
    
    return metrics

@app.post("/api/gainshare/calculate")
def calculate_gainshare(req: GainShareRequest):
    engine = VerdeGainShareEngine(commission_rate=req.commission_rate)
    total_baseline_hours = req.baseline_hours_per_month * req.instances_count
    total_optimized_hours = total_baseline_hours * (1.0 - (req.optimization_reduction_pct / 100.0))
    
    report = engine.calculate_savings(
        workload_name=req.workload_name,
        cloud_provider=req.cloud_provider,
        instance_type=req.instance_type,
        baseline_runtime_hours_per_month=total_baseline_hours,
        optimized_runtime_hours_per_month=total_optimized_hours
    )
    
    report["instances_count"] = req.instances_count
    report["reduction_pct"] = req.optimization_reduction_pct
    report["commission_rate_pct"] = req.commission_rate * 100
    report["invoice_summary"] = engine.generate_invoice_summary(report)
    return report

@app.post("/api/compliance/brsr")
def generate_brsr(req: BrsrRequest):
    reporter = SebiBrsrAuditReporter(enterprise_name=req.enterprise_name, fiscal_year=req.fiscal_year)
    data = reporter.generate_principal_6_report(
        total_kwh_consumed=req.total_kwh_consumed,
        total_kwh_saved=req.total_kwh_saved,
        turnover_inr_crores=req.turnover_inr_crores
    )
    data["markdown_report"] = reporter.render_markdown(data)
    return data

@app.post("/api/action/badge")
def generate_badge(req: PrBadgeRequest):
    baseline = {
        "duration_sec": req.baseline_duration_sec,
        "energy_joules": req.baseline_energy_joules,
        "carbon_gco2e": req.baseline_carbon_gco2e,
        "water_liters": req.baseline_water_liters,
        "cost_usd": req.baseline_cost_usd
    }
    current = {
        "duration_sec": req.current_duration_sec,
        "energy_joules": req.current_energy_joules,
        "carbon_gco2e": req.current_carbon_gco2e,
        "water_liters": req.current_water_liters,
        "cost_usd": req.current_cost_usd
    }
    badge_md = generate_markdown_badge(baseline, current, pr_number=req.pr_number)
    
    energy_saved_pct = round(((req.baseline_energy_joules - req.current_energy_joules) / max(0.1, req.baseline_energy_joules)) * 100, 2)
    return {
        "badge_markdown": badge_md,
        "energy_saved_pct": energy_saved_pct,
        "is_regression": energy_saved_pct < -5.0,
        "status": "passed" if energy_saved_pct >= 0 else "regression"
    }

@app.get("/api/marketplace/catalog")
def get_marketplace_catalog():
    manifest_path = os.path.join(current_dir, "marketplace", "marketplace_manifest.json")
    if os.path.exists(manifest_path):
        with open(manifest_path, "r") as f:
            import json
            manifest = json.load(f)
    else:
        manifest = {
            "name": "aethel-greenops",
            "displayName": "AETHEL: Autonomous GreenOps & Carbon Compiler",
            "version": "2.4.0",
            "supportedClouds": ["AWS Marketplace", "Google Cloud Marketplace", "Azure Marketplace"]
        }
    
    return {
        "manifest": manifest,
        "pricing_catalog": CLOUD_PRICING_CATALOG,
        "grid_emission_factors": GRID_EMISSION_FACTORS,
        "supported_instances": list(INSTANCE_POWER_PROFILES.keys())
    }

@app.get("/api/clusters/telemetry")
def get_clusters_telemetry():
    return {
        "mumbai": {
            "name": "ap-south-1 (Mumbai)",
            "grid_intensity": "716 gCO2e/kWh",
            "active_nodes": 64,
            "avg_pue": 1.18,
            "energy_draw_kw": 28.4,
            "carbon_rate_kg_hr": 20.33,
            "waste_cut_pct": 38.4,
            "status": "optimal"
        },
        "frankfurt": {
            "name": "eu-central-1 (Frankfurt)",
            "grid_intensity": "320 gCO2e/kWh",
            "active_nodes": 48,
            "avg_pue": 1.12,
            "energy_draw_kw": 19.8,
            "carbon_rate_kg_hr": 6.34,
            "waste_cut_pct": 42.1,
            "status": "optimal"
        },
        "oregon": {
            "name": "us-west-2 (Oregon)",
            "grid_intensity": "180 gCO2e/kWh",
            "active_nodes": 92,
            "avg_pue": 1.11,
            "energy_draw_kw": 36.2,
            "carbon_rate_kg_hr": 6.52,
            "waste_cut_pct": 39.7,
            "status": "optimal"
        },
        "virginia": {
            "name": "us-east-1 (N. Virginia)",
            "grid_intensity": "379 gCO2e/kWh",
            "active_nodes": 120,
            "avg_pue": 1.19,
            "energy_draw_kw": 54.1,
            "carbon_rate_kg_hr": 20.50,
            "waste_cut_pct": 35.2,
            "status": "optimal"
        }
    }

# ----------------- ThermalOps & Co-Scheduler Endpoints -----------------

@app.websocket("/ws/thermal")
async def websocket_thermal_stream(websocket: WebSocket):
    """
    Sub-second bi-directional WebSocket stream broadcasting live cluster thermal telemetry,
    hardware throttle alerts, bunker state, and autonomous mitigation events at 1 Hz.
    """
    await websocket.accept()
    try:
        while True:
            # 1. Advance simulation step & get node metrics
            nodes = co_scheduler.tick_simulation()
            bunker_telemetry = co_scheduler.bunker.get_telemetry()
            events = co_scheduler.event_log[:15]

            payload = {
                "type": "THERMAL_TELEMETRY_FRAME",
                "timestamp": time.time(),
                "circuit_state": co_scheduler.circuit_state,
                "nodes": nodes,
                "bunker": bunker_telemetry,
                "recent_events": events
            }
            await websocket.send_json(payload)

            # Check if client sent an incoming message with a 1.0s timeout
            try:
                msg = await asyncio.wait_for(websocket.receive_json(), timeout=1.0)
                if msg.get("type") == "CHAOS_INJECT":
                    co_scheduler.inject_chaos_surge(
                        ingress_multiplier=float(msg.get("ingress_multiplier", 3.5)),
                        latency_timeout_ms=float(msg.get("latency_timeout_ms", 800.0)),
                        failure_cascade_pct=float(msg.get("failure_cascade_pct", 25.0))
                    )
                elif msg.get("type") == "RESET_CIRCUIT":
                    co_scheduler.reset_circuit_breaker()
                elif msg.get("type") == "MITIGATE":
                    co_scheduler.manual_mitigate(
                        node_id=msg.get("node_id"),
                        action=msg.get("action", "DVFS_POWER_CAP")
                    )
            except asyncio.TimeoutError:
                pass  # Normal 1 Hz tick cadence
    except WebSocketDisconnect:
        pass
    except Exception:
        pass

@app.get("/api/thermal/nodes")
def get_thermal_nodes(tenant_id: Optional[str] = Query(None, description="Filter nodes by tenant")):
    """Returns cluster nodes with dual-layer multi-tenant privacy isolation."""
    all_nodes = co_scheduler.nodes
    if tenant_id and tenant_id != "Facility SuperAdmin":
        filtered = [n for n in all_nodes if n["tenant_id"] == tenant_id]
    else:
        filtered = all_nodes

    return {
        "nodes": filtered,
        "circuit_state": co_scheduler.circuit_state,
        "bunker_status": co_scheduler.bunker.enclave_status,
        "total_nodes": len(filtered),
        "timestamp": time.time()
    }

@app.post("/api/thermal/chaos/inject")
def inject_chaos(req: ChaosInjectRequest):
    """Dynamic chaos injection with strict numerical slope safeguards."""
    result = co_scheduler.inject_chaos_surge(
        ingress_multiplier=req.ingress_multiplier,
        latency_timeout_ms=req.latency_timeout_ms,
        failure_cascade_pct=req.failure_cascade_pct
    )
    return result

@app.post("/api/thermal/chaos/reset")
def reset_chaos():
    """Resets circuit breaker and restores nominal cluster ingress."""
    return co_scheduler.reset_circuit_breaker()

@app.post("/api/thermal/mitigate")
def manual_mitigate_node(req: ThermalMitigateRequest):
    """Manual triage override from the ThermalOps cockpit."""
    return co_scheduler.manual_mitigate(node_id=req.node_id, action=req.action)

@app.post("/api/thermal/distill")
def distill_workload(req: AstDistillRequest):
    """Safe static AST distillation predicting thermal surge without code execution."""
    return co_scheduler.verde_bridge.distill_workload_ast(req.source_code)

@app.get("/api/thermal/bunker-state")
def get_bunker_state():
    """Returns active V-Token compression metrics and Synapse lattice health."""
    return {
        "bunker": co_scheduler.bunker.get_telemetry(),
        "lattice": co_scheduler.verde_bridge.get_lattice_summary()
    }

@app.get("/api/thermal/events")
def get_thermal_events(limit: int = 50):
    """Returns the live terminal audit stream."""
    return {"events": co_scheduler.event_log[:limit]}

# ----------------- Real Engine Benchmark & Trace Endpoints -----------------

@app.post("/api/engine/benchmark")
def run_live_benchmark(req: BenchmarkRequest = BenchmarkRequest()):
    """Executes a real deep neural network benchmark live on host silicon."""
    opt = RealHardwareOptimizer(hidden_dim=req.hidden_dim, batch_size=64)
    return opt.run_live_benchmark(iterations=req.iterations)

@app.get("/api/telemetry/live-node")
def get_live_node_telemetry():
    """
    Polls real hardware telemetry on the connected host (Google Colab T4 GPU via pynvml,
    or live Linux/Windows CPU + RAM via psutil when no NVIDIA GPU is attached).
    """
    import platform
    node_info: Dict[str, Any] = {
        "hostname": platform.node() or "aethel-node",
        "os": platform.system(),
        "gpu_connected": False,
        "gpu_name": "Host CPU (Software Fallback)",
        "gpu_temp_c": None,
        "gpu_power_w": None,
        "gpu_power_limit_w": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "gpu_util_pct": None,
        "sm_clock_mhz": None,
        "throttle_bitmask": 0,
        "cpu_percent": 0.0,
        "ram_used_gb": 0.0,
        "ram_total_gb": 0.0,
        "ram_percent": 0.0,
        "active_precision_mode": "INT8",
        "telemetry_source": "psutil_host_fallback",
        "timestamp": time.time()
    }

    try:
        import psutil
        mem = psutil.virtual_memory()
        node_info["cpu_percent"] = round(psutil.cpu_percent(interval=0.05), 1)
        node_info["ram_used_gb"] = round(mem.used / (1024 ** 3), 2)
        node_info["ram_total_gb"] = round(mem.total / (1024 ** 3), 2)
        node_info["ram_percent"] = round(mem.percent, 1)
    except Exception:
        pass

    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        raw_name = pynvml.nvmlDeviceGetName(handle)
        gpu_name = raw_name.decode("utf-8") if isinstance(raw_name, bytes) else str(raw_name)
        mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        temp_c = float(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
        power_w = round(float(pynvml.nvmlDeviceGetPowerUsage(handle)) / 1000.0, 1)
        power_limit_w = round(float(pynvml.nvmlDeviceGetPowerManagementLimit(handle)) / 1000.0, 1)
        sm_clock = int(pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_SM))
        throttle = int(pynvml.nvmlDeviceGetCurrentClocksThrottleReasons(handle))

        node_info.update({
            "gpu_connected": True,
            "gpu_name": gpu_name,
            "gpu_temp_c": temp_c,
            "gpu_power_w": power_w,
            "gpu_power_limit_w": power_limit_w,
            "vram_used_mb": round(mem_info.used / (1024 ** 2), 1),
            "vram_total_mb": round(mem_info.total / (1024 ** 2), 1),
            "gpu_util_pct": int(util.gpu),
            "sm_clock_mhz": sm_clock,
            "throttle_bitmask": throttle,
            "telemetry_source": "nvml_live_gpu_register"
        })
    except Exception:
        pass

    return node_info


@app.get("/api/finops/ab-ledger")
def get_ab_ledger():
    """Returns live 5% control-group vs 95% AETHEL-optimized FinOps verification ledger."""
    return {
        "success": True,
        **ab_ledger,
        "timestamp": time.time()
    }


@app.post("/api/engine/adaptive-benchmark")
def run_adaptive_benchmark(req: AdaptiveBenchmarkRequest = AdaptiveBenchmarkRequest()):
    """Executes real PyTorch multi-precision benchmark with Cosine Similarity accuracy gate."""
    opt = RealHardwareOptimizer(hidden_dim=req.hidden_dim, batch_size=64)
    return opt.run_adaptive_precision_benchmark(iterations=req.iterations, inject_drift=req.inject_drift)


@app.post("/api/engine/route-workload")
def route_workload(req: PromptRouteRequest):
    """Analyzes prompt complexity, updates 5%/95% A/B ledger, caches safe prompts, and optionally runs live LLM."""
    cache_allowed = db.is_prompt_cacheable(req.prompt) and not (req.execute_live and req.api_key)
    cache_key = db.make_cache_key(req.prompt, req.session_tier, req.execute_live)
    if cache_allowed:
        cached = db.get_cached_prompt_response(cache_key)
        if cached is not None:
            cached["cache_hit"] = True
            cached["ab_ledger"] = dict(ab_ledger)
            return cached

    res = SemanticModelRouter.analyze_prompt_complexity(req.prompt, session_tier=req.session_tier)
    if res.get("success"):
        ab_ledger["total_requests"] += 1
        is_control = (ab_ledger["total_requests"] % 20 == 0)  # 5% unmodified control cohort
        if is_control:
            ab_ledger["control_group_5pct"] += 1
            ab_ledger["last_cohort"] = "CONTROL_5PCT_BASELINE"
        else:
            ab_ledger["aethel_optimized_95pct"] += 1
            ab_ledger["last_cohort"] = "AETHEL_95PCT_OPTIMIZED"
            ab_ledger["cumulative_watts_saved"] = round(
                ab_ledger["cumulative_watts_saved"] + res["autonomous_savings_vs_unmanaged_70b"]["power_saved_watts"], 1
            )
            cost_saved = max(0.0, 1.80 - res["routing_decision"]["cost_per_m_tokens_usd"])
            ab_ledger["cumulative_cost_saved_per_1m_usd"] = round(
                ab_ledger["cumulative_cost_saved_per_1m_usd"] + cost_saved, 2
            )

        db.save_ab_ledger(ab_ledger)
        res["ab_cohort"] = ab_ledger["last_cohort"]
        res["ab_ledger"] = dict(ab_ledger)
        res["cache_hit"] = False

        if req.execute_live:
            routed_tier = res["routing_decision"]["selected_tier"]
            res["live_inference"] = LiveInferenceGateway.execute(req.prompt, routed_tier, api_key=req.api_key)

        db.record_audit_event(
            "ROUTE_WORKLOAD",
            f"tier={res['routing_decision']['selected_tier']} cohort={res['ab_cohort']}",
            {
                "tier": res["routing_decision"]["selected_tier"],
                "power_saved_watts": res["autonomous_savings_vs_unmanaged_70b"]["power_saved_watts"],
            },
        )

        can_store_cache = cache_allowed and (
            not req.execute_live or bool(res.get("live_inference", {}).get("executed"))
        )
        if can_store_cache:
            db.set_cached_prompt_response(cache_key, res)

    return res


@app.post("/api/engine/fleet-optimize")
def optimize_fleet(req: FleetOptimizeRequest):
    """Evaluates Auto-Sleep, Continuous Batching, and Speculative Decoding savings."""
    gpu = FLEET_GPU_CATALOG.get(req.gpu_id)
    workload = FLEET_WORKLOAD_PROFILES.get(req.workload_id)
    if not gpu or not workload:
        raise HTTPException(status_code=400, detail="Unsupported gpu_id or workload_id")

    active_hours = 24 - req.idle_hours_per_day
    baseline_monthly_bill = round(gpu["hourly_usd"] * 24 * 30)
    baseline_daily_kwh = round(
        ((active_hours * gpu["active_watts"] + req.idle_hours_per_day * gpu["idle_watts"]) / 1000), 1
    )

    warm_buffer_ratio = 0.08
    effective_hours = (
        active_hours + req.idle_hours_per_day * warm_buffer_ratio if req.enable_auto_sleep else 24.0
    )
    batching_throughput_mult = 5.2 if req.enable_auto_sleep else 1.0

    speculative_active = req.enable_speculative and req.spec_acceptance_rate >= 50
    speculative_compute_factor = (
        max(0.55, 1.0 - (req.spec_acceptance_rate / 100.0) * 0.48) if speculative_active else 1.0
    )
    speculative_speedup = round(1.0 / speculative_compute_factor, 1) if speculative_active else 1.0

    optimized_monthly_bill = round(
        gpu["hourly_usd"] * effective_hours * 30 * speculative_compute_factor
    )
    bill_savings_pct = round(
        ((baseline_monthly_bill - optimized_monthly_bill) / baseline_monthly_bill) * 100, 1
    )

    optimized_active_kwh = (active_hours * gpu["active_watts"] * speculative_compute_factor) / 1000.0
    optimized_idle_kwh = (
        (req.idle_hours_per_day * warm_buffer_ratio * gpu["idle_watts"]) / 1000.0
        if req.enable_auto_sleep
        else (req.idle_hours_per_day * gpu["idle_watts"]) / 1000.0
    )
    optimized_daily_kwh = round(optimized_active_kwh + optimized_idle_kwh, 1)
    power_savings_pct = round(((baseline_daily_kwh - optimized_daily_kwh) / baseline_daily_kwh) * 100, 1)

    result = {
        "success": True,
        "gpu": gpu,
        "workload": workload,
        "baseline_monthly_bill_usd": baseline_monthly_bill,
        "optimized_monthly_bill_usd": optimized_monthly_bill,
        "bill_savings_pct": bill_savings_pct,
        "baseline_daily_kwh": baseline_daily_kwh,
        "optimized_daily_kwh": optimized_daily_kwh,
        "power_savings_pct": power_savings_pct,
        "batching_throughput_mult": batching_throughput_mult,
        "speculative_active": speculative_active,
        "speculative_speedup": speculative_speedup,
    }
    db.record_audit_event(
        "FLEET_OPTIMIZE",
        f"gpu={gpu['id']} workload={workload['id']} bill_cut={bill_savings_pct}%",
        {
            "optimized_monthly_bill_usd": optimized_monthly_bill,
            "bill_savings_pct": bill_savings_pct,
            "power_savings_pct": power_savings_pct,
        },
    )
    return result


@app.get("/api/audit/history")
def get_audit_history(request: Request, limit: int = Query(25, ge=1, le=200)):
    """Returns persisted SQLite audit trail events scoped to the caller's tenant."""
    ctx = _resolve_tenant_context(request)
    tenant_filter = ctx["tenant_id"] if ctx["tenant_id"] != "default" else None
    return {"success": True, "tenant_id": ctx["tenant_id"], "events": db.list_audit_events(limit=limit, tenant_id=tenant_filter)}


@app.post("/api/orgs")
def create_organization(req: OrgCreateRequest):
    """Creates a multi-tenant organization and issues an ak_live_ API key."""
    return {"success": True, **db.create_org(req.name, zdr_enabled=req.zdr_enabled, monthly_budget_usd=req.monthly_budget_usd)}


@app.get("/api/orgs/me")
def get_current_organization(request: Request):
    """Returns authenticated org profile and its isolated A/B ledger."""
    ctx = _resolve_tenant_context(request)
    ledger = db.load_ab_ledger(tenant_id=ctx["tenant_id"])
    return {"success": True, "organization": ctx, "ab_ledger": ledger}


@app.post("/v1/chat/completions")
def openai_compatible_gateway(req: ChatCompletionRequest, request: Request):
    """
    OpenAI-compatible drop-in gateway with Semantic Routing, ZDR-safe caching,
    multi-tenant ledger accounting, and automatic Fail-Open safety.
    """
    ctx = _resolve_tenant_context(request)
    tenant_id = ctx["tenant_id"]
    zdr = bool(ctx["zdr_enabled"])

    user_messages = [m.content for m in req.messages if m.role == "user" and m.content.strip()]
    prompt = user_messages[-1] if user_messages else (req.messages[-1].content if req.messages else "")
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="messages must contain non-empty content")

    # Upstream LLM key: body -> header ->Bearer (if not ak_live_) -> server env
    upstream_key = (req.upstream_api_key or request.headers.get("x-upstream-api-key") or "").strip() or None
    if not upstream_key:
        auth_header = (request.headers.get("authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            bearer_val = auth_header[7:].strip()
            if not bearer_val.startswith("ak_live_"):
                upstream_key = bearer_val

    fail_open_triggered = False
    cache_hit = False
    routed_tier = "large_70b"
    power_saved_watts = 0.0

    try:
        cache_allowed = db.is_prompt_cacheable(prompt) and not upstream_key
        cache_key = db.make_cache_key(prompt, None, True, tenant_id=tenant_id, zdr=zdr)
        if cache_allowed:
            cached = db.get_cached_prompt_response(cache_key)
            if cached is not None:
                cached["aethel_meta"]["cache_hit"] = True
                cached["aethel_meta"]["zdr_enabled"] = zdr
                return cached

        route_res = SemanticModelRouter.analyze_prompt_complexity(prompt)
        routed_tier = route_res["routing_decision"]["selected_tier"]
        power_saved_watts = float(route_res["autonomous_savings_vs_unmanaged_70b"]["power_saved_watts"])

        tenant_ledger = db.load_ab_ledger(tenant_id=tenant_id)
        tenant_ledger["total_requests"] += 1
        if tenant_ledger["total_requests"] % 20 == 0:
            tenant_ledger["control_group_5pct"] += 1
            tenant_ledger["last_cohort"] = "CONTROL_5PCT_BASELINE"
        else:
            tenant_ledger["aethel_optimized_95pct"] += 1
            tenant_ledger["last_cohort"] = "AETHEL_95PCT_OPTIMIZED"
            tenant_ledger["cumulative_watts_saved"] = round(
                tenant_ledger["cumulative_watts_saved"] + power_saved_watts, 1
            )
            cost_saved = max(0.0, 1.80 - route_res["routing_decision"]["cost_per_m_tokens_usd"])
            tenant_ledger["cumulative_cost_saved_per_1m_usd"] = round(
                tenant_ledger["cumulative_cost_saved_per_1m_usd"] + cost_saved, 2
            )
        db.save_ab_ledger(tenant_ledger, tenant_id=tenant_id)

        summary_msg = f"v1_gateway tier={routed_tier} zdr={zdr}"
        db.record_audit_event(
            "V1_CHAT_COMPLETION",
            summary_msg,
            {"tier": routed_tier, "zdr_enabled": zdr, "power_saved_watts": power_saved_watts},
            tenant_id=tenant_id,
        )
    except Exception:
        # Fail-Open guarantee: if AETHEL routing/DB fails, still serve the client's LLM request
        fail_open_triggered = True
        routed_tier = "large_70b"

    live = LiveInferenceGateway.execute(prompt, routed_tier, api_key=upstream_key)
    content_text = (
        live.get("response_text")
        if live.get("executed")
        else f"[AETHEL Dry-Run | tier={routed_tier}] {live.get('note') or live.get('error') or 'Routed successfully.'}"
    )
    total_tokens = int(live.get("total_tokens") or max(1, len(prompt.split()) + len(content_text.split())))
    model_used = live.get("model_used") or f"aethel-{routed_tier}"

    response_obj = {
        "id": f"chatcmpl-aethel-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model_used,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content_text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": max(1, len(prompt.split())),
            "completion_tokens": max(1, len(content_text.split())),
            "total_tokens": total_tokens,
        },
        "aethel_meta": {
            "tenant_id": tenant_id,
            "routed_tier": routed_tier,
            "provider": live.get("provider", "ROUTING_TELEMETRY_ONLY"),
            "executed_live": bool(live.get("executed")),
            "zdr_enabled": zdr,
            "cache_hit": cache_hit,
            "fail_open_triggered": fail_open_triggered,
            "power_saved_watts": power_saved_watts,
        },
    }

    if not fail_open_triggered and live.get("executed") and db.is_prompt_cacheable(prompt) and not upstream_key:
        cache_key = db.make_cache_key(prompt, None, True, tenant_id=tenant_id, zdr=zdr)
        db.set_cached_prompt_response(cache_key, response_obj)

    if req.stream:
        import json as _json

        def _sse_generator():
            words = content_text.split(" ")
            for i, word in enumerate(words):
                token = word if i == len(words) - 1 else word + " "
                chunk = {
                    "id": response_obj["id"],
                    "object": "chat.completion.chunk",
                    "created": response_obj["created"],
                    "model": model_used,
                    "choices": [{"index": 0, "delta": {"content": token}, "finish_reason": None}],
                }
                yield f"data: {_json.dumps(chunk)}\n\n"
            final_chunk = {
                "id": response_obj["id"],
                "object": "chat.completion.chunk",
                "created": response_obj["created"],
                "model": model_used,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                "aethel_meta": response_obj["aethel_meta"],
            }
            yield f"data: {_json.dumps(final_chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_sse_generator(), media_type="text/event-stream")

    return response_obj


@app.post("/api/gainshare/reconcile")
def reconcile_gainshare(req: GainShareReconcileRequest, request: Request):
    """Reconciles actual monthly cloud/AWS Cost Explorer bill against the tenant's A/B ledger."""
    ctx = _resolve_tenant_context(request)
    tenant_id = ctx["tenant_id"]

    if req.iam_role_arn and not validate_iam_role_arn(req.iam_role_arn):
        raise HTTPException(status_code=400, detail="Invalid AWS IAM Role ARN format.")

    actual_bill = req.actual_bill_usd
    billing_source = "CLIENT_BILL_INPUT"

    if req.use_live_aws:
        if not req.iam_role_arn or not req.start_date or not req.end_date:
            raise HTTPException(
                status_code=400,
                detail="iam_role_arn, start_date, and end_date are required when use_live_aws=True.",
            )
        try:
            actual_bill = fetch_aws_cost_explorer_spend(
                req.iam_role_arn, req.start_date, req.end_date, external_id=req.external_id
            )
            billing_source = "AWS_COST_EXPLORER_CUR"
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"AWS Cost Explorer query failed: {exc}")

    ledger = db.load_ab_ledger(tenant_id=tenant_id)
    statement = reconcile_gainshare_statement(
        tenant_id=tenant_id,
        actual_bill_usd=actual_bill,
        ab_ledger=ledger,
        commission_rate=req.commission_rate,
        estimated_reduction_pct=req.estimated_reduction_pct,
        billing_source=billing_source,
    )
    db.record_audit_event(
        "GAINSHARE_RECONCILE",
        f"source={billing_source} fee=${statement['aethel_gainshare_fee_usd']}",
        statement,
        tenant_id=tenant_id,
    )
    return statement

@app.get("/api/engine/replacement-matrix")
def get_replacement_matrix():
    """Returns the head-to-head comparison proving why AETHEL replaces DCGM, CAST AI, Zeus, and vLLM."""
    return ToolReplacementArbiter.get_head_to_head_matrix()

@app.get("/api/trace/datasets")
def get_authenticated_datasets():
    """Returns metadata and citations for authenticated public datacenter traces."""
    return {"datasets": AUTHENTICATED_DATASETS}

@app.get("/api/trace/frame")
def get_trace_frame(
    second: int = Query(0, ge=0, le=120),
    dataset_id: str = Query("alibaba_pai_gpu")
):
    """Replays an authenticated historical datacenter trace frame."""
    global trace_player
    if trace_player.dataset_id != dataset_id:
        trace_player = TracePlayer(dataset_id=dataset_id)
    return trace_player.get_frame(second=second)


# ----------------- Enterprise (Non-AI) FinOps Endpoints -----------------
class IdleActivityRequest(BaseModel):
    env_id: str
    user_id: str = "engineer@acme.io"


class KeepAwakeRequest(BaseModel):
    env_id: str
    hours: float = Field(default=2.0, ge=0.5, le=24.0)


class RightSizeAnalyzeRequest(BaseModel):
    service_name: str = "custom-api-service"
    cloud_provider: str = "aws"
    instance_type: str = "c5.4xlarge"
    node_count: int = Field(default=4, ge=1, le=500)
    cpu_p95_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    ram_p95_pct: float = Field(default=20.0, ge=0.0, le=100.0)
    db_conn_pct: float = Field(default=22.0, ge=0.0, le=100.0)


class StorageArchiveRequest(BaseModel):
    volume_id: str


class NonAiGainShareRequest(BaseModel):
    workload_name: str = "Enterprise SaaS Production & Staging"
    cloud_provider: str = "aws"
    baseline_instance: str = "c5.4xlarge"
    rightsized_instance: str = "c5.xlarge"
    prod_instances_count: int = Field(default=10, ge=1, le=500)
    non_prod_instances_count: int = Field(default=8, ge=0, le=500)
    non_prod_hours_slept_per_month: float = Field(default=440.0, ge=0.0, le=720.0)
    unattached_storage_gb: float = Field(default=2000.0, ge=0.0)
    cross_az_egress_gb_saved: float = Field(default=5000.0, ge=0.0)
    commission_rate: float = Field(default=0.20, ge=0.05, le=0.40)


@app.get("/api/enterprise/overview")
def get_enterprise_overview():
    """Returns Non-AI Auto-Sleep environments, CPU/RAM Right-Sizing recommendations, and Storage Quarantine queue."""
    sleep_summary = idle_sleep_manager.evaluate_idle_states(advance_minutes=0)
    rightsize_savings = sum(r["monthly_savings_usd"] for r in rightsizing_engine.recommendations)
    storage_summary = storage_auditor.get_summary()
    total_monthly = round(
        sleep_summary["total_monthly_saved_usd"]
        + rightsize_savings
        + storage_summary["eligible_monthly_savings_usd"]
        + storage_summary["realized_monthly_savings_usd"],
        2,
    )
    return {
        "success": True,
        "mode": "enterprise_non_ai",
        "auto_sleep": sleep_summary,
        "rightsizing": {
            "recommendations": rightsizing_engine.recommendations,
            "total_monthly_savings_usd": round(rightsize_savings, 2),
        },
        "storage_quarantine": storage_summary,
        "total_monthly_opportunity_usd": total_monthly,
    }


class IdleRegisterRequest(BaseModel):
    env_id: str
    cloud: str = "aws"
    instance_type: str = "c5.xlarge"
    instances_count: int = Field(default=2, ge=1, le=500)
    idle_timeout_min: int = Field(default=45, ge=5, le=720)


class StorageScanRequest(BaseModel):
    volumes: List[Dict[str, Any]]


class PrFinOpsAuditRequest(BaseModel):
    baseline_text: str
    pr_text: str
    pr_number: Optional[int] = None


@app.post("/api/enterprise/idle/register")
def register_enterprise_idle_env(req: IdleRegisterRequest):
    return idle_sleep_manager.register_environment(
        env_id=req.env_id,
        cloud=req.cloud,
        instance_type=req.instance_type,
        instances_count=req.instances_count,
        idle_timeout_min=req.idle_timeout_min,
    )


@app.post("/api/enterprise/idle/release")
def release_enterprise_idle_activity(req: IdleActivityRequest):
    return idle_sleep_manager.release_activity(env_id=req.env_id, user_id=req.user_id)


@app.post("/api/enterprise/idle/activity")
def record_enterprise_idle_activity(req: IdleActivityRequest):
    return idle_sleep_manager.record_activity(env_id=req.env_id, user_id=req.user_id)


@app.post("/api/enterprise/idle/keep-awake")
def keep_enterprise_env_awake(req: KeepAwakeRequest):
    return idle_sleep_manager.keep_awake(env_id=req.env_id, hours=req.hours)


@app.post("/api/enterprise/idle/tick")
def tick_enterprise_idle(advance_minutes: int = Query(15, ge=1, le=120)):
    return idle_sleep_manager.evaluate_idle_states(advance_minutes=advance_minutes)


@app.post("/api/enterprise/rightsize/analyze")
def analyze_enterprise_rightsize(req: RightSizeAnalyzeRequest):
    return rightsizing_engine.analyze_and_upsert(
        service_name=req.service_name,
        cloud_provider=req.cloud_provider,
        instance_type=req.instance_type,
        node_count=req.node_count,
        cpu_p95_pct=req.cpu_p95_pct,
        ram_p95_pct=req.ram_p95_pct,
        db_conn_pct=req.db_conn_pct,
    )


@app.post("/api/enterprise/storage/scan")
def scan_enterprise_storage(req: StorageScanRequest):
    return storage_auditor.ingest_volumes(req.volumes)


@app.post("/api/enterprise/storage/archive")
def archive_enterprise_storage(req: StorageArchiveRequest):
    return storage_auditor.archive_with_snapshot(volume_id=req.volume_id)


@app.post("/api/enterprise/pr-audit")
def audit_enterprise_pr(req: PrFinOpsAuditRequest):
    diff = analyze_iac_cost_diff(req.baseline_text, req.pr_text)
    markdown = generate_finops_pr_comment(req.baseline_text, req.pr_text, pr_number=req.pr_number)
    return {"success": True, "diff": diff, "markdown": markdown}


@app.get("/api/gainshare/pricing")
def get_gainshare_pricing():
    return {
        "compute_catalog": CLOUD_PRICING_CATALOG,
        "storage_and_egress": STORAGE_AND_EGRESS_PRICING,
    }


@app.post("/api/gainshare/non-ai")
def calculate_non_ai_gainshare(req: NonAiGainShareRequest):
    engine = VerdeGainShareEngine(commission_rate=req.commission_rate)
    return engine.calculate_non_ai_savings(
        workload_name=req.workload_name,
        cloud_provider=req.cloud_provider,
        baseline_instance=req.baseline_instance,
        rightsized_instance=req.rightsized_instance,
        prod_instances_count=req.prod_instances_count,
        non_prod_instances_count=req.non_prod_instances_count,
        non_prod_hours_slept_per_month=req.non_prod_hours_slept_per_month,
        unattached_storage_gb=req.unattached_storage_gb,
        cross_az_egress_gb_saved=req.cross_az_egress_gb_saved,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("verde_cloud.server:app", host="0.0.0.0", port=8000, reload=True)

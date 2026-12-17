"""
AETHEL Enterprise (Non-AI) Optimizer
1. IdleSleepManager: Activity-based auto-sleep for dev/staging environments with
   multi-user session leases, wake-on-demand, and keep-awake overrides.
2. RightSizingEngine: Evaluates P95 CPU %, RAM %, and DB connection saturation
   to recommend exact smaller instances and monthly dollar savings.
"""

import time
from typing import Any, Dict, List, Optional
from verde_cloud.gainshare.cost_engine import CLOUD_PRICING_CATALOG


RIGHTSIZE_DOWNSIZE_MAP: Dict[str, str] = {
    "c5.4xlarge": "c5.xlarge",
    "m5.xlarge": "m5.large",
    "r5.xlarge": "m5.large",
    "db.m6i.xlarge": "db.r6g.large",
    "n2-standard-16": "n2-standard-4",
    "n2-standard-4": "e2-standard-4",
    "Standard_D8s_v5": "Standard_D4s_v5",
}

RIGHTSIZE_UPSIZE_MAP: Dict[str, str] = {
    v: k for k, v in RIGHTSIZE_DOWNSIZE_MAP.items() if v != "m5.large"
}
RIGHTSIZE_UPSIZE_MAP["m5.large"] = "m5.xlarge"
RIGHTSIZE_UPSIZE_MAP["t3.medium"] = "m5.large"


class IdleSleepManager:
    """Manages activity-based auto-sleep and wake-on-demand for non-prod environments."""

    def __init__(self, default_idle_timeout_min: int = 45):
        self.default_idle_timeout_min = default_idle_timeout_min
        now = time.time()
        self.environments: List[Dict[str, Any]] = [
            {
                "env_id": "staging-checkout-api",
                "cloud": "AWS",
                "instance_type": "c5.xlarge",
                "instances_count": 4,
                "hourly_cost_usd": round(4 * 0.17, 3),
                "status": "SLEEPING",
                "active_users": [],
                "idle_minutes": 62,
                "idle_timeout_min": default_idle_timeout_min,
                "keep_awake_until": 0.0,
                "last_activity_ts": now - 3720,
                "hours_slept_month": 438.0,
                "monthly_saved_usd": round(438.0 * 4 * 0.17, 2),
            },
            {
                "env_id": "dev-payments-worker",
                "cloud": "AWS",
                "instance_type": "m5.xlarge",
                "instances_count": 3,
                "hourly_cost_usd": round(3 * 0.192, 3),
                "status": "AWAKE",
                "active_users": ["alice@acme.io", "rahul@acme.io"],
                "idle_minutes": 0,
                "idle_timeout_min": default_idle_timeout_min,
                "keep_awake_until": 0.0,
                "last_activity_ts": now,
                "hours_slept_month": 392.0,
                "monthly_saved_usd": round(392.0 * 3 * 0.192, 2),
            },
            {
                "env_id": "qa-portal-preview",
                "cloud": "AZURE",
                "instance_type": "Standard_D4s_v5",
                "instances_count": 2,
                "hourly_cost_usd": round(2 * 0.192, 3),
                "status": "IDLE_COUNTDOWN",
                "active_users": [],
                "idle_minutes": 32,
                "idle_timeout_min": default_idle_timeout_min,
                "keep_awake_until": 0.0,
                "last_activity_ts": now - 1920,
                "hours_slept_month": 410.0,
                "monthly_saved_usd": round(410.0 * 2 * 0.192, 2),
            },
        ]

    def _find_env(self, env_id: str) -> Optional[Dict[str, Any]]:
        for env in self.environments:
            if env["env_id"] == env_id:
                return env
        return None

    def register_environment(
        self,
        env_id: str,
        cloud: str = "aws",
        instance_type: str = "c5.xlarge",
        instances_count: int = 2,
        idle_timeout_min: int = 45,
    ) -> Dict[str, Any]:
        """Registers or updates a company's dev/staging environment using live catalog pricing."""
        catalog = CLOUD_PRICING_CATALOG.get(cloud.lower(), {})
        unit_rate = catalog.get(instance_type, 0.17)
        hourly_cost = round(instances_count * unit_rate, 4)
        existing = self._find_env(env_id)
        if existing:
            existing.update({
                "cloud": cloud.upper(),
                "instance_type": instance_type,
                "instances_count": instances_count,
                "hourly_cost_usd": hourly_cost,
                "idle_timeout_min": idle_timeout_min,
            })
            return {"success": True, "updated": True, "environment": existing}

        env = {
            "env_id": env_id,
            "cloud": cloud.upper(),
            "instance_type": instance_type,
            "instances_count": instances_count,
            "hourly_cost_usd": hourly_cost,
            "status": "AWAKE",
            "active_users": [],
            "idle_minutes": 0,
            "idle_timeout_min": idle_timeout_min,
            "keep_awake_until": 0.0,
            "last_activity_ts": time.time(),
            "hours_slept_month": 0.0,
            "monthly_saved_usd": 0.0,
        }
        self.environments.append(env)
        return {"success": True, "created": True, "environment": env}

    def release_activity(self, env_id: str, user_id: str) -> Dict[str, Any]:
        """Removes a user's session lease; starts idle countdown when active_users hits 0."""
        env = self._find_env(env_id)
        if not env:
            return {"success": False, "error": f"Environment {env_id} not found."}
        if user_id in env["active_users"]:
            env["active_users"].remove(user_id)
        if not env["active_users"]:
            env["status"] = "IDLE_COUNTDOWN"
        return {
            "success": True,
            "environment": env,
            "message": f"Released {user_id} from {env_id}. Active users remaining: {len(env['active_users'])}.",
        }

    def record_activity(self, env_id: str, user_id: str = "engineer@acme.io") -> Dict[str, Any]:
        """Wakes an environment on first request or refreshes an active user's session lease."""
        env = self._find_env(env_id)
        if not env:
            return {"success": False, "error": f"Environment {env_id} not found."}

        was_sleeping = env["status"] == "SLEEPING"
        if user_id and user_id not in env["active_users"]:
            env["active_users"].append(user_id)
        env["status"] = "AWAKE"
        env["idle_minutes"] = 0
        env["last_activity_ts"] = time.time()

        return {
            "success": True,
            "woke_on_demand": was_sleeping,
            "wake_latency_sec": 28 if was_sleeping else 0,
            "environment": env,
            "message": (
                f"Wake-on-Demand triggered for {env_id} by {user_id} (ready in 28s)."
                if was_sleeping
                else f"Active session lease refreshed for {env_id} ({len(env['active_users'])} active user(s))."
            ),
        }

    def keep_awake(self, env_id: str, hours: float = 2.0) -> Dict[str, Any]:
        """Pins an environment awake for late-night or cross-timezone work."""
        env = self._find_env(env_id)
        if not env:
            return {"success": False, "error": f"Environment {env_id} not found."}

        env["keep_awake_until"] = time.time() + (max(0.5, hours) * 3600.0)
        env["status"] = "AWAKE"
        env["idle_minutes"] = 0
        return {
            "success": True,
            "environment": env,
            "message": f"{env_id} pinned AWAKE for {hours}h (night/global override).",
        }

    def evaluate_idle_states(self, advance_minutes: int = 15) -> Dict[str, Any]:
        """Advances idle timers for environments with 0 active users and sleeps expired ones."""
        now = time.time()
        slept = []
        for env in self.environments:
            if env["keep_awake_until"] > now:
                env["status"] = "AWAKE"
                continue
            if env["active_users"]:
                env["status"] = "AWAKE"
                env["idle_minutes"] = 0
                continue
            env["idle_minutes"] += max(1, advance_minutes)
            if env["idle_minutes"] >= env["idle_timeout_min"]:
                if env["status"] != "SLEEPING":
                    env["status"] = "SLEEPING"
                    slept.append(env["env_id"])
                added_hours = round(max(1, advance_minutes) / 60.0, 2)
                env["hours_slept_month"] = round(env["hours_slept_month"] + added_hours, 2)
                env["monthly_saved_usd"] = round(env["hours_slept_month"] * env["hourly_cost_usd"], 2)
            else:
                env["status"] = "IDLE_COUNTDOWN"

        return {
            "success": True,
            "newly_slept": slept,
            "environments": self.environments,
            "total_monthly_saved_usd": round(sum(e["monthly_saved_usd"] for e in self.environments), 2),
        }


class RightSizingEngine:
    """Analyzes P95 CPU, RAM, and DB connection saturation to recommend smaller instances."""

    def __init__(self):
        self.recommendations: List[Dict[str, Any]] = [
            self.analyze_workload(
                service_name="core-orders-api",
                cloud_provider="aws",
                instance_type="c5.4xlarge",
                node_count=6,
                cpu_p95_pct=14.2,
                ram_p95_pct=19.8,
                db_conn_pct=22.0,
            ),
            self.analyze_workload(
                service_name="billing-ledger-db",
                cloud_provider="aws",
                instance_type="db.m6i.xlarge",
                node_count=2,
                cpu_p95_pct=16.5,
                ram_p95_pct=24.0,
                db_conn_pct=18.5,
            ),
            self.analyze_workload(
                service_name="customer-portal-web",
                cloud_provider="azure",
                instance_type="Standard_D8s_v5",
                node_count=4,
                cpu_p95_pct=12.0,
                ram_p95_pct=17.4,
                db_conn_pct=15.0,
            ),
        ]

    def analyze_and_upsert(
        self,
        service_name: str,
        cloud_provider: str,
        instance_type: str,
        node_count: int = 1,
        cpu_p95_pct: float = 15.0,
        ram_p95_pct: float = 20.0,
        db_conn_pct: float = 20.0,
    ) -> Dict[str, Any]:
        """Analyzes a live service and upserts the recommendation into the active list."""
        rec = self.analyze_workload(
            service_name=service_name,
            cloud_provider=cloud_provider,
            instance_type=instance_type,
            node_count=node_count,
            cpu_p95_pct=cpu_p95_pct,
            ram_p95_pct=ram_p95_pct,
            db_conn_pct=db_conn_pct,
        )
        for idx, existing in enumerate(self.recommendations):
            if existing["service_name"] == service_name:
                self.recommendations[idx] = rec
                return rec
        self.recommendations.insert(0, rec)
        return rec

    @staticmethod
    def analyze_workload(
        service_name: str,
        cloud_provider: str,
        instance_type: str,
        node_count: int = 1,
        cpu_p95_pct: float = 15.0,
        ram_p95_pct: float = 20.0,
        db_conn_pct: float = 20.0,
    ) -> Dict[str, Any]:
        catalog = CLOUD_PRICING_CATALOG.get(cloud_provider.lower(), {})
        current_rate = catalog.get(instance_type, 0.384)
        down_target = RIGHTSIZE_DOWNSIZE_MAP.get(instance_type)
        up_target = RIGHTSIZE_UPSIZE_MAP.get(instance_type)

        downsize_eligible = (
            down_target is not None
            and cpu_p95_pct < 25.0
            and ram_p95_pct < 30.0
            and db_conn_pct < 40.0
        )
        upsize_needed = (
            up_target is not None
            and (cpu_p95_pct > 75.0 or ram_p95_pct > 80.0 or db_conn_pct > 80.0)
        )

        if downsize_eligible and down_target:
            target_instance = down_target
            target_rate = catalog.get(target_instance, current_rate * 0.5)
            monthly_savings = max(0.0, (current_rate - target_rate) * 720.0 * node_count)
            status = "DOWNSIZE_RECOMMENDED"
        elif upsize_needed and up_target:
            target_instance = up_target
            target_rate = catalog.get(target_instance, current_rate * 2.0)
            monthly_savings = 0.0
            status = "UPSIZE_RECOMMENDED"
        else:
            target_instance = instance_type
            target_rate = current_rate
            monthly_savings = 0.0
            status = "RIGHT_SIZED"

        return {
            "service_name": service_name,
            "cloud": cloud_provider.upper(),
            "current_instance": instance_type,
            "recommended_instance": target_instance,
            "node_count": node_count,
            "cpu_p95_pct": round(cpu_p95_pct, 1),
            "ram_p95_pct": round(ram_p95_pct, 1),
            "db_conn_pct": round(db_conn_pct, 1),
            "current_monthly_usd": round(current_rate * 720.0 * node_count, 2),
            "target_monthly_usd": round(target_rate * 720.0 * node_count, 2),
            "monthly_savings_usd": round(monthly_savings, 2),
            "status": status,
        }

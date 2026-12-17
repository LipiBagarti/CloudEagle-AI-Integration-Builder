"""Integration runtime monitoring telemetry service (combines SQLite state with clearly labelled sample metrics)."""
from __future__ import annotations

from typing import List

from app.models.schemas import IntegrationDetail, MonitoringMetricItem, MonitoringResponse


def build_monitoring_snapshot(integrations: List[IntegrationDetail]) -> MonitoringResponse:
    """Build monitoring dashboard metrics from persisted integration state plus clearly labelled sample sync stats."""
    items: List[MonitoringMetricItem] = []

    for idx, item in enumerate(integrations):
        failed_tests = [t for t in item.sandbox.tests if t.status in ("failed", "blocked")]
        passed_tests = [t for t in item.sandbox.tests if t.status == "passed"]
        rate_desc = item.docs_spec.rate_limit if item.docs_spec else "100 req/min"

        if item.status == "deployed":
            health = "healthy"
            total_req = max(120, item.users_synced * 3 + 45 + idx * 17)
            failed_req = max(0, idx % 3)
            succ_req = total_req - failed_req
            rl_remaining = "84 / 100 remaining"
            retry_status = f"Healthy (0 active retries · policy: max {item.config.max_retries})"
            errors: List[str] = []
            last_sync = item.deployment.deployed_at or item.last_run
        elif item.status == "failed" or failed_tests:
            health = "failing"
            total_req = 48 + idx * 5
            failed_req = 12
            succ_req = total_req - failed_req
            rl_remaining = "N/A (Halted on Auth Error)"
            retry_status = f"Fail-fast halted (max {item.config.max_retries} retries)"
            errors = [
                item.failure_reason
                or (failed_tests[0].summary if failed_tests else "Connector verification failed")
            ]
            last_sync = item.sandbox.last_run_at or item.last_run
        elif item.status == "sandbox_passed":
            health = "degraded" if not item.deployment.human_approved else "healthy"
            total_req = len(passed_tests) * 14
            failed_req = 0
            succ_req = total_req
            rl_remaining = "96 / 100 (Mock Sandbox)"
            retry_status = f"Backoff verified ({item.config.max_retries} max retries)"
            errors = []
            last_sync = item.sandbox.last_run_at or item.last_run
        else:
            health = "idle"
            total_req = 0
            failed_req = 0
            succ_req = 0
            rl_remaining = "Pending live activation"
            retry_status = f"Configured (max {item.config.max_retries} retries)"
            errors = (
                [item.sandbox.unavailable_reason]
                if item.sandbox.unavailable_reason
                else []
            )
            last_sync = item.sandbox.last_run_at

        items.append(
            MonitoringMetricItem(
                integration_id=item.id,
                name=item.name,
                category=item.category,
                status=item.status,
                health=health,  # type: ignore[arg-type]
                total_requests=total_req,
                successful_requests=succ_req,
                failed_requests=failed_req,
                last_sync_at=last_sync,
                rate_limit_remaining=rl_remaining,
                rate_limit_ceiling=rate_desc,
                recent_errors=errors,
                retry_status=retry_status,
                telemetry_mode="sample_mock",
            )
        )

    total_requests = sum(i.total_requests for i in items)
    total_success = sum(i.successful_requests for i in items)
    total_failed = sum(i.failed_requests for i in items)

    return MonitoringResponse(
        summary={
            "total_integrations": len(items),
            "healthy_count": sum(1 for i in items if i.health == "healthy"),
            "failing_count": sum(1 for i in items if i.health == "failing"),
            "total_requests": total_requests,
            "successful_requests": total_success,
            "failed_requests": total_failed,
        },
        telemetry_label="Mock / Sample Telemetry — Simulated API request & sync counters (no external production scheduler attached)",
        items=items,
    )

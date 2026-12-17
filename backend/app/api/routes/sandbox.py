"""Isolated Docker sandbox status and execution endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_repository
from app.core.config import get_settings
from app.db.repository import IntegrationRepository
from app.models.schemas import (
    SandboxStatusResponse,
    SandboxTestRequest,
    SandboxTestResponse,
)
from app.services.docker_sandbox import check_docker_availability
from app.services.sandbox_runner import execute_sandbox_suite

router = APIRouter(tags=["Sandbox Testing"])


@router.get(
    "/api/sandbox/status",
    response_model=SandboxStatusResponse,
    summary="Check Isolated Docker Sandbox Availability",
)
def get_sandbox_status(request: Request) -> SandboxStatusResponse:
    """Reports whether Docker and the sandbox image are ready without running any connector code."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    avail = check_docker_availability(settings)
    status_str = (
        "ready"
        if (avail.available and avail.image_ready)
        else ("image_missing" if avail.available else "unavailable")
    )
    reason = avail.reason
    if avail.available and not avail.image_ready:
        reason = (
            f"Docker daemon v{avail.docker_version} is running, but image '{settings.sandbox_docker_image}' "
            "is not built yet. Build it with: docker build -t integrateai-sandbox:latest ./backend/sandbox"
        )
    return SandboxStatusResponse(
        docker_available=avail.available,
        docker_version=avail.docker_version,
        image_ready=avail.image_ready,
        sandbox_status=status_str,
        reason=reason,
        limits={
            "image": settings.sandbox_docker_image,
            "cpus": settings.sandbox_cpu_limit,
            "memory": settings.sandbox_memory_limit,
            "pids_limit": settings.sandbox_pids_limit,
            "timeout_seconds": settings.sandbox_timeout_seconds,
            "network": "none",
            "host_mounts": "disabled",
        },
    )


@router.post(
    "/api/sandbox/test",
    response_model=SandboxTestResponse,
    summary="Execute Sandbox Verification Suite in Isolated Docker Container",
)
def run_sandbox_tests(
    payload: SandboxTestRequest,
    request: Request,
    repo: IntegrationRepository = Depends(get_repository),
) -> SandboxTestResponse:
    """Scans code, runs all 5 verification tests exclusively inside an isolated Docker container, and stores redacted audit logs."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    integration = repo.get_integration(payload.integration_id)

    report = execute_sandbox_suite(
        app_name=integration.name,
        version=integration.code_generation.version,
        docs_spec=integration.docs_spec,
        config=integration.config,
        files=integration.files,
        scenario=payload.scenario,
        existing_tests=integration.sandbox.tests if payload.test_id else None,
        single_test_id=payload.test_id,
        settings=settings,
    )
    updated = repo.record_sandbox_run(
        integration_id=integration.id,
        tests=report.tests,
        logs=report.logs,
        sandbox_status=report.sandbox_status,
        unavailable_reason=report.unavailable_reason,
        audit_event=report.audit_event,
        audit_summary=report.audit_summary,
    )
    passed_count = sum(1 for t in updated.sandbox.tests if t.status == "passed")
    total_count = len(updated.sandbox.tests)
    return SandboxTestResponse(
        integration_id=updated.id,
        sandbox_available=report.sandbox_available,
        sandbox_status=report.sandbox_status,
        unavailable_reason=report.unavailable_reason,
        passed_count=passed_count,
        total_count=total_count,
        all_passed=(
            report.sandbox_status == "completed"
            and total_count > 0
            and passed_count == total_count
        ),
        tests=updated.sandbox.tests,
        logs=updated.sandbox.logs,
        audit_logs=updated.sandbox.audit_logs,
        integration=updated,
    )

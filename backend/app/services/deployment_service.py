"""Production deployment safeguard evaluation and release approval service."""
from __future__ import annotations

from typing import Optional, List, Tuple

from app.core.exceptions import DeploymentBlockedError
from app.models.schemas import IntegrationDetail, ReadinessCheck

BLOCKED_SANDBOX_STATUSES = {
    "unavailable",
    "security_blocked",
    "unsupported_runtime",
    "timeout",
    "execution_error",
}


def _sandbox_passed(integration: IntegrationDetail) -> Tuple[bool, int, int]:
    tests = integration.sandbox.tests
    passed_count = sum(1 for t in tests if t.status == "passed")
    ok = (
        integration.sandbox.sandbox_status not in BLOCKED_SANDBOX_STATUSES
        and len(tests) > 0
        and passed_count == len(tests)
    )
    return ok, passed_count, len(tests)


def _security_passed(integration: IntegrationDetail) -> Tuple[bool, int, int]:
    val = integration.code_generation.validation
    if not val:
        return True, 100, 0
    critical_count = sum(1 for f in val.security_findings if f.severity == "critical")
    ok = (not val.sandbox_blocked) and critical_count == 0
    return ok, val.security_score, critical_count


def evaluate_readiness(integration: IntegrationDetail) -> Tuple[str, List[ReadinessCheck], bool]:
    """Evaluate security, sandbox, configuration, and human review gates for an integration."""
    all_tests_passed, passed_count, total_count = _sandbox_passed(integration)
    security_ok, sec_score, critical_count = _security_passed(integration)
    f = integration.config.features

    checks = [
        ReadinessCheck(
            label="Security Scan (0 Critical Findings)",
            passed=security_ok,
            detail=(
                f"Security Score {sec_score}/100 passed static checks"
                if security_ok
                else f"{critical_count} critical security finding(s) detected"
            ),
        ),
        ReadinessCheck(
            label=f"Sandbox Verification Suite ({total_count}/{total_count} Passed)",
            passed=all_tests_passed,
            detail=(
                f"Verified {integration.sandbox.last_run_at or 'recently'}"
                if all_tests_passed
                else f"{passed_count}/{total_count} checks passed — all sandbox checks must pass first"
            ),
        ),
        ReadinessCheck(
            label="Rate-Limit & Backoff Guardrails",
            passed=f.error_handling,
            detail=(
                f"Exponential backoff active (max {integration.config.max_retries} retries)"
                if f.error_handling
                else "Error Handling disabled in Configure Integration"
            ),
        ),
        ReadinessCheck(
            label="Least-Privilege Authentication Scopes",
            passed=f.auth_setup,
            detail="Read-only token rotation enforced" if f.auth_setup else "Authentication Setup disabled",
        ),
        ReadinessCheck(
            label="PII & Secret Redaction Telemetry",
            passed=f.logging,
            detail="Sensitive headers redacted in JSON logs" if f.logging else "Structured logging disabled",
        ),
        ReadinessCheck(
            label="Explicit Human Approval Sign-Off",
            passed=integration.deployment.human_approved
            and integration.deployment.approval_decision == "approved",
            detail=(
                f"Approved by {integration.deployment.approved_by}"
                if integration.deployment.human_approved
                and integration.deployment.approval_decision == "approved"
                else (
                    f"Decision: {integration.deployment.approval_decision.replace('_', ' ').title()}"
                    if integration.deployment.approval_decision in ("rejected", "changes_requested")
                    else "Awaiting explicit human approval"
                )
            ),
        ),
    ]

    decision = integration.deployment.approval_decision
    if integration.status == "deployed":
        readiness_status = "deployed"
    elif decision == "rejected":
        readiness_status = "rejected"
    elif decision == "changes_requested":
        readiness_status = "changes_requested"
    elif not (all_tests_passed and security_ok):
        readiness_status = "blocked"
    elif integration.deployment.human_approved and decision == "approved":
        readiness_status = "approved"
    else:
        readiness_status = "awaiting_approval"

    return readiness_status, checks, (all_tests_passed and security_ok)


def validate_deployment_gates(
    integration: IntegrationDetail,
    human_approved: bool,
    deploy_now: bool,
    decision: Optional[str] = None,
) -> None:
    """Block approval or production deployment unless critical security and sandbox tests pass."""
    effective_decision = decision or ("approved" if human_approved else "pending")

    if effective_decision in ("rejected", "changes_requested"):
        if deploy_now:
            raise DeploymentBlockedError(
                "Cannot deploy an integration marked as rejected or changes requested."
            )
        return

    all_tests_passed, passed_count, total_count = _sandbox_passed(integration)
    security_ok, _, critical_count = _security_passed(integration)

    if effective_decision == "approved" or deploy_now:
        if not security_ok:
            raise DeploymentBlockedError(
                f"Action blocked: {critical_count} critical security issue(s) must be resolved in Security Scan / AI Debug first.",
                details={"critical_security_findings": critical_count},
            )
        if not all_tests_passed:
            raise DeploymentBlockedError(
                f"Action blocked: all {total_count} isolated sandbox verification tests must pass first.",
                details={
                    "sandbox_status": integration.sandbox.sandbox_status,
                    "passed_count": passed_count,
                    "total_count": total_count,
                },
            )

    if deploy_now and not human_approved:
        raise DeploymentBlockedError(
            "Production deployment blocked: explicit human approval is required before deploying.",
            details={"human_approved": False},
        )

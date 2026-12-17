"""Deployment approval and production safeguard enforcement endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_repository
from app.core.exceptions import DeploymentBlockedError
from app.db.repository import IntegrationRepository
from app.models.schemas import DeploymentApproveRequest, DeploymentApproveResponse
from app.services.deployment_service import evaluate_readiness, validate_deployment_gates

router = APIRouter(tags=["Deployment"])


@router.post(
    "/api/deployment/approve",
    response_model=DeploymentApproveResponse,
    summary="Review, Approve/Reject, or Manually Deploy Integration",
)
def approve_deployment(
    payload: DeploymentApproveRequest,
    repo: IntegrationRepository = Depends(get_repository),
) -> DeploymentApproveResponse:
    """Processes explicit human review decisions (Approve / Reject / Request Changes) and manual deployment."""
    existing = repo.get_integration(payload.integration_id)
    effective_decision = payload.decision or ("approved" if payload.human_approved else "pending")

    try:
        validate_deployment_gates(
            integration=existing,
            human_approved=payload.human_approved,
            deploy_now=payload.deploy_now,
            decision=effective_decision,
        )
    except DeploymentBlockedError as exc:
        repo.record_audit_event(
            integration_id=existing.id,
            event_type="DEPLOYMENT_BLOCKED",
            status="blocked",
            summary=exc.message,
        )
        raise

    updated = repo.update_deployment(
        integration_id=existing.id,
        human_approved=payload.human_approved,
        approved_by=payload.approved_by,
        environment=payload.environment,
        deploy_now=payload.deploy_now,
        decision=effective_decision,
        reviewer_comments=payload.reviewer_comments,
    )

    comment_suffix = f" ({payload.reviewer_comments})" if payload.reviewer_comments else ""
    if payload.deploy_now:
        repo.record_audit_event(
            integration_id=existing.id,
            event_type="DEPLOYMENT_APPROVED",
            status="deployed",
            summary=f"Approved by {payload.approved_by} and deployed to {payload.environment}.{comment_suffix}",
        )
    elif effective_decision == "approved":
        repo.record_audit_event(
            integration_id=existing.id,
            event_type="DEPLOYMENT_APPROVED_REVIEW",
            status="approved",
            summary=f"Human approval recorded by {payload.approved_by}.{comment_suffix}",
        )
    elif effective_decision == "rejected":
        repo.record_audit_event(
            integration_id=existing.id,
            event_type="DEPLOYMENT_REJECTED",
            status="rejected",
            summary=f"Release rejected by {payload.approved_by}.{comment_suffix}",
        )
    elif effective_decision == "changes_requested":
        repo.record_audit_event(
            integration_id=existing.id,
            event_type="DEPLOYMENT_CHANGES_REQUESTED",
            status="changes_requested",
            summary=f"Changes requested by {payload.approved_by}.{comment_suffix}",
        )

    updated = repo.get_integration(existing.id)
    readiness_status, checks, _ = evaluate_readiness(updated)
    return DeploymentApproveResponse(
        integration_id=updated.id,
        deployed=updated.status == "deployed",
        readiness_status=readiness_status,
        readiness_checks=checks,
        deployment=updated.deployment,
        integration=updated,
    )

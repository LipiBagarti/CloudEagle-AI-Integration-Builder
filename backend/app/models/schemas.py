"""Pydantic v2 request and response schemas for IntegrateAI API."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.security import redact_string, sanitize_docs_url


class RequestParameter(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    location: Literal["query", "path", "header", "cookie", "body"] = "query"
    param_type: str = Field(default="string", max_length=60)
    required: bool = False
    description: str = Field(default="", max_length=300)


class ResponseSchemaField(BaseModel):
    status_code: str = Field(default="200", max_length=10)
    content_type: str = Field(default="application/json", max_length=80)
    description: str = Field(default="", max_length=300)
    fields: List[str] = Field(default_factory=list)


class AuthMethodDetail(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scheme_type: str = Field(..., min_length=1, max_length=60)
    location: str = Field(default="Authorization header", max_length=120)
    scopes: List[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=300)


class EndpointSpec(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"] = "GET"
    path: str = Field(..., min_length=1, max_length=300)
    purpose: str = Field(default="", max_length=400)
    parameters: List[RequestParameter] = Field(default_factory=list)
    response_schemas: List[ResponseSchemaField] = Field(default_factory=list)


class AnalysisStepDetail(BaseModel):
    id: str = Field(..., min_length=1, max_length=60)
    label: str = Field(..., min_length=1, max_length=200)
    status: Literal["pending", "running", "passed", "failed", "skipped"] = "passed"
    detail: str = Field(default="", max_length=400)
    duration_ms: Optional[int] = None


class DocsSpec(BaseModel):
    base_url: str = Field(..., min_length=1, max_length=300)
    auth_method: str = Field(..., min_length=1, max_length=250)
    auth_methods: List[AuthMethodDetail] = Field(default_factory=list)
    rate_limit: str = Field(..., min_length=1, max_length=250)
    pagination_style: str = Field(..., min_length=1, max_length=250)
    spec_confidence: str = Field(default="95%", max_length=20)
    extraction_source: str = Field(default="openapi_parser", max_length=60)
    spec_format: Optional[str] = Field(default=None, max_length=80)
    is_demo_fallback: bool = False
    fallback_reason: Optional[str] = Field(default=None, max_length=400)
    redirects_followed: int = 0
    dns_revalidations: int = 0
    summary: str = Field(default="", max_length=800)
    endpoints: List[EndpointSpec] = Field(default_factory=list)
    analysis_steps: List[AnalysisStepDetail] = Field(default_factory=list)


class FeatureFlags(BaseModel):
    api_client: bool = True
    auth_setup: bool = True
    users_usage: bool = True
    error_handling: bool = True
    pagination: bool = True
    logging: bool = True


class IntegrationConfig(BaseModel):
    language: Literal["python", "typescript", "go"] = "python"
    ai_model: Literal["claude-3-5-sonnet", "gpt-4o", "gemini-2-5-pro"] = "claude-3-5-sonnet"
    max_retries: int = Field(default=4, ge=1, le=10)
    page_size: int = Field(default=50, ge=10, le=500)
    sync_interval: str = Field(default="Every 6 hours", min_length=2, max_length=60)
    features: FeatureFlags = Field(default_factory=FeatureFlags)


class GeneratedFile(BaseModel):
    path: str = Field(..., min_length=1, max_length=200)
    name: str = Field(..., min_length=1, max_length=120)
    folder: str = Field(default="root", max_length=120)
    language: str = Field(default="python", max_length=40)
    module_key: str = Field(default="core", max_length=40)
    content: str = Field(..., max_length=200000)


class CodeValidationCheck(BaseModel):
    file_path: str
    language: str
    syntax_valid: bool
    message: str


class SecurityFinding(BaseModel):
    severity: Literal["critical", "high", "medium", "low", "warning", "info"]
    category: str = "general"
    rule: str
    file_path: str
    line_number: Optional[int] = None
    code_snippet: str = ""
    message: str
    explanation: str = ""
    recommendation: str = ""


class CodeValidateResponse(BaseModel):
    valid: bool
    language: str
    files_checked: int
    security_score: int = 100
    grade: str = "A"
    sandbox_blocked: bool = False
    severity_counts: Dict[str, int] = Field(default_factory=dict)
    checks_run: List[str] = Field(default_factory=list)
    scanned_at: Optional[str] = None
    checks: List[CodeValidationCheck]
    security_findings: List[SecurityFinding]
    summary: str


class CodeVersionEntry(BaseModel):
    version: str
    generated_at: str
    summary: str = ""
    source: str = "code_generation"


class CodeGenerationMeta(BaseModel):
    version: str
    generated_at: Optional[str] = None
    custom_instruction: str = ""
    is_demo_generated: bool = True
    generation_provider: str = "deterministic_demo"
    generation_label: str = "Demo Mode — No Live AI API Connected (Deterministic Demo Generator)"
    validation: Optional[CodeValidateResponse] = None
    version_history: List[CodeVersionEntry] = Field(default_factory=list)


class SandboxTestResult(BaseModel):
    id: str
    name: str
    category: str
    status: Literal["pending", "running", "passed", "failed", "blocked", "unavailable"]
    duration_ms: Optional[int] = None
    summary: str
    trace: str


class SandboxAuditLogEntry(BaseModel):
    id: Optional[int] = None
    event_type: str
    status: str
    summary: str
    created_at: str


class SandboxState(BaseModel):
    last_run_at: Optional[str] = None
    environment: str = "Isolated Docker Sandbox (--network=none, --read-only)"
    sandbox_status: str = "ready"
    unavailable_reason: Optional[str] = None
    tests: List[SandboxTestResult]
    logs: List[str]
    audit_logs: List[SandboxAuditLogEntry] = Field(default_factory=list)


class DeploymentInfo(BaseModel):
    human_approved: bool = False
    approval_decision: Literal["pending", "approved", "rejected", "changes_requested"] = "pending"
    approved_by: str = "Priya Sharma (Platform Lead)"
    reviewer_comments: str = ""
    reviewed_at: Optional[str] = None
    deployed_at: Optional[str] = None
    environment: str = "us-east-1-prod"
    webhook_endpoint: str


class IntegrationDetail(BaseModel):
    id: str
    name: str
    category: str
    docs_url: str
    docs_status: Literal["idle", "analyzing", "completed", "failed"]
    analyzed_at: Optional[str] = None
    status: Literal["draft", "configured", "sandbox_passed", "failed", "deployed"]
    users_synced: int = 0
    last_run: str
    failure_reason: Optional[str] = None
    docs_spec: Optional[DocsSpec] = None
    config: IntegrationConfig
    code_generation: CodeGenerationMeta
    files: List[GeneratedFile] = Field(default_factory=list)
    sandbox: SandboxState
    deployment: DeploymentInfo


class DashboardSummary(BaseModel):
    total: int
    successful: int
    failed: int
    in_pipeline: int
    total_users_synced: int


class IntegrationListResponse(BaseModel):
    summary: DashboardSummary
    integrations: List[IntegrationDetail]


# --- Endpoint Requests & Responses ---


class DocumentationAnalyzeRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
                "app_name": "Calendly",
                "docs_url": "https://developer.calendly.com/api-docs/4b402d5ab3edd-calendly-developer",
                "category": "Scheduling",
                "source_mode": "auto",
            }
        }
    )

    integration_id: Optional[str] = Field(default=None, max_length=100)
    app_name: str = Field(..., min_length=1, max_length=100)
    docs_url: str = Field(..., min_length=1, max_length=500)
    category: Optional[str] = Field(default=None, max_length=60)
    source_mode: Literal["auto", "live", "demo"] = "auto"

    @field_validator("app_name")
    @classmethod
    def clean_app_name(cls, v: str) -> str:
        cleaned = redact_string(v.strip())
        if not cleaned:
            raise ValueError("app_name must not be empty.")
        return cleaned

    @field_validator("docs_url")
    @classmethod
    def validate_and_sanitize_url(cls, v: str) -> str:
        return sanitize_docs_url(v)


class DocumentationAnalyzeResponse(BaseModel):
    analysis_status: Literal["completed"]
    is_demo_fallback: bool = False
    fallback_reason: Optional[str] = None
    docs_spec: DocsSpec
    integration: IntegrationDetail


class IntegrationConfigureRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
                "language": "python",
                "ai_model": "claude-3-5-sonnet",
                "max_retries": 4,
                "page_size": 50,
                "sync_interval": "Every 6 hours",
                "features": {
                    "api_client": True,
                    "auth_setup": True,
                    "users_usage": True,
                    "error_handling": True,
                    "pagination": True,
                    "logging": True,
                },
            }
        }
    )

    integration_id: str = Field(..., min_length=1, max_length=100)
    language: Literal["python", "typescript", "go"] = "python"
    ai_model: Literal["claude-3-5-sonnet", "gpt-4o", "gemini-2-5-pro"] = "claude-3-5-sonnet"
    max_retries: int = Field(default=4, ge=1, le=10)
    page_size: int = Field(default=50, ge=10, le=500)
    sync_interval: str = Field(default="Every 6 hours", min_length=2, max_length=60)
    features: FeatureFlags = Field(default_factory=FeatureFlags)
    invalidate_sandbox: bool = True


class CodeGenerateRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
                "custom_instruction": "Enforce strict 10s request timeout",
                "increment_version": True,
            }
        }
    )

    integration_id: str = Field(..., min_length=1, max_length=100)
    custom_instruction: str = Field(default="", max_length=500)
    increment_version: bool = True

    @field_validator("custom_instruction")
    @classmethod
    def scrub_instruction(cls, v: str) -> str:
        return redact_string(v.strip())


class CodeGenerateResponse(BaseModel):
    integration_id: str
    version: str
    generated_at: str
    language: str
    ai_model: str
    is_demo_generated: bool = True
    generation_provider: str = "deterministic_demo"
    generation_label: str = "Deterministic Demo Generator (No API Key Available)"
    validation: CodeValidateResponse
    files: List[GeneratedFile]
    integration: IntegrationDetail


class CodeValidateRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
            }
        }
    )

    integration_id: Optional[str] = Field(default=None, max_length=100)
    language: Optional[Literal["python", "typescript", "go"]] = None
    files: Optional[List[GeneratedFile]] = None


class SandboxTestRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
                "scenario": "standard",
            }
        }
    )

    integration_id: str = Field(..., min_length=1, max_length=100)
    scenario: Literal["standard", "auth_failure", "rate_limit_failure", "timeout_failure"] = "standard"
    test_id: Optional[
        Literal[
            "auth",
            "connection",
            "users",
            "usage",
            "pagination",
            "rate_limiting",
            "invalid_credentials",
            "api_errors",
            "timeout_handling",
        ]
    ] = None


class SandboxStatusResponse(BaseModel):
    docker_available: bool
    docker_version: Optional[str] = None
    image_ready: bool = False
    sandbox_status: str
    reason: Optional[str] = None
    limits: dict


class SandboxTestResponse(BaseModel):
    integration_id: str
    sandbox_available: bool
    sandbox_status: str
    unavailable_reason: Optional[str] = None
    passed_count: int
    total_count: int
    all_passed: bool
    tests: List[SandboxTestResult]
    logs: List[str]
    audit_logs: List[SandboxAuditLogEntry] = Field(default_factory=list)
    integration: IntegrationDetail


class ReadinessCheck(BaseModel):
    label: str
    passed: bool
    detail: str


class DeploymentApproveRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "integration_id": "int-calendly",
                "human_approved": True,
                "approved_by": "Priya Sharma (Platform Lead)",
                "deploy_now": True,
                "environment": "us-east-1-prod",
            }
        }
    )

    integration_id: str = Field(..., min_length=1, max_length=100)
    human_approved: bool = False
    decision: Optional[Literal["approved", "rejected", "changes_requested"]] = None
    approved_by: str = Field(default="Priya Sharma (Platform Lead)", min_length=1, max_length=120)
    reviewer_comments: str = Field(default="", max_length=1000)
    deploy_now: bool = True
    environment: str = Field(default="us-east-1-prod", min_length=2, max_length=60)

    @field_validator("approved_by", "reviewer_comments")
    @classmethod
    def sanitize_approver(cls, v: str, info: Any) -> str:
        cleaned = redact_string(v.strip())
        if info.field_name == "approved_by" and not cleaned:
            raise ValueError("approved_by must not be empty.")
        return cleaned


class DeploymentApproveResponse(BaseModel):
    integration_id: str
    deployed: bool
    readiness_status: str
    readiness_checks: List[ReadinessCheck]
    deployment: DeploymentInfo
    integration: IntegrationDetail


class SecurityScanRequest(BaseModel):
    integration_id: Optional[str] = Field(default=None, max_length=100)
    language: Optional[Literal["python", "typescript", "go"]] = None
    files: Optional[List[GeneratedFile]] = None


class SecurityScanResponse(BaseModel):
    integration_id: Optional[str] = None
    report: CodeValidateResponse
    integration: Optional[IntegrationDetail] = None


class DebugSuggestion(BaseModel):
    id: str
    test_id: str
    test_name: str
    severity: Literal["critical", "high", "medium", "low"] = "high"
    root_cause: str
    explanation: str
    target_file: str
    original_code: str
    suggested_code: str
    unified_diff: str
    confidence: str = "92%"
    is_demo_generated: bool = True
    generation_label: str = "Demo Mode — No Live AI API Connected (Rule-Based Debugger)"


class DebugAnalyzeRequest(BaseModel):
    integration_id: str = Field(..., min_length=1, max_length=100)
    test_id: Optional[str] = Field(default=None, max_length=60)


class DebugAnalyzeResponse(BaseModel):
    integration_id: str
    failed_count: int
    is_demo_generated: bool = True
    generation_label: str
    suggestions: List[DebugSuggestion]
    version: str


class DebugApplyRequest(BaseModel):
    integration_id: str = Field(..., min_length=1, max_length=100)
    suggestion_id: str = Field(..., min_length=1, max_length=100)
    target_file: str = Field(..., min_length=1, max_length=200)
    patched_code: str = Field(..., min_length=1, max_length=200000)
    explanation_summary: str = Field(default="", max_length=400)
    confirmed: bool = False


class DebugApplyResponse(BaseModel):
    integration_id: str
    previous_version: str
    new_version: str
    applied_file: str
    validation: CodeValidateResponse
    integration: IntegrationDetail


class MonitoringMetricItem(BaseModel):
    integration_id: str
    name: str
    category: str
    status: str
    health: Literal["healthy", "degraded", "failing", "idle"]
    total_requests: int
    successful_requests: int
    failed_requests: int
    last_sync_at: Optional[str] = None
    rate_limit_remaining: str
    rate_limit_ceiling: str
    recent_errors: List[str] = Field(default_factory=list)
    retry_status: str
    telemetry_mode: str = "sample_mock"


class MonitoringResponse(BaseModel):
    summary: Dict[str, Any]
    telemetry_label: str
    items: List[MonitoringMetricItem]


class AuditLogRecord(BaseModel):
    id: int
    integration_id: str
    integration_name: str
    event_type: str
    status: str
    summary: str
    created_at: str


class AuditLogsResponse(BaseModel):
    total: int
    logs: List[AuditLogRecord]

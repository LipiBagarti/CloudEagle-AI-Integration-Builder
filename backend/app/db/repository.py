"""Repository handling SQLite persistence for integrations, files, and sandbox runs."""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import List, Optional

from app.core.exceptions import IntegrationNotFoundError
from app.core.security import redact_string
from app.db.database import SQLiteDatabase, utc_now_str
from app.models.schemas import (
    AuditLogRecord,
    CodeGenerationMeta,
    CodeValidateResponse,
    CodeVersionEntry,
    DashboardSummary,
    DeploymentInfo,
    DocsSpec,
    GeneratedFile,
    IntegrationConfig,
    IntegrationDetail,
    SandboxAuditLogEntry,
    SandboxState,
    SandboxTestResult,
)
from app.services.code_generator import GenerationMetadata
from app.services.sandbox_runner import create_pending_tests


class IntegrationRepository:
    """Data access repository backed by SQLite."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self.db = db

    def _hydrate(self, conn: sqlite3.Connection, row: sqlite3.Row) -> IntegrationDetail:
        integration_id = row["id"]
        docs_spec = DocsSpec.model_validate_json(row["docs_spec_json"]) if row["docs_spec_json"] else None
        config = IntegrationConfig.model_validate_json(row["config_json"])
        deployment = DeploymentInfo.model_validate_json(row["deployment_json"])

        file_rows = conn.execute(
            """
            SELECT path, name, folder, language, module_key, content
            FROM generated_files
            WHERE integration_id = ?
            ORDER BY folder, path
            """,
            (integration_id,),
        ).fetchall()
        files = [
            GeneratedFile(
                path=fr["path"],
                name=fr["name"],
                folder=fr["folder"],
                language=fr["language"],
                module_key=fr["module_key"],
                content=fr["content"],
            )
            for fr in file_rows
        ]

        run_row = conn.execute(
            """
            SELECT last_run_at, environment, sandbox_status, unavailable_reason, tests_json, logs_json
            FROM sandbox_runs
            WHERE integration_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (integration_id,),
        ).fetchone()

        audit_rows = conn.execute(
            """
            SELECT id, event_type, status, summary, created_at
            FROM sandbox_audit_logs
            WHERE integration_id = ?
            ORDER BY id DESC
            LIMIT 25
            """,
            (integration_id,),
        ).fetchall()
        audit_logs = [
            SandboxAuditLogEntry(
                id=ar["id"],
                event_type=ar["event_type"],
                status=ar["status"],
                summary=redact_string(ar["summary"]),
                created_at=ar["created_at"],
            )
            for ar in audit_rows
        ]

        if run_row:
            tests = [SandboxTestResult(**t) for t in json.loads(run_row["tests_json"])]
            logs = [redact_string(str(line)) for line in json.loads(run_row["logs_json"])]
            sandbox = SandboxState(
                last_run_at=run_row["last_run_at"],
                environment=run_row["environment"],
                sandbox_status=run_row["sandbox_status"] or "completed",
                unavailable_reason=run_row["unavailable_reason"],
                tests=tests,
                logs=logs,
                audit_logs=audit_logs,
            )
        else:
            sandbox = SandboxState(
                last_run_at=None,
                sandbox_status="ready",
                tests=create_pending_tests(row["name"]),
                logs=["[init] Sandbox container idle. Run verification tests before deploy."],
                audit_logs=audit_logs,
            )

        raw_code_meta = {}
        if "code_meta_json" in row.keys() and row["code_meta_json"]:
            try:
                raw_code_meta = json.loads(row["code_meta_json"])
            except json.JSONDecodeError:
                raw_code_meta = {}

        validation_obj = None
        if isinstance(raw_code_meta.get("validation"), dict):
            validation_obj = CodeValidateResponse.model_validate(raw_code_meta["validation"])

        raw_history = raw_code_meta.get("version_history")
        version_history: List[CodeVersionEntry] = []
        if isinstance(raw_history, list) and raw_history:
            for item in raw_history:
                if isinstance(item, dict):
                    version_history.append(CodeVersionEntry.model_validate(item))
        elif row["code_generated_at"]:
            version_history.append(
                CodeVersionEntry(
                    version=row["code_version"],
                    generated_at=row["code_generated_at"],
                    summary=f"Generated {row['code_version']} ({len(files)} files)",
                    source="code_generation",
                )
            )

        return IntegrationDetail(
            id=integration_id,
            name=row["name"],
            category=row["category"],
            docs_url=row["docs_url"],
            docs_status=row["docs_status"],
            analyzed_at=row["analyzed_at"],
            status=row["status"],
            users_synced=row["users_synced"],
            last_run=row["last_run"],
            failure_reason=row["failure_reason"],
            docs_spec=docs_spec,
            config=config,
            code_generation=CodeGenerationMeta(
                version=row["code_version"],
                generated_at=row["code_generated_at"],
                custom_instruction=row["custom_instruction"] or "",
                is_demo_generated=raw_code_meta.get("is_demo_generated", True),
                generation_provider=raw_code_meta.get("generation_provider", "deterministic_demo"),
                generation_label=raw_code_meta.get(
                    "generation_label",
                    "Demo Mode — No Live AI API Connected (Deterministic Demo Generator)",
                ),
                validation=validation_obj,
                version_history=version_history,
            ),
            files=files,
            sandbox=sandbox,
            deployment=deployment,
        )

    def list_integrations(self) -> tuple[DashboardSummary, List[IntegrationDetail]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM integrations ORDER BY sort_order ASC, created_at DESC;"
            ).fetchall()
            items = [self._hydrate(conn, r) for r in rows]
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

        summary = DashboardSummary(
            total=len(items),
            successful=sum(1 for i in items if i.status == "deployed"),
            failed=sum(1 for i in items if i.status == "failed"),
            in_pipeline=sum(
                1 for i in items if i.status in ("draft", "configured", "sandbox_passed")
            ),
            total_users_synced=sum(i.users_synced for i in items),
        )
        return summary, items

    def get_integration(self, integration_id: str) -> IntegrationDetail:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT * FROM integrations WHERE id = ?;", (integration_id,)
            ).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)
            return self._hydrate(conn, row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def upsert_documentation_analysis(
        self,
        integration_id: Optional[str],
        app_name: str,
        docs_url: str,
        category: str,
        docs_spec: DocsSpec,
        initial_files: List[GeneratedFile],
        gen_meta: Optional[GenerationMetadata] = None,
        validation: Optional[CodeValidateResponse] = None,
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            existing = None
            if integration_id:
                existing = conn.execute(
                    "SELECT * FROM integrations WHERE id = ?;", (integration_id,)
                ).fetchone()

            existing_history = self._read_history(existing["code_meta_json"]) if existing else []
            version_to_record = existing["code_version"] if existing else "v1.0"
            next_history = [
                CodeVersionEntry(
                    version=version_to_record,
                    generated_at=now,
                    summary=f"Analyzed {app_name} docs ({len(docs_spec.endpoints)} endpoints) and built {len(initial_files)} files",
                    source="doc_analysis",
                ),
                *existing_history,
            ][:20]
            code_meta_json = self._serialize_code_meta(gen_meta, validation, next_history)

            target_id = integration_id or f"int-{uuid.uuid4().hex[:10]}"

            if existing:
                next_status = "configured" if existing["status"] == "draft" else existing["status"]
                conn.execute(
                    """
                    UPDATE integrations
                    SET name = ?, category = ?, docs_url = ?, docs_status = 'completed',
                        analyzed_at = ?, status = ?, last_run = 'Docs analyzed',
                        docs_spec_json = ?, code_meta_json = COALESCE(?, code_meta_json), updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        app_name,
                        category,
                        docs_url,
                        now,
                        next_status,
                        docs_spec.model_dump_json(),
                        code_meta_json,
                        now,
                        target_id,
                    ),
                )
            else:
                default_cfg = IntegrationConfig()
                default_deploy = DeploymentInfo(
                    human_approved=False,
                    approved_by="Priya Sharma (Platform Lead)",
                    deployed_at=None,
                    environment="us-east-1-prod",
                    webhook_endpoint=f"https://hooks.integrateai.io/v1/sync/{target_id}",
                )
                conn.execute(
                    """
                    INSERT INTO integrations (
                        id, name, category, docs_url, docs_status, analyzed_at,
                        status, users_synced, last_run, failure_reason,
                        docs_spec_json, config_json, code_version, code_generated_at,
                        custom_instruction, code_meta_json, deployment_json, sort_order, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'completed', ?, 'configured', 0, 'Docs analyzed', NULL, ?, ?, 'v1.0', ?, '', ?, ?, 0, ?, ?)
                    """,
                    (
                        target_id,
                        app_name,
                        category,
                        docs_url,
                        now,
                        docs_spec.model_dump_json(),
                        default_cfg.model_dump_json(),
                        now,
                        code_meta_json,
                        default_deploy.model_dump_json(),
                        now,
                        now,
                    ),
                )
                pending = create_pending_tests(app_name)
                conn.execute(
                    """
                    INSERT INTO sandbox_runs (
                        integration_id, last_run_at, environment, tests_json, logs_json,
                        passed_count, total_count, created_at
                    ) VALUES (?, NULL, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        target_id,
                        "Isolated Sandbox Vault (mock-live-replay)",
                        json.dumps([t.model_dump() for t in pending]),
                        json.dumps(["[init] Docs parsed. Ready to configure and test in sandbox."]),
                        len(pending),
                        now,
                    ),
                )

            self._replace_files(conn, target_id, initial_files)
            self._insert_audit_row(
                conn,
                target_id,
                "DOC_ANALYZED",
                "completed",
                f"Analyzed {app_name} documentation ({docs_spec.extraction_source}, {len(docs_spec.endpoints)} endpoints).",
                now,
            )
            if validation:
                self._insert_audit_row(
                    conn,
                    target_id,
                    "SECURITY_SCAN",
                    "passed" if not validation.sandbox_blocked else "blocked",
                    validation.summary,
                    now,
                )
            conn.commit()
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (target_id,)).fetchone()
            return self._hydrate(conn, row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def update_configuration(
        self,
        integration_id: str,
        config: IntegrationConfig,
        regenerated_files: List[GeneratedFile],
        invalidate_sandbox: bool = True,
        gen_meta: Optional[GenerationMetadata] = None,
        validation: Optional[CodeValidateResponse] = None,
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)

            code_meta_json = self._serialize_code_meta(
                gen_meta, validation, self._read_history(row["code_meta_json"])
            )
            deploy = DeploymentInfo.model_validate_json(row["deployment_json"])
            next_status = row["status"]

            if invalidate_sandbox:
                deploy.human_approved = False
                deploy.approval_decision = "pending"
                if next_status != "deployed":
                    next_status = "configured"
                pending = create_pending_tests(row["name"])
                conn.execute(
                    """
                    INSERT INTO sandbox_runs (
                        integration_id, last_run_at, environment, tests_json, logs_json,
                        passed_count, total_count, created_at
                    ) VALUES (?, NULL, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        integration_id,
                        "Isolated Sandbox Vault (mock-live-replay)",
                        json.dumps([t.model_dump() for t in pending]),
                        json.dumps(["[config-change] Module configuration updated. Re-run sandbox tests."]),
                        len(pending),
                        now,
                    ),
                )

            conn.execute(
                """
                UPDATE integrations
                SET config_json = ?, status = ?, deployment_json = ?,
                    code_generated_at = ?, code_meta_json = COALESCE(?, code_meta_json),
                    last_run = 'Config updated', updated_at = ?
                WHERE id = ?
                """,
                (
                    config.model_dump_json(),
                    next_status,
                    deploy.model_dump_json(),
                    now,
                    code_meta_json,
                    now,
                    integration_id,
                ),
            )
            self._replace_files(conn, integration_id, regenerated_files)
            self._insert_audit_row(
                conn,
                integration_id,
                "CONFIG_UPDATED",
                "completed",
                f"Updated runtime config ({config.language}, retries={config.max_retries}, page_size={config.page_size}).",
                now,
            )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            return self._hydrate(conn, updated_row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def save_generated_code(
        self,
        integration_id: str,
        version: str,
        custom_instruction: str,
        files: List[GeneratedFile],
        gen_meta: Optional[GenerationMetadata] = None,
        validation: Optional[CodeValidateResponse] = None,
        source_event: str = "CODE_GENERATED",
        summary_note: Optional[str] = None,
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)

            existing_meta = self._read_meta_dict(row["code_meta_json"])
            resolved_meta = gen_meta or GenerationMetadata(
                is_demo_generated=bool(existing_meta.get("is_demo_generated", True)),
                generation_provider=str(existing_meta.get("generation_provider", "deterministic_demo")),
                generation_label=str(
                    existing_meta.get(
                        "generation_label",
                        "Demo Mode — No Live AI API Connected (Deterministic Demo Generator)",
                    )
                ),
            )
            existing_history = self._read_history(row["code_meta_json"])
            next_history = [
                CodeVersionEntry(
                    version=version,
                    generated_at=now,
                    summary=summary_note or f"Version {version} generated ({len(files)} files)",
                    source="ai_debug_fix" if source_event == "CODE_FIX_APPLIED" else "code_generation",
                ),
                *existing_history,
            ][:20]
            code_meta_json = self._serialize_code_meta(resolved_meta, validation, next_history)

            deploy = DeploymentInfo.model_validate_json(row["deployment_json"])
            next_status = row["status"]
            if source_event == "CODE_FIX_APPLIED":
                deploy.human_approved = False
                deploy.approval_decision = "pending"
                if next_status != "deployed":
                    next_status = "configured"

            conn.execute(
                """
                UPDATE integrations
                SET code_version = ?, code_generated_at = ?, custom_instruction = ?,
                    code_meta_json = COALESCE(?, code_meta_json),
                    status = ?, deployment_json = ?,
                    last_run = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    version,
                    now,
                    custom_instruction,
                    code_meta_json,
                    next_status,
                    deploy.model_dump_json(),
                    summary_note or f"Code {version} generated",
                    now,
                    integration_id,
                ),
            )
            self._replace_files(conn, integration_id, files)
            self._insert_audit_row(
                conn,
                integration_id,
                source_event,
                "completed",
                summary_note or f"Generated connector code {version} ({len(files)} files).",
                now,
            )
            if validation:
                self._insert_audit_row(
                    conn,
                    integration_id,
                    "SECURITY_SCAN",
                    "passed" if not validation.sandbox_blocked else "blocked",
                    validation.summary,
                    now,
                )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            return self._hydrate(conn, updated_row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def save_security_scan(
        self,
        integration_id: str,
        report: CodeValidateResponse,
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)

            raw_meta = self._read_meta_dict(row["code_meta_json"])
            raw_meta["validation"] = report.model_dump()
            conn.execute(
                """
                UPDATE integrations
                SET code_meta_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(raw_meta), now, integration_id),
            )
            self._insert_audit_row(
                conn,
                integration_id,
                "SECURITY_SCAN",
                "blocked" if report.sandbox_blocked else "passed",
                report.summary,
                now,
            )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            return self._hydrate(conn, updated_row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    @staticmethod
    def _read_meta_dict(raw_json: Optional[str]) -> dict:
        if not raw_json:
            return {}
        try:
            parsed = json.loads(raw_json)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    @classmethod
    def _read_history(cls, raw_json: Optional[str]) -> List[CodeVersionEntry]:
        meta = cls._read_meta_dict(raw_json)
        items = meta.get("version_history") or []
        out: List[CodeVersionEntry] = []
        for entry in items:
            if isinstance(entry, dict):
                out.append(CodeVersionEntry.model_validate(entry))
        return out

    @staticmethod
    def _insert_audit_row(
        conn: sqlite3.Connection,
        integration_id: str,
        event_type: str,
        status: str,
        summary: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO sandbox_audit_logs (
                integration_id, event_type, status, summary, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (integration_id, event_type, status, redact_string(summary), created_at),
        )

    @staticmethod
    def _serialize_code_meta(
        gen_meta: Optional[GenerationMetadata],
        validation: Optional[CodeValidateResponse],
        version_history: Optional[List[CodeVersionEntry]] = None,
    ) -> Optional[str]:
        if gen_meta is None and validation is None and version_history is None:
            return None
        return json.dumps(
            {
                "is_demo_generated": gen_meta.is_demo_generated if gen_meta else True,
                "generation_provider": gen_meta.generation_provider if gen_meta else "deterministic_demo",
                "generation_label": (
                    gen_meta.generation_label
                    if gen_meta
                    else "Demo Mode — No Live AI API Connected (Deterministic Demo Generator)"
                ),
                "validation": validation.model_dump() if validation else None,
                "version_history": [v.model_dump() for v in (version_history or [])],
            }
        )

    def record_sandbox_run(
        self,
        integration_id: str,
        tests: List[SandboxTestResult],
        logs: List[str],
        sandbox_status: str = "completed",
        unavailable_reason: Optional[str] = None,
        audit_event: str = "SANDBOX_EXECUTION_COMPLETED",
        audit_summary: str = "",
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)

            passed_count = sum(1 for t in tests if t.status == "passed")
            all_passed = len(tests) > 0 and passed_count == len(tests)
            any_failed = any(t.status in ("failed", "blocked") for t in tests)
            unavailable = sandbox_status in ("unavailable", "unsupported_runtime", "security_blocked", "timeout", "execution_error")

            deploy = DeploymentInfo.model_validate_json(row["deployment_json"])
            next_status = row["status"]
            failure_reason = None

            if any_failed or unavailable:
                if any_failed or sandbox_status == "security_blocked":
                    next_status = "failed"
                    failed_item = next((t for t in tests if t.status in ("failed", "blocked")), None)
                    failure_reason = redact_string(
                        unavailable_reason
                        or (failed_item.summary if failed_item else "Sandbox check failed")
                    )
                else:
                    if row["status"] != "deployed":
                        next_status = "configured"
                    failure_reason = redact_string(unavailable_reason or "Sandbox unavailable")
                deploy.human_approved = False
                deploy.approval_decision = "pending"
            elif all_passed:
                next_status = "deployed" if row["status"] == "deployed" else "sandbox_passed"

            safe_logs = [redact_string(str(line)) for line in logs]
            safe_reason = redact_string(unavailable_reason) if unavailable_reason else None
            safe_audit = redact_string(audit_summary or f"{passed_count}/{len(tests)} checks")

            conn.execute(
                """
                INSERT INTO sandbox_runs (
                    integration_id, last_run_at, environment, sandbox_status, unavailable_reason,
                    tests_json, logs_json, passed_count, total_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    integration_id,
                    now,
                    "Isolated Docker Sandbox (--network=none, --read-only)",
                    sandbox_status,
                    safe_reason,
                    json.dumps([t.model_dump() for t in tests]),
                    json.dumps(safe_logs),
                    passed_count,
                    len(tests),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO sandbox_audit_logs (
                    integration_id, event_type, status, summary, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    integration_id,
                    audit_event,
                    sandbox_status if unavailable else ("passed" if all_passed else "failed"),
                    safe_audit,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE integrations
                SET status = ?, failure_reason = ?, deployment_json = ?,
                    last_run = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    next_status,
                    failure_reason,
                    deploy.model_dump_json(),
                    "Security blocked"
                    if sandbox_status == "security_blocked"
                    else ("Sandbox unavailable" if sandbox_status == "unavailable" else "Sandbox verified"),
                    now,
                    integration_id,
                ),
            )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            return self._hydrate(conn, updated_row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def record_audit_event(
        self,
        integration_id: str,
        event_type: str,
        status: str,
        summary: str,
    ) -> None:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            conn.execute(
                """
                INSERT INTO sandbox_audit_logs (
                    integration_id, event_type, status, summary, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (integration_id, event_type, status, redact_string(summary), now),
            )
            conn.commit()
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def update_deployment(
        self,
        integration_id: str,
        human_approved: bool,
        approved_by: str,
        environment: str,
        deploy_now: bool,
        decision: Optional[str] = None,
        reviewer_comments: str = "",
    ) -> IntegrationDetail:
        now = utc_now_str()
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            if not row:
                raise IntegrationNotFoundError(integration_id)

            deploy = DeploymentInfo.model_validate_json(row["deployment_json"])
            effective_decision = decision or ("approved" if human_approved else "pending")
            deploy.approval_decision = effective_decision  # type: ignore[assignment]
            deploy.human_approved = bool(human_approved and effective_decision == "approved")
            deploy.approved_by = approved_by
            deploy.reviewer_comments = redact_string(reviewer_comments)
            deploy.reviewed_at = now
            deploy.environment = environment

            next_status = row["status"]
            users_synced = row["users_synced"]
            last_run = row["last_run"]
            failure_reason = row["failure_reason"]

            if effective_decision == "rejected":
                if next_status != "deployed":
                    next_status = "failed"
                failure_reason = redact_string(
                    f"Production approval rejected by {approved_by}: {reviewer_comments or 'No comment provided'}"
                )
                last_run = "Approval rejected"
            elif effective_decision == "changes_requested":
                if next_status != "deployed":
                    next_status = "configured"
                last_run = "Changes requested"
            elif deploy_now:
                deploy.deployed_at = now
                next_status = "deployed"
                users_synced = users_synced if users_synced > 0 else 124
                last_run = "Deployed just now"
                failure_reason = None
            elif effective_decision == "approved":
                last_run = f"Approved by {approved_by}"

            conn.execute(
                """
                UPDATE integrations
                SET status = ?, users_synced = ?, last_run = ?, failure_reason = ?,
                    deployment_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    next_status,
                    users_synced,
                    last_run,
                    failure_reason,
                    deploy.model_dump_json(),
                    now,
                    integration_id,
                ),
            )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM integrations WHERE id = ?;", (integration_id,)).fetchone()
            return self._hydrate(conn, updated_row)
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def list_all_audit_logs(
        self,
        integration_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: int = 200,
    ) -> List[AuditLogRecord]:
        conn = self.db.connect()
        try:
            clauses = []
            params: list = []
            if integration_id:
                clauses.append("a.integration_id = ?")
                params.append(integration_id)
            if event_type:
                clauses.append("a.event_type = ?")
                params.append(event_type)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = conn.execute(
                f"""
                SELECT a.id, a.integration_id, i.name AS integration_name,
                       a.event_type, a.status, a.summary, a.created_at
                FROM sandbox_audit_logs a
                JOIN integrations i ON i.id = a.integration_id
                {where_sql}
                ORDER BY a.id DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
            return [
                AuditLogRecord(
                    id=r["id"],
                    integration_id=r["integration_id"],
                    integration_name=r["integration_name"],
                    event_type=r["event_type"],
                    status=r["status"],
                    summary=redact_string(r["summary"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]
        finally:
            if self.db.database_path != ":memory:":
                conn.close()

    def _replace_files(
        self,
        conn: sqlite3.Connection,
        integration_id: str,
        files: List[GeneratedFile],
    ) -> None:
        conn.execute("DELETE FROM generated_files WHERE integration_id = ?;", (integration_id,))
        for f in files:
            conn.execute(
                """
                INSERT INTO generated_files (
                    integration_id, path, name, folder, language, module_key, content
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (integration_id, f.path, f.name, f.folder, f.language, f.module_key, f.content),
            )

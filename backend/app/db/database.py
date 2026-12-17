"""SQLite connection manager, schema initialization, and initial demo seeding."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.core.logging import get_logger
from app.models.schemas import DeploymentInfo, FeatureFlags, IntegrationConfig
from app.services.code_generator import generate_code_with_validation
from app.services.doc_analyzer import extract_docs_specification
from app.services.sandbox_runner import create_seeded_demo_tests

logger = get_logger("integrateai.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS integrations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    docs_url TEXT NOT NULL,
    docs_status TEXT NOT NULL,
    analyzed_at TEXT,
    status TEXT NOT NULL,
    users_synced INTEGER NOT NULL DEFAULT 0,
    last_run TEXT NOT NULL,
    failure_reason TEXT,
    docs_spec_json TEXT,
    config_json TEXT NOT NULL,
    code_version TEXT NOT NULL DEFAULT 'v1.0',
    code_generated_at TEXT,
    custom_instruction TEXT NOT NULL DEFAULT '',
    code_meta_json TEXT,
    deployment_json TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS generated_files (
    integration_id TEXT NOT NULL,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    folder TEXT NOT NULL,
    language TEXT NOT NULL,
    module_key TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (integration_id, path),
    FOREIGN KEY (integration_id) REFERENCES integrations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sandbox_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    integration_id TEXT NOT NULL,
    last_run_at TEXT,
    environment TEXT NOT NULL,
    sandbox_status TEXT NOT NULL DEFAULT 'completed',
    unavailable_reason TEXT,
    tests_json TEXT NOT NULL,
    logs_json TEXT NOT NULL,
    passed_count INTEGER NOT NULL DEFAULT 0,
    total_count INTEGER NOT NULL DEFAULT 9,
    created_at TEXT NOT NULL,
    FOREIGN KEY (integration_id) REFERENCES integrations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sandbox_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    integration_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (integration_id) REFERENCES integrations(id) ON DELETE CASCADE
);
"""


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


class SQLiteDatabase:
    """Thread-safe SQLite database manager supporting file and in-memory DBs."""

    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        self._memory_conn: sqlite3.Connection | None = None
        if database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        if self.database_path == ":memory:":
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._memory_conn.row_factory = sqlite3.Row
                self._memory_conn.execute("PRAGMA foreign_keys = ON;")
            return self._memory_conn

        conn = sqlite3.connect(self.database_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def session(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if self.database_path != ":memory:":
                conn.close()

    def init_schema(self) -> None:
        conn = self.connect()
        try:
            conn.executescript(SCHEMA_SQL)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(integrations);").fetchall()}
            if "code_meta_json" not in cols:
                conn.execute("ALTER TABLE integrations ADD COLUMN code_meta_json TEXT;")
            sbx_cols = {r[1] for r in conn.execute("PRAGMA table_info(sandbox_runs);").fetchall()}
            if "sandbox_status" not in sbx_cols:
                conn.execute("ALTER TABLE sandbox_runs ADD COLUMN sandbox_status TEXT NOT NULL DEFAULT 'completed';")
            if "unavailable_reason" not in sbx_cols:
                conn.execute("ALTER TABLE sandbox_runs ADD COLUMN unavailable_reason TEXT;")
            conn.commit()
            self._seed_if_empty(conn)
        finally:
            if self.database_path != ":memory:":
                conn.close()

    def reset_demo_seed(self) -> None:
        conn = self.connect()
        try:
            conn.execute("DELETE FROM sandbox_audit_logs;")
            conn.execute("DELETE FROM sandbox_runs;")
            conn.execute("DELETE FROM generated_files;")
            conn.execute("DELETE FROM integrations;")
            conn.commit()
            self._seed_if_empty(conn)
        finally:
            if self.database_path != ":memory:":
                conn.close()

    def _seed_if_empty(self, conn: sqlite3.Connection) -> None:
        count = conn.execute("SELECT COUNT(*) FROM integrations;").fetchone()[0]
        if count > 0:
            return

        logger.info("Seeding initial SQLite demo integrations")
        now = utc_now_str()

        seed_items = [
            {
                "id": "int-calendly",
                "name": "Calendly",
                "category": "Scheduling",
                "docs_url": "https://developer.calendly.com/api-docs/4b402d5ab3edd-calendly-developer",
                "status": "sandbox_passed",
                "users_synced": 148,
                "last_run": "12 mins ago",
                "language": "python",
                "ai_model": "claude-3-5-sonnet",
                "max_retries": 4,
                "page_size": 50,
                "sync_interval": "Every 6 hours",
                "version": "v1.2",
                "scenario": "standard",
                "human_approved": False,
                "approved_by": "Priya Sharma (Platform Lead)",
                "deployed_at": None,
                "failure_reason": None,
            },
            {
                "id": "int-slack",
                "name": "Slack Enterprise",
                "category": "Collaboration",
                "docs_url": "https://api.slack.com/methods",
                "status": "deployed",
                "users_synced": 1420,
                "last_run": "24 mins ago",
                "language": "python",
                "ai_model": "claude-3-5-sonnet",
                "max_retries": 5,
                "page_size": 100,
                "sync_interval": "Every 4 hours",
                "version": "v2.4",
                "scenario": "standard",
                "human_approved": True,
                "approved_by": "Alex Rivera (SecOps)",
                "deployed_at": "2026-12-15 09:24 UTC",
                "failure_reason": None,
            },
            {
                "id": "int-hubspot",
                "name": "HubSpot CRM",
                "category": "Sales & Marketing",
                "docs_url": "https://developers.hubspot.com/docs/api/settings/user-provisioning",
                "status": "failed",
                "users_synced": 0,
                "last_run": "1 hour ago",
                "language": "typescript",
                "ai_model": "gpt-4o",
                "max_retries": 3,
                "page_size": 50,
                "sync_interval": "Daily at 02:00 UTC",
                "version": "v1.1",
                "scenario": "auth_failure",
                "human_approved": False,
                "approved_by": "Priya Sharma (Platform Lead)",
                "deployed_at": None,
                "failure_reason": "401 Unauthorized: OAuth refresh token revoked or missing read scope for HubSpot CRM.",
            },
            {
                "id": "int-figma",
                "name": "Figma Organization",
                "category": "Design",
                "docs_url": "https://www.figma.com/developers/api",
                "status": "deployed",
                "users_synced": 215,
                "last_run": "45 mins ago",
                "language": "python",
                "ai_model": "claude-3-5-sonnet",
                "max_retries": 4,
                "page_size": 100,
                "sync_interval": "Every 12 hours",
                "version": "v1.5",
                "scenario": "standard",
                "human_approved": True,
                "approved_by": "Priya Sharma (Platform Lead)",
                "deployed_at": "2026-12-14 11:30 UTC",
                "failure_reason": None,
            },
            {
                "id": "int-linear",
                "name": "Linear",
                "category": "Engineering",
                "docs_url": "https://developers.linear.app/docs/graphql/working-with-the-graphql-api",
                "status": "deployed",
                "users_synced": 312,
                "last_run": "1 hour ago",
                "language": "go",
                "ai_model": "gemini-2-5-pro",
                "max_retries": 3,
                "page_size": 50,
                "sync_interval": "Every 6 hours",
                "version": "v1.0",
                "scenario": "standard",
                "human_approved": True,
                "approved_by": "Marcus Chen (Infra)",
                "deployed_at": "2026-12-12 16:22 UTC",
                "failure_reason": None,
            },
            {
                "id": "int-notion",
                "name": "Notion Workspace",
                "category": "Knowledge Base",
                "docs_url": "https://developers.notion.com/reference/intro",
                "status": "deployed",
                "users_synced": 890,
                "last_run": "2 hours ago",
                "language": "python",
                "ai_model": "claude-3-5-sonnet",
                "max_retries": 5,
                "page_size": 100,
                "sync_interval": "Every 6 hours",
                "version": "v1.3",
                "scenario": "standard",
                "human_approved": True,
                "approved_by": "Priya Sharma (Platform Lead)",
                "deployed_at": "2026-12-10 08:58 UTC",
                "failure_reason": None,
            },
            {
                "id": "int-zoom",
                "name": "Zoom Workplace",
                "category": "Video Conferencing",
                "docs_url": "https://developers.zoom.us/docs/api/",
                "status": "deployed",
                "users_synced": 1104,
                "last_run": "3 hours ago",
                "language": "python",
                "ai_model": "gpt-4o",
                "max_retries": 4,
                "page_size": 300,
                "sync_interval": "Daily at 00:00 UTC",
                "version": "v1.4",
                "scenario": "standard",
                "human_approved": True,
                "approved_by": "Alex Rivera (SecOps)",
                "deployed_at": "2026-12-09 14:40 UTC",
                "failure_reason": None,
            },
        ]

        for idx, item in enumerate(seed_items):
            spec, _ = extract_docs_specification(item["name"], item["docs_url"])
            cfg = IntegrationConfig(
                language=item["language"],
                ai_model=item["ai_model"],
                max_retries=item["max_retries"],
                page_size=item["page_size"],
                sync_interval=item["sync_interval"],
                features=FeatureFlags(),
            )
            deploy_info = DeploymentInfo(
                human_approved=item["human_approved"],
                approval_decision="approved" if item["human_approved"] else "pending",
                approved_by=item["approved_by"],
                reviewed_at=now if item["human_approved"] else None,
                deployed_at=item["deployed_at"],
                environment="us-east-1-prod",
                webhook_endpoint=f"https://hooks.integrateai.io/v1/sync/{item['id']}",
            )
            files, gen_meta, validation = generate_code_with_validation(
                app_name=item["name"],
                docs_url=item["docs_url"],
                docs_spec=spec,
                config=cfg,
                version=item["version"],
            )
            code_meta_payload = json.dumps(
                {
                    "is_demo_generated": gen_meta.is_demo_generated,
                    "generation_provider": gen_meta.generation_provider,
                    "generation_label": gen_meta.generation_label,
                    "validation": validation.model_dump(),
                    "version_history": [
                        {
                            "version": item["version"],
                            "generated_at": now,
                            "summary": f"Seeded baseline {cfg.language} connector ({len(files)} files)",
                            "source": "code_generation",
                        }
                    ],
                }
            )
            conn.execute(
                """
                INSERT INTO integrations (
                    id, name, category, docs_url, docs_status, analyzed_at,
                    status, users_synced, last_run, failure_reason,
                    docs_spec_json, config_json, code_version, code_generated_at,
                    custom_instruction, code_meta_json, deployment_json, sort_order, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    item["name"],
                    item["category"],
                    item["docs_url"],
                    "completed",
                    now,
                    item["status"],
                    item["users_synced"],
                    item["last_run"],
                    item["failure_reason"],
                    spec.model_dump_json(),
                    cfg.model_dump_json(),
                    item["version"],
                    now,
                    "",
                    code_meta_payload,
                    deploy_info.model_dump_json(),
                    idx + 1,
                    now,
                    now,
                ),
            )
            for f in files:
                conn.execute(
                    """
                    INSERT INTO generated_files (
                        integration_id, path, name, folder, language, module_key, content
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (item["id"], f.path, f.name, f.folder, f.language, f.module_key, f.content),
                )

            tests, logs = create_seeded_demo_tests(
                app_name=item["name"],
                scenario=item["scenario"],
            )
            passed_count = sum(1 for t in tests if t.status == "passed")
            conn.execute(
                """
                INSERT INTO sandbox_runs (
                    integration_id, last_run_at, environment, sandbox_status, unavailable_reason,
                    tests_json, logs_json, passed_count, total_count, created_at
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    now,
                    "Isolated Docker Sandbox (Seeded Snapshot)",
                    "completed",
                    json.dumps([t.model_dump() for t in tests]),
                    json.dumps(logs),
                    passed_count,
                    len(tests),
                    now,
                ),
            )
            for ev_type, ev_status, ev_summary in (
                (
                    "DOC_ANALYZED",
                    "completed",
                    f"Analyzed {item['name']} docs ({len(spec.endpoints)} endpoints via {spec.extraction_source}).",
                ),
                (
                    "CODE_GENERATED",
                    "completed",
                    f"Generated {item['version']} {cfg.language} package ({len(files)} files).",
                ),
                (
                    "SECURITY_SCAN",
                    "passed" if not validation.sandbox_blocked else "blocked",
                    validation.summary,
                ),
                (
                    "SANDBOX_EXECUTION_COMPLETED" if passed_count == len(tests) else "SANDBOX_EXECUTION_FAILED",
                    "passed" if passed_count == len(tests) else "failed",
                    f"Sandbox verification snapshot ({passed_count}/{len(tests)} checks passed).",
                ),
            ):
                conn.execute(
                    """
                    INSERT INTO sandbox_audit_logs (
                        integration_id, event_type, status, summary, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (item["id"], ev_type, ev_status, ev_summary, now),
                )
        conn.commit()

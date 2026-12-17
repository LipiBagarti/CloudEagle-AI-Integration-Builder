# IntegrateAI – AI-Powered SaaS Integration Builder

IntegrateAI is a full-stack SaaS integration builder prototype built with **React + Vite + Tailwind CSS + Monaco Editor** on the frontend and **Python FastAPI + SQLite + Docker Sandbox** on the backend. It demonstrates an end-to-end governed workflow:

`API Documentation -> AI Code Generation -> Security Scanning -> Sandbox Testing -> AI Debugging -> Human Approval -> Production Readiness` (+ **Integration Monitoring** & **Audit Logs**).

---

## Architecture Overview

```text
├── src/                        # React + Vite frontend (navy/white/violet design system)
│   ├── components/             # AppShell navigation, PageHeader, StatusBadge, ui/ primitives
│   ├── context/                # IntegrationContext (FastAPI sync + honest offline fallback)
│   ├── pages/                  # Dashboard, Connect App, Configure, Code Generation, Security Scan,
│   │                           # Sandbox Testing, AI Debug & Fix, Production Approval, Monitoring, Audit Logs
│   ├── services/apiClient.js   # Typed HTTP client & snake_case/camelCase DTO mapper
│   └── utils/                  # Local Monaco workers, deterministic codegen & URL validation
├── tests/                      # Node frontend unit tests (`npm test`)
├── backend/                    # Modular Python FastAPI backend
│   ├── app/
│   │   ├── api/routes/         # health, integrations, documentation, configuration, codegen,
│   │   │                       # security, sandbox, debug, deployment, operations (monitoring/audit)
│   │   ├── core/               # config, exceptions, structured JSON logging, secret/SSRF security
│   │   ├── db/                 # SQLite schema, migrations, demo seeding, repository
│   │   ├── fixtures/           # Sample OpenAPI JSON/YAML & HTML fixtures (for Demo/Fallback mode)
│   │   ├── models/schemas.py   # Pydantic v2 request/response schemas
│   │   └── services/           # SSRF URL fetcher, OpenAPI/HTML parsers, LLM provider abstraction,
│   │                           # codegen, 7-point security scanner, Docker sandbox, AI debugger, monitoring
│   ├── sandbox/Dockerfile      # Non-root Python 3.12 isolated sandbox container image
│   ├── requirements.txt        # Pinned backend Python dependencies
│   └── tests/                  # Pytest unit & API integration tests
├── .env.example                # Frontend optional env variables
├── backend/.env.example        # Backend configuration & optional LLM provider keys
└── .gitignore
```

---

## Key Capabilities & Honest Safeguards

- **API Documentation Analyzer (`/connect`)**: Accepts OpenAPI JSON/YAML and HTML references; blocks SSRF (localhost, private/CGNAT IPs, internal DNS, obfuscated IPs, DNS rebinding, redirect loops); searches extracted endpoints; parses live URLs first and clearly labels Demo Fallback when offline.
- **AI Code Generation (`/code`)**: Synthesizes modular Python packages (`client.py`, `auth.py`, `users.py`, `usage.py`, `pagination.py`, `exceptions.py`, `logger.py`, `requirements.txt`, `README.md`, `.env.example`) plus TypeScript/Go options. Displays **"Demo Mode — No Live AI API Connected"** when no LLM key is configured.
- **Security Scan (`/security`)**: Checks hardcoded keys/passwords, exposed secrets, unsafe AST/exec/subprocess primitives, insecure HTTP/disabled TLS verification, risky dependencies, excessive scopes, and sensitive logging. Scores `0–100` (`A`–`F`) and **blocks sandbox execution** on critical findings.
- **Sandbox Testing (`/sandbox`)**: Executes 9 verification tests (`auth`, `connection`, `users`, `usage`, `pagination`, `rate_limiting`, `invalid_credentials`, `api_errors`, `timeout_handling`) inside an ephemeral `--network=none --read-only` Docker container with mock fixtures. **Refuses host execution** and reports `Sandbox Unavailable` if Docker is absent.
- **AI Debug & Fix (`/debug`)**: Explains failing/blocked tests, shows unified + side-by-side diffs, requires explicit user confirmation before applying versioned patches (`v1.x -> v1.y`), and never modifies live production state. Clearly labels demo-generated diagnostics when no live LLM key is set.
- **Production Approval (`/deploy`)**: Enforces all mandatory sandbox tests and 0 critical security findings prior to human sign-off (`Approve`, `Changes`, `Reject`). Never auto-deploys; distinguishes `Ready for Approval`, `Approved`, and manually triggered `Deployed`.
- **Integration Monitoring (`/monitoring`) & Audit Logs (`/audit-logs`)**: Tracks runtime health, request counts, retries, and rate-limit status (clearly labelled mock/sample telemetry alongside SQLite status), plus a searchable cross-workspace audit stream.

---

## Prerequisites

- **Node.js** `20+` and **npm**
- **Python** `3.11+` (tested on Python `3.14.5`)
- **Docker** *(optional)* — required for live isolated sandbox container execution. Without Docker, sandbox execution is safely blocked (`Sandbox Unavailable`) rather than executed on the host.

---

## Local Setup & Execution

Clone the repository and start the backend and frontend services locally:

```bash
git clone https://github.com/LipiBagarti/CloudEagle-AI-Integration-Builder.git
cd CloudEagle-AI-Integration-Builder
```

### 1. Backend Setup (FastAPI + SQLite)

```bash
cd backend
python -m pip install -r requirements.txt
cp .env.example .env   # Windows PowerShell: Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **Health Check:** `http://127.0.0.1:8000/api/health`

### 2. Frontend Setup (React + Vite)

From the project root:

```bash
npm install
npm run dev
```

- Open `http://localhost:5173/`
- Vite proxies `/api/*` requests to `http://127.0.0.1:8000` (see `vite.config.js`).

### 3. Docker Sandbox Container Image *(Optional)*

```bash
docker build -t integrateai-sandbox:latest ./backend/sandbox
```

Containers enforce `--network=none`, `--read-only`, `--tmpfs /workspace`, `--cpus=0.5`, `--memory=256m`, `--pids-limit=64`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, UID `10001`, and zero host directory or Docker socket mounts.

---

## Running Tests & Verification

```bash
# Backend unit & API integration tests (pytest)
python -m pytest backend/tests/ -v

# Frontend unit & design system tests (Node)
npm test

# Frontend production bundle check
npm run build
```

---

## API Endpoints Summary

- `GET /api/health` — Database & non-sensitive runtime status
- `GET /api/integrations` / `GET /api/integrations/{id}` / `POST /api/integrations/reset`
- `POST /api/documentation/analyze` — SSRF-safe URL fetch, OpenAPI/HTML parsing & SQLite persistence
- `POST /api/integration/configure` — Save module flags, language, retries & regenerate code
- `POST /api/code/generate` / `POST /api/code/validate` — Synthesize code & run AST validation
- `POST /api/security/scan` — 7-category static vulnerability scan & score
- `GET /api/sandbox/status` / `POST /api/sandbox/test` — Docker sandbox check & 9-test execution
- `POST /api/debug/analyze` / `POST /api/debug/apply` — Diagnose failures, diff & confirm versioned fix
- `POST /api/deployment/approve` — Human review (`approved`/`rejected`/`changes_requested`) & manual deploy gate
- `GET /api/monitoring` / `GET /api/audit-logs` — Integration health telemetry & global audit stream

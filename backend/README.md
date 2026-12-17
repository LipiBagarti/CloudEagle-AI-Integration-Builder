# IntegrateAI Python FastAPI Backend

Modular FastAPI backend for **IntegrateAI – AI-Powered SaaS Integration Builder**.

## Architecture
- `app/main.py` — FastAPI application factory, CORS middleware, structured request logging, Swagger UI (`/docs`).
- `app/core/` — Environment configuration (`config.py`), secret/URL redaction (`security.py`), structured JSON logging (`logging.py`), and domain exception handlers (`exceptions.py`).
- `app/db/` — SQLite connection management, auto-seeded schema (`database.py`), and repository persistence (`repository.py`).
- `app/models/schemas.py` — Pydantic v2 request/response schemas and OpenAPI examples.
- `app/services/` — API documentation analyzer, multi-language code generator, AST & static security code validator, sandbox test runner, and deployment safeguard service.
- `app/api/routes/` — Modular REST endpoints.

## Running Independently

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Health Check: `http://127.0.0.1:8000/api/health`

## Running Tests

```bash
cd backend
pytest -v
```

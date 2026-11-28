# DukaanIQ Backend

> "Your Shop. Your Language. Your Voice."

Production-style FastAPI backend for Indian kirana shops with multilingual voice/AI accounting, Smart Bill Scanner (Gemini 2.5 Flash OCR), Udhar & Khata ledger, inventory tracking, and SSE live updates.

## Setup & Run (Local)

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # or cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --reload-dir app
```

- Swagger UI: `http://127.0.0.1:8000/docs`
- Minimal API Test Console: `http://127.0.0.1:8000/dev/ui`
- Health check: `http://127.0.0.1:8000/api/v1/health`

## Docker

```bash
cd backend
docker compose up --build
```

## Tests

```bash
cd backend
pytest -v
```

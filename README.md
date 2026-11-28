# DukaanIQ — Your Shop. Your Language. Your Voice.

**DukaanIQ** is an AI-powered, voice-first Kirana Shop & Wholesale Dealer Operating System designed for small Indian retailers. It combines 5-language voice & chat accounting (**English, Hindi, Bengali, Hinglish, Benglish**), wholesale bill & barcode/expiry OCR, automated Expiry Rescue, Missed-Demand tracking, Nearby Supplier price comparison, and a B2B Dealer portal.

---

## System & Tech Architecture

```mermaid
flowchart LR
    subgraph Client ["Frontend (Vercel Static Hosting)"]
        UI["HTML5 + Tailwind CSS + Vanilla JS\n(index, auth, shopkeeper, dealer)"]
        STT["Web Speech API (STT / TTS)\n& Soundbox WebAudio"]
        CAM["Back-Camera WebRTC\n+ BarcodeDetector"]
    end

    subgraph Backend ["Backend (Railway FastAPI Container)"]
        API["FastAPI Controllers\n(/api/v1/* + CORS + Rate Limiter)"]
        SVC["Domain Services\n(Voice, Ledger, Purchase, Expiry, Supplier, Demand)"]
        AI["AI Orchestrator\n(Qwen4-Max Primary -> Gemini 2.5 Flash -> Keyword Fast-Path)"]
    end

    subgraph Data ["Database & Storage"]
        PG[("Managed PostgreSQL (Prod)\n/ SQLite (Local Dev)")]
        FS["Uploads Storage\n(./storage/uploads)"]
    end

    UI -->|"HTTPS REST JSON / Multipart"| API
    STT --> UI
    CAM --> UI
    API --> SVC
    SVC --> AI
    SVC -->|"SQLAlchemy 2.0 + Alembic"| PG
    SVC --> FS
```

### Tech Stack
| Layer | Technology |
|---|---|
| **Frontend** | HTML5, Tailwind CSS (CDN), Vanilla ES6 JS, Material Symbols, Web Speech API (`SpeechRecognition` & `speechSynthesis`), WebRTC `getUserMedia` + `BarcodeDetector` |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, Alembic, Pillow, RapidFuzz |
| **AI / Vision / NLP** | **Qwen4-Max** (`Qwen-Ambassador/Qwen4-Max` via ModelScope OpenAI-compatible API), **Google Gemini 2.5 Flash** (`google-genai`), and deterministic 5-language Kirana keyword/number-word engine |
| **Database** | **SQLite** for zero-setup local development (`dukaaniq.db`), **Railway Managed PostgreSQL** (`psycopg` v3) for production |
| **Hosting & CI/CD** | **Vercel** (Frontend), **Railway** (Backend + PostgreSQL), **GitHub Auto-Deploy** on `push` to `main` |

---

## Core Modules & Capabilities

1. **5-Language Voice & AI Copilot (`/ai-hub`)**
   - Supports **English, हिन्दी, বাংলা, Hinglish, and Benglish** with live shop-context grounding, confirmation cards for write intents (`RECORD_SALE`, `ADD_UDHAR`, `RECEIVE_PAYMENT`, `ADD_STOCK`, `PURCHASE_EXPENSE`), 10-second Undo, and prompt-injection/cross-shop guards.
2. **Hisab-Kitab Ledger & Voice Udhar Khata (`/ledger`, `/khata`)**
   - Real-time Cash/UPI/Udhar ledger, customer credit balances, auto-created walk-in Khata entries, and 1-tap WhatsApp UPI reminders.
3. **Smart Bill Scanner & Live AI Bill Generator (`/scanner`)**
   - Scans uploaded wholesale parchi / GST bills (or generates a live demo bill PNG) via Qwen4-Max Vision / Gemini OCR into editable stock drafts.
4. **Smart Expiry Alert & Expiry Rescue + Back-Camera Barcode OCR (`/expiry-rescue`)**
   - Scans product barcodes (EAN/UPC/Code128) and printed expiry dates using the phone's rear camera (`BarcodeDetector` + Vision OCR), remembers barcode history, generates stage alerts (`30D`, `15D`, `7D`, `3D`, `DUE_TODAY`, `EXPIRED`), and enforces below-purchase-cost protection on clearance discounts/bundles.
5. **Out-of-Stock Missed Demand & Nearby Suppliers (`/suppliers`)**
   - Logs timestamped customer requests for unavailable products, recommends restocking, searches suppliers by GPS or PIN/area, and compares net landed cost (`Qty × Rate − Supplier Discount + Delivery`).
6. **Dealer Portal (`dealer.html`) & Real-Time Soundbox**
   - Receives 1-tap shopkeeper restock requests (`/api/v1/dealer/requests`) and announces verified today's UPI collections.

---

## How the Database Is Managed

- **ORM & Schema (`backend/app/db/models.py`)**: All 16 tables (`shops`, `users`, `otp_requests`, `sessions`, `products`, `stock_movements`, `customers`, `transactions`, `sale_lines`, `udhar_ledger`, `purchases`, `purchase_lines`, `pending_actions`, `chat_messages`, `audit_logs`, `sellers`, `product_batches`, `expiry_notifications`, `supplier_offers`, `missed_demands`, `restock_requests`) are defined with SQLAlchemy 2.0 `Mapped` models and multi-tenant `shop_id` isolation.
- **Engine & Driver (`backend/app/core/config.py`, `backend/app/db/session.py`)**:
  - Locally defaults to `sqlite:///./dukaaniq.db`.
  - In production, `DATABASE_URL` accepts Railway's `postgres://` or `postgresql://` string and automatically normalizes it to `postgresql+psycopg://` (using `psycopg[binary]>=3.2.0`).
- **Migrations & Auto-Sync (`backend/alembic/` + `backend/app/main.py`)**:
  - `alembic upgrade head` runs on container startup to apply versioned migrations.
  - `_ensure_sqlite_columns()` in `app.main.lifespan` additionally runs `Base.metadata.create_all(bind=engine)` and idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` checks so new columns (such as `barcode`) are safely applied on both fresh PostgreSQL and existing SQLite databases.

### Recommended Production Database: **Railway Managed PostgreSQL**
- Provisioned inside the same Railway project as the FastAPI service for low-latency private networking, automatic `DATABASE_URL` injection, persistent volumes, and automated backups (unlike ephemeral container SQLite files, which reset on redeploy).

---

## Local Development Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
# Add your QWEN_API_KEY (and optional GEMINI_API_KEY) in backend/.env
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser.

### Run Automated Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Production Deployment Guide (Railway + PostgreSQL + Vercel)

### Step 1: Deploy Backend + Database on Railway
1. Create a new project on **[Railway](https://railway.app/)** → **Deploy from GitHub Repo** → select `anuska06-bot/DukaanIQ`.
2. In the Backend service **Settings**:
   - Set **Root Directory** to `backend`.
   - Railway automatically detects `backend/Dockerfile` and `backend/railway.json` (healthcheck at `/api/v1/health`).
3. Click **+ New → Database → Add PostgreSQL** in the same Railway project.
4. In the Backend service **Variables**, add:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (Railway Reference Variable)
   - `APP_ENV` = `production`
   - `QWEN_API_KEY` = your ModelScope token
   - `QWEN_BASE_URL` = `https://api-inference.modelscope.ai/v1`
   - `QWEN_MODEL` = `Qwen-Ambassador/Qwen4-Max`
   - `GEMINI_API_KEY` = *(optional fallback + audio file upload transcription)*
   - `OTP_PROVIDER` = `demo` *(until SMS gateway is wired)*
   - `ALLOWED_ORIGINS` = `https://your-vercel-app.vercel.app`
5. Generate a public domain in Railway Networking (e.g. `https://dukaaniq-api.up.railway.app`) and verify `https://dukaaniq-api.up.railway.app/api/v1/health` returns `{"ok": true, ...}`.

### Step 2: Deploy Frontend on Vercel
1. Set `PRODUCTION_API_URL` in `frontend/js/app-config.js` to your Railway URL (e.g. `https://dukaaniq-api.up.railway.app`), commit, and push to `main` (or pass `?api=https://your-railway-url` once in browser URL).
2. Go to **[Vercel](https://vercel.com/)** → **Add New Project** → import `anuska06-bot/DukaanIQ`.
   - Root `vercel.json` automatically configures `outputDirectory: "frontend"` and `cleanUrls: true` (no build command needed).
3. Click **Deploy**.

### Step 3: Automatic Updates on Every Change (CI/CD)
Both **Railway** and **Vercel** watch the `main` branch of `https://github.com/anuska06-bot/DukaanIQ.git`:
- Whenever you push code (`git add . && git commit -m "..." && git push origin main`), **Railway** automatically rebuilds the backend container, runs `alembic upgrade head` + schema sync against PostgreSQL, and **Vercel** automatically redeploys the updated frontend in seconds.

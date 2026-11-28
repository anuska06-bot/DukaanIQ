# DukaanIQ — Backend Handoff & Integration Contract

This package is pre-arranged so a backend developer (or another Antigravity instance) can implement the FastAPI backend and connect it to `frontend/` with **zero HTML/CSS refactoring**.

---

## 1. End-to-End UI Flow (Line-by-Line)

```
frontend/index.html                  (Landing / Front Page)
   │  "Login" ───────────────────────▶ frontend/auth.html#login
   │  "Sign Up" / "Get Started" ─────▶ frontend/auth.html#signup
   ▼
frontend/auth.html                   (Role-Based Login & Sign Up)
   │  Select Role: Shopkeeper | Dealer
   │  Send OTP + Verify 6-digit OTP
   ├── role == "shopkeeper" ─────────▶ frontend/shopkeeper.html
   └── role == "dealer"     ─────────▶ frontend/dealer.html
```

- Every protected page (`shopkeeper.html`, `dealer.html`) calls `window.DukaanAuth.requireAuth('<role>')` on load.
- If unauthenticated, it redirects to `auth.html?role=<role>#login`.
- If authenticated under the opposite role (e.g. a Dealer opening `shopkeeper.html`), it redirects to that user's own dashboard (`dealer.html`).

---

## 2. How Frontend Talks to Backend (`frontend/js/api-client.js`)

All network calls are centralized in `frontend/js/api-client.js` and configured in `frontend/js/app-config.js`:

- **Base URL:** Defaults to `""` when served by FastAPI on port `8000`, or `http://localhost:8000` when opened from `file://` or a static dev server.
- **Auth Headers Sent Automatically:**
  - `Authorization: Bearer <token>`
  - `X-User-Role: shopkeeper | dealer`
- **Mock Fallback Mode:** `DUKAAN_CONFIG.USE_MOCK_FALLBACK = true` allows the UI to work standalone before the backend is started. When FastAPI is running on `:8000`, live HTTP responses automatically override the fallback. Flip `USE_MOCK_FALLBACK: false` in `frontend/js/app-config.js` once all endpoints are live.

---

## 3. Required FastAPI Endpoints

### A. Role Authentication (`prefix="/api/v1/auth"`)
Spec reference: `backend_specs/api/auth_roles_and_portal_spec.py`

| Method | Path | Request Body | Response / Error Contract |
|---|---|---|---|
| `POST` | `/api/v1/auth/login/otp/request` | `{ role, mobile }` | `200 { status, message }` or `409 { detail: { code: "ROLE_MISMATCH", message, registered_role } }` |
| `POST` | `/api/v1/auth/login/otp/verify` | `{ role, mobile, otp }` | `200 { status, token, user: { id, role, mobile, fullName, businessName, category, city, gstin, language } }` |
| `POST` | `/api/v1/auth/signup/otp/request` | `{ role, mobile, full_name, language, shop_name?, shop_category?, dealer_business_name?, dealer_city?, dealer_gstin? }` | `200 { status, message, role }` or `409 ROLE_MISMATCH` |
| `POST` | `/api/v1/auth/signup/otp/verify` | Same + `otp` | `200 { status, token, user: { ... } }` |

### B. Multilingual AI Assistant (`prefix="/api/v1/ai"`)
Spec reference: `backend_specs/api/ai_chat_spec.py` & `backend_specs/knowledge_base/app_guide_5_langs.md`

| Method | Path | Request Body | Response |
|---|---|---|---|
| `POST` | `/api/v1/ai/chat` | `{ message, language_hint, mode, source, reply_mode }` | `{ reply_text, detected_language, detection_step, audio_lang, route, source_label, intent, pending_action_id, action_data, choices, suggested_chips }` |

### C. Dealer B2B Requisitions (`prefix="/api/v1/dealer"`)
Currently wired in `frontend/js/api-client.js` (and ready to expand):

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/dealer/requests` | List incoming kirana restock requests |
| `POST` | `/api/v1/dealer/requests` | Shopkeeper submits a 1-tap restock request |
| `PATCH` | `/api/v1/dealer/requests/{id}` | Dealer accepts (with ETA) or rejects a request |

### D. Recommended Additional Shopkeeper & Dealer Endpoints to Add
- `GET/POST /api/v1/shopkeeper/ledger` — Daily cashbook & UPI settlements
- `GET/POST /api/v1/shopkeeper/khata` & `POST /api/v1/shopkeeper/khata/{id}/pay` — Customer credit & repayments
- `POST /api/v1/shopkeeper/scanner/ocr` — Bill/parchi image upload -> parsed items JSON
- `GET/POST/PATCH /api/v1/dealer/products` — Wholesale SKU catalog & stock/price updates
- `GET/PUT /api/v1/dealer/settings` — Distributor entity profile, GSTIN, MOV, authorized brands

---

## 4. Recommended FastAPI Project Layout

Place your new backend folder right beside `frontend/` (or mount `frontend/` as static files in FastAPI):

```
DukaanIQ/
├── frontend/                   # Already wired & ready!
│   ├── index.html
│   ├── auth.html
│   ├── shopkeeper.html
│   ├── dealer.html
│   ├── css/shared.css
│   └── js/
│       ├── app-config.js
│       └── api-client.js
├── backend/                    # To be created by backend Antigravity
│   ├── main.py                 # FastAPI app + CORS + StaticFiles serving `../frontend`
│   ├── database.py             # SQLAlchemy + SQLite (or PostgreSQL)
│   ├── models.py               # User, ShopProfile, DealerProfile, LedgerEntry, KhataAccount, Product, RestockRequest
│   ├── schemas.py              # Pydantic request/response models
│   ├── auth.py                 # JWT / token + OTP store + require_role guard
│   └── routes/
│       ├── auth_portal.py
│       ├── ai_chat.py
│       ├── shopkeeper.py
│       └── dealer.py
└── backend_specs/              # Reference specs from Stitch
```

Serving `frontend/` directly from FastAPI (`app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")`) avoids all CORS issues and makes `http://localhost:8000/index.html` work out of the box.

# Copy-Paste Prompts for Backend Antigravity

Use these sequential prompts in your **backend Antigravity** workspace after extracting `DukaanIQ-Backend-Handoff.zip`. Each prompt builds cleanly on the previous one.

---

## Prompt 1 — Scaffold FastAPI + Database + Static Frontend Serving
> Read `backend_specs/README_BACKEND_HANDOFF.md` and `backend_specs/api/auth_roles_and_portal_spec.py`.
> Create a clean FastAPI backend inside `backend/` using Python, FastAPI, Pydantic, and SQLite (SQLAlchemy).
> Requirements:
> 1. Enable CORS for localhost and mount `../frontend` at `/` using `StaticFiles(..., html=True)` so `index.html`, `auth.html`, `shopkeeper.html`, and `dealer.html` are served directly on `http://localhost:8000`.
> 2. Create database models in `backend/models.py` for: `User` (id, mobile unique, role `shopkeeper|dealer|admin`, status, full_name, language_pref), `ShopProfile`, `DealerProfile`, `LedgerEntry`, `KhataCustomer`, `DealerProduct`, `RestockRequest`, and `Notification`.
> 3. Seed demo users on startup (`9876543210` as Shopkeeper "Sharma Kirana Store", `9811223344` as Dealer "Agro Kirana Distributors Pvt. Ltd.") plus initial products and restock requests matching `frontend/dealer.html` and `frontend/shopkeeper.html`.
> 4. Add `backend/requirements.txt` and verify the server starts cleanly on port 8000.

---

## Prompt 2 — Implement Role-Based OTP Auth & Strict Role Guards
> Implement `backend/routes/auth_portal.py` following `backend_specs/api/auth_roles_and_portal_spec.py` and the exact contract expected by `frontend/js/api-client.js`:
> 1. `POST /api/v1/auth/signup/otp/request` and `POST /api/v1/auth/signup/otp/verify` supporting both `shopkeeper` (shop_name, shop_category, language) and `dealer` (dealer_business_name, dealer_city, dealer_gstin).
> 2. `POST /api/v1/auth/login/otp/request` and `POST /api/v1/auth/login/otp/verify` with strict `ROLE_MISMATCH` checking (HTTP 409 with `{ detail: { code: "ROLE_MISMATCH", message, registered_role } }`). Accept OTP `123456` in dev mode (or generate & log OTP).
> 3. Return `{ status: "success", token, user: { id, role, mobile, fullName, businessName, category, city, gstin, language } }` on verify so `frontend/auth.html` stores the session and routes Shopkeepers to `shopkeeper.html` and Dealers to `dealer.html`.
> 4. Implement JWT/Bearer + `X-User-Role` dependency `require_role(["shopkeeper"])` and `require_role(["dealer"])`.
> 5. Write pytest tests for signup, login, and 409 role-mismatch protection.

---

## Prompt 3 — Implement 5-Language AI Chat & Voice Intent Endpoint
> Read `backend_specs/api/ai_chat_spec.py` and `backend_specs/knowledge_base/app_guide_5_langs.md`.
> Implement `POST /api/v1/ai/chat` in `backend/routes/ai_chat.py`:
> 1. Use the 5-language detector (`en`, `hi`, `bn`, `hinglish`, `benglish`) for Devanagari, Bengali, and Romanized markers.
> 2. Query real Shopkeeper DB totals (today's sales, pending udhar, low stock items) for `shop_data` questions so numbers are never hardcoded/hallucinated.
> 3. Answer app-guide questions (`udhar`, `scanner`, `language`, `voice`, `undo`) from `app_guide_5_langs.md` in the detected language.
> 4. Return structured `action_data` (`RECORD_UDHAR`) when the user says an udhar command like `"Rahul ne 250 rupaye udhar liye"`, and add `POST /api/v1/ai/action/confirm` + `POST /api/v1/ai/action/undo` (10-second undo support).

---

## Prompt 4 — Wire Shopkeeper & Dealer CRUD APIs End-to-End
> Implement `backend/routes/shopkeeper.py` and `backend/routes/dealer.py` and connect `frontend/js/api-client.js` (then set `USE_MOCK_FALLBACK: false` in `frontend/js/app-config.js`):
> 1. **Shopkeeper APIs (`require_role(["shopkeeper"])`):**
>    - `GET/POST /api/v1/shopkeeper/ledger` (manual entries, bill stock-in, CSV export)
>    - `GET/POST /api/v1/shopkeeper/khata` and `POST /api/v1/shopkeeper/khata/{id}/pay`
>    - `POST /api/v1/shopkeeper/scanner/ocr` (bill image upload & parsed line items)
> 2. **Dealer & Cross-Role Restock APIs:**
>    - `GET /api/v1/dealer/requests` (`require_role(["dealer"])`)
>    - `POST /api/v1/dealer/requests` (`require_role(["shopkeeper", "dealer"])` — allows Shopkeeper 1-tap reorder to appear live on Dealer dashboard!)
>    - `PATCH /api/v1/dealer/requests/{id}` (Accept with ETA / Reject)
>    - `GET/POST/PATCH /api/v1/dealer/products`, `GET/PUT /api/v1/dealer/settings`, `GET/POST /api/v1/dealer/notifications/read-all`.
> 3. Test the full browser flow: Front Page -> Shopkeeper Sign Up/Login -> Send Reorder -> Logout -> Dealer Login -> Accept Reorder!

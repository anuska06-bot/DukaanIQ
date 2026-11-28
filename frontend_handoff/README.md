# DukaanIQ — Voice-First Kirana & B2B Wholesale UI

Clean, error-fixed, backend-ready multi-page UI extracted and wired from Stitch Project `8548083111258814323`.

## Page Flow

1. **[frontend/index.html](frontend/index.html)** — Animated Kirana Landing Page (groceries, marigolds, swimming fish, 3-language tagline rotation, Login & Sign Up nav, Get Started CTA).
2. **[frontend/auth.html](frontend/auth.html)** — Role-Based Login & Sign Up Portal:
   - Supports **Shopkeeper** and **Dealer** roles with role-specific Sign Up fields, 6-digit OTP verification, Soundbox login chime, 3-language toggle (`EN` / `हिं` / `বাংলা`), and `409 ROLE_MISMATCH` detection.
   - Automatically routes **Shopkeepers -> `shopkeeper.html`** and **Dealers -> `dealer.html`**.
3. **[frontend/shopkeeper.html](frontend/shopkeeper.html)** — Shopkeeper Kirana AI OS (5 views: Dashboard, Hisab-Kitab Ledger, Smart Bill Scanner, Voice Udhar & Khata, and 5-Language AI Intelligence Hub).
4. **[frontend/dealer.html](frontend/dealer.html)** — B2B Dealer Wholesale Dashboard (8 modules: Overview, Shopkeeper Requests, Product Management, Price & Offers, Nearby Shops Map, Notifications, Sales & Reports CSV, Settings).

## Demo Credentials (Mock & Seeded Backend)

- **Demo OTP:** `123456`
- **Shopkeeper Mobile:** `9876543210` (Sharma Kirana Store — Ramesh Sharma)
- **Dealer Mobile:** `9811223344` (Agro Kirana Distributors — Mukesh Agarwal)

## Quick Preview (Local Static Server)

```bash
cd frontend
python -m http.server 8080
# Open http://localhost:8080/index.html
```

## Key Fixes Applied Over Raw Stitch Export

- **Auth JS/HTML Crash Fixed:** Synced DOM IDs (`loginContainer`, `signupContainer`, `loginOtpForm`), implemented missing `handleRoleChange()`, `quickSwitchRoleFromError()`, Bengali (`bn`) i18n, and removed the raw `uuidMachine` text & stub overlay.
- **Role-Based Routing & Guards:** Added `frontend/js/app-config.js` and `frontend/js/api-client.js` with `DukaanAuth.requireAuth('shopkeeper' | 'dealer')` so each role opens its dedicated dashboard and cannot leak into the other.
- **Shopkeeper AI & Module Fixes:** Unified duplicate `sendMainMessage` scripts, aligned `benglish` language key, respected Text/Voice reply modes, made Ledger/Scanner/Khata interactive, and wired 1-tap Reorder directly to Dealer Requests.
- **Dealer Dashboard Fixes:** Added Logout/Switch Account controls, fixed quote-breaking inline handlers, made request counts & overview cards live, fixed CSV `Blob` export, and persisted/rehydrated Dealer Settings.

## Backend Handoff

- Read [backend_specs/README_BACKEND_HANDOFF.md](backend_specs/README_BACKEND_HANDOFF.md)
- Use copy-paste prompts in [backend_specs/PROMPTS_FOR_BACKEND.md](backend_specs/PROMPTS_FOR_BACKEND.md)
- Reference Python specs in `backend_specs/api/` and `backend_specs/knowledge_base/`

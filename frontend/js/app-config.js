/**
 * DukaanIQ Frontend Configuration
 * ---------------------------------------------------------------------------
 * Resolves the FastAPI backend URL across:
 *   1. Explicit query param (?api=https://your-app.up.railway.app) -> saved in localStorage
 *   2. Stored override in localStorage (`dukaaniq_api_base`)
 *   3. `PRODUCTION_API_URL` below (set this to your deployed Railway backend URL)
 *   4. Same-origin (`''`) when FastAPI serves `frontend/` directly on :8000
 *   5. `http://localhost:8000` when opened via file:// or local static dev server
 */
(function (global) {
  const PRODUCTION_API_URL = 'https://dukaaniq-production.up.railway.app';

  const isLocalAltPort =
    global.location.protocol === 'file:' ||
    ((global.location.hostname === 'localhost' || global.location.hostname === '127.0.0.1') &&
      global.location.port !== '8000');

  let storedBase = '';
  try {
    const params = new URLSearchParams(global.location.search || '');
    const qp = params.get('api');
    if (qp) {
      global.localStorage.setItem('dukaaniq_api_base', qp.replace(/\/+$/, ''));
    }
    storedBase = global.localStorage.getItem('dukaaniq_api_base') || '';
  } catch (_) {
    storedBase = '';
  }

  const resolvedBase =
    storedBase ||
    (isLocalAltPort ? 'http://localhost:8000' : (PRODUCTION_API_URL ? PRODUCTION_API_URL.replace(/\/+$/, '') : ''));

  global.DUKAAN_CONFIG = {
    APP_NAME: 'DukaanIQ',
    VERSION: '3.4.0',
    API_BASE_URL: resolvedBase,
    USE_MOCK_FALLBACK: true,
    DEMO_OTP: '123456',
    ROLE_ROUTES: {
      shopkeeper: 'shopkeeper.html',
      dealer: 'dealer.html'
    },
    AUTH_ROUTE: 'auth.html',
    HOME_ROUTE: 'index.html'
  };
})(window);

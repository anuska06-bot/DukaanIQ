/**
 * DukaanIQ Frontend Configuration
 * ---------------------------------------------------------------------------
 * Single place for the Backend team / Antigravity to point the UI at FastAPI.
 * When FastAPI serves `frontend/` directly on the same origin (e.g. :8000),
 * API_BASE_URL resolves to '' (relative `/api/v1/...`).
 * When `frontend/` is opened via file:// or a static dev server (e.g. :5500),
 * it targets http://localhost:8000 by default.
 */
(function (global) {
  const isFileOrAltPort =
    global.location.protocol === 'file:' ||
    (global.location.hostname === 'localhost' && global.location.port !== '8000') ||
    (global.location.hostname === '127.0.0.1' && global.location.port !== '8000');

  const storedBase = (function () {
    try {
      return global.localStorage.getItem('dukaaniq_api_base') || '';
    } catch (_) {
      return '';
    }
  })();

  global.DUKAAN_CONFIG = {
    APP_NAME: 'DukaanIQ',
    VERSION: '3.4.0',
    API_BASE_URL: storedBase || (isFileOrAltPort ? 'http://localhost:8000' : ''),
    // Set to false in production once all FastAPI endpoints are implemented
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

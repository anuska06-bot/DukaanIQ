/**
 * DukaanIQ Shared Auth Guard & API Client
 * ---------------------------------------------------------------------------
 * Handles:
 *  1. Role-based session management (Shopkeeper vs Dealer)
 *  2. Automatic redirection & route guarding across pages
 *  3. Live FastAPI `/api/v1/...` calls with clean offline mock fallback
 */
(function (global) {
  const SESSION_KEY = 'dukaaniq_session';
  const USERS_KEY = 'dukaaniq_users_v1';
  const SHOP_LEDGER_KEY = 'dukaaniq_sk_ledger_v1';
  const SHOP_KHATA_KEY = 'dukaaniq_sk_khata_v1';
  const DEALER_PRODUCTS_KEY = 'dukaaniq_products_v2';
  const DEALER_REQUESTS_KEY = 'dukaaniq_requests_v2';
  const DEALER_NOTIFS_KEY = 'dukaaniq_notifs_v2';
  const DEALER_SETTINGS_KEY = 'dukaaniq_settings_v2';

  const DEFAULT_USERS = {
    '9876543210': {
      id: 'usr-sk-1',
      role: 'shopkeeper',
      mobile: '9876543210',
      fullName: 'Ramesh Sharma',
      businessName: 'Sharma Kirana Store',
      category: 'Kirana & General Store',
      city: 'Connaught Place, New Delhi',
      language: 'hi'
    },
    '9811223344': {
      id: 'usr-dl-1',
      role: 'dealer',
      mobile: '9811223344',
      fullName: 'Mukesh Agarwal',
      businessName: 'Agro Kirana Distributors Pvt. Ltd.',
      category: 'FMCG & Grains Wholesale',
      city: 'Central Okhla Phase III, New Delhi',
      gstin: '07AABCU9603R1ZN',
      language: 'hi'
    }
  };

  function safeGet(key) {
    try {
      return global.localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function safeSet(key, value) {
    try {
      global.localStorage.setItem(key, value);
    } catch (_) {
      /* ignore storage errors */
    }
  }

  function safeRemove(key) {
    try {
      global.localStorage.removeItem(key);
    } catch (_) {
      /* ignore */
    }
  }

  function readJson(key, fallback) {
    const raw = safeGet(key);
    if (!raw) return fallback;
    try {
      return JSON.parse(raw);
    } catch (_) {
      return fallback;
    }
  }

  function writeJson(key, value) {
    safeSet(key, JSON.stringify(value));
  }

  function getUserRegistry() {
    const stored = readJson(USERS_KEY, {});
    return Object.assign({}, DEFAULT_USERS, stored);
  }

  function saveUserToRegistry(userObj) {
    const stored = readJson(USERS_KEY, {});
    stored[userObj.mobile] = userObj;
    writeJson(USERS_KEY, stored);
  }

  // -------------------- AUTH & ROUTE GUARD --------------------
  const DukaanAuth = {
    getSession() {
      return readJson(SESSION_KEY, null);
    },

    setSession(session) {
      writeJson(SESSION_KEY, session);
    },

    clearSession() {
      safeRemove(SESSION_KEY);
    },

    getRouteForRole(role) {
      const r = (role || '').toLowerCase();
      return (global.DUKAAN_CONFIG && global.DUKAAN_CONFIG.ROLE_ROUTES[r]) || 'shopkeeper.html';
    },

    redirectToRoleDashboard(role) {
      const target = this.getRouteForRole(role);
      global.location.href = target;
    },

    /**
     * Enforces login + role match on protected dashboards.
     * Returns the valid session object, or redirects immediately.
     */
    requireAuth(expectedRole) {
      const session = this.getSession();
      if (!session || !session.role || !session.token) {
        const roleQuery = expectedRole ? `?role=${encodeURIComponent(expectedRole)}` : '';
        global.location.replace(`auth.html${roleQuery}#login`);
        return null;
      }
      if (expectedRole && session.role.toLowerCase() !== expectedRole.toLowerCase()) {
        global.location.replace(this.getRouteForRole(session.role));
        return null;
      }
      return session;
    },

    logout() {
      this.clearSession();
      global.location.href = 'auth.html#login';
    }
  };

  // -------------------- HTTP + MOCK FALLBACK --------------------
  async function apiRequest(endpoint, options, mockFn) {
    const cfg = global.DUKAAN_CONFIG || { API_BASE_URL: '', USE_MOCK_FALLBACK: true };
    const url = `${cfg.API_BASE_URL || ''}${endpoint}`;
    const session = DukaanAuth.getSession();

    const headers = Object.assign(
      { 'Content-Type': 'application/json' },
      session && session.token ? { Authorization: `Bearer ${session.token}` } : {},
      session && session.role ? { 'X-User-Role': session.role } : {},
      (options && options.headers) || {}
    );

    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 3500);
      const res = await fetch(url, {
        method: (options && options.method) || 'GET',
        headers,
        body: options && options.body ? JSON.stringify(options.body) : undefined,
        signal: controller.signal
      });
      clearTimeout(timeoutId);

      // If static server returned 404/405 for `/api/...`, allow mock fallback
      if ((res.status === 404 || res.status === 405) && cfg.USE_MOCK_FALLBACK && mockFn) {
        return await mockFn();
      }

      const raw = await res.json().catch(() => ({}));
      if (!res.ok || (raw && raw.ok === false)) {
        const errObj = (raw && raw.error) || {};
        const errDetails = (errObj && errObj.details) || raw.detail || errObj;
        const msg = errObj.message_en || (raw && raw.detail && (raw.detail.message || raw.detail)) || raw.message || `HTTP ${res.status}`;
        const err = new Error(msg);
        err.status = res.status;
        err.detail = errDetails;
        throw err;
      }
      // Unwrap FastAPI { ok: true, data: ... } envelope seamlessly
      if (raw && raw.ok === true && raw.data !== undefined) {
        return raw.data;
      }
      return raw;
    } catch (err) {
      // Real HTTP errors (e.g., 409 ROLE_MISMATCH, 400, 401, 403) must propagate
      if (err && err.status) {
        throw err;
      }
      // Network unreachable / backend offline -> use mock fallback if enabled
      if (cfg.USE_MOCK_FALLBACK && mockFn) {
        return await mockFn();
      }
      throw err;
    }
  }

  function cleanMobile(raw) {
    let m = String(raw || '').trim().replace(/[\s-]/g, '');
    if (m.startsWith('+91')) m = m.slice(3);
    return m;
  }

  function isValidIndianMobile(m) {
    return /^[6-9]\d{9}$/.test(m);
  }

  // -------------------- API SURFACE --------------------
  const DukaanAPI = {
    storage: {
      readJson,
      writeJson,
      keys: {
        SHOP_LEDGER_KEY,
        SHOP_KHATA_KEY,
        DEALER_PRODUCTS_KEY,
        DEALER_REQUESTS_KEY,
        DEALER_NOTIFS_KEY,
        DEALER_SETTINGS_KEY
      }
    },

    auth: {
      async requestLoginOtp({ role, mobile }) {
        const m = cleanMobile(mobile);
        return apiRequest('/api/v1/auth/login/otp/request', {
          method: 'POST',
          body: { role, mobile: m }
        }, async () => {
          if (!isValidIndianMobile(m)) {
            const err = new Error('Enter a valid 10-digit Indian phone number starting with 6-9');
            err.status = 422;
            throw err;
          }
          const registry = getUserRegistry();
          const existing = registry[m];
          if (existing && existing.role !== role) {
            const targetCap = existing.role.charAt(0).toUpperCase() + existing.role.slice(1);
            const err = new Error(`This number (+91 ${m}) is registered as ${targetCap}. Switch role to continue.`);
            err.status = 409;
            err.detail = {
              code: 'ROLE_MISMATCH',
              message: `This number (+91 ${m}) is registered as ${targetCap}. Switch role to continue.`,
              registered_role: existing.role
            };
            throw err;
          }
          return {
            status: 'success',
            message: `OTP sent to +91 ${m}. Demo OTP: 123456`,
            role
          };
        });
      },

      async verifyLoginOtp({ role, mobile, otp, username }) {
        const m = cleanMobile(mobile);
        return apiRequest('/api/v1/auth/login/otp/verify', {
          method: 'POST',
          body: { role, mobile: m, otp }
        }, async () => {
          if (!/^\d{6}$/.test(String(otp || ''))) {
            const err = new Error('Please enter a valid 6-digit OTP (Demo: 123456)');
            err.status = 400;
            throw err;
          }
          const registry = getUserRegistry();
          let user = registry[m];
          if (user && user.role !== role) {
            const targetCap = user.role.charAt(0).toUpperCase() + user.role.slice(1);
            const err = new Error(`This number is registered as ${targetCap}.`);
            err.status = 409;
            err.detail = { code: 'ROLE_MISMATCH', registered_role: user.role };
            throw err;
          }
          if (!user) {
            user = {
              id: 'usr-' + Date.now(),
              role,
              mobile: m,
              fullName: username || (role === 'dealer' ? 'Partner Dealer' : 'Kirana Merchant'),
              businessName: role === 'dealer'
                ? (username ? `${username} Wholesale Hub` : 'Agro Kirana Distributors')
                : (username ? `${username} Store` : 'Sharma Kirana Store'),
              category: role === 'dealer' ? 'Wholesale Distributor' : 'Kirana & General Store',
              city: role === 'dealer' ? 'Okhla Phase III, New Delhi' : 'New Delhi',
              language: 'hi'
            };
            saveUserToRegistry(user);
          }
          return {
            status: 'success',
            token: 'dq_tok_' + Date.now(),
            user
          };
        });
      },

      async requestSignupOtp(payload) {
        const m = cleanMobile(payload.mobile);
        return apiRequest('/api/v1/auth/signup/otp/request', {
          method: 'POST',
          body: Object.assign({}, payload, { mobile: m })
        }, async () => {
          if (!isValidIndianMobile(m)) {
            const err = new Error('Must be a valid 10-digit Indian phone number starting with 6-9');
            err.status = 422;
            throw err;
          }
          const registry = getUserRegistry();
          const existing = registry[m];
          if (existing && existing.role !== payload.role) {
            const targetCap = existing.role.charAt(0).toUpperCase() + existing.role.slice(1);
            const err = new Error(`This mobile is already registered as ${targetCap}. Please switch role or login.`);
            err.status = 409;
            err.detail = { code: 'ROLE_MISMATCH', registered_role: existing.role };
            throw err;
          }
          return {
            status: 'success',
            message: `OTP sent to +91 ${m}. Demo OTP: 123456`,
            role: payload.role
          };
        });
      },

      async verifySignupOtp(payload) {
        const m = cleanMobile(payload.mobile);
        return apiRequest('/api/v1/auth/signup/otp/verify', {
          method: 'POST',
          body: Object.assign({}, payload, { mobile: m })
        }, async () => {
          if (!/^\d{6}$/.test(String(payload.otp || ''))) {
            const err = new Error('Please enter the 6-digit OTP (Demo: 123456)');
            err.status = 400;
            throw err;
          }
          const user = {
            id: 'usr-' + Date.now(),
            role: payload.role,
            mobile: m,
            fullName: payload.full_name,
            businessName: payload.role === 'dealer'
              ? (payload.dealer_business_name || payload.shop_name)
              : (payload.shop_name || payload.dealer_business_name),
            category: payload.role === 'dealer'
              ? 'Wholesale Distributor'
              : (payload.shop_category || 'Kirana & General Store'),
            city: payload.dealer_city || payload.shop_address || 'New Delhi',
            gstin: payload.dealer_gstin || '',
            language: payload.language || 'hi'
          };
          saveUserToRegistry(user);

          // If a dealer signs up, seed dealer settings with their business details
          if (user.role === 'dealer') {
            const existingCfg = readJson(DEALER_SETTINGS_KEY, {});
            writeJson(DEALER_SETTINGS_KEY, Object.assign({}, existingCfg, {
              bizName: user.businessName,
              gstin: user.gstin || existingCfg.gstin || '07AABCU9603R1ZN',
              address: user.city || existingCfg.address || 'Okhla Industrial Area, New Delhi'
            }));
          }

          return {
            status: 'success',
            token: 'dq_tok_' + Date.now(),
            user
          };
        });
      }
    },

    ai: {
      async chat(payload) {
        return apiRequest('/api/v1/ai/chat', {
          method: 'POST',
          body: payload
        }, null);
      }
    },

    dealer: {
      async getRequests() {
        return apiRequest('/api/v1/dealer/requests', { method: 'GET' }, async () => {
          return readJson(DEALER_REQUESTS_KEY, null);
        });
      },
      async createRequest(reqObj) {
        return apiRequest('/api/v1/dealer/requests', { method: 'POST', body: reqObj }, async () => {
          const list = readJson(DEALER_REQUESTS_KEY, []);
          list.unshift(reqObj);
          writeJson(DEALER_REQUESTS_KEY, list);
          return reqObj;
        });
      },
      async updateRequest(id, patch) {
        return apiRequest(`/api/v1/dealer/requests/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: patch
        }, async () => {
          const list = readJson(DEALER_REQUESTS_KEY, []);
          const idx = list.findIndex((r) => r.id === id);
          if (idx >= 0) {
            list[idx] = Object.assign({}, list[idx], patch);
            writeJson(DEALER_REQUESTS_KEY, list);
            return list[idx];
          }
          return null;
        });
      }
    }
  };

  global.DukaanAuth = DukaanAuth;
  global.DukaanAPI = DukaanAPI;
})(window);

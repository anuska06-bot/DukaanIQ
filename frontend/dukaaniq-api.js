(function (global) {
  const API_BASE = "/api/v1";
  const TOKEN_KEY = "dukaaniq_token";
  const SESSION_KEY = "dukaaniq_session";

  function getToken() {
    try {
      return localStorage.getItem(TOKEN_KEY) || "";
    } catch {
      return "";
    }
  }

  function setSession(token, data) {
    try {
      localStorage.setItem(TOKEN_KEY, token);
      const shop = data.shop || {};
      const user = data.user || {};
      localStorage.setItem(
        SESSION_KEY,
        JSON.stringify({
          token: token,
          shopName: shop.name || "My Kirana Store",
          ownerName: shop.owner_name || "Merchant",
          phone: user.mobile || shop.mobile || "",
          category: shop.shop_type || "kirana",
          language: shop.language_pref || "en",
          shop: shop,
          user: user,
          loginTime: new Date().toISOString(),
        })
      );
    } catch (e) {
      console.warn("Could not persist session:", e);
    }
  }

  function clearSession() {
    try {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(SESSION_KEY);
    } catch {}
  }

  function getSession() {
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  function makeIdempotencyKey(prefix) {
    return (prefix || "req") + "-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
  }

  async function apiFetch(path, options) {
    const opts = options ? { ...options } : {};
    const headers = { ...(opts.headers || {}) };
    const token = getToken();
    if (token && !headers["Authorization"]) {
      headers["Authorization"] = "Bearer " + token;
    }
    if (opts.body && !(opts.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (opts.idempotent && !headers["Idempotency-Key"]) {
      headers["Idempotency-Key"] = makeIdempotencyKey("ui");
    }
    opts.headers = headers;

    const res = await fetch(API_BASE + path, opts);
    let payload = null;
    try {
      payload = await res.json();
    } catch {
      throw new Error("Server returned invalid JSON (" + res.status + ")");
    }

    if (res.status === 401 && !opts.skipAuthRedirect) {
      clearSession();
      if (!window.location.pathname.startsWith("/auth") && !window.location.pathname.startsWith("/login") && !window.location.pathname.startsWith("/signup")) {
        window.location.href = "/auth";
      }
    }

    if (!res.ok || !payload || payload.ok === false) {
      const errObj = (payload && payload.error) || {};
      const err = new Error(errObj.message_en || "Request failed (" + res.status + ")");
      err.code = errObj.code || "HTTP_" + res.status;
      err.status = res.status;
      err.multilingual = errObj;
      throw err;
    }

    return payload;
  }

  function formatINR(paise) {
    const val = Number(paise || 0) / 100;
    return "₹" + val.toLocaleString("en-IN", { minimumFractionDigits: val % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 });
  }

  global.DukaanIQApi = {
    API_BASE,
    getToken,
    getSession,
    setSession,
    clearSession,
    apiFetch,
    formatINR,
    makeIdempotencyKey,
  };
})(window);

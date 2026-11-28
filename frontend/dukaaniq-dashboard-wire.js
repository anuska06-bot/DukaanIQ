(function () {
  if (!window.DukaanIQApi) return;
  const { apiFetch, getToken, formatINR, clearSession } = window.DukaanIQApi;

  if (!getToken()) {
    window.location.href = "/auth";
    return;
  }

  const state = {
    shop: null,
    customers: [],
    activeCustomerId: null,
    activePendingActionId: null,
    activePurchaseId: null,
    transactions: [],
  };

  function setText(id, text) {
    const el = document.getElementById(id);
    if (el && text !== undefined && text !== null) el.textContent = text;
  }

  async function hydrateDashboard() {
    try {
      const [meRes, dashRes, khataRes, custRes, txRes, demandRes, sellerRes, clearanceRes, prestockRes] = await Promise.allSettled([
        apiFetch("/auth/me"),
        apiFetch("/dashboard/summary"),
        apiFetch("/khata/summary"),
        apiFetch("/customers"),
        apiFetch("/transactions?page_size=20"),
        apiFetch("/missed-demands"),
        apiFetch("/sellers"),
        apiFetch("/inventory/clearance?days=7"),
        apiFetch("/inventory/prestock"),
      ]);

      if (meRes.status === "fulfilled" && meRes.value.data) {
        state.shop = meRes.value.data.shop;
      }

      if (dashRes.status === "fulfilled" && dashRes.value.data) {
        const d = dashRes.value.data;
        const todayEl = document.querySelector("[data-kpi='today-sales']");
        if (todayEl) todayEl.textContent = formatINR(d.today_sales_paise);
      }

      if (custRes.status === "fulfilled" && Array.isArray(custRes.value.data)) {
        state.customers = custRes.value.data;
        if (state.customers.length > 0 && !state.activeCustomerId) {
          await loadCustomerDetail(state.customers[0].id);
        }
      }

      if (txRes.status === "fulfilled" && txRes.value.data && Array.isArray(txRes.value.data.items)) {
        state.transactions = txRes.value.data.items;
        renderLedgerTable(state.transactions);
      }

      if (demandRes && demandRes.status === "fulfilled" && demandRes.value.data) {
        renderMissedDemands(demandRes.value.data.recommendations || []);
      }

      if (sellerRes && sellerRes.status === "fulfilled" && Array.isArray(sellerRes.value.data)) {
        renderSellers(sellerRes.value.data);
      }

      if (clearanceRes && clearanceRes.status === "fulfilled" && Array.isArray(clearanceRes.value.data)) {
        renderNearExpiryClearance(clearanceRes.value.data);
      }

      if (prestockRes && prestockRes.status === "fulfilled" && prestockRes.value.data) {
        renderPrestockReady(prestockRes.value.data.prestock_items || []);
      }
    } catch (e) {
      console.warn("Dashboard hydration error:", e);
    }
  }

  async function loadCustomerDetail(customerId) {
    try {
      state.activeCustomerId = customerId;
      const res = await apiFetch("/customers/" + customerId + "/ledger");
      const { customer, entries } = res.data;
      setText("active-customer-name", customer.name);
      setText("active-customer-phone", customer.phone ? "+91 " + customer.phone : "No phone");
      setText("ram-ray-balance", formatINR(customer.balance_paise));
      const badge = document.getElementById("customer-status-badge");
      if (badge) badge.textContent = customer.status === "paid" ? "PAID" : "PENDING";

      const avatar = document.getElementById("customer-avatar-box");
      if (avatar && customer.name) {
        avatar.textContent = customer.name
          .split(" ")
          .map((n) => n[0])
          .join("")
          .slice(0, 2)
          .toUpperCase();
      }

      const txnList = document.getElementById("ram-ray-txn-list");
      if (txnList && Array.isArray(entries) && entries.length > 0) {
        txnList.innerHTML = entries
          .slice()
          .reverse()
          .slice(0, 8)
          .map(
            (e) =>
              `<div class="flex items-center justify-between py-2 border-b border-slate-100 text-sm">
                <div>
                  <span class="font-semibold">${e.entry_type}</span>
                  <span class="text-xs text-slate-500 ml-2">${e.note || ""}</span>
                </div>
                <div class="font-bold ${e.entry_type === "GIVEN" ? "text-red-600" : "text-emerald-600"}">
                  ${e.entry_type === "GIVEN" ? "+" : "-"}${formatINR(e.amount_paise)}
                </div>
              </div>`
          )
          .join("");
      }
    } catch (e) {
      console.warn("Customer detail load failed:", e);
    }
  }

  function renderLedgerTable(items) {
    const tbody = document.getElementById("hk-ledger-body");
    if (!tbody || !items || items.length === 0) return;
    tbody.innerHTML = items
      .map(
        (tx) =>
          `<tr class="border-b border-slate-100 hover:bg-slate-50">
            <td class="px-4 py-3 text-xs font-mono text-slate-500">${tx.id.slice(0, 8)}</td>
            <td class="px-4 py-3 text-sm font-semibold">${tx.type}</td>
            <td class="px-4 py-3 text-sm">${tx.description || "-"}</td>
            <td class="px-4 py-3 text-xs uppercase">${tx.payment_mode}</td>
            <td class="px-4 py-3 text-sm font-bold">${formatINR(tx.amount_paise)}</td>
            <td class="px-4 py-3 text-xs">${tx.status}</td>
          </tr>`
      )
      .join("");
  }

  // Override dockExecuteCommand to hit real /api/v1/voice/interpret
  const prevExecute = window.dockExecuteCommand;
  window.dockExecuteCommand = async function (cmd) {
    if (!cmd || !cmd.trim()) return;
    setText("global-voice-feedback-preview", 'Processing: "' + cmd + '"...');
    try {
      const langMap = { EN: "en", HI: "hi", HINGLISH: "hinglish" };
      const lang = langMap[window.currentKiranaLang] || "auto";
      const res = await apiFetch("/voice/interpret", {
        method: "POST",
        body: JSON.stringify({ text: cmd.trim(), language: lang, source: "voice" }),
      });
      const d = res.data;
      setText("global-voice-feedback-preview", d.reply_text || "Done");

      if (d.mode === "pending_confirmation" && d.pending_action) {
        state.activePendingActionId = d.pending_action.id;
        const card = document.getElementById("live-voice-sale-card");
        if (card) {
          card.classList.remove("hidden");
          card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
        if (typeof window.dockSpeak === "function") window.dockSpeak(d.reply_text);
      } else if (d.mode === "answer" || d.mode === "executed") {
        if (typeof window.dockSpeak === "function") window.dockSpeak(d.reply_text);
        if (d.mode === "executed") hydrateDashboard();
      }
    } catch (err) {
      setText("global-voice-feedback-preview", err.message || "Voice error");
      if (typeof prevExecute === "function") {
        // Keep UI responsive
      }
    }
  };

  window.confirmVoiceSale = async function () {
    if (!state.activePendingActionId) return;
    try {
      await apiFetch("/pending-actions/" + state.activePendingActionId + "/confirm", {
        method: "POST",
        idempotent: true,
        body: JSON.stringify({}),
      });
      state.activePendingActionId = null;
      if (typeof window.dismissVoiceSaleCard === "function") window.dismissVoiceSaleCard();
      setText("global-voice-feedback-preview", "Entry confirmed and saved!");
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Could not confirm action");
    }
  };

  window.undoVoiceSale = async function () {
    try {
      if (state.activePendingActionId) {
        await apiFetch("/pending-actions/" + state.activePendingActionId + "/cancel", { method: "POST" });
        state.activePendingActionId = null;
      } else {
        await apiFetch("/undo/last", { method: "POST" });
      }
      if (typeof window.dismissVoiceSaleCard === "function") window.dismissVoiceSaleCard();
      setText("global-voice-feedback-preview", "Undone!");
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Undo failed");
    }
  };

  window.selectCustomer = async function (name) {
    if (typeof window.switchTab === "function") window.switchTab("udhar");
    const found = state.customers.find((c) => c.name.toLowerCase() === String(name).toLowerCase());
    if (found) {
      await loadCustomerDetail(found.id);
    } else {
      setText("active-customer-name", name);
    }
  };

  window.copyReminderText = async function (name, amt) {
    try {
      if (state.activeCustomerId) {
        const res = await apiFetch("/reminders/whatsapp", {
          method: "POST",
          body: JSON.stringify({ customer_id: state.activeCustomerId, language: "hi" }),
        });
        await navigator.clipboard.writeText(res.data.message);
        if (res.data.wa_link) window.open(res.data.wa_link, "_blank");
        return;
      }
    } catch {}
    navigator.clipboard.writeText("Namaste " + name + " ji, aapka baki udhar ₹" + amt + " hai.");
  };

  window.confirmAndStockAll = async function () {
    if (!state.activePurchaseId) {
      alert("Upload and scan a bill first.");
      return;
    }
    try {
      await apiFetch("/purchases/" + state.activePurchaseId + "/confirm", { method: "POST" });
      state.activePurchaseId = null;
      alert("Bill confirmed! Stock and cost prices updated.");
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Failed to confirm purchase");
    }
  };

  window.downloadSalesCSV = async function () {
    try {
      const res = await apiFetch("/transactions?page_size=100");
      const items = (res.data && res.data.items) || [];
      const rows = [["ID", "Type", "Amount_INR", "Mode", "Status", "Description", "Created_At"]];
      items.forEach((t) => {
        rows.push([
          t.id,
          t.type,
          (t.amount_paise / 100).toFixed(2),
          t.payment_mode,
          t.status,
          '"' + String(t.description || "").replace(/"/g, '""') + '"',
          t.created_at || "",
        ]);
      });
      const csv = rows.map((r) => r.join(",")).join("\n");
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "dukaaniq-hisab-kitab.csv";
      a.click();
    } catch (err) {
      alert(err.message || "CSV export failed");
    }
  };

  // Wire Bill Scanner file input
  document.addEventListener("DOMContentLoaded", function () {
    hydrateDashboard();

    const fileInput = document.getElementById("scanner-file-input");
    if (fileInput) {
      fileInput.addEventListener("change", async function () {
        if (!fileInput.files || !fileInput.files.length) return;
        const wrap = document.getElementById("scan-progress-wrap");
        if (wrap) wrap.classList.remove("hidden");
        try {
          const fd = new FormData();
          fd.append("file", fileInput.files[0]);
          const res = await apiFetch("/bills/scan", { method: "POST", body: fd });
          state.activePurchaseId = res.data.id;
          const card = document.getElementById("scanned-result-card");
          if (card) card.scrollIntoView({ behavior: "smooth" });
          setText("scan-status-text", "Bill scanned (" + res.data.lines.length + " lines). Click Confirm to stock.");
        } catch (err) {
          alert(err.message || "Bill scan failed");
        } finally {
          if (wrap) wrap.classList.add("hidden");
        }
      });
    }

    // Live SSE subscription
    try {
      const es = new EventSource("/api/v1/events/stream?token=" + encodeURIComponent(getToken()));
      ["sale:created", "udhar:changed", "stock:changed", "purchase:saved", "undo:done", "demand:logged"].forEach((evt) => {
        es.addEventListener(evt, () => hydrateDashboard());
      });
    } catch {}
  });

  function renderMissedDemands(recs) {
    const box = document.getElementById("missed-demand-recommendations");
    if (!box) return;
    if (!recs || recs.length === 0) {
      box.innerHTML = '<p class="text-xs text-outline">No out-of-stock requests logged yet.</p>';
      return;
    }
    box.innerHTML = recs
      .map((r) => {
        const sellerTxt =
          r.matched_sellers && r.matched_sellers.length > 0
            ? "Seller: <strong>" + r.matched_sellers[0].name + "</strong> (" + (r.matched_sellers[0].brands || []).join(", ") + ")"
            : "No matching seller yet";
        const lastTime = r.last_requested_at ? new Date(r.last_requested_at).toLocaleString("en-IN") : "";
        return (
          '<div class="p-3 rounded-xl bg-surface-container-low border border-outline-variant/30 flex items-start justify-between gap-3">' +
          '<div>' +
          '<p class="font-bold text-on-surface">' + r.product_name + ' <span class="ml-1 px-2 py-0.5 rounded-full text-xs bg-amber-100 text-amber-800">' + r.request_count + 'x requested</span></p>' +
          '<p class="text-xs text-on-surface-variant mt-0.5">' + sellerTxt + '</p>' +
          '<p class="text-[11px] text-outline mt-0.5">Latest: ' + lastTime + '</p>' +
          '</div>' +
          '<button type="button" onclick="resolveMissedDemand(\'' + r.id + '\')" class="px-2.5 py-1 rounded-lg bg-emerald-100 text-emerald-800 text-xs font-bold hover:bg-emerald-200 cursor-pointer">Mark Stocked</button>' +
          '</div>'
        );
      })
      .join("");
  }

  function renderSellers(sellers) {
    const box = document.getElementById("sellers-directory-list");
    if (!box) return;
    if (!sellers || sellers.length === 0) {
      box.innerHTML = '<p class="text-xs text-outline">No sellers added yet.</p>';
      return;
    }
    box.innerHTML = sellers
      .map(
        (s) =>
          '<div class="p-3 rounded-xl bg-surface-container-low border border-outline-variant/30">' +
          '<p class="font-bold text-on-surface">' + s.name + (s.phone ? ' <span class="text-xs font-normal text-outline">(' + s.phone + ')</span>' : '') + '</p>' +
          '<p class="text-xs text-on-surface-variant mt-0.5">Brands: ' + ((s.brands || []).join(", ") || "-") + '</p>' +
          '<p class="text-xs text-outline mt-0.5">Products: ' + ((s.product_categories || []).join(", ") || "-") + '</p>' +
          '</div>'
      )
      .join("");
  }

  window.logMissedDemandFromUI = async function () {
    const inp = document.getElementById("missed-demand-input");
    const brandInp = document.getElementById("missed-demand-brand");
    const product_name = inp ? inp.value.trim() : "";
    const brand = brandInp ? brandInp.value.trim() : "";
    if (!product_name) return alert("Enter the requested product name.");
    try {
      await apiFetch("/missed-demands", {
        method: "POST",
        body: JSON.stringify({ product_name, brand: brand || null, source: "manual" }),
      });
      if (inp) inp.value = "";
      if (brandInp) brandInp.value = "";
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Could not log request");
    }
  };

  window.resolveMissedDemand = async function (id) {
    try {
      await apiFetch("/missed-demands/" + id + "/resolve", {
        method: "POST",
        body: JSON.stringify({ status: "STOCKED" }),
      });
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Could not resolve");
    }
  };

  window.addSellerFromUI = async function () {
    const name = (document.getElementById("seller-name-input")?.value || "").trim();
    const phone = (document.getElementById("seller-phone-input")?.value || "").trim();
    const brandsRaw = document.getElementById("seller-brands-input")?.value || "";
    const catsRaw = document.getElementById("seller-categories-input")?.value || "";
    if (!name) return alert("Enter seller name.");
    const brands = brandsRaw.split(",").map((x) => x.trim()).filter(Boolean);
    const product_categories = catsRaw.split(",").map((x) => x.trim()).filter(Boolean);
    try {
      await apiFetch("/sellers", {
        method: "POST",
        body: JSON.stringify({ name, phone: phone || null, brands, product_categories }),
      });
      ["seller-name-input", "seller-phone-input", "seller-brands-input", "seller-categories-input"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Could not add seller");
    }
  };

  function renderNearExpiryClearance(items) {
    const box = document.getElementById("near-expiry-clearance-list");
    if (!box) return;
    if (!items || items.length === 0) {
      box.innerHTML = '<p class="text-xs text-outline">No products expiring within 7 days.</p>';
      return;
    }
    box.innerHTML = items
      .map((p) => {
        const badge =
          p.promo_type === "BOGO"
            ? '<span class="ml-1 px-2 py-0.5 rounded-full text-xs bg-purple-100 text-purple-800">BOGO Active</span>'
            : p.promo_type === "PERCENT_OFF"
              ? '<span class="ml-1 px-2 py-0.5 rounded-full text-xs bg-emerald-100 text-emerald-800">' + p.discount_percent + '% OFF</span>'
              : '<span class="ml-1 px-2 py-0.5 rounded-full text-xs bg-red-100 text-red-800">Expires in ' + p.days_to_expiry + 'd</span>';
        return (
          '<div class="p-3 rounded-xl bg-surface-container-low border border-outline-variant/30 flex items-center justify-between gap-2">' +
          '<div>' +
          '<p class="font-bold text-on-surface">' + p.name_en + badge + '</p>' +
          '<p class="text-xs text-outline mt-0.5">Stock: ' + p.stock_qty + ' ' + p.unit + ' • Price: ' + formatINR(p.effective_selling_price_paise) + '</p>' +
          '</div>' +
          '<div class="flex gap-1.5">' +
          '<button type="button" onclick="applyClearancePromo(\'' + p.id + '\', \'PERCENT_OFF\', 25)" class="px-2.5 py-1 rounded-lg bg-amber-100 text-amber-900 text-xs font-bold hover:bg-amber-200 cursor-pointer">25% OFF</button>' +
          '<button type="button" onclick="applyClearancePromo(\'' + p.id + '\', \'BOGO\', 0)" class="px-2.5 py-1 rounded-lg bg-purple-100 text-purple-900 text-xs font-bold hover:bg-purple-200 cursor-pointer">BOGO</button>' +
          '</div>' +
          '</div>'
        );
      })
      .join("");
  }

  function renderPrestockReady(items) {
    const box = document.getElementById("prestock-ready-list");
    if (!box) return;
    if (!items || items.length === 0) {
      box.innerHTML = '<p class="text-xs text-outline">Inventory is well stocked.</p>';
      return;
    }
    box.innerHTML = items
      .map((item) => {
        const sub =
          item.source === "low_stock"
            ? 'Left: ' + item.qty_left + ' ' + item.unit + ' • Pre-stock: ' + item.recommended_order_qty + ' ' + item.unit
            : 'Requested ' + item.request_count + 'x by customers';
        return (
          '<div class="p-3 rounded-xl bg-surface-container-low border border-outline-variant/30 flex items-center justify-between">' +
          '<div>' +
          '<p class="font-bold text-on-surface">' + item.name + '</p>' +
          '<p class="text-xs text-outline mt-0.5">' + sub + '</p>' +
          '</div>' +
          '<span class="px-2 py-0.5 rounded-full text-xs font-bold ' + (item.priority === 'high' ? 'bg-red-100 text-red-800' : 'bg-amber-100 text-amber-800') + '">' + item.priority.toUpperCase() + '</span>' +
          '</div>'
        );
      })
      .join("");
  }

  window.applyClearancePromo = async function (productId, promoType, discountPercent) {
    try {
      await apiFetch("/products/" + productId + "/clearance", {
        method: "POST",
        body: JSON.stringify({ promo_type: promoType, discount_percent: discountPercent }),
      });
      await hydrateDashboard();
    } catch (err) {
      alert(err.message || "Could not apply clearance promo");
    }
  };
})();

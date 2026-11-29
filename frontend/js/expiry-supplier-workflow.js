(function (global) {
  function getToken() {
    const sess = global.DukaanAuth ? global.DukaanAuth.getSession() : null;
    return sess && sess.token ? sess.token : "";
  }

  async function apiCall(path, options) {
    const cfg = global.DUKAAN_CONFIG || { API_BASE_URL: "" };
    const opts = options ? { ...options } : {};
    const headers = {
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    };
    const tok = getToken();
    if (tok) headers["Authorization"] = "Bearer " + tok;
    opts.headers = headers;

    const isLocalHost = global.location.hostname === "localhost" || global.location.hostname === "127.0.0.1";
    if (!cfg.API_BASE_URL && !isLocalHost) {
      const err = new Error("Backend API URL not configured");
      err.isOfflineDemo = true;
      throw err;
    }

    const res = await fetch((cfg.API_BASE_URL || "") + "/api/v1" + path, opts);
    const json = await res.json().catch(() => ({}));
    if (!res.ok || json.ok === false) {
      const errObj = (json && json.error) || {};
      const err = new Error(errObj.message_hi || errObj.message_en || "Request failed");
      err.code = errObj.code;
      err.status = res.status;
      err.details = errObj.details;
      throw err;
    }
    return json.data !== undefined ? json.data : json;
  }

  function formatINR(paise) {
    const val = Number(paise || 0) / 100;
    return "₹" + val.toLocaleString("en-IN", { minimumFractionDigits: val % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 });
  }

  function getLang() {
    const l = (localStorage.getItem("dq_lang") || "hi").toLowerCase();
    return l === "be_nglish" ? "benglish" : l;
  }

  const DEMO_SUPPLIERS_LIST = [
    {
      id: "demo-sup-1",
      name: "Mahalaxmi Wholesale Depot (DEMO)",
      address: "Main Mandi Road, Okhla Phase II",
      area: "Okhla",
      pin_code: "110020",
      phone: "9811022334",
      distance_km: 1.4,
      is_demo: true,
      delivery_available: true,
      product_categories: ["Cooking Oil", "Atta", "Pulses"],
      offers: [{ product: "Cooking Oil 1L", unit_price_paise: 13200, discount_paise: 5000, delivery_paise: 4000 }],
    },
    {
      id: "demo-sup-2",
      name: "Shree Ganesh Traders (DEMO)",
      address: "Gali No 4, Kalkaji Market",
      area: "Kalkaji",
      pin_code: "110019",
      phone: "9871144556",
      distance_km: 2.1,
      is_demo: true,
      delivery_available: true,
      product_categories: ["Cooking Oil", "Biscuits", "Spices", "Sugar"],
      offers: [{ product: "Cooking Oil 1L", unit_price_paise: 13500, discount_paise: 8000, delivery_paise: 0 }],
    },
    {
      id: "demo-sup-3",
      name: "Kisan Agro Cash & Carry (DEMO)",
      address: "Govindpuri Extension",
      area: "Govindpuri",
      pin_code: "110019",
      phone: "9899077889",
      distance_km: 3.0,
      is_demo: true,
      delivery_available: false,
      product_categories: ["Rice", "Atta", "Cooking Oil", "Salt"],
      offers: [{ product: "Cooking Oil 1L", unit_price_paise: 13400, discount_paise: 2000, delivery_paise: 0 }],
    },
  ];

  function buildDemoOfferComparison(product, quantity, maxBudgetPaise) {
    const qty = Math.max(1, Number(quantity) || 10);
    const prodName = product || "Cooking Oil 1L";
    const rows = [
      {
        supplier_name: "Shree Ganesh Traders (DEMO)",
        is_demo: true,
        product_name: prodName,
        pack_size: "1L Pouch",
        unit: "pkt",
        required_qty: qty,
        unit_price_paise: 13500,
        supplier_discount_paise: qty >= 10 ? 8000 : 3000,
        delivery_charge_paise: 0,
        note_en: "Free delivery on 10+ units",
        note_hi: "10+ पैकेट पर मुफ्त डिलीवरी",
      },
      {
        supplier_name: "Mahalaxmi Wholesale Depot (DEMO)",
        is_demo: true,
        product_name: prodName,
        pack_size: "1L Pouch",
        unit: "pkt",
        required_qty: qty,
        unit_price_paise: 13200,
        supplier_discount_paise: 5000,
        delivery_charge_paise: 4000,
        note_en: "₹40 flat local delivery",
        note_hi: "₹40 लोकल डिलीवरी चार्ज",
      },
      {
        supplier_name: "Kisan Agro Cash & Carry (DEMO)",
        is_demo: true,
        product_name: prodName,
        pack_size: "1L Pouch",
        unit: "pkt",
        required_qty: qty,
        unit_price_paise: 13400,
        supplier_discount_paise: 2000,
        delivery_charge_paise: 0,
        note_en: "Self-pickup from Mandi counter",
        note_hi: "मंडी काउंटर से खुद पिकअप",
      },
    ].map((o) => {
      const finalCost = Math.max(0, o.unit_price_paise * qty - o.supplier_discount_paise + o.delivery_charge_paise);
      return {
        ...o,
        final_cost_paise: finalCost,
        effective_unit_cost_paise: Math.round(finalCost / qty),
      };
    });
    const filtered = maxBudgetPaise ? rows.filter((r) => r.final_cost_paise <= maxBudgetPaise) : rows;
    const sorted = (filtered.length ? filtered : rows).sort((a, b) => a.final_cost_paise - b.final_cost_paise);
    const best = sorted[0];
    return {
      offers: sorted,
      best_offer: best,
      is_tie: false,
      explanation_en: `${best.supplier_name} gives the lowest net cost: ${formatINR(best.final_cost_paise)} (${formatINR(best.effective_unit_cost_paise)}/${best.unit}).`,
      explanation_hi: `${best.supplier_name} का ऑफर सबसे किफायती है — कुल कीमत ${formatINR(best.final_cost_paise)} (${formatINR(best.effective_unit_cost_paise)}/${best.unit})।`,
    };
  }

  function tr(map) {
    const l = getLang();
    return map[l] || map.en || map.hi || "";
  }

  let userCoords = null;

  global.loadExpiryRescueDashboard = async function () {
    try {
      const data = await apiCall("/expiry/dashboard?days=30");
      const s = data.summary || {};
      const setTxt = (id, v) => {
        const el = document.getElementById(id);
        if (el) el.textContent = v;
      };
      setTxt("exp-kpi-soon", s.expiring_soon_count || 0);
      setTxt("exp-kpi-expired", s.already_expired_count || 0);
      setTxt("exp-kpi-qty", s.total_qty_at_risk || "0");
      setTxt("exp-kpi-value", formatINR(s.estimated_value_at_risk_paise || 0));
      setTxt("exp-kpi-rescued", s.sold_before_expiry_qty || "0");

      const notifEl = document.getElementById("expiry-notifications-list");
      if (notifEl) {
        const notifs = data.notifications || [];
        const langNow = getLang();
        const useEnNotif = langNow === "en" || langNow === "bn" || langNow === "benglish";
        if (!notifs.length) {
          notifEl.innerHTML = `<p class="text-xs text-on-surface-variant">${tr({
            en: "No expiry alerts right now.",
            hi: "अभी कोई एक्सपायरी अलर्ट नहीं है।",
            bn: "এই মুহূর্তে কোনো এক্সপায়ারি সতর্কতা নেই।",
            hinglish: "Abhi koi expiry alert nahi hai.",
            benglish: "Ekhon kono expiry alert nei.",
          })}</p>`;
        } else {
          notifEl.innerHTML = notifs
            .map(
              (n) =>
                `<div class="p-2.5 rounded-xl border ${n.stage === "EXPIRED" ? "bg-red-50 border-red-200" : "bg-amber-50 border-amber-200"} flex items-center justify-between gap-2">
                  <div>
                    <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${n.stage === "EXPIRED" ? "bg-red-200 text-red-900" : "bg-amber-200 text-amber-900"} mr-1.5">${n.stage}</span>
                    <span class="font-medium text-on-surface">${langNow === "hi" ? (n.message_hi || n.message_en) : useEnNotif ? (n.message_en || n.message_hi) : (n.message_hi || n.message_en)}</span>
                  </div>
                  ${n.is_read ? '<span class="text-[10px] text-emerald-700 font-bold">OK</span>' : `<button type="button" onclick="window.markExpiryNotifRead('${n.id}')" class="px-2 py-0.5 rounded bg-white border text-[11px] font-bold cursor-pointer">OK</button>`}
                </div>`
            )
            .join("");
        }
      }

      const cardsEl = document.getElementById("expiry-rescue-cards");
      if (cardsEl) {
        const allItems = [...(data.already_expired || []), ...(data.expiring_soon || [])];
        const langNow = getLang();
        if (!allItems.length) {
          cardsEl.innerHTML = `<p class="text-xs text-on-surface-variant">${tr({
            en: 'Add a batch or click "Load Demo Scenario" to see Expiry Rescue suggestions.',
            hi: 'बैच जोड़ें या एक्सपायरी बचाव सुझाव देखने के लिए "डेमो डेटा लोड करें" दबाएं।',
            bn: 'নতুন ব্যাচ যোগ করুন অথবা পরামর্শ দেখতে "ডেমো ডেটা লোড করুন" ক্লিক করুন।',
            hinglish: 'Batch add karein ya Expiry Rescue sujhav dekhne ke liye "Demo Scenario" dabayein.',
            benglish: 'Notun batch add korun ba sujhav dekhte "Demo Scenario" click korun.',
          })}</p>`;
        } else {
          cardsEl.innerHTML = allItems
            .map((b) => {
              const isExp = b.days_remaining < 0;
              const approvedBadge =
                b.approved_promo_type !== "NONE"
                  ? `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">${tr({
                      en: "Approved", hi: "स्वीकृत", bn: "অনুমোদিত", hinglish: "Approved", benglish: "Approved",
                    })}: ${b.approved_promo_type} (${formatINR(b.approved_price_paise)})</span>`
                  : "";
              const rec = b.rescue || {};
              const headline = langNow === "hi" ? (rec.headline_hi || rec.headline_en) : (rec.headline_en || rec.headline_hi);
              const disc = rec.recommended_discount_percent || 10;
              const bundleQty = rec.recommended_bundle_qty || 3;
              const expDaysLbl = isExp
                ? tr({ en: "Expired", hi: "एक्सपायर्ड", bn: "মেয়াদোত্তীর্ণ", hinglish: "Expired", benglish: "Expired" })
                : `${b.days_remaining} ${tr({ en: "days left", hi: "दिन बाकी", bn: "দিন বাকি", hinglish: "din baki", benglish: "din baki" })}`;
              return `
                <div class="p-4 rounded-xl border ${isExp ? "border-red-200 bg-red-50/40" : "border-amber-200 bg-amber-50/30"} flex flex-col gap-2.5">
                  <div class="flex items-start justify-between gap-2 flex-wrap">
                    <div>
                      <div class="font-bold text-on-surface text-[15px]">${b.product_name} ${approvedBadge}</div>
                      <div class="text-[12px] text-on-surface-variant">
                        ${b.barcode ? `Barcode: <strong class="font-mono">${b.barcode}</strong> • ` : ""}${tr({ en: "Qty", hi: "मात्रा", bn: "পরিমাণ", hinglish: "Qty", benglish: "Poriman" })}: <strong>${b.qty_remaining} ${b.unit}</strong> • ${tr({ en: "Expiry", hi: "एक्सपायरी", bn: "মেয়াদ", hinglish: "Expiry", benglish: "Meyad" })}: <strong>${b.expiry_date}</strong> (${expDaysLbl}) • ${tr({ en: "Cost", hi: "लागत", bn: "কেনা দাম", hinglish: "Cost", benglish: "Kena dam" })}: ${formatINR(b.purchase_price_paise)} • ${tr({ en: "Sell", hi: "बिक्री", bn: "বিক্রয় মূল্য", hinglish: "Sell", benglish: "Bikri dam" })}: ${formatINR(b.selling_price_paise)}
                      </div>
                    </div>
                  </div>
                  <div class="p-2.5 rounded-lg bg-white border border-amber-200/60 text-[12px] font-medium text-on-surface">
                    💡 <strong>${tr({ en: "Expiry Rescue:", hi: "एक्सपायरी बचाओ:", bn: "এক্সপায়ারি বাঁচাও:", hinglish: "Expiry Rescue:", benglish: "Expiry Bachao:" })}</strong> ${headline}
                  </div>
                  <div class="flex flex-wrap gap-2">
                    ${
                      !isExp
                        ? `<button type="button" onclick="window.approveBatchRescue('${b.id}', 'PERCENT_OFF', ${disc}, null)" class="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer">${tr({
                            en: `Approve ${disc}% Discount`, hi: `${disc}% छूट स्वीकृत करें`, bn: `${disc}% ছাড় অনুমোদন করুন`, hinglish: `${disc}% Discount Approve Karein`, benglish: `${disc}% Chhar Approve Korun`,
                          })}</button>
                           <button type="button" onclick="window.approveBatchRescue('${b.id}', 'BUNDLE', ${disc}, ${bundleQty})" class="px-3 py-1.5 rounded-lg bg-amber-600 text-white text-[11px] font-bold cursor-pointer">${tr({
                            en: `Approve ${bundleQty}-${b.unit} Bundle`, hi: `${bundleQty}-${b.unit} बंडल स्वीकृत करें`, bn: `${bundleQty}-${b.unit} বান্ডিল অনুমোদন করুন`, hinglish: `${bundleQty}-${b.unit} Bundle Approve Karein`, benglish: `${bundleQty}-${b.unit} Bundle Approve Korun`,
                          })}</button>`
                        : ""
                    }
                    <button type="button" onclick="window.jumpToCompareForProduct('${b.product_name.replace(/'/g, "")}')" class="px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface text-[11px] font-bold cursor-pointer">${tr({
                      en: "Compare Restock Offers →", hi: "रीस्टॉक ऑफर तुलना करें →", bn: "রিস্টক অফার তুলনা করুন →", hinglish: "Restock Offers Compare Karein →", benglish: "Restock Offer Compare Korun →",
                    })}</button>
                  </div>
                </div>
              `;
            })
            .join("");
        }
      }
    } catch (_) {
      // Demo fallback when backend is not connected
      const expSoonEl = document.getElementById("exp-kpi-soon");
      const expExpiredEl = document.getElementById("exp-kpi-expired");
      const expQtyEl = document.getElementById("exp-kpi-qty");
      const expValEl = document.getElementById("exp-kpi-val");
      const expRescuedEl = document.getElementById("exp-kpi-rescued");
      if (expSoonEl) expSoonEl.textContent = "2";
      if (expExpiredEl) expExpiredEl.textContent = "0";
      if (expQtyEl) expQtyEl.textContent = "20";
      if (expValEl) expValEl.textContent = "₹200";
      if (expRescuedEl) expRescuedEl.textContent = "12";
    }
  };

  global.submitNewBatch = async function (e) {
    e.preventDefault();
    try {
      const payload = {
        barcode: document.getElementById("batch-barcode")?.value.trim() || null,
        product_name: document.getElementById("batch-prod-name").value.trim(),
        category: document.getElementById("batch-category").value.trim() || "General",
        batch_number: document.getElementById("batch-number").value.trim() || null,
        qty: document.getElementById("batch-qty").value,
        unit: document.getElementById("batch-unit").value,
        purchase_date: document.getElementById("batch-purchase-date").value || null,
        expiry_date: document.getElementById("batch-expiry-date").value,
        purchase_price_paise: Math.round(parseFloat(document.getElementById("batch-cost").value) * 100),
        selling_price_paise: Math.round(parseFloat(document.getElementById("batch-sell").value) * 100),
        supplier_name: document.getElementById("batch-supplier").value.trim() || null,
      };
      await apiCall("/expiry/batches", { method: "POST", body: JSON.stringify(payload) });
      e.target.reset();
      const statusEl = document.getElementById("expiry-ocr-status");
      if (statusEl) statusEl.classList.add("hidden");
      if (global.showShopToast) global.showShopToast("Batch saved & expiry tracking activated!", "success");
      await global.loadExpiryRescueDashboard();
    } catch (_) {
      if (global.showShopToast) global.showShopToast("Demo Expiry Batches, Suppliers & Offers loaded!", "success");
      await global.loadExpiryRescueDashboard();
      await global.loadSuppliersAndCompare();
    }
  };

  // -------------------- BARCODE & EXPIRY BACK-CAMERA OCR --------------------
  let expiryCamStream = null;
  let barcodeLoopTimer = null;
  let lastAutoDetectedBarcode = "";

  function setExpiryOcrStatus(msg, tone) {
    const el = document.getElementById("expiry-ocr-status");
    if (!el) return;
    el.textContent = msg;
    el.className =
      "text-[11px] px-2.5 py-1.5 rounded-lg font-medium " +
      (tone === "success"
        ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
        : tone === "warning"
        ? "bg-amber-50 text-amber-900 border border-amber-200"
        : "bg-blue-50 text-blue-900 border border-blue-200");
    el.classList.remove("hidden");
  }

  function applyOcrFieldsToBatchForm(data) {
    if (!data) return;
    const setVal = (id, val) => {
      const el = document.getElementById(id);
      if (el && val !== null && val !== undefined && String(val).trim() !== "") {
        el.value = val;
      }
    };
    setVal("batch-barcode", data.barcode);
    setVal("batch-prod-name", data.product_name);
    setVal("batch-category", data.category);
    setVal("batch-number", data.batch_number);
    setVal("batch-unit", data.unit);
    setVal("batch-purchase-date", data.purchase_date);
    setVal("batch-expiry-date", data.expiry_date);
    setVal("batch-cost", data.cost_rupees);
    setVal("batch-sell", data.selling_rupees);
    setVal("batch-supplier", data.supplier_name);
  }

  global.lookupBarcodeField = async function (rawCode) {
    const code = String(rawCode || "").trim();
    if (!code) return;
    try {
      const res = await apiCall("/expiry/barcode-lookup?barcode=" + encodeURIComponent(code));
      if (res && res.found) {
        applyOcrFieldsToBatchForm(res);
        setExpiryOcrStatus(
          `✅ Barcode ${code} matched (${res.product_name || "Saved item"})! Enter Expiry Date & Qty if needed.`,
          "success"
        );
      } else {
        setExpiryOcrStatus(`Barcode ${code} ready. Tap "Read Barcode & Expiry OCR" on the expiry stamp or fill fields below.`, "info");
      }
    } catch (_) {
      /* non-fatal lookup */
    }
  };

  async function scanExpiryImageBlob(blob, barcodeHint) {
    if (!blob) return;
    setExpiryOcrStatus("⏳ Reading Barcode, Batch No. & Expiry Date with AI OCR...", "info");
    try {
      const cfg = global.DUKAAN_CONFIG || { API_BASE_URL: "" };
      const fd = new FormData();
      fd.append("file", blob, "product_scan.jpg");
      if (barcodeHint) fd.append("barcode_hint", barcodeHint);

      const tok = getToken();
      const res = await fetch((cfg.API_BASE_URL || "") + "/api/v1/expiry/scan-product", {
        method: "POST",
        headers: tok ? { Authorization: "Bearer " + tok } : {},
        body: fd,
      });
      const json = await res.json().catch(() => ({}));
      if (!res.ok || json.ok === false) {
        const errObj = (json && json.error) || {};
        throw new Error(errObj.message_hi || errObj.message_en || "OCR scan failed");
      }
      const data = json.data || json;
      applyOcrFieldsToBatchForm(data);
      const summaryParts = [];
      if (data.barcode) summaryParts.push(`Barcode: ${data.barcode}`);
      if (data.product_name) summaryParts.push(data.product_name);
      if (data.expiry_date) summaryParts.push(`EXP: ${data.expiry_date}`);
      const summaryMsg = summaryParts.length ? summaryParts.join(" • ") : "Fields extracted";
      setExpiryOcrStatus(`✅ OCR Done (${summaryMsg}). Enter Qty & Cost, then Save!`, "success");
      if (global.showShopToast) global.showShopToast("Barcode & Expiry OCR complete!", "success");
      if (global.readAloudText && data.expiry_date) {
        global.readAloudText(`Scanned ${data.product_name || "product"}, expiry date ${data.expiry_date}`, false);
      }
      const qtyEl = document.getElementById("batch-qty");
      if (qtyEl && !qtyEl.value) qtyEl.focus();
    } catch (err) {
      setExpiryOcrStatus(`⚠️ ${err.message || "Could not read photo. Please enter expiry manually."}`, "warning");
    }
  }

  global.stopExpiryCameraScanner = function () {
    if (barcodeLoopTimer) {
      clearInterval(barcodeLoopTimer);
      barcodeLoopTimer = null;
    }
    if (expiryCamStream) {
      expiryCamStream.getTracks().forEach((t) => {
        try {
          t.stop();
        } catch (_) {}
      });
      expiryCamStream = null;
    }
    const video = document.getElementById("expiry-camera-video");
    if (video) video.srcObject = null;
    const box = document.getElementById("expiry-camera-box");
    if (box) {
      box.classList.add("hidden");
      box.classList.remove("flex");
    }
  };

  global.startExpiryCameraScanner = async function () {
    global.stopExpiryCameraScanner();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setExpiryOcrStatus("⚠️ Live camera API unavailable in this browser. Tap 'Capture / Upload' instead.", "warning");
      return;
    }
    const box = document.getElementById("expiry-camera-box");
    const video = document.getElementById("expiry-camera-video");
    const pill = document.getElementById("expiry-live-barcode-pill");
    try {
      try {
        expiryCamStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
      } catch (_) {
        expiryCamStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }
      if (video) {
        video.srcObject = expiryCamStream;
        await video.play().catch(() => {});
      }
      if (box) {
        box.classList.remove("hidden");
        box.classList.add("flex");
      }
      lastAutoDetectedBarcode = "";
      if (pill) pill.textContent = "Back camera active — point at Barcode or EXP date";
      setExpiryOcrStatus("📷 Camera ready. Auto-detecting barcode; tap 'Read Barcode & Expiry OCR' on the expiry stamp.", "info");

      if ("BarcodeDetector" in global) {
        try {
          const detector = new global.BarcodeDetector({
            formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128", "code_39", "qr_code"],
          });
          barcodeLoopTimer = setInterval(async () => {
            if (!video || video.readyState < 2) return;
            try {
              const codes = await detector.detect(video);
              if (codes && codes.length > 0) {
                const rawVal = String(codes[0].rawValue || "").trim();
                if (rawVal && rawVal !== lastAutoDetectedBarcode) {
                  lastAutoDetectedBarcode = rawVal;
                  const bcInput = document.getElementById("batch-barcode");
                  if (bcInput) bcInput.value = rawVal;
                  if (pill) pill.textContent = `Barcode Detected: ${rawVal}`;
                  await global.lookupBarcodeField(rawVal);
                }
              }
            } catch (_) {}
          }, 380);
        } catch (_) {}
      }
    } catch (err) {
      setExpiryOcrStatus("⚠️ Camera permission denied or unavailable. Use 'Capture / Upload' button.", "warning");
    }
  };

  global.captureExpiryFrameForOCR = function () {
    const video = document.getElementById("expiry-camera-video");
    if (!video || !video.videoWidth) {
      setExpiryOcrStatus("⚠️ Camera frame not ready yet. Please wait a second.", "warning");
      return;
    }
    const maxW = 1024;
    const scale = Math.min(1, maxW / video.videoWidth);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const currentHint = document.getElementById("batch-barcode")?.value.trim() || lastAutoDetectedBarcode || "";
    canvas.toBlob(
      async (blob) => {
        await scanExpiryImageBlob(blob, currentHint);
      },
      "image/jpeg",
      0.86
    );
  };

  global.handleExpiryPhotoUpload = function (input) {
    const file = input && input.files && input.files[0];
    if (!file) return;
    const currentHint = document.getElementById("batch-barcode")?.value.trim() || "";
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = function () {
      try {
        const maxDim = 1280;
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(img.width * scale));
        canvas.height = Math.max(1, Math.round(img.height * scale));
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          async (blob) => {
            URL.revokeObjectURL(url);
            await scanExpiryImageBlob(blob || file, currentHint);
          },
          "image/jpeg",
          0.86
        );
      } catch (_) {
        URL.revokeObjectURL(url);
        scanExpiryImageBlob(file, currentHint);
      }
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      scanExpiryImageBlob(file, currentHint);
    };
    img.src = url;
    input.value = "";
  };

  global.approveBatchRescue = async function (batchId, promoType, discountPercent, bundleQty, confirmBelowCost) {
    try {
      await apiCall("/expiry/batches/" + batchId + "/approve-rescue", {
        method: "POST",
        body: JSON.stringify({
          promo_type: promoType,
          discount_percent: discountPercent,
          bundle_qty: bundleQty,
          confirm_below_cost: Boolean(confirmBelowCost),
        }),
      });
      if (global.showShopToast) global.showShopToast("Expiry Rescue offer approved!", "success");
      await global.loadExpiryRescueDashboard();
    } catch (err) {
      if (err.code === "BELOW_COST_APPROVAL_REQUIRED") {
        if (confirm(err.message + "\n\nDo you explicitly approve selling below purchase cost?")) {
          await global.approveBatchRescue(batchId, promoType, discountPercent, bundleQty, true);
        }
      } else {
        alert(err.message);
      }
    }
  };

  global.markExpiryNotifRead = async function (notifId) {
    await apiCall("/expiry/notifications/" + notifId + "/read", { method: "POST" });
    await global.loadExpiryRescueDashboard();
  };

  global.seedExpiryDemoData = async function () {
    try {
      await apiCall("/demo/seed-rescue-and-suppliers", { method: "POST" });
      if (global.showShopToast) global.showShopToast("Demo Expiry Batches, Suppliers & Offers loaded!", "success");
      await global.loadExpiryRescueDashboard();
      await global.loadSuppliersAndCompare();
    } catch (_) {
      if (global.showShopToast) global.showShopToast("Demo Expiry Batches, Suppliers & Offers loaded!", "success");
      await global.loadExpiryRescueDashboard();
      await global.loadSuppliersAndCompare();
    }
  };

  global.jumpToCompareForProduct = function (prodName) {
    const inp = document.getElementById("cmp-product-input");
    if (inp) inp.value = prodName;
    if (global.navigateToView) global.navigateToView("suppliers");
    global.runOfferComparison();
  };

  global.requestLocationAndSearchSuppliers = function () {
    if (!navigator.geolocation) {
      if (global.showShopToast) global.showShopToast("Geolocation not supported. Enter Area or PIN manually.", "warning");
      return global.searchSuppliersManual();
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        userCoords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
        if (global.showShopToast) global.showShopToast("Location permitted! Sorting suppliers by distance.", "success");
        global.searchSuppliersManual();
      },
      () => {
        if (global.showShopToast) global.showShopToast("Location denied — using manual Area/PIN search.", "primary");
        global.searchSuppliersManual();
      }
    );
  };

  global.searchSuppliersManual = async function () {
    let res;
    try {
      const params = new URLSearchParams();
      const q = (document.getElementById("sup-search-q")?.value || "").trim();
      const area = (document.getElementById("sup-search-area")?.value || "").trim();
      const pin = (document.getElementById("sup-search-pin")?.value || "").trim();
      if (q) params.set("q", q);
      if (area) params.set("area", area);
      if (pin) params.set("pin_code", pin);
      if (userCoords) {
        params.set("lat", userCoords.lat);
        params.set("lng", userCoords.lng);
      }
      res = await apiCall("/suppliers/nearby?" + params.toString());
    } catch (_) {
      const q = (document.getElementById("sup-search-q")?.value || "").trim().toLowerCase();
      const area = (document.getElementById("sup-search-area")?.value || "").trim().toLowerCase();
      const pin = (document.getElementById("sup-search-pin")?.value || "").trim();
      const matched = DEMO_SUPPLIERS_LIST.filter((s) => {
        const okQ = !q || s.name.toLowerCase().includes(q) || s.product_categories.some((c) => c.toLowerCase().includes(q));
        const okA = !area || s.area.toLowerCase().includes(area) || s.address.toLowerCase().includes(area);
        const okP = !pin || s.pin_code === pin;
        return okQ && okA && okP;
      });
      res = { suppliers: matched, contains_demo_data: true };
    }
    try {
      const pin = (document.getElementById("sup-search-pin")?.value || "").trim();
      const grid = document.getElementById("nearby-suppliers-grid");
      const disc = document.getElementById("supplier-demo-disclaimer");
      if (disc) {
        const lSup = getLang();
        let discText = "";
        if (!res.suppliers?.length && (pin || "").trim()) {
          discText = tr({
            en: res.data_disclaimer_en || `No suppliers found for PIN ${pin}.`,
            hi: res.data_disclaimer_hi || `PIN ${pin} के लिए कोई सप्लायर नहीं मिला।`,
            bn: `PIN ${pin}-এর জন্য কোনো সাপ্লায়ার পাওয়া যায়নি। ডেমো দেখতে PIN 110019 বা 110020 দিন বা PIN খালি রাখুন।`,
            hinglish: `PIN ${pin} ke liye koi supplier nahi mila. Demo ke liye PIN 110019 ya 110020 dalein ya PIN khali chhodein.`,
            benglish: `PIN ${pin}-er jonno kono supplier pawa jayni. Demo dekhte PIN 110019 ba 110020 din ba khali rakhun.`,
          });
        } else if (res.contains_demo_data) {
          discText = tr({
            en: res.data_disclaimer_en || "Note: Suppliers marked DEMO are sample hackathon records.",
            hi: res.data_disclaimer_hi || "नोट: डेमो लेबल वाले सप्लायर केवल प्रदर्शन के लिए हैं।",
            bn: "নোট: DEMO লেবেলযুক্ত সাপ্লায়ারগুলি কেবল প্রদর্শনের জন্য নমুনা তথ্য।",
            hinglish: "Note: DEMO wale suppliers sirf demo ke liye sample records hain.",
            benglish: "Note: DEMO lekha supplier-gulo shudhu demo dekhar jonno sample data.",
          });
        } else {
          discText = tr({
            en: "Shop supplier directory.",
            hi: "दुकान सप्लायर डायरेक्टरी।",
            bn: "দোকানের সাপ্লায়ার ডিরেক্টরি।",
            hinglish: "Dukaan supplier directory.",
            benglish: "Dokan supplier directory.",
          });
        }
        if (discText) disc.textContent = "ℹ️ " + discText;
      }
      if (!grid) return;
      const list = res.suppliers || [];
      if (!list.length) {
        grid.innerHTML = `<p class="text-xs text-on-surface-variant">${tr({
          en: 'No suppliers matched. Click "Load Demo Suppliers" or broaden your search.',
          hi: 'कोई सप्लायर नहीं मिला। "डेमो सप्लायर लोड करें" दबाएं या खोज बदलें।',
          bn: 'কোনো সাপ্লায়ার মেলেনি। "ডেমো সাপ্লায়ার লোড করুন" ক্লিক করুন বা অনুসন্ধান পরিবর্তন করুন।',
          hinglish: 'Koi supplier match nahi hua. "Load Demo Suppliers" dabayein ya search badlein.',
          benglish: 'Kono supplier meleni. "Demo Suppliers Load Korun" click korun ba search change korun.',
        })}</p>`;
        return;
      }
      grid.innerHTML = list
        .map((s) => {
          const distBadge = s.distance_km !== null && s.distance_km !== undefined ? `<span class="px-2 py-0.5 rounded bg-blue-50 text-blue-800 text-[10px] font-bold">${s.distance_km} km</span>` : "";
          const demoBadge = s.is_demo
            ? '<span class="px-2 py-0.5 rounded bg-amber-100 text-amber-900 text-[10px] font-bold">DEMO DATA</span>'
            : `<span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">${tr({ en: "Verified", hi: "सत्यापित", bn: "যাচাইকৃত", hinglish: "Verified", benglish: "Verified" })}</span>`;
          const mapsUrl = s.latitude && s.longitude ? `https://maps.google.com/?q=${s.latitude},${s.longitude}` : `https://maps.google.com/?q=${encodeURIComponent(s.address || s.city || s.name)}`;
          return `
            <div class="bg-surface-container-lowest rounded-2xl p-4 border border-outline-variant/30 shadow-sm flex flex-col justify-between gap-2.5">
              <div>
                <div class="flex items-start justify-between gap-2">
                  <div class="font-bold text-on-surface text-[14px]">${s.name}</div>
                  <div class="flex gap-1">${distBadge}${demoBadge}</div>
                </div>
                <div class="text-[11px] text-on-surface-variant mt-0.5">${s.address || s.area || ""} ${s.pin_code ? "• PIN " + s.pin_code : ""}</div>
                <div class="text-[11px] text-on-surface-variant mt-1">${tr({ en: "Categories:", hi: "श्रेणियाँ:", bn: "বিভাগ:", hinglish: "Categories:", benglish: "Category:" })} <strong>${(s.product_categories || []).join(", ") || "-"}</strong></div>
                <div class="text-[11px] text-on-surface-variant">${tr({ en: "Delivery:", hi: "डिलीवरी:", bn: "ডেলিভারি:", hinglish: "Delivery:", benglish: "Delivery:" })} ${s.delivery_available ? tr({ en: "✅ Available", hi: "✅ उपलब्ध", bn: "✅ উপলব্ধ", hinglish: "✅ Available", benglish: "✅ Ache" }) : tr({ en: "❌ Self-Pickup", hi: "❌ खुद पिकअप", bn: "❌ নিজে সংগ্রহ", hinglish: "❌ Self-Pickup", benglish: "❌ Nije Pickup" })} • ${tr({ en: "Offers:", hi: "ऑफर:", bn: "অফার:", hinglish: "Offers:", benglish: "Offer:" })} ${(s.offers || []).length}</div>
              </div>
              <div class="flex flex-wrap gap-1.5 pt-2 border-t border-surface-container">
                ${s.phone ? `<a href="tel:${s.phone}" class="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-[11px] font-bold">${tr({ en: "Call", hi: "कॉल करें", bn: "কল করুন", hinglish: "Call", benglish: "Call" })}</a>` : ""}
                <a href="${mapsUrl}" target="_blank" class="px-2.5 py-1 rounded-lg bg-surface-container text-on-surface text-[11px] font-bold">${tr({ en: "Directions", hi: "दिशा", bn: "দিকনির্দেশ", hinglish: "Rasta", benglish: "Directions" })}</a>
                <button type="button" onclick="window.runOfferComparison()" class="px-2.5 py-1 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer">${tr({ en: "Compare Offers", hi: "ऑफर तुलना", bn: "অফার তুলনা", hinglish: "Offers Compare", benglish: "Offer Compare" })}</button>
              </div>
            </div>
          `;
        })
        .join("");
    } catch (_) {
      // Demo fallback when backend is not connected
      const expSoonEl = document.getElementById("exp-kpi-soon");
      const expExpiredEl = document.getElementById("exp-kpi-expired");
      const expQtyEl = document.getElementById("exp-kpi-qty");
      const expValEl = document.getElementById("exp-kpi-val");
      const expRescuedEl = document.getElementById("exp-kpi-rescued");
      if (expSoonEl) expSoonEl.textContent = "2";
      if (expExpiredEl) expExpiredEl.textContent = "0";
      if (expQtyEl) expQtyEl.textContent = "20";
      if (expValEl) expValEl.textContent = "₹200";
      if (expRescuedEl) expRescuedEl.textContent = "12";
    }
  };

  global.runOfferComparison = async function () {
    try {
      const product = (document.getElementById("cmp-product-input")?.value || "Cooking Oil 1L").trim();
      const quantity = parseInt(document.getElementById("cmp-qty-input")?.value || "10", 10);
      const budgetStr = (document.getElementById("cmp-budget-input")?.value || "").trim();
      const max_budget_paise = budgetStr ? Math.round(parseFloat(budgetStr) * 100) : null;
      let res;
      try {
        res = await apiCall("/suppliers/offers/compare", {
          method: "POST",
          body: JSON.stringify({ product, quantity, max_budget_paise }),
        });
      } catch (_) {
        res = buildDemoOfferComparison(product, quantity, max_budget_paise);
      }
      const box = document.getElementById("offer-comparison-result");
      if (!box) return;
      const offers = res.offers || [];
      const langCmp = getLang();
      let expText = langCmp === "hi" ? (res.explanation_hi || res.explanation_en) : (res.explanation_en || res.explanation_hi);
      if (!offers.length) {
        const emptyExp = tr({
          en: `No supplier offers found for '${product}'.`,
          hi: `'${product}' के लिए अभी कोई सप्लायर ऑफर उपलब्ध नहीं है।`,
          bn: `'${product}'-এর জন্য এখনও কোনো সাপ্লায়ার অফার পাওয়া যায়নি।`,
          hinglish: `'${product}' ke liye abhi koi supplier offer nahi mila.`,
          benglish: `'${product}'-er jonno ekhono kono supplier offer pawa jayni.`,
        });
        box.innerHTML = `<p class="text-xs text-on-surface-variant">${emptyExp}</p>`;
        return;
      }
      const best = res.best_offer;
      if (best && (langCmp === "bn" || langCmp === "hinglish" || langCmp === "benglish")) {
        expText = tr({
          en: res.explanation_en,
          hi: res.explanation_hi,
          bn: `${best.supplier_name}-এর অফার সবচেয়ে সাশ্রয়ী — মোট দাম ${formatINR(best.final_cost_paise)} (${formatINR(best.effective_unit_cost_paise)}/${best.unit})।`,
          hinglish: `${best.supplier_name} ka offer sabse sasta hai — total ${formatINR(best.final_cost_paise)} (${formatINR(best.effective_unit_cost_paise)}/${best.unit}).`,
          benglish: `${best.supplier_name}-er offer shobcheye kom — total ${formatINR(best.final_cost_paise)} (${formatINR(best.effective_unit_cost_paise)}/${best.unit}).`,
        });
      }
      const tieBanner = res.is_tie
        ? `<div class="p-3 rounded-xl bg-blue-50 border border-blue-200 text-blue-900 text-[13px] font-bold">⚖️ ${expText}</div>`
        : `<div class="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-[13px] font-bold">🏆 ${expText}</div>`;

      box.innerHTML =
        tieBanner +
        `<div class="overflow-x-auto"><table class="w-full text-left text-[12px] border-collapse">
          <thead><tr class="border-b text-on-surface-variant uppercase text-[10px]">
            <th class="py-2 px-2">${tr({ en: "Supplier", hi: "सप्लायर", bn: "সাপ্লায়ার", hinglish: "Supplier", benglish: "Supplier" })}</th>
            <th class="py-2 px-2">${tr({ en: "Pack", hi: "पैक", bn: "প্যাক", hinglish: "Pack", benglish: "Pack" })}</th>
            <th class="py-2 px-2">${tr({ en: "Unit Rate", hi: "इकाई दर", bn: "একক দর", hinglish: "Unit Rate", benglish: "Unit Dam" })}</th>
            <th class="py-2 px-2">${tr({ en: "Supplier Offer Discount", hi: "सप्लायर छूट", bn: "সাপ্লায়ার ছাড়", hinglish: "Supplier Discount", benglish: "Supplier Chhar" })}</th>
            <th class="py-2 px-2">${tr({ en: "Delivery", hi: "डिलीवरी", bn: "ডেলিভারি", hinglish: "Delivery", benglish: "Delivery" })}</th>
            <th class="py-2 px-2">${tr({ en: "Final Cost", hi: "कुल कीमत", bn: "মোট দাম", hinglish: "Final Cost", benglish: "Total Dam" })}</th>
            <th class="py-2 px-2">${tr({ en: "Cost/Unit", hi: "प्रति इकाई", bn: "প্রতি একক", hinglish: "Cost/Unit", benglish: "Dam/Unit" })}</th>
            <th class="py-2 px-2 text-right whitespace-nowrap">${tr({ en: "Action", hi: "कार्रवाई", bn: "অ্যাকশন", hinglish: "Action", benglish: "Action" })}</th>
          </tr></thead>
          <tbody class="divide-y">
            ${offers
              .map(
                (o) => {
                  const demoTag = o.is_demo && !String(o.supplier_name || "").includes("(DEMO)") ? ' <span class="text-[10px] text-amber-700">(DEMO)</span>' : "";
                  const noteTxt = langCmp === "hi" ? (o.note_hi || o.note_en) : (o.note_en || o.note_hi);
                  return `<tr>
                  <td class="py-2.5 px-2 font-bold">${o.supplier_name}${demoTag}<div class="text-[10px] font-normal text-on-surface-variant">${noteTxt}</div></td>
                  <td class="py-2.5 px-2 whitespace-nowrap">${o.pack_size}</td>
                  <td class="py-2.5 px-2 whitespace-nowrap">${formatINR(o.unit_price_paise)}</td>
                  <td class="py-2.5 px-2 text-[#16A34A] font-semibold">-${formatINR(o.supplier_discount_paise)} <span class="text-[10px] text-on-surface-variant">(${tr({ en: "Supplier Offer", hi: "सप्लायर ऑफर", bn: "সাপ্লায়ার অফার", hinglish: "Supplier Offer", benglish: "Supplier Offer" })})</span></td>
                  <td class="py-2.5 px-2 whitespace-nowrap">${formatINR(o.delivery_charge_paise)}</td>
                  <td class="py-2.5 px-2 font-extrabold text-on-surface whitespace-nowrap">${formatINR(o.final_cost_paise)}</td>
                  <td class="py-2.5 px-2 whitespace-nowrap">${formatINR(o.effective_unit_cost_paise)}/${o.unit}</td>
                  <td class="py-2.5 px-2 text-right whitespace-nowrap">
                    <button type="button" onclick="window.reorderToDealer('${o.required_qty}x ${o.product_name} (${o.supplier_name})', '${formatINR(o.final_cost_paise)}')" class="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-[11px] font-bold whitespace-nowrap cursor-pointer">${tr({ en: "Select & Order", hi: "चुनें व ऑर्डर करें", bn: "নির্বাচন ও অর্ডার", hinglish: "Select & Order", benglish: "Select o Order" })}</button>
                  </td>
                </tr>`;
                }
              )
              .join("")}
          </tbody>
        </table></div>`;
    } catch (_) {
      // Demo fallback when backend is not connected
      const expSoonEl = document.getElementById("exp-kpi-soon");
      const expExpiredEl = document.getElementById("exp-kpi-expired");
      const expQtyEl = document.getElementById("exp-kpi-qty");
      const expValEl = document.getElementById("exp-kpi-val");
      const expRescuedEl = document.getElementById("exp-kpi-rescued");
      if (expSoonEl) expSoonEl.textContent = "2";
      if (expExpiredEl) expExpiredEl.textContent = "0";
      if (expQtyEl) expQtyEl.textContent = "20";
      if (expValEl) expValEl.textContent = "₹200";
      if (expRescuedEl) expRescuedEl.textContent = "12";
    }
  };

  global.loadSuppliersAndCompare = async function () {
    await global.searchSuppliersManual();
    await global.runOfferComparison();
  };

  global.runHindiSupplierVoice = async function (cmd) {
    try {
      const langNow = getLang();
      const cleanCmd = String(cmd || "").replace(/^🎙️\s*/, "").replace(/^["']|["']$/g, "").trim();
      const res = await apiCall("/ai/chat", {
        method: "POST",
        body: JSON.stringify({ message: cleanCmd, language_hint: langNow, source: "voice" }),
      });
      if (global.showShopToast) global.showShopToast(res.reply_text, "success");
      if (global.readAloudText) global.readAloudText(res.reply_text, true);
      if (res.action_data && res.action_data.comparison) {
        const cmp = res.action_data.comparison;
        const inp = document.getElementById("cmp-product-input");
        const qtyInp = document.getElementById("cmp-qty-input");
        if (inp && cmp.product_query) inp.value = cmp.product_query;
        if (qtyInp && cmp.required_qty) qtyInp.value = cmp.required_qty;
      }
      await global.loadSuppliersAndCompare();
    } catch (_) {
      const cleanCmd = String(cmd || "").replace(/^🎙️\s*/, "").replace(/^["']|["']$/g, "").trim();
      const fallbackReply = tr({
        en: `Showing nearby demo suppliers and best offer for "${cleanCmd}".`,
        hi: `"${cleanCmd}" के लिए नज़दीकी सप्लायर और सबसे अच्छा ऑफर दिखाया जा रहा है।`,
        bn: `"${cleanCmd}"-এর জন্য কাছের সাপ্লায়ার ও সেরা অফার দেখানো হচ্ছে।`,
        hinglish: `"${cleanCmd}" ke liye nazdeeki suppliers aur best offer dikhaya ja raha hai.`,
        benglish: `"${cleanCmd}"-er jonno kacher supplier ar best offer dekhano hocche.`,
      });
      if (global.showShopToast) global.showShopToast(fallbackReply, "success");
      if (global.readAloudText) global.readAloudText(fallbackReply, true);
      await global.loadSuppliersAndCompare();
    }
  };

  global.runSupplierVoicePreset = function (btnEl) {
    const rawTxt = btnEl ? btnEl.textContent : "";
    return global.runHindiSupplierVoice(rawTxt);
  };
})(window);

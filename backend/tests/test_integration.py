from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.core.rate_limit import rate_limiter
from app.db.session import Base, _make_engine, get_db
from app.integrations.gemini import BillOcrRowSchema, BillOcrSchema
from app.main import app
from sqlalchemy.orm import sessionmaker

TEST_ENGINE = _make_engine("sqlite:///./test_integration.db")
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)


def _override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_db():
    rate_limiter.clear()
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    yield
    Base.metadata.drop_all(bind=TEST_ENGINE)
    app.dependency_overrides.clear()


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_sample_png_bytes() -> bytes:
    img = Image.new("RGB", (100, 100), color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_full_end_to_end_flows():
    client = TestClient(app)

    # 1. Signup -> OTP verify -> Dashboard summary
    r = client.post(
        "/api/v1/auth/signup/otp/request",
        json={
            "shop_name": "Sharma Kirana",
            "owner_name": "Rajesh Sharma",
            "mobile": "9876543210",
            "language": "hi",
            "shop_type": "kirana",
        },
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.post(
        "/api/v1/auth/signup/otp/verify",
        json={"mobile": "9876543210", "otp": "123456"},
    )
    assert r.status_code == 200
    token = r.json()["data"]["token"]
    headers = _auth_headers(token)

    r = client.get("/api/v1/dashboard/summary", headers=headers)
    assert r.status_code == 200
    assert r.json()["data"]["today_sales_paise"] == 0

    # Create product & customers
    r = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name_en": "Toor Dal Premium",
            "name_hi": "तूर दाल",
            "unit": "kg",
            "stock_qty": 10,
            "min_threshold": 5,
            "cost_price_paise": 13000,
            "selling_price_paise": 15500,
        },
    )
    assert r.status_code == 200
    dal_id = r.json()["data"]["id"]

    r = client.post("/api/v1/customers", headers=headers, json={"name": "Rahul", "phone": "9876543212"})
    assert r.status_code == 200
    rahul_id = r.json()["data"]["id"]

    r = client.post("/api/v1/customers", headers=headers, json={"name": "Ram Ray", "phone": "9876543211"})
    assert r.status_code == 200

    # 2. Scan a bill (mock Gemini OCR) -> confirm -> stock rises
    mock_ocr = BillOcrSchema(
        supplier="Metro Wholesale",
        bill_date="2026-11-28",
        rows=[
            BillOcrRowSchema(
                serial_no=1,
                brand_item="Toor Dal Premium",
                qty=5.0,
                unit="kg",
                selling_price=160.0,
                cost_price=135.0,
                gst_percent=0.0,
                printed_amount=675.0,
                confidence=0.95,
            )
        ],
        subtotal=675.0,
        gst=0.0,
        interest=0.0,
        total=675.0,
    )
    with patch("app.services.purchase_service.gemini_client.scan_bill", return_value=mock_ocr):
        r = client.post(
            "/api/v1/bills/scan",
            headers=headers,
            files={"file": ("bill.png", _make_sample_png_bytes(), "image/png")},
        )
    assert r.status_code == 200
    purchase_id = r.json()["data"]["id"]
    assert r.json()["data"]["status"] == "DRAFT"

    r = client.post(f"/api/v1/purchases/{purchase_id}/confirm", headers=headers)
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "CONFIRMED"

    r = client.get("/api/v1/products", headers=headers)
    assert float(r.json()["data"][0]["stock_qty"]) == 15.0

    # 3. "Rahul ne 250 rupaye udhar liye" -> confirm -> Khata balance 250
    r = client.post(
        "/api/v1/voice/interpret",
        headers=headers,
        json={"text": "Rahul ne 250 rupaye udhar liye", "language": "hinglish", "source": "voice"},
    )
    assert r.status_code == 200
    pending_id = r.json()["data"]["pending_action"]["id"]
    r = client.post(f"/api/v1/pending-actions/{pending_id}/confirm", headers=headers, json={})
    assert r.status_code == 200

    r = client.get(f"/api/v1/customers/{rahul_id}", headers=headers)
    assert r.json()["data"]["balance_paise"] == 25000

    # 3b. AI chat udhar for a brand-new customer ("Ramesh") -> confirm auto-creates customer
    r_new_udhar = client.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={"message": "Ramesh ka 250 udhar likh lo", "language_hint": "hinglish"},
    )
    assert r_new_udhar.status_code == 200
    assert r_new_udhar.json()["data"]["mode"] == "pending_confirmation"
    ramesh_pa = r_new_udhar.json()["data"]["pending_action"]
    assert ramesh_pa["intent"]["customer_name"] == "Ramesh"
    r_ramesh_conf = client.post(f"/api/v1/pending-actions/{ramesh_pa['id']}/confirm", headers=headers, json={})
    assert r_ramesh_conf.status_code == 200
    custs = client.get("/api/v1/customers", headers=headers).json()["data"]
    ramesh = [c for c in custs if c["name"] == "Ramesh"]
    assert len(ramesh) == 1
    assert client.get(f"/api/v1/customers/{ramesh[0]['id']}", headers=headers).json()["data"]["balance_paise"] == 25000

    # 4. "Rahul ne 200 rupaye jama kiye" -> balance 50
    r = client.post(
        "/api/v1/voice/interpret",
        headers=headers,
        json={"text": "Rahul ne 200 rupaye jama kiye", "language": "hinglish", "source": "voice"},
    )
    pending_id_2 = r.json()["data"]["pending_action"]["id"]
    r = client.post(f"/api/v1/pending-actions/{pending_id_2}/confirm", headers=headers, json={})
    assert r.status_code == 200

    r = client.get(f"/api/v1/customers/{rahul_id}", headers=headers)
    assert r.json()["data"]["balance_paise"] == 5000

    # 5. "Aaj 500 rupaye ka maal becha" -> confirm -> today's sales rise
    r = client.post(
        "/api/v1/voice/interpret",
        headers=headers,
        json={"text": "Aaj 500 rupaye ka maal becha", "language": "hinglish", "source": "voice"},
    )
    pending_id_3 = r.json()["data"]["pending_action"]["id"]
    r = client.post(f"/api/v1/pending-actions/{pending_id_3}/confirm", headers=headers, json={})
    assert r.status_code == 200

    r = client.get("/api/v1/dashboard/summary", headers=headers)
    assert r.json()["data"]["today_sales_paise"] >= 50000

    # Direct product sale -> stock falls, then undo within 10s reverses it
    r = client.post(
        "/api/v1/sales",
        headers={**headers, "Idempotency-Key": "direct-sale-1"},
        json={"items": [{"product_id": dal_id, "qty": 2}], "payment_mode": "cash"},
    )
    assert r.status_code == 200
    assert float(client.get("/api/v1/products", headers=headers).json()["data"][0]["stock_qty"]) == 13.0

    r = client.post("/api/v1/undo/last", headers=headers)
    assert r.status_code == 200
    assert float(client.get("/api/v1/products", headers=headers).json()["data"][0]["stock_qty"]) == 15.0

    # 6. "Ram Ray ka udhar dikhao" -> customer ledger answer
    r = client.post(
        "/api/v1/voice/interpret",
        headers=headers,
        json={"text": "Ram Ray ka udhar dikhao", "language": "hinglish", "source": "voice"},
    )
    assert r.status_code == 200
    assert r.json()["data"]["intent"] == "SHOW_CUSTOMER"
    assert r.json()["data"]["data"]["customer"] == "Ram Ray"

    # 7. Cross-shop isolation via HTTP
    r_req_b = client.post(
        "/api/v1/auth/signup/otp/request",
        json={"shop_name": "Other Shop", "owner_name": "Owner B", "mobile": "9111111111", "language": "en", "shop_type": "kirana"},
    )
    assert r_req_b.status_code == 200
    token_b = client.post(
        "/api/v1/auth/signup/otp/verify", json={"mobile": "9111111111", "otp": "123456"}
    ).json()["data"]["token"]
    r_b = client.get("/api/v1/products", headers=_auth_headers(token_b))
    assert r_b.status_code == 200
    assert r_b.json()["data"] == []

    # 8. Sellers & Missed Demand (out-of-stock request + AI chat logging + recommendation)
    r_seller = client.post(
        "/api/v1/sellers",
        headers=headers,
        json={
            "name": "Metro Wholesale Agency",
            "phone": "9811290182",
            "brands": ["HUL", "Clinic Plus"],
            "product_categories": ["Shampoo", "Soap"],
        },
    )
    assert r_seller.status_code == 200

    # First customer asks at dashboard (manual log)
    r_md1 = client.post(
        "/api/v1/missed-demands",
        headers=headers,
        json={"product_name": "Clinic Plus Shampoo", "brand": "Clinic Plus", "category": "Shampoo"},
    )
    assert r_md1.status_code == 200
    demand_id = r_md1.json()["data"]["entry"]["id"]

    # Second customer asks via AI Help Desk / Voice chat
    r_ai = client.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={"message": "Customer asked for Clinic Plus Shampoo", "language": "en"},
    )
    assert r_ai.status_code == 200
    assert r_ai.json()["data"]["intent"] == "LOG_MISSED_DEMAND"

    r_list = client.get("/api/v1/missed-demands", headers=headers)
    assert r_list.status_code == 200
    recs = r_list.json()["data"]["recommendations"]
    assert len(recs) == 1
    assert recs[0]["request_count"] == 2
    assert len(recs[0]["timestamps"]) == 2
    assert recs[0]["matched_sellers"][0]["name"] == "Metro Wholesale Agency"

    r_ins = client.get("/api/v1/ai/insights", headers=headers)
    assert r_ins.status_code == 200
    assert any(c["type"] == "missed_demand" for c in r_ins.json()["data"])

    r_res = client.post(f"/api/v1/missed-demands/{demand_id}/resolve", headers=headers, json={"status": "STOCKED"})
    assert r_res.status_code == 200
    assert r_res.json()["data"]["resolved_count"] == 2

    # 9. Near-Expiry Clearance (BOGO / 25% OFF) & Blinkit Pre-Stock Ready List
    exp_date = (datetime.now(timezone.utc).date() + timedelta(days=2)).isoformat()
    r_exp = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name_en": "Amul Milk 500ml",
            "unit": "packet",
            "stock_qty": 10,
            "min_threshold": 4,
            "cost_price_paise": 2400,
            "selling_price_paise": 2800,
            "expiry_date": exp_date,
        },
    )
    assert r_exp.status_code == 200
    milk_id = r_exp.json()["data"]["id"]

    r_clr = client.get("/api/v1/inventory/clearance?days=7", headers=headers)
    assert r_clr.status_code == 200
    assert len(r_clr.json()["data"]) == 1
    assert r_clr.json()["data"][0]["suggested_promo"] == "BOGO"

    r_apply = client.post(
        f"/api/v1/products/{milk_id}/clearance",
        headers=headers,
        json={"promo_type": "PERCENT_OFF", "discount_percent": 25},
    )
    assert r_apply.status_code == 200
    assert r_apply.json()["data"]["effective_selling_price_paise"] == 2100

    r_pre = client.get("/api/v1/inventory/prestock", headers=headers)
    assert r_pre.status_code == 200
    assert r_pre.json()["data"]["near_expiry_count"] == 1

    # 10. 5-Language AI Chat + Dealer Portal + New Frontend Routes
    for lang in ("en", "hi", "bn", "hinglish", "benglish"):
        r_lang = client.post(
            "/api/v1/ai/chat",
            headers=headers,
            json={"message": "Aaj kitna bika?", "language_hint": lang},
        )
        assert r_lang.status_code == 200
        assert r_lang.json()["data"]["detected_language"] == lang
        assert len(r_lang.json()["data"]["reply_text"]) > 5

    # Role mismatch check (shopkeeper number trying dealer login -> 409 ROLE_MISMATCH)
    r_mismatch = client.post(
        "/api/v1/auth/login/otp/request",
        json={"mobile": "9876543210", "role": "dealer"},
    )
    assert r_mismatch.status_code == 409
    assert r_mismatch.json()["error"]["code"] == "ROLE_MISMATCH"

    # Dealer restock request lifecycle
    r_dr = client.post(
        "/api/v1/dealer/requests",
        headers=headers,
        json={"items": "10x Toor Dal 1kg", "amount": "₹1,420", "terms": "COD"},
    )
    assert r_dr.status_code == 200
    req_id = r_dr.json()["data"]["db_id"]
    r_dr_patch = client.patch(
        f"/api/v1/dealer/requests/{req_id}",
        headers=headers,
        json={"status": "ACCEPTED", "eta": "30 mins"},
    )
    assert r_dr_patch.status_code == 200
    assert r_dr_patch.json()["data"]["status"] == "ACCEPTED"

    for route in ("/", "/index.html", "/auth.html", "/shopkeeper.html", "/dealer.html", "/css/shared.css", "/js/app-config.js", "/js/api-client.js"):
        assert client.get(route).status_code == 200

    # 11. Expiry Alert, Expiry Rescue (below-cost guard), Nearby Suppliers & Hindi Voice
    r_demo = client.post("/api/v1/demo/seed-rescue-and-suppliers", headers=headers)
    assert r_demo.status_code == 200
    dash1 = r_demo.json()["data"]
    assert dash1["summary"]["expiring_soon_count"] >= 2
    notif_count_1 = len(dash1["notifications"])

    # Refreshing dashboard must NOT duplicate notifications
    dash2 = client.get("/api/v1/expiry/dashboard", headers=headers).json()["data"]
    assert len(dash2["notifications"]) == notif_count_1

    parle_batch = [b for b in dash2["expiring_soon"] if "Parle-G" in b["product_name"]][0]
    # Attempting 50% off (below purchase cost 800 paise) without confirm_below_cost -> 422
    r_bc = client.post(
        f"/api/v1/expiry/batches/{parle_batch['id']}/approve-rescue",
        headers=headers,
        json={"promo_type": "PERCENT_OFF", "discount_percent": 50, "confirm_below_cost": False},
    )
    assert r_bc.status_code == 422
    assert r_bc.json()["error"]["code"] == "BELOW_COST_APPROVAL_REQUIRED"

    # Approving safe 15% bundle offer succeeds
    r_ok = client.post(
        f"/api/v1/expiry/batches/{parle_batch['id']}/approve-rescue",
        headers=headers,
        json={"promo_type": "BUNDLE", "discount_percent": 15, "bundle_qty": 3},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"]["status"] == "RESCUED"

    # Nearby suppliers with geolocation + manual PIN fallback
    r_sup_geo = client.get("/api/v1/suppliers/nearby?q=Oil&lat=28.54&lng=77.26", headers=headers)
    assert r_sup_geo.status_code == 200
    assert r_sup_geo.json()["data"]["contains_demo_data"] is True
    assert r_sup_geo.json()["data"]["suppliers"][0]["distance_km"] is not None

    r_sup_pin = client.get("/api/v1/suppliers/nearby?pin_code=110019", headers=headers)
    assert r_sup_pin.status_code == 200
    assert r_sup_pin.json()["data"]["count"] >= 1

    # Hindi Voice Intents (all 7)
    hindi_cases = [
        ("कौन सा सामान एक्सपायर होने वाला है?", "EXPIRY_CHECK"),
        ("बिस्किट एक्सपायर होने वाले हैं इन्हें बचाने के लिए ऑफर बताओ", "EXPIRY_RESCUE"),
        ("मेरे आस-पास कौन-कौन से सप्लायर हैं?", "NEARBY_SUPPLIER_SEARCH"),
        ("मेरे नज़दीक तेल के डीलर दिखाओ।", "PRODUCT_DEALER_SEARCH"),
        ("मेरे आस-पास के सभी तेल सप्लायर की कीमत तुलना करो।", "SUPPLIER_PRICE_COMPARISON"),
        ("दस तेल के पैकेट खरीदने पर किस डीलर का ऑफर सबसे अच्छा है?", "BULK_OFFER_SEARCH"),
        ("इस सामान को खरीदने पर कितनी बचत होगी?", "PURCHASE_SAVINGS_CHECK"),
    ]
    for phrase, expected_intent in hindi_cases:
        r_v = client.post(
            "/api/v1/ai/chat",
            headers=headers,
            json={"message": phrase, "language_hint": "hi"},
        )
        assert r_v.status_code == 200
        assert r_v.json()["data"]["intent"] == expected_intent

    # 12. Live AI Bill Generator + OCR Scan -> Confirm -> Health check
    with patch(
        "app.services.purchase_service.gemini_client.scan_bill",
        return_value=mock_ocr,
    ):
        r_gen = client.post("/api/v1/bills/generate-ai", headers=headers)
    assert r_gen.status_code == 200
    gen_data = r_gen.json()["data"]
    assert gen_data["generated_bill_image_data_url"].startswith("data:image/png;base64,")
    assert gen_data["status"] == "DRAFT"
    r_gen_conf = client.post(f"/api/v1/purchases/{gen_data['id']}/confirm", headers=headers)
    assert r_gen_conf.status_code == 200
    assert r_gen_conf.json()["data"]["status"] == "CONFIRMED"

    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert "qwen_configured" in r_health.json()["data"]

    # 13. Expiry Rescue Barcode + Product Label OCR + Barcode Lookup
    from app.integrations.gemini import ProductLabelOcrSchema
    exp_4d = (datetime.now(timezone.utc).date() + timedelta(days=4)).isoformat()
    mock_label_ocr = ProductLabelOcrSchema(
        barcode="8901058891234",
        product_name="Maggi 2-Minute Noodles 280g",
        category="Instant Food",
        batch_number="MG-26-B4",
        expiry_date=exp_4d,
        mrp_rupees=56.0,
        unit="packet",
        confidence=0.95,
    )
    with patch("app.services.expiry_service.gemini_client.scan_product_label", return_value=mock_label_ocr):
        r_scan_prod = client.post(
            "/api/v1/expiry/scan-product",
            headers=headers,
            files={"file": ("packet.png", _make_sample_png_bytes(), "image/png")},
            data={"barcode_hint": "8901058891234"},
        )
    assert r_scan_prod.status_code == 200
    scan_data = r_scan_prod.json()["data"]
    assert scan_data["barcode"] == "8901058891234"
    assert scan_data["expiry_date"] == exp_4d
    assert scan_data["selling_rupees"] == 56.0

    r_add_bc = client.post(
        "/api/v1/expiry/batches",
        headers=headers,
        json={
            "barcode": "8901058891234",
            "product_name": "Maggi 2-Minute Noodles 280g",
            "category": "Instant Food",
            "batch_number": "MG-26-B4",
            "unit": "packet",
            "qty": 15,
            "expiry_date": exp_4d,
            "purchase_price_paise": 4600,
            "selling_price_paise": 5600,
            "supplier_name": "Nestle Hub",
        },
    )
    assert r_add_bc.status_code == 200
    assert r_add_bc.json()["data"]["barcode"] == "8901058891234"

    r_lk = client.get("/api/v1/expiry/barcode-lookup?barcode=8901058891234", headers=headers)
    assert r_lk.status_code == 200
    assert r_lk.json()["data"]["found"] is True
    assert r_lk.json()["data"]["source"] == "batch_history"
    assert r_lk.json()["data"]["cost_rupees"] == 46.0

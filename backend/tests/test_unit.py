from decimal import Decimal
import pytest

from app.core.errors import AppError
from app.core.money import multiply_qty_paise, paise_to_rupees, rupees_to_paise
from app.core.rate_limit import rate_limiter
from app.db.models import Customer, Product, Shop, User
from app.db.session import Base, _make_engine
from app.schemas.domain import (
    ProductCreate,
    SaleCreateRequest,
    SaleItemInput,
    StockAdjustRequest,
    UdharCreateRequest,
    UdharRepaymentRequest,
)
from app.services.catalog_service import CatalogService
from app.services.ledger_service import LedgerService
from app.utils.fuzzy import normalize_name
from app.utils.number_words import convert_number_words
from sqlalchemy.orm import sessionmaker


def _make_test_db():
    engine = _make_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return Session()


def _create_shop_and_user(db, mobile="9999900001", name="Shop A"):
    shop = Shop(name=name, owner_name="Owner", mobile=mobile, language_pref="en", shop_type="kirana")
    db.add(shop)
    db.flush()
    user = User(shop_id=shop.id, mobile=mobile, role="owner")
    db.add(user)
    db.commit()
    return shop, user


def test_money_rounding():
    assert rupees_to_paise("250.555") == 25056
    assert rupees_to_paise(Decimal("10.005")) == 1001
    assert paise_to_rupees(25050) == Decimal("250.50")
    assert multiply_qty_paise(Decimal("1.5"), 15500) == 23250


def test_number_words_multilingual():
    assert "250" in convert_number_words("do sau pachaas rupaye")
    assert "250" in convert_number_words("দুইশো পঞ্চাশ টাকা")
    assert "500" in convert_number_words("पांच सौ रुपये")
    assert "1200" in convert_number_words("ek hazaar do sau")


def test_stock_never_negative():
    db = _make_test_db()
    shop, user = _create_shop_and_user(db)
    cat = CatalogService(db)
    prod = cat.create_product(
        shop.id,
        user.id,
        ProductCreate(name_en="Sugar", unit="kg", stock_qty=Decimal("2"), selling_price_paise=5000),
    )
    with pytest.raises(AppError) as exc:
        cat.adjust_stock(shop.id, user.id, prod["id"], StockAdjustRequest(qty=Decimal("-5"), reason="adjustment"))
    assert exc.value.code == "INSUFFICIENT_STOCK"

    # Explicit adjustment flag allows negative
    adjusted = cat.adjust_stock(
        shop.id, user.id, prod["id"], StockAdjustRequest(qty=Decimal("-5"), reason="adjustment", allow_negative=True)
    )
    assert Decimal(adjusted["stock_qty"]) == Decimal("-3.000")


def test_profit_null_when_cost_missing():
    db = _make_test_db()
    shop, user = _create_shop_and_user(db)
    cat = CatalogService(db)
    prod = cat.create_product(
        shop.id,
        user.id,
        ProductCreate(name_en="Unpriced Cost Item", unit="piece", stock_qty=Decimal("10"), cost_price_paise=None, selling_price_paise=2000),
    )
    ledger = LedgerService(db)
    tx, warnings = ledger.record_sale(
        shop.id,
        user.id,
        SaleCreateRequest(items=[SaleItemInput(product_id=prod["id"], qty=Decimal("2"))], payment_mode="cash"),
    )
    assert "profit_estimate_unavailable" in warnings
    assert tx["sale_lines"][0]["line_profit_paise"] is None


def test_udhar_balance_and_repayment_warning_and_advance():
    db = _make_test_db()
    shop, user = _create_shop_and_user(db)
    cust = Customer(shop_id=shop.id, name="Rahul", normalized_name=normalize_name("Rahul"))
    db.add(cust)
    db.commit()

    ledger = LedgerService(db)
    ledger.record_udhar(shop.id, user.id, UdharCreateRequest(customer_id=cust.id, amount_paise=25000))
    assert ledger.get_customer_detail(shop.id, cust.id)["balance_paise"] == 25000

    # Repayment exceeding due without confirm_advance raises warning error
    with pytest.raises(AppError) as exc:
        ledger.record_repayment(shop.id, user.id, UdharRepaymentRequest(customer_id=cust.id, amount_paise=30000))
    assert exc.value.code == "REPAYMENT_EXCEEDS_DUE"

    # Confirming advance succeeds and records negative balance
    _, warnings = ledger.record_repayment(
        shop.id, user.id, UdharRepaymentRequest(customer_id=cust.id, amount_paise=30000, confirm_advance=True)
    )
    assert "advance_recorded" in warnings
    assert ledger.get_customer_detail(shop.id, cust.id)["balance_paise"] == -5000


def test_idempotency_and_undo_reversal():
    db = _make_test_db()
    shop, user = _create_shop_and_user(db)
    cat = CatalogService(db)
    prod = cat.create_product(
        shop.id,
        user.id,
        ProductCreate(name_en="Atta", unit="kg", stock_qty=Decimal("10"), cost_price_paise=4000, selling_price_paise=4500),
    )
    ledger = LedgerService(db)
    req = SaleCreateRequest(items=[SaleItemInput(product_id=prod["id"], qty=Decimal("2"))], payment_mode="cash")

    tx1, _ = ledger.record_sale(shop.id, user.id, req, idempotency_key="sale-key-1")
    tx2, _ = ledger.record_sale(shop.id, user.id, req, idempotency_key="sale-key-1")
    assert tx1["id"] == tx2["id"]
    assert Decimal(cat.list_products(shop.id)[0]["stock_qty"]) == Decimal("8.000")

    ledger.undo_last(shop.id, user.id)
    assert Decimal(cat.list_products(shop.id)[0]["stock_qty"]) == Decimal("10.000")
    assert ledger.get_transaction(shop.id, tx1["id"])["status"] == "UNDONE"


def test_shop_isolation():
    db = _make_test_db()
    shop_a, user_a = _create_shop_and_user(db, mobile="9999900001", name="Shop A")
    shop_b, user_b = _create_shop_and_user(db, mobile="9999900002", name="Shop B")

    cat = CatalogService(db)
    prod_a = cat.create_product(
        shop_a.id, user_a.id, ProductCreate(name_en="Secret Tea", unit="packet", stock_qty=Decimal("5"), selling_price_paise=10000)
    )
    assert len(cat.list_products(shop_a.id)) == 1
    assert len(cat.list_products(shop_b.id)) == 0
    with pytest.raises(AppError):
        cat.update_product(shop_b.id, user_b.id, prod_a["id"], {})


def test_offer_comparison_tie_and_min_qty_math():
    from app.schemas.domain import OfferCompareRequest, SellerCreate, SupplierOfferCreate
    from app.services.supplier_service import SupplierDiscoveryService

    db = _make_test_db()
    shop, user = _create_shop_and_user(db)
    svc = SupplierDiscoveryService(db)
    sup_a = svc.create_supplier(shop.id, user.id, SellerCreate(name="Dealer A", is_demo=True))
    sup_b = svc.create_supplier(shop.id, user.id, SellerCreate(name="Dealer B", is_demo=True))
    sup_c = svc.create_supplier(shop.id, user.id, SellerCreate(name="Dealer C", is_demo=True))

    # Dealer A: 10 * 100 - 50 + 0 = 950
    svc.create_offer(shop.id, user.id, SupplierOfferCreate(supplier_id=sup_a["id"], product_name="Cooking Oil", pack_size="1L", unit_price_paise=10000, discount_amount_paise=5000, min_order_qty=10, delivery_charge_paise=0, is_demo=True))
    # Dealer B: 10 * 92 - 0 + 30 = 950 (Exact Tie!)
    svc.create_offer(shop.id, user.id, SupplierOfferCreate(supplier_id=sup_b["id"], product_name="Cooking Oil", pack_size="1L", unit_price_paise=9200, discount_amount_paise=0, min_order_qty=1, delivery_charge_paise=3000, is_demo=True))
    # Dealer C: min_order_qty=20 (ineligible for qty=10)
    svc.create_offer(shop.id, user.id, SupplierOfferCreate(supplier_id=sup_c["id"], product_name="Cooking Oil", pack_size="1L", unit_price_paise=8500, discount_percent=10, min_order_qty=20, delivery_charge_paise=0, is_demo=True))

    cmp = svc.compare_offers(shop.id, OfferCompareRequest(product="Cooking Oil", quantity=10))
    assert cmp["is_tie"] is True
    assert set(cmp["tied_suppliers"]) == {"Dealer A", "Dealer B"}
    assert cmp["best_offer"]["final_cost_paise"] == 95000
    c_row = [o for o in cmp["offers"] if o["supplier_name"] == "Dealer C"][0]
    assert c_row["eligible"] is False


def test_multilingual_ai_training_and_qwen_routing():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.integrations.gemini import GeminiClient, keyword_fallback_parse

    # Deterministic checks for newly expanded intents
    assert keyword_fallback_parse("Tata Salt kitna bacha hai", "hinglish").intent == "CHECK_STOCK"
    assert keyword_fallback_parse("Aajke koto lav holo", "benglish").intent == "PROFIT_TODAY"
    assert keyword_fallback_parse("Which missed demand items did customers ask for?", "en").intent == "GENERAL_QUESTION"
    assert keyword_fallback_parse("Customer asked for Dove Shampoo", "en").intent == "LOG_MISSED_DEMAND"

    # Verify Qwen client is invoked for nuanced queries with training prompt & shop_context
    gc = GeminiClient()
    mock_qwen = MagicMock()
    mock_qwen.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content='{"intent":"RECORD_SALE","language":"hinglish","customer_name":null,"items":[{"product_name":"Sugar","qty":2,"unit":"kg"}],"amount_paise":10000,"payment_mode":"cash","confidence":0.95,"ambiguities":[],"reply_text":"2 kg Sugar sale recorded?"}'
                )
            )
        ]
    )
    gc._get_qwen_client = lambda: mock_qwen
    parsed = gc.parse_intent(
        "Chini do kilo le gaye bhaiya sau rupaye diye",
        language="hinglish",
        shop_context={"today_sales": "₹1,200"},
    )
    assert parsed.ai_used is True
    assert parsed.intent == "RECORD_SALE"
    assert parsed.items[0].product_name == "Sugar"
    call_msgs = mock_qwen.chat.completions.create.call_args.kwargs["messages"]
    assert "DukaanIQ AI" in call_msgs[0]["content"]
    assert "₹1,200" in call_msgs[1]["content"]

    mock_qwen.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Customers asked for Dove Shampoo (2 times)."))]
    )
    ans = gc.answer_shop_question("What did customers ask for?", "en", {"open_missed_demands": [{"product": "Dove Shampoo", "requests": 2}]}, "fallback")
    assert "Dove Shampoo" in ans

    # Indian Hindi Devanagari & Bengali/Benglish/Hinglish spoken phrases
    p_hi_udhar = keyword_fallback_parse("राहुल ने दो सौ पचास रुपये उधार लिए", "hi")
    assert p_hi_udhar.intent == "ADD_UDHAR"
    assert p_hi_udhar.customer_name == "राहुल"
    assert p_hi_udhar.amount_paise == 25000

    p_hi_sale = keyword_fallback_parse("आज कितनी बिक्री हुई?", "hi")
    assert p_hi_sale.intent == "TODAY_SALES"

    p_bn_sup = keyword_fallback_parse("আমার আশেপাশে কোন কোন সাপ্লায়ার আছে?", "bn")
    assert p_bn_sup.intent == "NEARBY_SUPPLIER_SEARCH"

    p_hi_oil = keyword_fallback_parse("मेरे नज़दीक तेल के डीलर दिखाओ", "hi")
    assert p_hi_oil.intent == "PRODUCT_DEALER_SEARCH"
    assert p_hi_oil.items[0].product_name == "Cooking Oil"

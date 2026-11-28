from decimal import Decimal
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import expiry_days
from app.db.models import (
    Customer,
    Product,
    Seller,
    Shop,
    ShopSetting,
    StockMovement,
    Transaction,
    UdharLedger,
    User,
)
from app.utils.fuzzy import normalize_name

logger = logging.getLogger(__name__)

DEMO_PRODUCTS = [
    ("Toor Dal Premium", "तूर दाल प्रीमियम", "তুর ডাল প্রিমিয়াম", "Toor Dal", "Toor Dal", "Pulses", "kg", "18.000", "5.000", 13000, 15500),
    ("Madhur Pure Sugar 5kg", "मधुर चीनी 5 किलो", "মধুর চিনি ৫ কেজি", "Madhur Cheeni 5kg", "Madhur Chini 5kg", "Staples", "packet", "6.000", "4.000", 22000, 25000),
    ("Fortune Mustard Oil 1L", "फॉर्च्यून सरसों तेल 1L", "ফরচুন সরষের তেল ১ লিটার", "Fortune Sarson Tel 1L", "Fortune Sorsher Tel 1L", "Oils", "bottle", "12.000", "5.000", 14500, 17000),
    ("Aashirvaad Atta 10kg", "आशीर्वाद आटा 10 किलो", "আশীর্বাদ আটা ১০ কেজি", "Aashirvaad Atta 10kg", "Aashirvaad Atta 10kg", "Staples", "packet", "4.000", "5.000", 39000, 44000),
    ("Maggi", "मैगी", "ম্যাগি", "Maggi", "Maggi", "Snacks", "packet", "35.000", "10.000", 1200, 1400),
    ("Parle-G", "पारले-जी", "পারলে-জি", "Parle-G", "Parle-G", "Biscuits", "packet", "48.000", "12.000", 850, 1000),
    ("Tata Tea Gold 500g", "टाटा टी गोल्ड 500g", "টাটা টি গোল্ড ৫০০ গ্রাম", "Tata Tea Gold", "Tata Tea Gold", "Beverages", "packet", "9.000", "4.000", 24000, 28500),
    ("Surf Excel 1kg", "सर्फ एक्सेल 1 किलो", "সার্ফ এক্সেল ১ কেজি", "Surf Excel 1kg", "Surf Excel 1kg", "Household", "packet", "3.000", "5.000", 11500, 13500),
    ("Amul Taaza", "अमूल ताज़ा", "আমুল তাজা", "Amul Taaza", "Amul Taaza", "Dairy", "packet", "20.000", "6.000", 2500, 2800),
    ("Red Label 500g", "रेड लेबल 500g", "রেড লেবেল ৫০০ গ্রাম", "Red Label 500g", "Red Label 500g", "Beverages", "packet", "7.000", "4.000", 23000, 26500),
    ("Classmate Notebook 120p", "क्लासमेट नोटबुक 120p", "ক্লাসমেট নোটবুক ১২০ পাতা", "Classmate Copy", "Classmate Khata", "Stationery", "piece", "15.000", "5.000", 4200, 5500),
]

DEMO_CUSTOMERS = [
    ("Ram Ray", "9876543211", "hi", 45000, 15000),
    ("Rahul", "9876543212", "hinglish", 20000, 0),
    ("Rahim", "9876543213", "bn", 32000, 10000),
    ("Ramesh", "9876543214", "hi", 0, 0),
]


def seed_demo_data(db: Session) -> None:
    cfg = get_settings()
    if not cfg.SEED_DEMO:
        return

    existing = db.scalar(select(Shop).where(Shop.mobile == "9876543210"))
    if existing is not None:
        return

    shop = Shop(
        name="Sharma Kirana & General Store",
        owner_name="Rajesh Sharma",
        mobile="9876543210",
        language_pref="hi",
        shop_type="kirana",
        address="14 Station Road, Kolkata",
    )
    db.add(shop)
    db.flush()

    user = User(shop_id=shop.id, mobile="9876543210", role="owner")
    db.add(user)
    db.flush()

    for k, v in [("language", "hi"), ("sound_on", "true"), ("undo_window_seconds", str(cfg.UNDO_WINDOW_SECONDS))]:
        db.add(ShopSetting(shop_id=shop.id, key=k, value=v))

    for sname, sphone, sbrands, scats in [
        ("Metro Wholesale Agency", "9811290182", ["HUL", "P&G", "Clinic Plus", "Sunsilk", "Surf Excel"], ["Shampoo", "Soap", "Detergent"]),
        ("Bengal FMCG Distributors", "9830011223", ["ITC", "Aashirvaad", "Nestle", "Maggi", "Tata Tea"], ["Atta", "Noodles", "Tea", "Biscuits"]),
        ("Annapurna Oil & Dal Traders", "9831144556", ["Fortune", "Madhur", "Toor Dal"], ["Oil", "Sugar", "Pulses"]),
    ]:
        db.add(Seller(shop_id=shop.id, name=sname, phone=sphone, brands=sbrands, product_categories=scats, is_demo=True))
    db.flush()

    from app.services.supplier_service import SupplierDiscoveryService
    SupplierDiscoveryService(db).seed_demo_hackathon_scenario(shop.id)

    for p in DEMO_PRODUCTS:
        prod = Product(
            shop_id=shop.id,
            name_en=p[0],
            name_hi=p[1],
            name_bn=p[2],
            name_hinglish=p[3],
            name_benglish=p[4],
            aliases=[p[0].lower(), p[3].lower()],
            category=p[5],
            unit=p[6],
            stock_qty=Decimal(p[7]),
            min_threshold=Decimal(p[8]),
            cost_price_paise=p[9],
            selling_price_paise=p[10],
        )
        db.add(prod)
        db.flush()
        db.add(
            StockMovement(
                shop_id=shop.id,
                product_id=prod.id,
                delta_qty=Decimal(p[7]),
                reason="adjustment",
                ref_type="seed",
                ref_id=prod.id,
            )
        )

    for cname, phone, lang, given, repaid in DEMO_CUSTOMERS:
        cust = Customer(
            shop_id=shop.id,
            name=cname,
            normalized_name=normalize_name(cname),
            phone=phone,
            language_pref=lang,
        )
        db.add(cust)
        db.flush()
        bal = 0
        if given > 0:
            tx_g = Transaction(
                shop_id=shop.id,
                type="UDHAR_GIVEN",
                amount_paise=given,
                customer_id=cust.id,
                payment_mode="udhar",
                description=f"Initial udhar for {cname}",
                source="manual",
                status="COMPLETED",
            )
            db.add(tx_g)
            db.flush()
            bal += given
            db.add(
                UdharLedger(
                    shop_id=shop.id,
                    customer_id=cust.id,
                    entry_type="GIVEN",
                    amount_paise=given,
                    balance_after_paise=bal,
                    transaction_id=tx_g.id,
                    note="Opening udhar",
                )
            )
        if repaid > 0:
            tx_r = Transaction(
                shop_id=shop.id,
                type="UDHAR_REPAYMENT",
                amount_paise=repaid,
                customer_id=cust.id,
                payment_mode="cash",
                description=f"Payment from {cname}",
                source="manual",
                status="COMPLETED",
            )
            db.add(tx_r)
            db.flush()
            bal -= repaid
            db.add(
                UdharLedger(
                    shop_id=shop.id,
                    customer_id=cust.id,
                    entry_type="REPAYMENT",
                    amount_paise=repaid,
                    balance_after_paise=bal,
                    transaction_id=tx_r.id,
                    note="Partial repayment",
                )
            )

    db.commit()
    logger.info("Seeded demo shop: Sharma Kirana & General Store (mobile 9876543210)")

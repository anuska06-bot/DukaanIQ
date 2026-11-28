from datetime import timedelta
import math
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_inr
from app.core.security import utcnow
from app.db.models import ProductBatch, Seller, SupplierOffer
from app.repositories.shop_repo import AuditRepository
from app.schemas.domain import OfferCompareRequest, SellerCreate, SupplierOfferCreate
from app.utils.fuzzy import normalize_name, similarity_score


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Pure Python Haversine distance in km (no paid Maps API required)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


class SupplierDiscoveryService:
    """Nearby supplier search & deterministic offer/bulk comparison."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditRepository(db)

    def create_supplier(self, shop_id: str, user_id: str, req: SellerCreate) -> Dict[str, Any]:
        name = req.name.strip()
        existing = self.db.scalar(select(Seller).where(Seller.shop_id == shop_id, Seller.name == name))
        if existing and existing.is_active:
            raise AppError(code="SELLER_EXISTS", status_code=409, message_en="Supplier with this name already exists.")
        s = Seller(
            shop_id=shop_id,
            name=name,
            business_name=req.business_name.strip() if req.business_name else name,
            phone=req.phone.strip() if req.phone else None,
            address=req.address.strip() if req.address else None,
            area=req.area.strip() if req.area else None,
            city=req.city.strip() if req.city else None,
            pin_code=req.pin_code.strip() if req.pin_code else None,
            latitude=req.latitude,
            longitude=req.longitude,
            brands=[b.strip() for b in req.brands if b.strip()],
            product_categories=[c.strip() for c in req.product_categories if c.strip()],
            delivery_available=req.delivery_available,
            is_verified=req.is_verified,
            is_demo=req.is_demo,
        )
        self.db.add(s)
        self.db.flush()
        self.audit.add(shop_id, user_id, "CREATE_SUPPLIER", "seller", s.id, None, {"name": s.name, "is_demo": s.is_demo})
        self.db.commit()
        return self._serialize_supplier(s)

    def search_nearby(
        self,
        shop_id: str,
        query: Optional[str] = None,
        category: Optional[str] = None,
        area: Optional[str] = None,
        city: Optional[str] = None,
        pin_code: Optional[str] = None,
        lat: Optional[float] = None,
        lng: Optional[float] = None,
    ) -> Dict[str, Any]:
        suppliers = list(
            self.db.scalars(
                select(Seller).where(Seller.shop_id == shop_id, Seller.is_active.is_(True))
            ).all()
        )
        offers = list(
            self.db.scalars(
                select(SupplierOffer).where(SupplierOffer.shop_id == shop_id)
            ).all()
        )
        offers_by_sup: Dict[str, List[Dict[str, Any]]] = {}
        for o in offers:
            offers_by_sup.setdefault(o.supplier_id, []).append(self._serialize_offer(o))

        q_low = (query or "").strip().lower()
        cat_low = (category or "").strip().lower()
        area_low = (area or "").strip().lower()
        city_low = (city or "").strip().lower()
        pin_clean = (pin_code or "").strip()

        results: List[Dict[str, Any]] = []
        for s in suppliers:
            sup_offers = offers_by_sup.get(s.id, [])
            score = 50.0

            # Product/category filter
            haystack = " ".join([
                s.name,
                s.business_name or "",
                " ".join(s.brands or []),
                " ".join(s.product_categories or []),
                " ".join(o["product_name"] + " " + (o["brand"] or "") for o in sup_offers),
            ]).lower()

            if cat_low and cat_low not in haystack and similarity_score(cat_low, haystack) < 55.0:
                continue
            if q_low:
                matched_tok = any(tok in haystack for tok in q_low.split() if len(tok) >= 2)
                if not matched_tok and similarity_score(q_low, haystack) < 45.0:
                    continue
                score += 30.0

            # Location matching: manual fallback when geolocation denied
            loc_str = " ".join([s.address or "", s.area or "", s.city or "", s.pin_code or ""]).lower()
            if pin_clean and (s.pin_code or "").strip() != pin_clean:
                continue
            if area_low and area_low not in loc_str:
                continue
            if city_low and city_low not in loc_str:
                continue
            if pin_clean and (s.pin_code or "").strip() == pin_clean:
                score += 40.0
            if area_low and area_low in loc_str:
                score += 25.0
            if city_low and city_low in loc_str:
                score += 20.0

            dist_km: Optional[float] = None
            if lat is not None and lng is not None and s.latitude is not None and s.longitude is not None:
                dist_km = haversine_km(lat, lng, s.latitude, s.longitude)

            item = self._serialize_supplier(s, distance_km=dist_km, offers=sup_offers)
            item["_sort_score"] = score
            results.append(item)

        if lat is not None and lng is not None:
            results.sort(key=lambda x: (x["distance_km"] if x["distance_km"] is not None else 9999.0, -x["_sort_score"]))
        else:
            results.sort(key=lambda x: -x["_sort_score"])

        for r in results:
            r.pop("_sort_score", None)

        has_demo = any(r["is_demo"] for r in results)
        if not results and pin_clean:
            disc_hi = f"PIN {pin_clean} के लिए कोई सप्लायर नहीं मिला। डेमो सप्लायर देखने के लिए PIN 110019 या 110020 चुनें या PIN खाली छोड़ें।"
            disc_en = f"No suppliers found for PIN {pin_clean}. Try PIN 110019 / 110020 for Demo Suppliers or clear PIN."
        elif has_demo:
            disc_hi = "नोट: डेमो लेबल वाले सप्लायर केवल प्रदर्शन (Hackathon Demo) के लिए हैं, वास्तविक सत्यापित डीलर नहीं।"
            disc_en = "Note: Suppliers marked DEMO are sample hackathon records, not live verified real-world distributors."
        else:
            disc_hi = "Verified shop supplier directory."
            disc_en = "Shop supplier directory."
        return {
            "suppliers": results,
            "count": len(results),
            "contains_demo_data": has_demo,
            "data_disclaimer_hi": disc_hi,
            "data_disclaimer_en": disc_en,
        }

    def create_offer(self, shop_id: str, user_id: str, req: SupplierOfferCreate) -> Dict[str, Any]:
        sup = self.db.scalar(select(Seller).where(Seller.shop_id == shop_id, Seller.id == req.supplier_id))
        if sup is None:
            raise AppError(code="SUPPLIER_NOT_FOUND", status_code=404, message_en="Supplier not found.")
        offer = SupplierOffer(
            shop_id=shop_id,
            supplier_id=sup.id,
            product_name=req.product_name.strip(),
            normalized_name=normalize_name(req.product_name),
            brand=req.brand.strip() if req.brand else None,
            pack_size=req.pack_size.strip(),
            unit=req.unit,
            unit_price_paise=req.unit_price_paise,
            bulk_qty=req.bulk_qty,
            discount_amount_paise=req.discount_amount_paise,
            discount_percent=req.discount_percent,
            min_order_qty=req.min_order_qty,
            delivery_charge_paise=req.delivery_charge_paise,
            valid_until=req.valid_until,
            conditions=req.conditions,
            stock_available=req.stock_available,
            is_demo=req.is_demo,
        )
        self.db.add(offer)
        self.db.flush()
        self.audit.add(shop_id, user_id, "CREATE_SUPPLIER_OFFER", "supplier_offer", offer.id, None, {"product": offer.product_name, "unit_price_paise": offer.unit_price_paise})
        self.db.commit()
        return self._serialize_offer(offer, supplier_name=sup.name)

    def compare_offers(self, shop_id: str, req: OfferCompareRequest) -> Dict[str, Any]:
        """Pure arithmetic fair comparison: final_cost = qty*unit - supplier_discount + delivery."""
        offers = list(
            self.db.scalars(select(SupplierOffer).where(SupplierOffer.shop_id == shop_id)).all()
        )
        suppliers = {
            s.id: s
            for s in self.db.scalars(select(Seller).where(Seller.shop_id == shop_id)).all()
        }

        q_norm = normalize_name(req.product)
        q_tokens = [t for t in q_norm.split() if len(t) >= 2]
        matched: List[SupplierOffer] = []
        for o in offers:
            hay = f"{o.product_name} {o.brand or ''}".lower()
            if any(t in hay for t in q_tokens) or similarity_score(q_norm, o.product_name) >= 55.0:
                if req.brand and o.brand and req.brand.lower() not in o.brand.lower():
                    continue
                matched.append(o)

        if not matched:
            return {
                "product_query": req.product,
                "required_qty": req.quantity,
                "comparable": False,
                "offers": [],
                "best_offer": None,
                "is_tie": False,
                "savings_paise": 0,
                "explanation_hi": f"'{req.product}' के लिए अभी कोई सप्लायर ऑफर उपलब्ध नहीं है।",
                "explanation_en": f"No supplier offers found for '{req.product}'.",
            }

        # Check pack-size equivalence
        pack_sizes = {o.pack_size.strip().lower() for o in matched}
        all_same_pack = len(pack_sizes) <= 1

        evaluated: List[Dict[str, Any]] = []
        for o in matched:
            sup = suppliers.get(o.supplier_id)
            sup_name = sup.name if sup else "Supplier"
            qty = req.quantity
            gross_paise = qty * o.unit_price_paise
            eligible = qty >= o.min_order_qty

            discount_paise = 0
            if eligible:
                if o.discount_amount_paise > 0:
                    discount_paise = o.discount_amount_paise
                elif o.discount_percent > 0:
                    discount_paise = int(round(gross_paise * o.discount_percent / 100))

            final_cost_paise = max(0, gross_paise - discount_paise + o.delivery_charge_paise)
            effective_unit_paise = int(round(final_cost_paise / qty))
            within_budget = True if req.max_budget_paise is None else final_cost_paise <= req.max_budget_paise

            note_en = "Eligible for this quantity." if eligible else f"Requires minimum order of {o.min_order_qty} {o.unit} to unlock offer."
            note_hi = "यह ऑफर आपकी मात्रा पर लागू है।" if eligible else f"यह ऑफर पाने के लिए कम से कम {o.min_order_qty} {o.unit} खरीदना ज़रूरी है।"

            evaluated.append({
                "offer_id": o.id,
                "supplier_id": o.supplier_id,
                "supplier_name": sup_name,
                "supplier_phone": sup.phone if sup else None,
                "product_name": o.product_name,
                "brand": o.brand,
                "pack_size": o.pack_size,
                "unit": o.unit,
                "required_qty": qty,
                "min_order_qty": o.min_order_qty,
                "eligible": eligible,
                "within_budget": within_budget,
                "unit_price_paise": o.unit_price_paise,
                "gross_price_paise": gross_paise,
                "supplier_discount_paise": discount_paise,
                "discount_percent": o.discount_percent,
                "offer_funded_by": "Supplier Offer",
                "delivery_charge_paise": o.delivery_charge_paise,
                "final_cost_paise": final_cost_paise,
                "effective_unit_cost_paise": effective_unit_paise,
                "conditions": o.conditions,
                "valid_until": o.valid_until.isoformat() if o.valid_until else None,
                "stock_available": o.stock_available,
                "is_demo": o.is_demo,
                "note_en": note_en,
                "note_hi": note_hi,
            })

        eligible_pool = [e for e in evaluated if e["eligible"] and e["within_budget"]]
        ranked_pool = eligible_pool if eligible_pool else evaluated
        ranked_pool.sort(key=lambda x: (x["final_cost_paise"], x["delivery_charge_paise"]))
        # Put eligible first when showing full list
        evaluated.sort(key=lambda x: (0 if (x["eligible"] and x["within_budget"]) else 1, x["final_cost_paise"]))

        best = ranked_pool[0] if ranked_pool else None
        tied = [e for e in ranked_pool if best and e["final_cost_paise"] == best["final_cost_paise"]]
        is_tie = len(tied) > 1

        # Compute actual savings against highest / second-best comparable eligible offer
        savings_vs_highest = 0
        savings_vs_second = 0
        if best and len(ranked_pool) > 1:
            non_tied = [e for e in ranked_pool if e["final_cost_paise"] > best["final_cost_paise"]]
            if non_tied:
                savings_vs_second = non_tied[0]["final_cost_paise"] - best["final_cost_paise"]
                savings_vs_highest = ranked_pool[-1]["final_cost_paise"] - best["final_cost_paise"]

        if not all_same_pack:
            exp_en = f"Offers have different pack sizes ({', '.join(sorted(pack_sizes))}) and are not 1:1 identical."
            exp_hi = f"ध्यान दें: इन ऑफर्स के पैक साइज अलग-अलग ({', '.join(sorted(pack_sizes))}) हैं, इसलिए सीधी तुलना से पहले साइज जांचें।"
        elif is_tie:
            names = " और ".join(t["supplier_name"] for t in tied)
            exp_hi = f"{names} दोनों की अंतिम कुल कीमत बराबर ({format_inr(best['final_cost_paise'])}) है (डिलीवरी व छूट के बाद)।"
            exp_en = f"{' & '.join(t['supplier_name'] for t in tied)} have the exact same final cost ({format_inr(best['final_cost_paise'])}) after discount and delivery."
        elif best:
            sav_txt = f" इससे आपको {format_inr(savings_vs_second)} की बचत होगी।" if savings_vs_second > 0 else ""
            exp_hi = f"{best['supplier_name']} का सप्लायर ऑफर सबसे किफायती है — कुल कीमत {format_inr(best['final_cost_paise'])} ({format_inr(best['effective_unit_cost_paise'])}/{best['unit']})।{sav_txt}"
            exp_en = f"{best['supplier_name']} offers the lowest final cost at {format_inr(best['final_cost_paise'])} ({format_inr(best['effective_unit_cost_paise'])}/{best['unit']})."
        else:
            exp_hi = "कोई उपयुक्त ऑफर नहीं मिला।"
            exp_en = "No matching offer found."

        return {
            "product_query": req.product,
            "required_qty": req.quantity,
            "comparable": all_same_pack,
            "offers": evaluated,
            "best_offer": best,
            "is_tie": is_tie,
            "tied_suppliers": [t["supplier_name"] for t in tied] if is_tie else [],
            "savings_vs_second_best_paise": savings_vs_second,
            "savings_vs_highest_paise": savings_vs_highest,
            "explanation_hi": exp_hi,
            "explanation_en": exp_en,
            "contains_demo_data": any(e["is_demo"] for e in evaluated),
        }

    def seed_demo_hackathon_scenario(self, shop_id: str) -> Dict[str, Any]:
        """Idempotently seed clearly labelled demo expiry batches, nearby suppliers, and offers."""
        today = utcnow().date()
        # 1. Seed 20 Parle-G biscuit packets expiring in 12 days + Oil batch expiring in 5 days
        existing_batches = list(self.db.scalars(select(ProductBatch).where(ProductBatch.shop_id == shop_id)).all())
        if not existing_batches:
            self.db.add_all([
                ProductBatch(
                    shop_id=shop_id,
                    product_name="Parle-G Biscuits",
                    category="Biscuits & Snacks",
                    batch_number="PG-2026-B12",
                    unit="packet",
                    initial_qty=20,
                    qty_remaining=20,
                    sold_before_expiry_qty=4,
                    purchase_date=today - timedelta(days=45),
                    expiry_date=today + timedelta(days=12),
                    purchase_price_paise=800,
                    selling_price_paise=1000,
                    supplier_name="Mahalaxmi Wholesale Agency (DEMO)",
                ),
                ProductBatch(
                    shop_id=shop_id,
                    product_name="Fortune Mustard Oil 1L",
                    category="Cooking Oil",
                    batch_number="FO-2026-A05",
                    unit="packet",
                    initial_qty=12,
                    qty_remaining=10,
                    sold_before_expiry_qty=2,
                    purchase_date=today - timedelta(days=60),
                    expiry_date=today + timedelta(days=5),
                    purchase_price_paise=14200,
                    selling_price_paise=16500,
                    supplier_name="Gupta Oil & Grains Hub (DEMO)",
                ),
            ])
            self.db.flush()

        # 2. Seed clearly labelled Demo Suppliers + Offers for fair comparison
        existing_sups = list(self.db.scalars(select(Seller).where(Seller.shop_id == shop_id)).all())
        if len(existing_sups) < 2:
            sup_a = Seller(
                shop_id=shop_id,
                name="Gupta Oil & Grains Hub (DEMO)",
                business_name="Gupta Wholesale Mandi (DEMO)",
                phone="9811000001",
                address="Shop 12, Sector 14 Market (DEMO)",
                area="Sector 14",
                city="New Delhi",
                pin_code="110019",
                latitude=28.5494,
                longitude=77.2510,
                brands=["Fortune", "Parle-G", "Tata"],
                product_categories=["Cooking Oil", "Biscuits", "Groceries"],
                delivery_available=True,
                is_verified=False,
                is_demo=True,
            )
            sup_b = Seller(
                shop_id=shop_id,
                name="Kisan Thok Bhandar (DEMO)",
                business_name="Kisan FMCG Distributors (DEMO)",
                phone="9811000002",
                address="Plot 4, Okhla Mandi Phase II (DEMO)",
                area="Okhla",
                city="New Delhi",
                pin_code="110020",
                latitude=28.5355,
                longitude=77.2710,
                brands=["Fortune", "Saffola", "Parle-G", "Britannia"],
                product_categories=["Cooking Oil", "Biscuits", "Pulses"],
                delivery_available=True,
                is_verified=False,
                is_demo=True,
            )
            sup_c = Seller(
                shop_id=shop_id,
                name="Mahalaxmi Wholesale Agency (DEMO)",
                business_name="Mahalaxmi Cash & Carry (DEMO)",
                phone="9811000003",
                address="45 Station Road (DEMO)",
                area="Kalkaji",
                city="New Delhi",
                pin_code="110019",
                latitude=28.5400,
                longitude=77.2600,
                brands=["Parle-G", "Britannia", "Fortune"],
                product_categories=["Biscuits", "Snacks", "Cooking Oil"],
                delivery_available=False,
                is_verified=False,
                is_demo=True,
            )
            self.db.add_all([sup_a, sup_b, sup_c])
            self.db.flush()

            self.db.add_all([
                SupplierOffer(
                    shop_id=shop_id,
                    supplier_id=sup_a.id,
                    product_name="Cooking Oil 1L",
                    normalized_name="cooking oil 1l",
                    brand="Fortune",
                    pack_size="1L",
                    unit="packet",
                    unit_price_paise=10000,
                    bulk_qty=10,
                    discount_amount_paise=5000,
                    min_order_qty=10,
                    delivery_charge_paise=0,
                    conditions="Supplier Offer: ₹50 off on 10+ packets, Free delivery",
                    is_demo=True,
                ),
                SupplierOffer(
                    shop_id=shop_id,
                    supplier_id=sup_b.id,
                    product_name="Cooking Oil 1L",
                    normalized_name="cooking oil 1l",
                    brand="Fortune",
                    pack_size="1L",
                    unit="packet",
                    unit_price_paise=9200,
                    bulk_qty=10,
                    discount_amount_paise=0,
                    min_order_qty=1,
                    delivery_charge_paise=3000,
                    conditions="Supplier Offer: Low base rate ₹92/pkt + ₹30 flat delivery",
                    is_demo=True,
                ),
                SupplierOffer(
                    shop_id=shop_id,
                    supplier_id=sup_c.id,
                    product_name="Cooking Oil 1L",
                    normalized_name="cooking oil 1l",
                    brand="Fortune",
                    pack_size="1L",
                    unit="packet",
                    unit_price_paise=8800,
                    bulk_qty=20,
                    discount_percent=5,
                    min_order_qty=20,
                    delivery_charge_paise=0,
                    conditions="Supplier Offer: 5% bulk discount only on 20+ packets (self-pickup)",
                    is_demo=True,
                ),
                SupplierOffer(
                    shop_id=shop_id,
                    supplier_id=sup_c.id,
                    product_name="Parle-G Biscuits Carton",
                    normalized_name="parle-g biscuits carton",
                    brand="Parle-G",
                    pack_size="1 carton (24 pkts)",
                    unit="carton",
                    unit_price_paise=21000,
                    bulk_qty=5,
                    discount_percent=8,
                    min_order_qty=5,
                    delivery_charge_paise=0,
                    conditions="Supplier Offer: 8% off on 5+ cartons",
                    is_demo=True,
                ),
                SupplierOffer(
                    shop_id=shop_id,
                    supplier_id=sup_b.id,
                    product_name="Parle-G Biscuits Carton",
                    normalized_name="parle-g biscuits carton",
                    brand="Parle-G",
                    pack_size="1 carton (24 pkts)",
                    unit="carton",
                    unit_price_paise=21500,
                    bulk_qty=5,
                    discount_amount_paise=4000,
                    min_order_qty=5,
                    delivery_charge_paise=2000,
                    conditions="Supplier Offer: ₹40 off on 5 cartons, ₹20 delivery",
                    is_demo=True,
                ),
            ])
        self.db.commit()
        return {"seeded": True}

    @staticmethod
    def _serialize_supplier(
        s: Seller,
        distance_km: Optional[float] = None,
        offers: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        return {
            "id": s.id,
            "name": s.name,
            "business_name": s.business_name or s.name,
            "phone": s.phone,
            "address": s.address,
            "area": s.area,
            "city": s.city,
            "pin_code": s.pin_code,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "distance_km": distance_km,
            "brands": s.brands or [],
            "product_categories": s.product_categories or [],
            "delivery_available": s.delivery_available,
            "is_verified": s.is_verified,
            "is_demo": s.is_demo,
            "verification_status": "verified_partner" if s.is_verified else ("demo_directory" if s.is_demo else "unverified"),
            "offers": offers or [],
        }

    @staticmethod
    def _serialize_offer(o: SupplierOffer, supplier_name: Optional[str] = None) -> Dict[str, Any]:
        return {
            "id": o.id,
            "supplier_id": o.supplier_id,
            "supplier_name": supplier_name,
            "product_name": o.product_name,
            "brand": o.brand,
            "pack_size": o.pack_size,
            "unit": o.unit,
            "unit_price_paise": o.unit_price_paise,
            "bulk_qty": o.bulk_qty,
            "discount_amount_paise": o.discount_amount_paise,
            "discount_percent": o.discount_percent,
            "min_order_qty": o.min_order_qty,
            "delivery_charge_paise": o.delivery_charge_paise,
            "valid_until": o.valid_until.isoformat() if o.valid_until else None,
            "conditions": o.conditions,
            "stock_available": o.stock_available,
            "is_demo": o.is_demo,
        }

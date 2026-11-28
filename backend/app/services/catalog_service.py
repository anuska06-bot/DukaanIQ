from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import quantize_qty
from app.core.security import utcnow
from app.db.models import Customer, Product, StockMovement
from app.events.bus import event_bus
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.repositories.shop_repo import AuditRepository
from app.schemas.domain import ClearanceApplyRequest, CustomerCreate, ProductCreate, ProductUpdate, StockAdjustRequest
from app.services.demand_service import DemandService
from app.utils.fuzzy import normalize_name


class CatalogService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.products = ProductRepository(db)
        self.customers = CustomerRepository(db)
        self.audit = AuditRepository(db)

    def list_products(
        self,
        shop_id: str,
        search: Optional[str] = None,
        category: Optional[str] = None,
        low_stock: bool = False,
    ) -> List[Dict[str, Any]]:
        rows = self.products.list_active(shop_id, search=search, category=category, low_stock=low_stock)
        return [self.serialize_product(p) for p in rows]

    def create_product(self, shop_id: str, user_id: str, req: ProductCreate) -> Dict[str, Any]:
        existing = self.products.get_by_name_en(shop_id, req.name_en.strip())
        if existing and existing.is_active:
            raise AppError(
                code="PRODUCT_EXISTS",
                status_code=409,
                message_en="A product with this English name already exists.",
                message_hi="Is naam ka product pehle se maujood hai.",
                message_bn="এই নামের একটি পণ্য ইতিমধ্যেই রয়েছে।",
            )
        qty = quantize_qty(req.stock_qty)
        thresh = quantize_qty(req.min_threshold)
        product = Product(
            shop_id=shop_id,
            name_en=req.name_en.strip(),
            name_hi=req.name_hi,
            name_bn=req.name_bn,
            name_hinglish=req.name_hinglish,
            name_benglish=req.name_benglish,
            aliases=req.aliases,
            category=req.category.strip(),
            unit=req.unit,
            stock_qty=qty,
            min_threshold=thresh,
            cost_price_paise=req.cost_price_paise,
            selling_price_paise=req.selling_price_paise,
            expiry_date=req.expiry_date,
            promo_type=req.promo_type,
            discount_percent=req.discount_percent if req.promo_type == "PERCENT_OFF" else 0,
        )
        self.products.create(product)
        if qty > Decimal("0"):
            self.products.add_movement(
                StockMovement(
                    shop_id=shop_id,
                    product_id=product.id,
                    delta_qty=qty,
                    reason="adjustment",
                    ref_type="product_init",
                    ref_id=product.id,
                )
            )
        after = self.serialize_product(product)
        self.audit.add(shop_id, user_id, "CREATE_PRODUCT", "product", product.id, None, after)
        self.db.commit()
        event_bus.publish(shop_id, "stock:changed", {"product_id": product.id})
        return after

    def update_product(self, shop_id: str, user_id: str, product_id: str, req: ProductUpdate) -> Dict[str, Any]:
        product = self.products.get_by_id(shop_id, product_id)
        if product is None or not product.is_active:
            raise AppError(
                code="PRODUCT_NOT_FOUND",
                status_code=404,
                message_en="Product not found.",
                message_hi="Product nahi mila.",
                message_bn="পণ্যটি পাওয়া যায়নি।",
            )
        before = self.serialize_product(product)
        for field in ("name_en", "name_hi", "name_bn", "name_hinglish", "name_benglish", "aliases", "category", "unit", "cost_price_paise", "selling_price_paise", "expiry_date", "promo_type", "discount_percent"):
            val = getattr(req, field)
            if val is not None:
                setattr(product, field, val.strip() if isinstance(val, str) else val)
        if req.min_threshold is not None:
            product.min_threshold = quantize_qty(req.min_threshold)
        after = self.serialize_product(product)
        self.audit.add(shop_id, user_id, "UPDATE_PRODUCT", "product", product.id, before, after)
        self.db.commit()
        return after

    def soft_delete_product(self, shop_id: str, user_id: str, product_id: str) -> Dict[str, Any]:
        product = self.products.get_by_id(shop_id, product_id)
        if product is None or not product.is_active:
            raise AppError(
                code="PRODUCT_NOT_FOUND",
                status_code=404,
                message_en="Product not found.",
                message_hi="Product nahi mila.",
                message_bn="পণ্যটি পাওয়া যায়নি।",
            )
        if Decimal(str(product.stock_qty)) > Decimal("0"):
            raise AppError(
                code="STOCK_NOT_EMPTY",
                status_code=422,
                message_en="Cannot delete a product while stock is greater than zero.",
                message_hi="Stock zero se zyada hone par product delete nahi ho sakta.",
                message_bn="স্টক শূন্যের বেশি থাকলে পণ্য মুছে ফেলা যাবে না।",
            )
        before = self.serialize_product(product)
        product.is_active = False
        self.audit.add(shop_id, user_id, "DELETE_PRODUCT", "product", product.id, before, {"is_active": False})
        self.db.commit()
        return {"deleted": True, "id": product.id}

    def adjust_stock(self, shop_id: str, user_id: str, product_id: str, req: StockAdjustRequest) -> Dict[str, Any]:
        product = self.products.get_by_id(shop_id, product_id)
        if product is None or not product.is_active:
            raise AppError(
                code="PRODUCT_NOT_FOUND",
                status_code=404,
                message_en="Product not found.",
                message_hi="Product nahi mila.",
                message_bn="পণ্যটি পাওয়া যায়নি।",
            )
        delta = quantize_qty(req.qty)
        if delta == Decimal("0"):
            raise AppError(
                code="INVALID_QTY",
                status_code=400,
                message_en="Quantity delta cannot be zero.",
                message_hi="Quantity zero nahi ho sakti.",
                message_bn="পরিমাণ শূন্য হতে পারে না।",
            )
        current = Decimal(str(product.stock_qty))
        new_qty = current + delta
        if new_qty < Decimal("0") and not (req.reason == "adjustment" and req.allow_negative):
            raise AppError(
                code="INSUFFICIENT_STOCK",
                status_code=422,
                message_en=f"Stock for {product.name_en} cannot go below zero (available: {current}).",
                message_hi=f"{product.name_en} ka stock zero se kam nahi ho sakta (uplabdh: {current}).",
                message_bn=f"{product.name_en}-এর স্টক শূন্যের নিচে যেতে পারে না (উপলব্ধ: {current})।",
            )
        before = {"stock_qty": str(current)}
        self.products.add_movement(
            StockMovement(
                shop_id=shop_id,
                product_id=product.id,
                delta_qty=delta,
                reason=req.reason,
                ref_type="manual_adjustment",
                ref_id=product.id,
            )
        )
        product.stock_qty = self.products.sum_movements(shop_id, product.id)
        after = {"stock_qty": str(product.stock_qty)}
        self.audit.add(shop_id, user_id, "ADJUST_STOCK", "product", product.id, before, after)
        self.db.commit()
        event_bus.publish(shop_id, "stock:changed", {"product_id": product.id, "stock_qty": str(product.stock_qty)})
        return self.serialize_product(product)

    def get_product_history(self, shop_id: str, product_id: str) -> Dict[str, Any]:
        product = self.products.get_by_id(shop_id, product_id)
        if product is None:
            raise AppError(
                code="PRODUCT_NOT_FOUND",
                status_code=404,
                message_en="Product not found.",
                message_hi="Product nahi mila.",
                message_bn="পণ্যটি পাওয়া যায়নি।",
            )
        movements = self.products.list_movements(shop_id, product_id)
        return {
            "product": self.serialize_product(product),
            "movements": [
                {
                    "id": m.id,
                    "delta_qty": str(m.delta_qty),
                    "reason": m.reason,
                    "ref_type": m.ref_type,
                    "ref_id": m.ref_id,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in movements
            ],
        }

    def list_customers(self, shop_id: str, search: Optional[str] = None) -> List[Dict[str, Any]]:
        rows = self.customers.list_active(shop_id, search=search)
        return [self.serialize_customer(c) for c in rows]

    def create_customer(self, shop_id: str, user_id: str, req: CustomerCreate) -> Dict[str, Any]:
        name = req.name.strip()
        if self.customers.get_by_name(shop_id, name):
            raise AppError(
                code="CUSTOMER_EXISTS",
                status_code=409,
                message_en="Customer with this name already exists.",
                message_hi="Is naam ka grahak pehle se hai.",
                message_bn="এই নামের গ্রাহক ইতিমধ্যেই আছেন।",
            )
        c = Customer(
            shop_id=shop_id,
            name=name,
            normalized_name=normalize_name(name),
            phone=req.phone.strip() if req.phone else None,
            language_pref=req.language_pref,
        )
        self.customers.create(c)
        after = self.serialize_customer(c)
        self.audit.add(shop_id, user_id, "CREATE_CUSTOMER", "customer", c.id, None, after)
        self.db.commit()
        return after

    def apply_clearance(self, shop_id: str, user_id: str, product_id: str, req: ClearanceApplyRequest) -> Dict[str, Any]:
        product = self.products.get_by_id(shop_id, product_id)
        if product is None or not product.is_active:
            raise AppError(
                code="PRODUCT_NOT_FOUND",
                status_code=404,
                message_en="Product not found.",
                message_hi="Product nahi mila.",
                message_bn="পণ্যটি পাওয়া যায়নি।",
            )
        before = self.serialize_product(product)
        product.promo_type = req.promo_type
        product.discount_percent = req.discount_percent if req.promo_type == "PERCENT_OFF" else 0
        after = self.serialize_product(product)
        self.audit.add(shop_id, user_id, "APPLY_CLEARANCE", "product", product.id, before, after)
        self.db.commit()
        event_bus.publish(shop_id, "stock:changed", {"product_id": product.id, "promo_type": product.promo_type})
        return after

    def list_near_expiry_clearance(self, shop_id: str, days: int = 7) -> List[Dict[str, Any]]:
        today = utcnow().date()
        rows = self.products.list_active(shop_id)
        expiring: List[Dict[str, Any]] = []
        for p in rows:
            if p.expiry_date is None or Decimal(str(p.stock_qty)) <= Decimal("0"):
                continue
            days_left = (p.expiry_date - today).days
            if days_left <= days:
                item = self.serialize_product(p)
                item["suggested_promo"] = "BOGO" if days_left <= 2 else "PERCENT_OFF"
                item["suggested_discount_percent"] = 50 if days_left <= 2 else 25
                item["urgency"] = "critical" if days_left <= 2 else "warning"
                expiring.append(item)
        expiring.sort(key=lambda x: x["days_to_expiry"] if x["days_to_expiry"] is not None else 9999)
        return expiring

    def get_prestock_ready_list(self, shop_id: str) -> Dict[str, Any]:
        """Blinkit-style pre-stocking list: low-stock items + open missed-demand items + matching sellers."""
        low_products = self.products.list_active(shop_id, low_stock=True)
        demand_svc = DemandService(self.db)
        sellers = demand_svc.list_sellers(shop_id)
        missed = demand_svc.list_missed_demands(shop_id, status="OPEN")

        prestock_items: List[Dict[str, Any]] = []
        for p in low_products:
            qty_left = Decimal(str(p.stock_qty))
            thresh = Decimal(str(p.min_threshold))
            target_qty = max(Decimal("1"), (thresh * Decimal("2")) - qty_left)
            prestock_items.append({
                "source": "low_stock",
                "product_id": p.id,
                "name": p.name_en,
                "unit": p.unit,
                "qty_left": str(qty_left),
                "recommended_order_qty": str(quantize_qty(target_qty)),
                "priority": "high" if qty_left <= Decimal("0") else "medium",
            })

        for rec in missed.get("recommendations") or []:
            prestock_items.append({
                "source": "missed_demand",
                "demand_id": rec["id"],
                "name": rec["product_name"],
                "request_count": rec["request_count"],
                "matched_sellers": rec["matched_sellers"],
                "priority": "high" if rec["request_count"] >= 2 else "medium",
            })

        return {
            "prestock_items": prestock_items,
            "sellers_count": len(sellers),
            "near_expiry_count": len(self.list_near_expiry_clearance(shop_id, days=7)),
        }

    @staticmethod
    def serialize_product(p: Product) -> Dict[str, Any]:
        today = utcnow().date()
        days_to_expiry = (p.expiry_date - today).days if p.expiry_date else None
        effective_price = p.selling_price_paise
        if p.promo_type == "PERCENT_OFF" and p.discount_percent > 0:
            effective_price = int(round(p.selling_price_paise * (100 - p.discount_percent) / 100))
        return {
            "id": p.id,
            "name_en": p.name_en,
            "name_hi": p.name_hi,
            "name_bn": p.name_bn,
            "name_hinglish": p.name_hinglish,
            "name_benglish": p.name_benglish,
            "aliases": p.aliases or [],
            "category": p.category,
            "unit": p.unit,
            "stock_qty": str(p.stock_qty),
            "min_threshold": str(p.min_threshold),
            "cost_price_paise": p.cost_price_paise,
            "selling_price_paise": p.selling_price_paise,
            "effective_selling_price_paise": effective_price,
            "expiry_date": p.expiry_date.isoformat() if p.expiry_date else None,
            "days_to_expiry": days_to_expiry,
            "promo_type": p.promo_type,
            "discount_percent": p.discount_percent,
            "is_low_stock": Decimal(str(p.stock_qty)) <= Decimal(str(p.min_threshold)),
        }

    @staticmethod
    def serialize_customer(c: Customer) -> Dict[str, Any]:
        return {
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "language_pref": c.language_pref,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }

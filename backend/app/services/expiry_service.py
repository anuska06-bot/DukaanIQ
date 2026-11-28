import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.money import format_inr, quantize_qty
from app.core.security import utcnow
from app.db.models import ExpiryNotification, Product, ProductBatch, SaleLine, Transaction
from app.events.bus import event_bus
from app.integrations.gemini import ProductLabelOcrSchema, gemini_client
from app.integrations.storage import detect_mime_from_magic_bytes
from app.repositories.catalog_repo import ProductRepository
from app.repositories.shop_repo import AuditRepository
from app.schemas.domain import BatchRescueApproveRequest, ProductBatchCreate
from app.utils.fuzzy import match_best

INDIAN_GS1_PREFIXES = {
    "8901058": ("Maggi / Nestlé Product", "Instant Food & Snacks", "packet"),
    "8901719": ("Parle Biscuits", "Biscuits & Snacks", "packet"),
    "8901063": ("Britannia Bakery / Biscuits", "Biscuits & Snacks", "packet"),
    "8901030": ("HUL Personal / Home Care", "Personal Care", "piece"),
    "8901491": ("PepsiCo / Lay's Snacks", "Biscuits & Snacks", "packet"),
    "8901262": ("Amul Dairy Product", "Dairy", "packet"),
    "8901725": ("ITC / Aashirvaad Grocery", "Grains & Flour", "packet"),
}


def _normalize_ocr_date(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    txt = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", txt):
        try:
            return date.fromisoformat(txt).isoformat()
        except ValueError:
            return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(txt, fmt).date().isoformat()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{2})[/\-](\d{4})", txt)
    if m:
        month, year = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12:
            last_day = calendar.monthrange(year, month)[1]
            return date(year, month, last_day).isoformat()
    m2 = re.fullmatch(r"(\d{4})[/\-](\d{2})", txt)
    if m2:
        year, month = int(m2.group(1)), int(m2.group(2))
        if 1 <= month <= 12:
            last_day = calendar.monthrange(year, month)[1]
            return date(year, month, last_day).isoformat()
    return None

DEFAULT_STAGES = (
    ("EXPIRED", -1),
    ("DUE_TODAY", 0),
    ("3D", 3),
    ("7D", 7),
    ("15D", 15),
    ("30D", 30),
)


def _fmt_qty(val: Any) -> str:
    d = Decimal(str(val or 0))
    if d == Decimal("0"):
        return "0"
    s = f"{d:f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _compute_stage(days_left: int) -> Optional[str]:
    if days_left < 0:
        return "EXPIRED"
    if days_left == 0:
        return "DUE_TODAY"
    if days_left <= 3:
        return "3D"
    if days_left <= 7:
        return "7D"
    if days_left <= 15:
        return "15D"
    if days_left <= 30:
        return "30D"
    return None


class ExpiryRescueService:
    """Smart Product Expiry Alert & Expiry Rescue engine (zero unnecessary AI calls)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.products = ProductRepository(db)
        self.audit = AuditRepository(db)
        self.cfg = get_settings()

    def lookup_barcode(self, shop_id: str, barcode: str) -> Dict[str, Any]:
        """Look up a barcode across prior batches, shop catalog, and Indian GS1 brand prefixes."""
        code = "".join(ch for ch in (barcode or "").strip() if ch.isalnum() or ch == "-")
        if not code:
            return {"found": False, "barcode": None}

        prev_batch = self.db.scalar(
            select(ProductBatch)
            .where(ProductBatch.shop_id == shop_id, ProductBatch.barcode == code)
            .order_by(desc(ProductBatch.created_at))
        )
        if prev_batch is not None:
            return {
                "found": True,
                "source": "batch_history",
                "barcode": code,
                "product_id": prev_batch.product_id,
                "product_name": prev_batch.product_name,
                "category": prev_batch.category,
                "unit": prev_batch.unit,
                "cost_rupees": round(prev_batch.purchase_price_paise / 100.0, 2),
                "selling_rupees": round(prev_batch.selling_price_paise / 100.0, 2),
                "supplier_name": prev_batch.supplier_name,
            }

        prod = self.db.scalar(
            select(Product).where(Product.shop_id == shop_id, Product.barcode == code, Product.is_active.is_(True))
        )
        if prod is not None:
            return {
                "found": True,
                "source": "catalog",
                "barcode": code,
                "product_id": prod.id,
                "product_name": prod.name_en,
                "category": prod.category,
                "unit": prod.unit,
                "cost_rupees": round(prod.cost_price_paise / 100.0, 2) if prod.cost_price_paise is not None else None,
                "selling_rupees": round(prod.selling_price_paise / 100.0, 2),
                "supplier_name": None,
            }

        for prefix, (name_hint, cat_hint, unit_hint) in INDIAN_GS1_PREFIXES.items():
            if code.startswith(prefix):
                return {
                    "found": True,
                    "source": "gs1_prefix",
                    "barcode": code,
                    "product_id": None,
                    "product_name": name_hint,
                    "category": cat_hint,
                    "unit": unit_hint,
                    "cost_rupees": None,
                    "selling_rupees": None,
                    "supplier_name": None,
                }
        return {"found": False, "barcode": code}

    def scan_product_label(
        self,
        shop_id: str,
        file_bytes: bytes,
        barcode_hint: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Extract barcode, batch number, MRP, and expiry date from a camera/upload image."""
        if len(file_bytes) == 0 or len(file_bytes) > self.cfg.max_upload_bytes:
            raise AppError(
                code="INVALID_FILE_SIZE",
                status_code=400,
                message_en=f"Image must be between 1 byte and {self.cfg.MAX_UPLOAD_MB} MB.",
                message_hi=f"Photo {self.cfg.MAX_UPLOAD_MB} MB se chhota hona chahiye.",
            )
        mime_type = detect_mime_from_magic_bytes(file_bytes)
        if mime_type not in ("image/jpeg", "image/png", "image/webp"):
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                status_code=400,
                message_en="Invalid photo format. Only JPG, PNG, or WEBP camera frames are supported.",
                message_hi="Sirf JPG, PNG ya WEBP camera photo upload karein.",
            )

        clean_hint = "".join(ch for ch in (barcode_hint or "").strip() if ch.isalnum() or ch == "-") or None
        ocr: ProductLabelOcrSchema = gemini_client.scan_product_label(file_bytes, mime_type, barcode_hint=clean_hint)
        final_barcode = "".join(ch for ch in (ocr.barcode or clean_hint or "").strip() if ch.isalnum() or ch == "-") or None

        hist: Dict[str, Any] = self.lookup_barcode(shop_id, final_barcode) if final_barcode else {"found": False}
        prod_name = ocr.product_name or (hist.get("product_name") if hist.get("found") else None)
        category = ocr.category or (hist.get("category") if hist.get("found") else None) or "General"
        unit = ocr.unit if ocr.unit in ("kg", "g", "l", "ml", "packet", "piece", "box", "bottle", "carton") else (hist.get("unit") or "packet")
        exp_norm = _normalize_ocr_date(ocr.expiry_date)
        mfg_norm = _normalize_ocr_date(ocr.mfg_date)

        # Fallback fuzzy lookup in active catalog if barcode didn't match but name was OCR'd
        cost_rupees = hist.get("cost_rupees")
        sell_rupees = ocr.mrp_rupees or hist.get("selling_rupees")
        product_id = hist.get("product_id")
        if prod_name and not product_id:
            m = match_best(
                prod_name,
                self.products.list_active(shop_id),
                lambda p: [p.name_en, p.name_hi or "", p.name_hinglish or "", *(p.aliases or [])],
                min_score=72.0,
            )
            if m.best is not None:
                product_id = m.best.id
                category = m.best.category or category
                unit = m.best.unit or unit
                if cost_rupees is None and m.best.cost_price_paise is not None:
                    cost_rupees = round(m.best.cost_price_paise / 100.0, 2)
                if sell_rupees is None:
                    sell_rupees = round(m.best.selling_price_paise / 100.0, 2)

        return {
            "barcode": final_barcode,
            "product_id": product_id,
            "product_name": prod_name,
            "category": category,
            "batch_number": ocr.batch_number,
            "expiry_date": exp_norm,
            "purchase_date": mfg_norm,
            "unit": unit,
            "cost_rupees": cost_rupees,
            "selling_rupees": sell_rupees,
            "supplier_name": hist.get("supplier_name"),
            "matched_from_history": bool(hist.get("found")),
            "match_source": hist.get("source"),
            "confidence": ocr.confidence,
            "raw_text_snippet": ocr.raw_text_snippet,
        }

    def add_batch(self, shop_id: str, user_id: str, req: ProductBatchCreate) -> Dict[str, Any]:
        clean_barcode = req.barcode.strip() if req.barcode else None
        product: Optional[Product] = None
        if req.product_id:
            product = self.products.get_by_id(shop_id, req.product_id)
        if product is None and clean_barcode:
            product = self.db.scalar(
                select(Product).where(Product.shop_id == shop_id, Product.barcode == clean_barcode, Product.is_active.is_(True))
            )
        if product is None:
            active_prods = self.products.list_active(shop_id)
            m = match_best(req.product_name, active_prods, lambda p: [p.name_en, p.name_hi or "", p.name_hinglish or "", *(p.aliases or [])], min_score=80.0)
            if m.best is not None:
                product = m.best

        qty = quantize_qty(req.qty)
        batch = ProductBatch(
            shop_id=shop_id,
            product_id=product.id if product else None,
            barcode=clean_barcode,
            product_name=req.product_name.strip(),
            category=req.category.strip(),
            batch_number=req.batch_number.strip() if req.batch_number else None,
            unit=req.unit,
            initial_qty=qty,
            qty_remaining=qty,
            purchase_date=req.purchase_date or utcnow().date(),
            expiry_date=req.expiry_date,
            purchase_price_paise=req.purchase_price_paise,
            selling_price_paise=req.selling_price_paise,
            supplier_name=req.supplier_name.strip() if req.supplier_name else None,
            status="ACTIVE" if (req.expiry_date - utcnow().date()).days >= 0 else "EXPIRED",
        )
        self.db.add(batch)
        if product is not None:
            if product.expiry_date is None or req.expiry_date < product.expiry_date:
                product.expiry_date = req.expiry_date
            if clean_barcode and not product.barcode:
                product.barcode = clean_barcode
        self.db.flush()
        self.audit.add(shop_id, user_id, "ADD_PRODUCT_BATCH", "product_batch", batch.id, None, {"product_name": batch.product_name, "barcode": clean_barcode, "expiry_date": batch.expiry_date.isoformat()})
        self.db.commit()
        self.sync_expiry_notifications(shop_id)
        event_bus.publish(shop_id, "stock:changed", {"batch_id": batch.id})
        return self._serialize_batch(batch, avg_daily_sales=Decimal("0"))

    def sync_expiry_notifications(self, shop_id: str) -> List[Dict[str, Any]]:
        """Idempotently generate stage notifications so dashboard refreshes never duplicate alerts."""
        today = utcnow().date()
        batches = list(
            self.db.scalars(
                select(ProductBatch).where(
                    ProductBatch.shop_id == shop_id,
                    ProductBatch.qty_remaining > Decimal("0"),
                    ProductBatch.status.in_(["ACTIVE", "RESCUED", "EXPIRED"]),
                )
            ).all()
        )
        created: List[ExpiryNotification] = []
        for b in batches:
            days_left = (b.expiry_date - today).days
            if days_left < 0 and b.status == "ACTIVE":
                b.status = "EXPIRED"
            stage = _compute_stage(days_left)
            if stage is None:
                continue
            exists = self.db.scalar(
                select(ExpiryNotification).where(
                    ExpiryNotification.shop_id == shop_id,
                    ExpiryNotification.batch_id == b.id,
                    ExpiryNotification.stage == stage,
                )
            )
            if exists is not None:
                continue
            qty_txt = _fmt_qty(b.qty_remaining)
            exp_txt = b.expiry_date.strftime("%d %B %Y")
            if stage == "EXPIRED":
                msg_en = f"EXPIRED: {b.product_name} ({qty_txt} {b.unit}) expired on {exp_txt}. Remove from shelf."
                msg_hi = f"एक्सपायरी अलर्ट: {b.product_name} ({qty_txt} {b.unit}) {exp_txt} को एक्सपायर हो चुका है। इसे शेल्फ से हटाएं।"
            elif stage == "DUE_TODAY":
                msg_en = f"Expiry Today: {b.product_name} ({qty_txt} {b.unit}) expires today ({exp_txt})."
                msg_hi = f"आज एक्सपायरी: {b.product_name} ({qty_txt} {b.unit}) आज ({exp_txt}) एक्सपायर हो रहा है।"
            else:
                msg_en = f"Expiry Alert: {b.product_name} ({qty_txt} {b.unit}) expires on {exp_txt} ({days_left} days left)."
                msg_hi = f"एक्सपायरी अलर्ट: {b.product_name} ({qty_txt} {b.unit}) {days_left} दिनों में ({exp_txt}) एक्सपायर होने वाला है।"

            notif = ExpiryNotification(
                shop_id=shop_id,
                batch_id=b.id,
                product_id=b.product_id,
                stage=stage,
                message_en=msg_en,
                message_hi=msg_hi,
            )
            self.db.add(notif)
            created.append(notif)
        if created:
            self.db.commit()
        return [self._serialize_notif(n) for n in created]

    def get_expiry_dashboard(self, shop_id: str, days: int = 30) -> Dict[str, Any]:
        self.sync_expiry_notifications(shop_id)
        today = utcnow().date()
        batches = list(
            self.db.scalars(
                select(ProductBatch)
                .where(ProductBatch.shop_id == shop_id)
                .order_by(ProductBatch.expiry_date.asc())
            ).all()
        )
        sales_velocity = self._compute_30d_velocity(shop_id)

        expiring_soon: List[Dict[str, Any]] = []
        already_expired: List[Dict[str, Any]] = []
        total_qty_at_risk = Decimal("0")
        value_at_risk_paise = 0
        sold_before_expiry_qty = Decimal("0")

        for b in batches:
            sold_before_expiry_qty += Decimal(str(b.sold_before_expiry_qty or 0))
            rem = Decimal(str(b.qty_remaining))
            if rem <= Decimal("0"):
                continue
            days_left = (b.expiry_date - today).days
            vel = sales_velocity.get(b.product_id or "", Decimal("0"))
            serialized = self._serialize_batch(b, avg_daily_sales=vel)
            if days_left < 0:
                already_expired.append(serialized)
                total_qty_at_risk += rem
                value_at_risk_paise += int(rem * Decimal(b.purchase_price_paise))
            elif days_left <= days:
                expiring_soon.append(serialized)
                total_qty_at_risk += rem
                value_at_risk_paise += int(rem * Decimal(b.purchase_price_paise))

        notifs = list(
            self.db.scalars(
                select(ExpiryNotification)
                .where(ExpiryNotification.shop_id == shop_id)
                .order_by(desc(ExpiryNotification.created_at))
                .limit(20)
            ).all()
        )

        return {
            "summary": {
                "expiring_soon_count": len(expiring_soon),
                "already_expired_count": len(already_expired),
                "total_qty_at_risk": _fmt_qty(total_qty_at_risk),
                "estimated_value_at_risk_paise": value_at_risk_paise,
                "sold_before_expiry_qty": _fmt_qty(sold_before_expiry_qty),
                "unread_notifications": sum(1 for n in notifs if not n.is_read),
            },
            "expiring_soon": expiring_soon,
            "already_expired": already_expired,
            "notifications": [self._serialize_notif(n) for n in notifs],
        }

    def approve_rescue_offer(
        self,
        shop_id: str,
        user_id: str,
        batch_id: str,
        req: BatchRescueApproveRequest,
    ) -> Dict[str, Any]:
        batch = self.db.scalar(
            select(ProductBatch).where(ProductBatch.shop_id == shop_id, ProductBatch.id == batch_id)
        )
        if batch is None:
            raise AppError(
                code="BATCH_NOT_FOUND",
                status_code=404,
                message_en="Product batch not found.",
                message_hi="Product batch nahi mila.",
                message_bn="পণ্য ব্যাচটি পাওয়া যায়নি।",
            )

        proposed_unit_paise = batch.selling_price_paise
        if req.promo_type == "PERCENT_OFF":
            proposed_unit_paise = int(round(batch.selling_price_paise * (100 - req.discount_percent) / 100))
        elif req.promo_type == "BUNDLE" and req.bundle_qty:
            if req.bundle_price_paise:
                proposed_unit_paise = int(round(req.bundle_price_paise / req.bundle_qty))
            else:
                proposed_unit_paise = int(round(batch.selling_price_paise * (100 - req.discount_percent) / 100))

        # Below-cost protection: never recommend/apply silently below purchase cost
        if proposed_unit_paise < batch.purchase_price_paise and not req.confirm_below_cost:
            raise AppError(
                code="BELOW_COST_APPROVAL_REQUIRED",
                status_code=422,
                message_en=(
                    f"Proposed offer price ({format_inr(proposed_unit_paise)}/{batch.unit}) is below purchase cost "
                    f"({format_inr(batch.purchase_price_paise)}/{batch.unit}). Set confirm_below_cost=true to approve."
                ),
                message_hi=(
                    f"चेतावनी: यह ऑफर कीमत ({format_inr(proposed_unit_paise)}) आपकी खरीद कीमत ({format_inr(batch.purchase_price_paise)}) से कम है। "
                    "कृपया स्पष्ट अनुमति (confirm_below_cost=true) से ही मंजूरी दें।"
                ),
                message_bn=(
                    f"সতর্কতা: প্রস্তাবিত মূল্য ({format_inr(proposed_unit_paise)}) আপনার ক্রয়মূল্যের ({format_inr(batch.purchase_price_paise)}) চেয়ে কম।"
                ),
                details={
                    "proposed_unit_paise": proposed_unit_paise,
                    "purchase_price_paise": batch.purchase_price_paise,
                },
            )

        before = {"promo_type": batch.approved_promo_type, "approved_price_paise": batch.approved_price_paise}
        batch.approved_promo_type = req.promo_type
        batch.approved_discount_percent = req.discount_percent if req.promo_type in ("PERCENT_OFF", "BUNDLE") else 0
        batch.approved_bundle_qty = req.bundle_qty
        batch.approved_price_paise = proposed_unit_paise
        batch.approved_below_cost = proposed_unit_paise < batch.purchase_price_paise
        batch.rescue_action_note = req.note
        if req.promo_type != "NONE":
            batch.status = "RESCUED"

        self.audit.add(shop_id, user_id, "APPROVE_EXPIRY_RESCUE", "product_batch", batch.id, before, {"promo_type": batch.approved_promo_type, "approved_price_paise": proposed_unit_paise})
        self.db.commit()
        event_bus.publish(shop_id, "stock:changed", {"batch_id": batch.id, "rescue_approved": True})
        return self._serialize_batch(batch, avg_daily_sales=Decimal("0"))

    def mark_notification_read(self, shop_id: str, notif_id: str) -> Dict[str, Any]:
        notif = self.db.scalar(
            select(ExpiryNotification).where(ExpiryNotification.shop_id == shop_id, ExpiryNotification.id == notif_id)
        )
        if notif is None:
            raise AppError(code="NOTIFICATION_NOT_FOUND", status_code=404, message_en="Notification not found.")
        notif.is_read = True
        self.db.commit()
        return self._serialize_notif(notif)

    def _compute_30d_velocity(self, shop_id: str) -> Dict[str, Decimal]:
        since = utcnow() - timedelta(days=30)
        rows = self.db.execute(
            select(SaleLine.product_id, func.coalesce(func.sum(SaleLine.qty), 0))
            .join(Transaction, SaleLine.transaction_id == Transaction.id)
            .where(
                SaleLine.shop_id == shop_id,
                Transaction.status == "COMPLETED",
                Transaction.created_at >= since,
            )
            .group_by(SaleLine.product_id)
        ).all()
        return {pid: Decimal(str(total)) / Decimal("30") for pid, total in rows if pid}

    @staticmethod
    def _build_rescue_suggestions(batch: ProductBatch, days_left: int, avg_daily_sales: Decimal) -> Dict[str, Any]:
        qty = Decimal(str(batch.qty_remaining))
        qty_int = int(qty)
        cost = batch.purchase_price_paise
        sell = batch.selling_price_paise
        margin = max(0, sell - cost)

        est_days_to_clear = float(qty / avg_daily_sales) if avg_daily_sales > Decimal("0") else None
        is_slow_for_expiry = est_days_to_clear is None or (days_left > 0 and est_days_to_clear > days_left)

        if days_left < 0:
            return {
                "headline_hi": f"{batch.product_name} एक्सपायर हो चुका है ({qty_int} {batch.unit})। इसे तुरंत शेल्फ से हटाएं और सप्लायर से रिटर्न पॉलिसी जांचें।",
                "headline_en": f"{batch.product_name} has expired ({qty_int} {batch.unit}). Remove from shelf and check supplier return policy.",
                "recommended_discount_percent": 0,
                "recommended_bundle_qty": None,
                "safe_floor_price_paise": cost,
                "actions": ["remove_from_shelf", "check_supplier_exchange"],
                "estimated_days_to_clear": est_days_to_clear,
            }

        # Keep discounted price >= purchase cost by default
        max_safe_discount_pct = int((margin * 100) / sell) if sell > 0 else 0
        suggested_disc = min(15 if days_left <= 7 else 10, max(5, max_safe_discount_pct))
        if max_safe_discount_pct < 5:
            suggested_disc = 0  # Don't suggest below-cost discount silently

        bundle_qty = 3 if qty_int >= 6 else (2 if qty_int >= 4 else None)
        if days_left <= 15 and bundle_qty:
            hi_msg = f"आपके {qty_int} {batch.product_name} {days_left} दिनों में एक्सपायर होने वाले हैं। इन्हें जल्दी बेचने के लिए {bundle_qty} {batch.unit} का छोटा बंडल ऑफर बना सकते हैं और इन्हें काउंटर के आगे रखें।"
            en_msg = f"Your {qty_int} {batch.product_name} expire in {days_left} days. Create a {bundle_qty}-{batch.unit} bundle offer and move them to the front counter."
        elif suggested_disc > 0:
            hi_msg = f"{qty_int} {batch.product_name} {days_left} दिनों में एक्सपायर होंगे। खरीद लागत बचाते हुए {suggested_disc}% की छोटी छूट दें।"
            en_msg = f"{qty_int} {batch.product_name} expire in {days_left} days. Offer {suggested_disc}% off (above purchase cost) to clear stock."
        else:
            hi_msg = f"{qty_int} {batch.product_name} {days_left} दिनों में एक्सपायर होंगे। इन्हें आगे रखें या सप्लायर से एक्सचेंज की बात करें।"
            en_msg = f"{qty_int} {batch.product_name} expire in {days_left} days. Place near billing counter or check supplier exchange."

        actions = ["front_counter_display"]
        if bundle_qty:
            actions.append("bundle_offer")
        if suggested_disc > 0:
            actions.append("small_discount")
        if is_slow_for_expiry and batch.supplier_name:
            actions.append("check_supplier_exchange")

        return {
            "headline_hi": hi_msg,
            "headline_en": en_msg,
            "recommended_discount_percent": suggested_disc,
            "recommended_bundle_qty": bundle_qty,
            "safe_floor_price_paise": cost,
            "actions": actions,
            "estimated_days_to_clear": round(est_days_to_clear, 1) if est_days_to_clear is not None else None,
        }

    def _serialize_batch(self, b: ProductBatch, avg_daily_sales: Decimal) -> Dict[str, Any]:
        today = utcnow().date()
        days_left = (b.expiry_date - today).days
        stage = _compute_stage(days_left) or "SAFE"
        rescue = self._build_rescue_suggestions(b, days_left, avg_daily_sales)
        return {
            "id": b.id,
            "product_id": b.product_id,
            "barcode": b.barcode,
            "product_name": b.product_name,
            "category": b.category,
            "batch_number": b.batch_number,
            "unit": b.unit,
            "initial_qty": _fmt_qty(b.initial_qty),
            "qty_remaining": _fmt_qty(b.qty_remaining),
            "sold_before_expiry_qty": _fmt_qty(b.sold_before_expiry_qty),
            "purchase_date": b.purchase_date.isoformat() if b.purchase_date else None,
            "expiry_date": b.expiry_date.isoformat(),
            "days_remaining": days_left,
            "stage": stage,
            "purchase_price_paise": b.purchase_price_paise,
            "selling_price_paise": b.selling_price_paise,
            "supplier_name": b.supplier_name,
            "status": b.status,
            "approved_promo_type": b.approved_promo_type,
            "approved_discount_percent": b.approved_discount_percent,
            "approved_bundle_qty": b.approved_bundle_qty,
            "approved_price_paise": b.approved_price_paise,
            "approved_below_cost": b.approved_below_cost,
            "rescue": rescue,
        }

    @staticmethod
    def _serialize_notif(n: ExpiryNotification) -> Dict[str, Any]:
        return {
            "id": n.id,
            "batch_id": n.batch_id,
            "product_id": n.product_id,
            "stage": n.stage,
            "message_en": n.message_en,
            "message_hi": n.message_hi,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }

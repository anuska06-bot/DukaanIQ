import base64
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.money import multiply_qty_paise, quantize_qty, rupees_to_paise
from app.db.models import Purchase, PurchaseLine, StockMovement, Transaction
from app.events.bus import event_bus
from app.integrations.gemini import BillOcrSchema, gemini_client
from app.integrations.storage import detect_mime_from_magic_bytes, get_storage_backend
from app.repositories.catalog_repo import ProductRepository
from app.repositories.ledger_repo import PurchaseRepository
from app.repositories.shop_repo import AuditRepository
from app.schemas.domain import PurchasePatchRequest
from app.utils.fuzzy import match_best


class PurchaseService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = PurchaseRepository(db)
        self.products = ProductRepository(db)
        self.audit = AuditRepository(db)
        self.cfg = get_settings()
        self.storage = get_storage_backend()

    def scan_bill(self, shop_id: str, user_id: str, file_bytes: bytes) -> Dict[str, Any]:
        if len(file_bytes) == 0 or len(file_bytes) > self.cfg.max_upload_bytes:
            raise AppError(
                code="INVALID_FILE_SIZE",
                status_code=400,
                message_en=f"File must be between 1 byte and {self.cfg.MAX_UPLOAD_MB} MB.",
                message_hi=f"File size {self.cfg.MAX_UPLOAD_MB} MB se kam honi chahiye.",
                message_bn=f"ফাইলের আকার {self.cfg.MAX_UPLOAD_MB} MB-এর মধ্যে হতে হবে।",
            )
        mime_type = detect_mime_from_magic_bytes(file_bytes)
        if mime_type is None:
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                status_code=400,
                message_en="Invalid file content. Only JPG, PNG, WEBP, or PDF are allowed.",
                message_hi="Galat file format. Sirf JPG, PNG, WEBP ya PDF allowed hain.",
                message_bn="অবৈধ ফাইল ফরম্যাট। শুধুমাত্র JPG, PNG, WEBP বা PDF অনুমোদিত।",
            )

        image_ref = self.storage.save_bill(shop_id, file_bytes, mime_type)
        ocr: BillOcrSchema = gemini_client.scan_bill(file_bytes, mime_type)

        active_products = self.products.list_active(shop_id)
        purchase = Purchase(
            shop_id=shop_id,
            supplier_name=ocr.supplier,
            bill_date=ocr.bill_date,
            bill_image_ref=image_ref,
            status="DRAFT",
            gst_paise=rupees_to_paise(ocr.gst),
            interest_paise=rupees_to_paise(ocr.interest),
            raw_ocr_json=ocr.model_dump(),
        )
        self.repo.create(purchase)

        suggestions: Dict[str, Any] = {}
        for idx, row in enumerate(ocr.rows, start=1):
            qty = quantize_qty(row.qty if row.qty is not None else 0)
            cost_paise = rupees_to_paise(row.cost_price if row.cost_price is not None else 0)
            sell_paise = rupees_to_paise(row.selling_price if row.selling_price is not None else 0)
            gst_pct = row.gst_percent if row.gst_percent is not None else 0.0
            printed_paise = rupees_to_paise(row.printed_amount) if row.printed_amount is not None else None

            retail_paise = multiply_qty_paise(qty, sell_paise)
            cost_total_paise = multiply_qty_paise(qty, cost_paise)
            gst_part = int(Decimal(cost_total_paise) * Decimal(str(gst_pct)) / Decimal("100"))
            line_total_paise = cost_total_paise + gst_part
            revenue_paise = retail_paise

            mismatch_paise: Optional[int] = None
            needs_review = row.confidence < 0.75 or row.qty is None or row.cost_price is None
            if printed_paise is not None:
                mismatch_paise = line_total_paise - printed_paise
                if abs(mismatch_paise) > 100:  # > Rs 1 difference
                    needs_review = True

            match = match_best(
                row.brand_item,
                active_products,
                lambda p: [
                    p.name_en,
                    p.name_hi or "",
                    p.name_bn or "",
                    p.name_hinglish or "",
                    p.name_benglish or "",
                    *(p.aliases or []),
                ],
                min_score=65.0,
            )
            matched_id = match.best.id if match.best is not None else None

            pl = PurchaseLine(
                shop_id=shop_id,
                purchase_id=purchase.id,
                product_id=matched_id,
                brand_item_text=row.brand_item,
                serial_no=row.serial_no or idx,
                qty=qty,
                unit=row.unit if row.unit in ("kg", "g", "l", "ml", "packet", "piece", "box", "bottle", "carton") else "piece",
                selling_price_paise=sell_paise,
                cost_price_paise=cost_paise,
                gst_percent=Decimal(str(gst_pct)),
                retail_amount_paise=retail_paise,
                revenue_paise=revenue_paise,
                interest_paise=0,
                line_total_paise=line_total_paise,
                printed_amount_paise=printed_paise,
                mismatch_paise=mismatch_paise,
                needs_review=needs_review,
                confidence=row.confidence,
            )
            self.db.add(pl)
            self.db.flush()
            if matched_id is None:
                suggestions[pl.id] = "suggest_new_product"

        self._recompute_purchase_totals(purchase)
        self.audit.add(shop_id, user_id, "SCAN_BILL_DRAFT", "purchase", purchase.id, None, {"supplier": purchase.supplier_name})
        self.db.commit()
        return self.serialize_purchase(purchase, suggestions=suggestions)

    def generate_and_scan_ai_demo_bill(self, shop_id: str, user_id: str) -> Dict[str, Any]:
        """Generate a realistic wholesale kirana bill PNG image and run it through the live OCR pipeline."""
        img = Image.new("RGB", (720, 520), color=(252, 252, 248))
        draw = ImageDraw.Draw(img)
        lines = [
            "SHREE GANESH WHOLESALERS - SADAR BAZAR",
            "TAX INVOICE / WHOLESALE PARCHI   Date: 29-11-2026",
            "----------------------------------------------------------------",
            "No  Item                       Qty    Rate     Retail   Amount",
            "1   Aashirvaad Atta 10kg       20 pkt  390.00   440.00   7800.00",
            "2   Tata Salt 1kg              50 pkt   24.00    28.00   1200.00",
            "3   Fortune Mustard Oil 1L     12 btl  145.00   170.00   1740.00",
            "4   Parle-G Biscuits           30 pkt    8.00    10.00    240.00",
            "----------------------------------------------------------------",
            "Subtotal: Rs 10,980.00   GST: Rs 87.00   TOTAL: Rs 11,067.00",
        ]
        y = 28
        for idx, txt in enumerate(lines):
            color = (15, 70, 50) if idx == 0 else (30, 41, 59)
            draw.text((28, y), txt, fill=color)
            y += 42 if idx in (0, 2, 8) else 36
        buf = BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        scanned = self.scan_bill(shop_id, user_id, png_bytes)
        scanned["generated_bill_image_data_url"] = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
        return scanned

    def get_purchase(self, shop_id: str, purchase_id: str) -> Dict[str, Any]:
        purchase = self.repo.get_by_id(shop_id, purchase_id)
        if purchase is None:
            raise AppError(
                code="PURCHASE_NOT_FOUND",
                status_code=404,
                message_en="Purchase not found.",
                message_hi="Purchase bill nahi mila.",
                message_bn="ক্রয় বিলটি পাওয়া যায়নি।",
            )
        return self.serialize_purchase(purchase)

    def patch_purchase(self, shop_id: str, user_id: str, purchase_id: str, req: PurchasePatchRequest) -> Dict[str, Any]:
        purchase = self.repo.get_by_id(shop_id, purchase_id)
        if purchase is None:
            raise AppError(
                code="PURCHASE_NOT_FOUND",
                status_code=404,
                message_en="Purchase not found.",
                message_hi="Purchase bill nahi mila.",
                message_bn="ক্রয় বিলটি পাওয়া যায়নি।",
            )
        if purchase.status != "DRAFT":
            raise AppError(
                code="PURCHASE_NOT_DRAFT",
                status_code=409,
                message_en="Only DRAFT purchases can be edited. Undo the confirmed purchase first.",
                message_hi="Sirf DRAFT bill edit ho sakta hai. Pehle confirmed bill ko undo karein.",
                message_bn="শুধুমাত্র DRAFT বিল এডিট করা যায়। আগে নিশ্চিত করা বিল আনডু করুন।",
            )

        before = self.serialize_purchase(purchase)
        if req.supplier_name is not None:
            purchase.supplier_name = req.supplier_name
        if req.bill_date is not None:
            purchase.bill_date = req.bill_date
        if req.gst_paise is not None:
            purchase.gst_paise = req.gst_paise
        if req.interest_paise is not None:
            purchase.interest_paise = req.interest_paise

        if req.lines:
            line_map = {l.id: l for l in purchase.lines}
            for lp in req.lines:
                if lp.id and lp.id in line_map:
                    line = line_map[lp.id]
                    if lp.product_id is not None:
                        line.product_id = lp.product_id
                    if lp.brand_item_text is not None:
                        line.brand_item_text = lp.brand_item_text
                    if lp.qty is not None:
                        line.qty = quantize_qty(lp.qty)
                    if lp.unit is not None:
                        line.unit = lp.unit
                    if lp.selling_price_paise is not None:
                        line.selling_price_paise = lp.selling_price_paise
                    if lp.cost_price_paise is not None:
                        line.cost_price_paise = lp.cost_price_paise
                    if lp.gst_percent is not None:
                        line.gst_percent = lp.gst_percent
                    if lp.interest_paise is not None:
                        line.interest_paise = lp.interest_paise

                    line.retail_amount_paise = multiply_qty_paise(line.qty, line.selling_price_paise)
                    cost_total = multiply_qty_paise(line.qty, line.cost_price_paise)
                    gst_part = int(Decimal(cost_total) * Decimal(str(line.gst_percent)) / Decimal("100"))
                    line.line_total_paise = cost_total + gst_part + line.interest_paise
                    line.revenue_paise = line.retail_amount_paise
                    if line.printed_amount_paise is not None:
                        line.mismatch_paise = line.line_total_paise - line.printed_amount_paise

        self._recompute_purchase_totals(purchase)
        after = self.serialize_purchase(purchase)
        self.audit.add(shop_id, user_id, "PATCH_PURCHASE", "purchase", purchase.id, before, after)
        self.db.commit()
        return after

    def confirm_purchase(self, shop_id: str, user_id: str, purchase_id: str) -> Dict[str, Any]:
        purchase = self.repo.get_by_id(shop_id, purchase_id)
        if purchase is None:
            raise AppError(
                code="PURCHASE_NOT_FOUND",
                status_code=404,
                message_en="Purchase not found.",
                message_hi="Purchase bill nahi mila.",
                message_bn="ক্রয় বিলটি পাওয়া যায়নি।",
            )
        if purchase.status != "DRAFT":
            raise AppError(
                code="PURCHASE_ALREADY_PROCESSED",
                status_code=409,
                message_en=f"Purchase is already {purchase.status}.",
                message_hi=f"Purchase pehle hi {purchase.status} hai.",
                message_bn=f"ক্রয় বিল ইতিমধ্যেই {purchase.status} অবস্থায় আছে।",
            )

        for line in purchase.lines:
            if line.product_id:
                product = self.products.get_by_id(shop_id, line.product_id)
                if product is not None:
                    self.products.add_movement(
                        StockMovement(
                            shop_id=shop_id,
                            product_id=product.id,
                            delta_qty=line.qty,
                            reason="purchase",
                            ref_type="purchase",
                            ref_id=purchase.id,
                        )
                    )
                    product.stock_qty = self.products.sum_movements(shop_id, product.id)
                    if line.cost_price_paise > 0:
                        product.cost_price_paise = line.cost_price_paise
                    if line.selling_price_paise > 0:
                        product.selling_price_paise = line.selling_price_paise

        tx = Transaction(
            shop_id=shop_id,
            type="PURCHASE_EXPENSE",
            amount_paise=purchase.total_paise,
            payment_mode="cash",
            description=f"Purchase from {purchase.supplier_name or 'Supplier'}",
            source="bill",
            status="COMPLETED",
        )
        self.db.add(tx)
        purchase.status = "CONFIRMED"
        self.db.flush()
        after = self.serialize_purchase(purchase)
        self.audit.add(shop_id, user_id, "CONFIRM_PURCHASE", "purchase", purchase.id, None, after)
        self.db.commit()
        event_bus.publish(shop_id, "purchase:saved", {"purchase_id": purchase.id, "total_paise": purchase.total_paise})
        event_bus.publish(shop_id, "stock:changed", {"purchase_id": purchase.id})
        return after

    def undo_purchase(self, shop_id: str, user_id: str, purchase_id: str) -> Dict[str, Any]:
        purchase = self.repo.get_by_id(shop_id, purchase_id)
        if purchase is None or purchase.status != "CONFIRMED":
            raise AppError(
                code="CANNOT_UNDO_PURCHASE",
                status_code=409,
                message_en="Only CONFIRMED purchases can be undone.",
                message_hi="Sirf CONFIRMED purchase undo ho sakta hai.",
                message_bn="শুধুমাত্র নিশ্চিত করা ক্রয় বিল আনডু করা যায়।",
            )
        for line in purchase.lines:
            if line.product_id:
                product = self.products.get_by_id(shop_id, line.product_id)
                if product is not None:
                    self.products.add_movement(
                        StockMovement(
                            shop_id=shop_id,
                            product_id=product.id,
                            delta_qty=-line.qty,
                            reason="undo",
                            ref_type="undo_purchase",
                            ref_id=purchase.id,
                        )
                    )
                    product.stock_qty = self.products.sum_movements(shop_id, product.id)

        purchase.status = "UNDONE"
        self.audit.add(shop_id, user_id, "UNDO_PURCHASE", "purchase", purchase.id, {"status": "CONFIRMED"}, {"status": "UNDONE"})
        self.db.commit()
        event_bus.publish(shop_id, "undo:done", {"purchase_id": purchase.id})
        event_bus.publish(shop_id, "stock:changed", {"purchase_id": purchase.id})
        return self.serialize_purchase(purchase)

    def _recompute_purchase_totals(self, purchase: Purchase) -> None:
        subtotal = sum(multiply_qty_paise(l.qty, l.cost_price_paise) for l in purchase.lines)
        purchase.subtotal_paise = subtotal
        purchase.total_paise = subtotal + purchase.gst_paise + purchase.interest_paise

    @staticmethod
    def serialize_purchase(purchase: Purchase, suggestions: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        suggestions = suggestions or {}
        total_cost = sum(multiply_qty_paise(l.qty, l.cost_price_paise) for l in purchase.lines)
        total_retail = sum(l.retail_amount_paise for l in purchase.lines)
        net_profit_or_loss = total_retail - total_cost - purchase.gst_paise - purchase.interest_paise
        return {
            "id": purchase.id,
            "supplier_name": purchase.supplier_name,
            "bill_date": purchase.bill_date,
            "bill_image_ref": purchase.bill_image_ref,
            "status": purchase.status,
            "subtotal_paise": purchase.subtotal_paise,
            "gst_paise": purchase.gst_paise,
            "interest_paise": purchase.interest_paise,
            "total_paise": purchase.total_paise,
            "totals_summary": {
                "total_cost_paise": total_cost,
                "total_retail_paise": total_retail,
                "total_gst_paise": purchase.gst_paise,
                "total_interest_paise": purchase.interest_paise,
                "net_profit_or_loss_paise": net_profit_or_loss,
            },
            "lines": [
                {
                    "id": l.id,
                    "product_id": l.product_id,
                    "brand_item_text": l.brand_item_text,
                    "serial_no": l.serial_no,
                    "qty": str(l.qty),
                    "unit": l.unit,
                    "selling_price_paise": l.selling_price_paise,
                    "cost_price_paise": l.cost_price_paise,
                    "gst_percent": str(l.gst_percent),
                    "retail_amount_paise": l.retail_amount_paise,
                    "revenue_paise": l.revenue_paise,
                    "interest_paise": l.interest_paise,
                    "line_total_paise": l.line_total_paise,
                    "printed_amount_paise": l.printed_amount_paise,
                    "mismatch_paise": l.mismatch_paise,
                    "needs_review": l.needs_review,
                    "confidence": l.confidence,
                    "suggestion": suggestions.get(l.id) or ("suggest_new_product" if l.product_id is None else None),
                }
                for l in purchase.lines
            ],
            "created_at": purchase.created_at.isoformat() if purchase.created_at else None,
        }

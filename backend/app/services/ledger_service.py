from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.money import format_inr, multiply_qty_paise, paise_to_rupees, quantize_qty
from app.core.security import utcnow
from app.db.models import SaleLine, StockMovement, Transaction, UdharLedger
from app.events.bus import event_bus
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.repositories.ledger_repo import LedgerRepository
from app.repositories.shop_repo import AuditRepository, SettingsRepository
from app.schemas.domain import (
    SaleCreateRequest,
    UdharCreateRequest,
    UdharRepaymentRequest,
    WhatsAppReminderRequest,
)
from app.utils.fuzzy import match_best


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _range_start(range_name: str) -> datetime:
    now = utcnow()
    if range_name == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if range_name == "week":
        return (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    if range_name == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


class LedgerService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = LedgerRepository(db)
        self.products = ProductRepository(db)
        self.customers = CustomerRepository(db)
        self.audit = AuditRepository(db)
        self.settings_repo = SettingsRepository(db)
        self.cfg = get_settings()

    def _validate_amount_limit(self, amount_paise: int, allow_large: bool) -> None:
        if amount_paise <= 0:
            raise AppError(
                code="INVALID_AMOUNT",
                status_code=400,
                message_en="Amount must be greater than zero.",
                message_hi="Rakam zero se zyada honi chahiye.",
                message_bn="পরিমাণ শূন্যের বেশি হতে হবে।",
            )
        if amount_paise > self.cfg.MAX_ENTRY_PAISE and not allow_large:
            raise AppError(
                code="AMOUNT_TOO_LARGE",
                status_code=422,
                message_en=f"Amount exceeds limit ({format_inr(self.cfg.MAX_ENTRY_PAISE)}). Confirm with allow_large=true.",
                message_hi=f"Rakam limit ({format_inr(self.cfg.MAX_ENTRY_PAISE)}) se zyada hai. Confirm karne ke liye allow_large bhejein.",
                message_bn=f"পরিমাণ সীমার ({format_inr(self.cfg.MAX_ENTRY_PAISE)}) চেয়ে বেশি। নিশ্চিত করতে allow_large পাঠান।",
            )

    def _check_idempotency(self, shop_id: str, idempotency_key: Optional[str]) -> Optional[Dict[str, Any]]:
        if not idempotency_key:
            return None
        existing = self.repo.get_by_idempotency_key(shop_id, idempotency_key)
        if existing is not None:
            return self.serialize_transaction(existing)
        return None

    def record_sale(
        self,
        shop_id: str,
        user_id: str,
        req: SaleCreateRequest,
        idempotency_key: Optional[str] = None,
        source: str = "manual",
    ) -> tuple[Dict[str, Any], List[str]]:
        cached = self._check_idempotency(shop_id, idempotency_key)
        if cached is not None:
            return cached, []

        if req.payment_mode == "udhar" and not req.customer_id:
            raise AppError(
                code="CUSTOMER_REQUIRED",
                status_code=400,
                message_en="Customer is required for an udhar sale.",
                message_hi="Udhar bikri ke liye grahak chuna zaroori hai.",
                message_bn="বাকি বিক্রির জন্য গ্রাহক নির্বাচন করা আবশ্যক।",
            )
        if req.customer_id:
            cust = self.customers.get_by_id(shop_id, req.customer_id)
            if cust is None:
                raise AppError(
                    code="CUSTOMER_NOT_FOUND",
                    status_code=404,
                    message_en="Customer not found.",
                    message_hi="Grahak nahi mila.",
                    message_bn="গ্রাহক পাওয়া যায়নি।",
                )

        warnings: List[str] = []
        total_paise = 0
        line_models: List[SaleLine] = []
        stock_deltas: List[tuple[Any, Decimal]] = []

        for item in req.items:
            product = self.products.get_by_id(shop_id, item.product_id)
            if product is None or not product.is_active:
                raise AppError(
                    code="PRODUCT_NOT_FOUND",
                    status_code=404,
                    message_en=f"Product {item.product_id} not found.",
                    message_hi="Product nahi mila.",
                    message_bn="পণ্যটি পাওয়া যায়নি।",
                )
            qty = quantize_qty(item.qty)
            if qty <= Decimal("0"):
                raise AppError(
                    code="INVALID_QTY",
                    status_code=400,
                    message_en="Quantity must be greater than zero.",
                    message_hi="Quantity zero se zyada honi chahiye.",
                    message_bn="পরিমাণ শূন্যের বেশি হতে হবে।",
                )
            avail = Decimal(str(product.stock_qty))
            if avail < qty:
                raise AppError(
                    code="INSUFFICIENT_STOCK",
                    status_code=422,
                    message_en=f"Insufficient stock for {product.name_en} (available: {avail}, requested: {qty}).",
                    message_hi=f"{product.name_en} ka stock kam hai (uplabdh: {avail}).",
                    message_bn=f"{product.name_en}-এর স্টক অপর্যাপ্ত (উপলব্ধ: {avail})।",
                )
            if product.selling_price_paise <= 0:
                raise AppError(
                    code="MISSING_SELLING_PRICE",
                    status_code=422,
                    message_en=f"Selling price is not set for {product.name_en}.",
                    message_hi=f"{product.name_en} ka selling price set nahi hai.",
                    message_bn=f"{product.name_en}-এর বিক্রয়মূল্য নির্ধারিত নেই।",
                )

            unit_sell_paise = product.selling_price_paise
            if product.promo_type == "PERCENT_OFF" and product.discount_percent > 0:
                unit_sell_paise = int(round(product.selling_price_paise * (100 - product.discount_percent) / 100))

            line_total = multiply_qty_paise(qty, unit_sell_paise)
            total_paise += line_total

            if product.cost_price_paise is None:
                line_cost = None
                line_profit = None
                if "profit_estimate_unavailable" not in warnings:
                    warnings.append("profit_estimate_unavailable")
            else:
                line_cost = multiply_qty_paise(qty, product.cost_price_paise)
                line_profit = line_total - line_cost
                if unit_sell_paise < product.cost_price_paise:
                    warnings.append(f"Selling price below cost for {product.name_en}")

            line_models.append(
                SaleLine(
                    shop_id=shop_id,
                    product_id=product.id,
                    qty=qty,
                    unit=product.unit,
                    selling_price_paise=unit_sell_paise,
                    cost_price_paise=product.cost_price_paise,
                    line_total_paise=line_total,
                    line_cost_paise=line_cost,
                    line_profit_paise=line_profit,
                )
            )
            stock_deltas.append((product, qty))

        self._validate_amount_limit(total_paise, req.allow_large)

        tx_type = "UDHAR_GIVEN" if req.payment_mode == "udhar" else "SALE"
        tx = Transaction(
            shop_id=shop_id,
            type=tx_type,
            amount_paise=total_paise,
            customer_id=req.customer_id,
            payment_mode=req.payment_mode,
            description=req.description or f"Sale ({len(line_models)} items)",
            source=source,
            status="COMPLETED",
            idempotency_key=idempotency_key,
        )
        self.db.add(tx)
        self.db.flush()

        for sl in line_models:
            sl.transaction_id = tx.id
            self.db.add(sl)

        for product, qty in stock_deltas:
            self.products.add_movement(
                StockMovement(
                    shop_id=shop_id,
                    product_id=product.id,
                    delta_qty=-qty,
                    reason="sale",
                    ref_type="transaction",
                    ref_id=tx.id,
                )
            )
            product.stock_qty = self.products.sum_movements(shop_id, product.id)

        if req.payment_mode == "udhar" and req.customer_id:
            prev_bal = self.repo.get_customer_balance_paise(shop_id, req.customer_id)
            new_bal = prev_bal + total_paise
            self.db.add(
                UdharLedger(
                    shop_id=shop_id,
                    customer_id=req.customer_id,
                    entry_type="GIVEN",
                    amount_paise=total_paise,
                    balance_after_paise=new_bal,
                    transaction_id=tx.id,
                    note=tx.description,
                )
            )

        serialized = self.serialize_transaction(tx)
        self.audit.add(shop_id, user_id, "CREATE_SALE", "transaction", tx.id, None, serialized)
        self.db.commit()
        event_bus.publish(shop_id, "sale:created", {"transaction_id": tx.id, "amount_paise": total_paise})
        event_bus.publish(shop_id, "stock:changed", {"transaction_id": tx.id})
        if req.payment_mode == "udhar":
            event_bus.publish(shop_id, "udhar:changed", {"customer_id": req.customer_id})
        return serialized, warnings

    def record_udhar(
        self,
        shop_id: str,
        user_id: str,
        req: UdharCreateRequest,
        idempotency_key: Optional[str] = None,
        source: str = "manual",
    ) -> tuple[Dict[str, Any], List[str]]:
        cached = self._check_idempotency(shop_id, idempotency_key)
        if cached is not None:
            return cached, []

        cust = self.customers.get_by_id(shop_id, req.customer_id)
        if cust is None:
            raise AppError(
                code="CUSTOMER_NOT_FOUND",
                status_code=404,
                message_en="Customer not found.",
                message_hi="Grahak nahi mila.",
                message_bn="গ্রাহক পাওয়া যায়নি।",
            )
        self._validate_amount_limit(req.amount_paise, req.allow_large)

        if req.items:
            sale_req = SaleCreateRequest(
                items=req.items,
                payment_mode="udhar",
                customer_id=req.customer_id,
                allow_large=req.allow_large,
                description=req.note,
            )
            return self.record_sale(shop_id, user_id, sale_req, idempotency_key=idempotency_key, source=source)

        tx = Transaction(
            shop_id=shop_id,
            type="UDHAR_GIVEN",
            amount_paise=req.amount_paise,
            customer_id=cust.id,
            payment_mode="udhar",
            description=req.note or f"Udhar given to {cust.name}",
            source=source,
            status="COMPLETED",
            idempotency_key=idempotency_key,
        )
        self.db.add(tx)
        self.db.flush()

        prev_bal = self.repo.get_customer_balance_paise(shop_id, cust.id)
        new_bal = prev_bal + req.amount_paise
        self.db.add(
            UdharLedger(
                shop_id=shop_id,
                customer_id=cust.id,
                entry_type="GIVEN",
                amount_paise=req.amount_paise,
                balance_after_paise=new_bal,
                transaction_id=tx.id,
                note=req.note,
            )
        )

        serialized = self.serialize_transaction(tx)
        serialized["balance_after_paise"] = new_bal
        self.audit.add(shop_id, user_id, "UDHAR_GIVEN", "transaction", tx.id, None, serialized)
        self.db.commit()
        event_bus.publish(shop_id, "udhar:changed", {"customer_id": cust.id, "balance_paise": new_bal})
        return serialized, []

    def record_repayment(
        self,
        shop_id: str,
        user_id: str,
        req: UdharRepaymentRequest,
        idempotency_key: Optional[str] = None,
        source: str = "manual",
    ) -> tuple[Dict[str, Any], List[str]]:
        cached = self._check_idempotency(shop_id, idempotency_key)
        if cached is not None:
            return cached, []

        cust = self.customers.get_by_id(shop_id, req.customer_id)
        if cust is None:
            raise AppError(
                code="CUSTOMER_NOT_FOUND",
                status_code=404,
                message_en="Customer not found.",
                message_hi="Grahak nahi mila.",
                message_bn="গ্রাহক পাওয়া যায়নি।",
            )
        self._validate_amount_limit(req.amount_paise, req.allow_large)

        current_bal = self.repo.get_customer_balance_paise(shop_id, cust.id)
        warnings: List[str] = []
        if req.amount_paise > current_bal and not req.confirm_advance:
            raise AppError(
                code="REPAYMENT_EXCEEDS_DUE",
                status_code=422,
                message_en=(
                    f"Repayment ({format_inr(req.amount_paise)}) exceeds pending due ({format_inr(current_bal)}). "
                    "Confirm with confirm_advance=true to record the extra as ADVANCE."
                ),
                message_hi=(
                    f"Jama rakam ({format_inr(req.amount_paise)}) baki ({format_inr(current_bal)}) se zyada hai. "
                    "Advance ke roop mein darj karne ke liye confirm_advance=true bhejein."
                ),
                message_bn=(
                    f"জমা দেওয়া টাকা ({format_inr(req.amount_paise)}) বকেয়া ({format_inr(current_bal)}) এর চেয়ে বেশি। "
                    "অগ্রিম হিসেবে যোগ করতে confirm_advance=true পাঠান।"
                ),
                details={"current_due_paise": current_bal, "repayment_paise": req.amount_paise},
            )

        tx = Transaction(
            shop_id=shop_id,
            type="UDHAR_REPAYMENT",
            amount_paise=req.amount_paise,
            customer_id=cust.id,
            payment_mode=req.payment_mode,
            description=req.note or f"Repayment from {cust.name}",
            source=source,
            status="COMPLETED",
            idempotency_key=idempotency_key,
        )
        self.db.add(tx)
        self.db.flush()

        new_bal = current_bal - req.amount_paise
        if req.amount_paise > current_bal:
            warnings.append("advance_recorded")
            if current_bal > 0:
                self.db.add(
                    UdharLedger(
                        shop_id=shop_id,
                        customer_id=cust.id,
                        entry_type="REPAYMENT",
                        amount_paise=current_bal,
                        balance_after_paise=0,
                        transaction_id=tx.id,
                        note=req.note,
                    )
                )
            advance_amt = req.amount_paise - max(0, current_bal)
            self.db.add(
                UdharLedger(
                    shop_id=shop_id,
                    customer_id=cust.id,
                    entry_type="ADVANCE",
                    amount_paise=advance_amt,
                    balance_after_paise=new_bal,
                    transaction_id=tx.id,
                    note="Customer advance",
                )
            )
        else:
            self.db.add(
                UdharLedger(
                    shop_id=shop_id,
                    customer_id=cust.id,
                    entry_type="REPAYMENT",
                    amount_paise=req.amount_paise,
                    balance_after_paise=new_bal,
                    transaction_id=tx.id,
                    note=req.note,
                )
            )

        serialized = self.serialize_transaction(tx)
        serialized["balance_after_paise"] = new_bal
        self.audit.add(shop_id, user_id, "UDHAR_REPAYMENT", "transaction", tx.id, None, serialized)
        self.db.commit()
        event_bus.publish(shop_id, "udhar:changed", {"customer_id": cust.id, "balance_paise": new_bal})
        return serialized, warnings

    def undo_last(self, shop_id: str, user_id: str) -> Dict[str, Any]:
        tx = self.repo.get_latest_completed_transaction(shop_id)
        if tx is None:
            raise AppError(
                code="NOTHING_TO_UNDO",
                status_code=404,
                message_en="No completed transaction found to undo.",
                message_hi="Undo karne ke liye koi transaction nahi mila.",
                message_bn="আনডু করার মতো কোনো লেনদেন পাওয়া যায়নি।",
            )
        settings_map = self.settings_repo.get_all(shop_id)
        window = int(settings_map.get("undo_window_seconds", str(self.cfg.UNDO_WINDOW_SECONDS)))
        elapsed = (utcnow() - _as_utc(tx.created_at)).total_seconds()
        if elapsed > window:
            raise AppError(
                code="UNDO_WINDOW_EXPIRED",
                status_code=422,
                message_en=f"Quick undo window ({window}s) has expired. Use transaction undo within the same day.",
                message_hi=f"Quick undo samay ({window}s) khatam ho gaya hai.",
                message_bn=f"দ্রুত আনডু সময় ({window} সেকেন্ড) শেষ হয়ে গেছে।",
            )
        return self._perform_undo(shop_id, user_id, tx)

    def undo_transaction(self, shop_id: str, user_id: str, tx_id: str) -> Dict[str, Any]:
        tx = self.repo.get_transaction(shop_id, tx_id)
        if tx is None:
            raise AppError(
                code="TRANSACTION_NOT_FOUND",
                status_code=404,
                message_en="Transaction not found.",
                message_hi="Transaction nahi mila.",
                message_bn="লেনদেন পাওয়া যায়নি।",
            )
        if tx.status == "UNDONE":
            raise AppError(
                code="ALREADY_UNDONE",
                status_code=409,
                message_en="Transaction is already undone.",
                message_hi="Yeh transaction pehle hi undo ho chuka hai.",
                message_bn="এই লেনদেনটি ইতিমধ্যেই আনডু করা হয়েছে।",
            )
        today_start = _range_start("today")
        if _as_utc(tx.created_at) < today_start:
            raise AppError(
                code="UNDO_EXPIRED",
                status_code=422,
                message_en="Transactions can only be undone on the same day.",
                message_hi="Transaction sirf usi din undo kiya ja sakta hai.",
                message_bn="লেনদেন শুধুমাত্র একই দিনে আনডু করা যায়।",
            )
        return self._perform_undo(shop_id, user_id, tx)

    def _perform_undo(self, shop_id: str, user_id: str, tx: Transaction) -> Dict[str, Any]:
        before = self.serialize_transaction(tx)
        now = utcnow()
        tx.status = "UNDONE"
        tx.undone_at = now

        # Reverse stock movements tied to this transaction
        for sl in tx.sale_lines:
            product = self.products.get_by_id(shop_id, sl.product_id)
            if product is not None:
                self.products.add_movement(
                    StockMovement(
                        shop_id=shop_id,
                        product_id=product.id,
                        delta_qty=sl.qty,
                        reason="undo",
                        ref_type="undo_transaction",
                        ref_id=tx.id,
                    )
                )
                product.stock_qty = self.products.sum_movements(shop_id, product.id)

        # Reverse udhar ledger entries tied to this transaction
        from sqlalchemy import select
        udhar_rows = list(
            self.db.scalars(
                select(UdharLedger).where(
                    UdharLedger.shop_id == shop_id,
                    UdharLedger.transaction_id == tx.id,
                )
            ).all()
        )
        undo_tx = Transaction(
            shop_id=shop_id,
            type="ADJUSTMENT",
            amount_paise=0,
            customer_id=tx.customer_id,
            payment_mode="none",
            description=f"Undo of {tx.type} ({tx.id})",
            source="manual",
            status="COMPLETED",
            undo_of_id=tx.id,
        )
        self.db.add(undo_tx)
        self.db.flush()

        for u in udhar_rows:
            cur_bal = self.repo.get_customer_balance_paise(shop_id, u.customer_id)
            if u.entry_type == "GIVEN":
                rev_type = "REPAYMENT"
                new_bal = cur_bal - u.amount_paise
            else:
                rev_type = "GIVEN"
                new_bal = cur_bal + u.amount_paise
            self.db.add(
                UdharLedger(
                    shop_id=shop_id,
                    customer_id=u.customer_id,
                    entry_type=rev_type,
                    amount_paise=u.amount_paise,
                    balance_after_paise=new_bal,
                    transaction_id=undo_tx.id,
                    note=f"Undo of {tx.id}",
                )
            )

        after = self.serialize_transaction(tx)
        self.audit.add(shop_id, user_id, "UNDO_TRANSACTION", "transaction", tx.id, before, after)
        self.db.commit()
        event_bus.publish(shop_id, "undo:done", {"undone_transaction_id": tx.id, "undo_transaction_id": undo_tx.id})
        event_bus.publish(shop_id, "stock:changed", {"transaction_id": tx.id})
        if tx.customer_id:
            event_bus.publish(shop_id, "udhar:changed", {"customer_id": tx.customer_id})
        return {"undone": after, "undo_transaction_id": undo_tx.id}

    def get_dashboard_summary(self, shop_id: str) -> Dict[str, Any]:
        today_start = _range_start("today")
        month_start = _range_start("month")

        month_txs = self.repo.list_completed_since(shop_id, month_start)
        today_txs = [t for t in month_txs if _as_utc(t.created_at) >= today_start]

        def _is_sale(t: Transaction) -> bool:
            return t.type in ("SALE", "UDHAR_GIVEN") and t.undo_of_id is None

        today_sales_paise = sum(t.amount_paise for t in today_txs if _is_sale(t))
        month_sales_paise = sum(t.amount_paise for t in month_txs if _is_sale(t))
        cash_today_paise = sum(
            t.amount_paise
            for t in today_txs
            if t.payment_mode == "cash" and t.type in ("SALE", "CASH_RECEIVED", "UDHAR_REPAYMENT")
        )
        upi_today_paise = sum(
            t.amount_paise
            for t in today_txs
            if t.payment_mode == "upi" and t.type in ("SALE", "UPI_RECEIVED", "UDHAR_REPAYMENT")
        )
        pending_udhar_paise = self.repo.get_total_pending_udhar_paise(shop_id)

        # Profit & Loss from today's sale lines
        today_lines = self.repo.list_sale_lines_since(shop_id, today_start)
        profit_today_paise: Optional[int] = 0
        loss_today_paise = 0
        loss_by_product: Dict[str, int] = {}
        has_missing_cost = False
        for sl in today_lines:
            if sl.line_profit_paise is None:
                has_missing_cost = True
            else:
                if sl.line_profit_paise >= 0:
                    profit_today_paise = (profit_today_paise or 0) + sl.line_profit_paise
                else:
                    loss_val = abs(sl.line_profit_paise)
                    loss_today_paise += loss_val
                    loss_by_product[sl.product_id] = loss_by_product.get(sl.product_id, 0) + loss_val

        loss_table: List[Dict[str, Any]] = []
        for pid, loss_paise in loss_by_product.items():
            prod = self.products.get_by_id(shop_id, pid)
            if prod:
                loss_table.append({
                    "product_id": pid,
                    "product": prod.name_en,
                    "loss_paise": loss_paise,
                    "qty_left": str(prod.stock_qty),
                })

        items_to_restock = self.get_restock_items(shop_id, limit=4)
        net_paise = (profit_today_paise or 0) - loss_today_paise
        return {
            "today_sales_paise": today_sales_paise,
            "month_sales_paise": month_sales_paise,
            "cash_today_paise": cash_today_paise,
            "upi_today_paise": upi_today_paise,
            "pending_udhar_paise": pending_udhar_paise,
            "profit_today_paise": None if (has_missing_cost and profit_today_paise == 0) else profit_today_paise,
            "loss_today_paise": loss_today_paise,
            "items_to_restock": items_to_restock,
            "loss_table": loss_table,
            "profit_vs_loss": {
                "net_paise": net_paise,
                "status": "profit" if net_paise >= 0 else "loss",
                "sentence": f"Today net {'profit' if net_paise >= 0 else 'loss'} is {format_inr(abs(net_paise))}.",
                "profit_estimate_unavailable": has_missing_cost,
            },
        }

    def get_restock_items(self, shop_id: str, limit: int = 4) -> List[Dict[str, Any]]:
        all_products = self.products.list_active(shop_id)
        low_or_sorted = sorted(
            all_products,
            key=lambda p: float(Decimal(str(p.stock_qty)) - Decimal(str(p.min_threshold))),
        )
        out: List[Dict[str, Any]] = []
        for p in low_or_sorted[:limit]:
            qty_left = Decimal(str(p.stock_qty))
            thresh = Decimal(str(p.min_threshold))
            restock_qty = max(Decimal("0"), (thresh * Decimal("2")) - qty_left)
            days_left = 0 if qty_left <= 0 else max(1, int(qty_left))
            out.append({
                "product_id": p.id,
                "name_en": p.name_en,
                "name_hi": p.name_hi,
                "name_bn": p.name_bn,
                "name_hinglish": p.name_hinglish,
                "name_benglish": p.name_benglish,
                "unit": p.unit,
                "qty_left": str(qty_left),
                "min_threshold": str(thresh),
                "restock_qty": str(quantize_qty(restock_qty)),
                "days_left": days_left,
            })
        return out

    def get_ledger_kpis(self, shop_id: str, range_name: str = "today") -> Dict[str, Any]:
        start_dt = _range_start(range_name)
        txs = self.repo.list_completed_since(shop_id, start_dt)
        sales_paise = sum(t.amount_paise for t in txs if t.type in ("SALE", "UDHAR_GIVEN") and t.undo_of_id is None)
        cash_paise = sum(t.amount_paise for t in txs if t.payment_mode == "cash" and t.type in ("SALE", "CASH_RECEIVED", "UDHAR_REPAYMENT"))
        upi_paise = sum(t.amount_paise for t in txs if t.payment_mode == "upi" and t.type in ("SALE", "UPI_RECEIVED", "UDHAR_REPAYMENT"))
        udhar_given_paise = sum(t.amount_paise for t in txs if t.type == "UDHAR_GIVEN")
        repayments_paise = sum(t.amount_paise for t in txs if t.type == "UDHAR_REPAYMENT")
        expenses_paise = sum(t.amount_paise for t in txs if t.type == "PURCHASE_EXPENSE")
        return {
            "range": range_name,
            "total_sales_paise": sales_paise,
            "cash_in_paise": cash_paise,
            "upi_in_paise": upi_paise,
            "udhar_given_paise": udhar_given_paise,
            "udhar_repaid_paise": repayments_paise,
            "expenses_paise": expenses_paise,
            "transaction_count": len(txs),
        }

    def list_transactions(
        self,
        shop_id: str,
        range_name: Optional[str] = None,
        tx_type: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        start_dt = _range_start(range_name) if range_name else None
        rows, total = self.repo.list_transactions(shop_id, start_dt=start_dt, tx_type=tx_type, page=page, page_size=page_size)
        return {
            "items": [self.serialize_transaction(t) for t in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def get_transaction(self, shop_id: str, tx_id: str) -> Dict[str, Any]:
        tx = self.repo.get_transaction(shop_id, tx_id)
        if tx is None:
            raise AppError(
                code="TRANSACTION_NOT_FOUND",
                status_code=404,
                message_en="Transaction not found.",
                message_hi="Transaction nahi mila.",
                message_bn="লেনদেন পাওয়া যায়নি।",
            )
        return self.serialize_transaction(tx)

    def get_khata_summary(self, shop_id: str) -> Dict[str, Any]:
        customers = self.customers.list_active(shop_id)
        customers_with_baki = 0
        total_baki = 0
        for c in customers:
            bal = self.repo.get_customer_balance_paise(shop_id, c.id)
            if bal > 0:
                customers_with_baki += 1
                total_baki += bal
        today_txs = self.repo.list_completed_since(shop_id, _range_start("today"))
        received_today = sum(t.amount_paise for t in today_txs if t.type == "UDHAR_REPAYMENT")
        return {
            "total_baki_paise": total_baki,
            "customers_with_baki": customers_with_baki,
            "received_today_paise": received_today,
        }

    def search_khata(self, shop_id: str, query: str) -> List[Dict[str, Any]]:
        customers = self.customers.list_active(shop_id)
        res = match_best(query, customers, lambda c: [c.name, c.phone or ""], min_score=40.0, max_candidates=6)
        out: List[Dict[str, Any]] = []
        for cust, score in res.candidates:
            bal = self.repo.get_customer_balance_paise(shop_id, cust.id)
            out.append({
                "id": cust.id,
                "name": cust.name,
                "phone": cust.phone,
                "balance_paise": bal,
                "status": "pending" if bal > 0 else "paid",
                "match_score": round(score, 1),
            })
        return out

    def get_customer_detail(self, shop_id: str, customer_id: str) -> Dict[str, Any]:
        cust = self.customers.get_by_id(shop_id, customer_id)
        if cust is None:
            raise AppError(
                code="CUSTOMER_NOT_FOUND",
                status_code=404,
                message_en="Customer not found.",
                message_hi="Grahak nahi mila.",
                message_bn="গ্রাহক পাওয়া যায়নি।",
            )
        bal = self.repo.get_customer_balance_paise(shop_id, cust.id)
        entries = self.repo.list_customer_ledger(shop_id, cust.id)
        last_date = entries[-1].created_at.isoformat() if entries else None
        return {
            "id": cust.id,
            "name": cust.name,
            "phone": cust.phone,
            "language_pref": cust.language_pref,
            "balance_paise": bal,
            "status": "pending" if bal > 0 else "paid",
            "last_activity_at": last_date,
        }

    def get_customer_ledger(self, shop_id: str, customer_id: str) -> Dict[str, Any]:
        detail = self.get_customer_detail(shop_id, customer_id)
        entries = self.repo.list_customer_ledger(shop_id, customer_id)
        return {
            "customer": detail,
            "entries": [
                {
                    "id": e.id,
                    "entry_type": e.entry_type,
                    "amount_paise": e.amount_paise,
                    "balance_after_paise": e.balance_after_paise,
                    "transaction_id": e.transaction_id,
                    "note": e.note,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in entries
            ],
        }

    def generate_whatsapp_reminder(self, shop_id: str, shop_name: str, req: WhatsAppReminderRequest) -> Dict[str, Any]:
        detail = self.get_customer_detail(shop_id, req.customer_id)
        bal = detail["balance_paise"]
        rupees_str = f"{paise_to_rupees(bal)}"
        name = detail["name"]
        if req.language in ("hi", "hinglish"):
            msg = f"Namaste {name} ji, {shop_name} par aapka Rs {rupees_str} baki hai. Kripya jaldi jama karein. Dhanyavaad!"
        elif req.language in ("bn", "benglish"):
            msg = f"নমস্কার {name}, {shop_name}-এ আপনার Rs {rupees_str} বাকি আছে। অনুগ্রহ করে শীঘ্রই পরিশোধ করুন। ধন্যবাদ!"
        else:
            msg = f"Hello {name}, your pending balance at {shop_name} is Rs {rupees_str}. Please pay at your convenience. Thank you!"
        phone = "".join(ch for ch in (detail["phone"] or "") if ch.isdigit())
        wa_link = f"https://wa.me/{'91' + phone[-10:] if len(phone) >= 10 else ''}?text={quote(msg)}"
        return {
            "customer_id": req.customer_id,
            "balance_paise": bal,
            "message": msg,
            "wa_link": wa_link,
        }

    @staticmethod
    def serialize_transaction(tx: Transaction) -> Dict[str, Any]:
        return {
            "id": tx.id,
            "type": tx.type,
            "amount_paise": tx.amount_paise,
            "customer_id": tx.customer_id,
            "payment_mode": tx.payment_mode,
            "description": tx.description,
            "source": tx.source,
            "status": tx.status,
            "idempotency_key": tx.idempotency_key,
            "undo_of_id": tx.undo_of_id,
            "undone_at": tx.undone_at.isoformat() if tx.undone_at else None,
            "created_at": tx.created_at.isoformat() if tx.created_at else None,
            "sale_lines": [
                {
                    "id": sl.id,
                    "product_id": sl.product_id,
                    "qty": str(sl.qty),
                    "unit": sl.unit,
                    "selling_price_paise": sl.selling_price_paise,
                    "cost_price_paise": sl.cost_price_paise,
                    "line_total_paise": sl.line_total_paise,
                    "line_cost_paise": sl.line_cost_paise,
                    "line_profit_paise": sl.line_profit_paise,
                }
                for sl in (tx.sale_lines or [])
            ],
        }

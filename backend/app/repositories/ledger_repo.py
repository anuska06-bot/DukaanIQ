from datetime import datetime
from typing import List, Optional

from sqlalchemy import case, desc, func, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Purchase, PurchaseLine, SaleLine, Transaction, UdharLedger


class LedgerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_idempotency_key(self, shop_id: str, key: str) -> Optional[Transaction]:
        return self.db.scalar(
            select(Transaction).where(
                Transaction.shop_id == shop_id,
                Transaction.idempotency_key == key,
            )
        )

    def get_transaction(self, shop_id: str, tx_id: str) -> Optional[Transaction]:
        stmt = (
            select(Transaction)
            .options(joinedload(Transaction.sale_lines))
            .where(Transaction.shop_id == shop_id, Transaction.id == tx_id)
        )
        return self.db.scalar(stmt)

    def get_latest_completed_transaction(self, shop_id: str) -> Optional[Transaction]:
        stmt = (
            select(Transaction)
            .options(joinedload(Transaction.sale_lines))
            .where(
                Transaction.shop_id == shop_id,
                Transaction.status == "COMPLETED",
                Transaction.undo_of_id.is_(None),
            )
            .order_by(desc(Transaction.created_at))
            .limit(1)
        )
        return self.db.scalar(stmt)

    def list_transactions(
        self,
        shop_id: str,
        start_dt: Optional[datetime] = None,
        tx_type: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[List[Transaction], int]:
        stmt = select(Transaction).where(Transaction.shop_id == shop_id)
        count_stmt = select(func.count(Transaction.id)).where(Transaction.shop_id == shop_id)
        if start_dt is not None:
            stmt = stmt.where(Transaction.created_at >= start_dt)
            count_stmt = count_stmt.where(Transaction.created_at >= start_dt)
        if tx_type:
            stmt = stmt.where(Transaction.type == tx_type)
            count_stmt = count_stmt.where(Transaction.type == tx_type)

        total = int(self.db.scalar(count_stmt) or 0)
        stmt = (
            stmt.options(joinedload(Transaction.sale_lines))
            .order_by(desc(Transaction.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list(self.db.scalars(stmt).unique().all())
        return rows, total

    def list_completed_since(self, shop_id: str, start_dt: datetime) -> List[Transaction]:
        stmt = (
            select(Transaction)
            .options(joinedload(Transaction.sale_lines))
            .where(
                Transaction.shop_id == shop_id,
                Transaction.status == "COMPLETED",
                Transaction.created_at >= start_dt,
            )
            .order_by(desc(Transaction.created_at))
        )
        return list(self.db.scalars(stmt).unique().all())

    def get_customer_balance_paise(self, shop_id: str, customer_id: str) -> int:
        # Balance = sum(GIVEN) - sum(REPAYMENT) - sum(ADVANCE)
        expr = func.coalesce(
            func.sum(
                case(
                    (UdharLedger.entry_type == "GIVEN", UdharLedger.amount_paise),
                    (UdharLedger.entry_type.in_(["REPAYMENT", "ADVANCE"]), -UdharLedger.amount_paise),
                    else_=0,
                )
            ),
            0,
        )
        val = self.db.scalar(
            select(expr).where(
                UdharLedger.shop_id == shop_id,
                UdharLedger.customer_id == customer_id,
            )
        )
        return int(val or 0)

    def list_customer_ledger(self, shop_id: str, customer_id: str) -> List[UdharLedger]:
        stmt = (
            select(UdharLedger)
            .where(UdharLedger.shop_id == shop_id, UdharLedger.customer_id == customer_id)
            .order_by(UdharLedger.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_total_pending_udhar_paise(self, shop_id: str) -> int:
        expr = func.coalesce(
            func.sum(
                case(
                    (UdharLedger.entry_type == "GIVEN", UdharLedger.amount_paise),
                    (UdharLedger.entry_type.in_(["REPAYMENT", "ADVANCE"]), -UdharLedger.amount_paise),
                    else_=0,
                )
            ),
            0,
        )
        rows = self.db.execute(
            select(UdharLedger.customer_id, expr.label("bal"))
            .where(UdharLedger.shop_id == shop_id)
            .group_by(UdharLedger.customer_id)
        ).all()
        return sum(max(0, int(r.bal or 0)) for r in rows)

    def list_sale_lines_since(self, shop_id: str, start_dt: datetime) -> List[SaleLine]:
        stmt = (
            select(SaleLine)
            .join(Transaction, SaleLine.transaction_id == Transaction.id)
            .where(
                SaleLine.shop_id == shop_id,
                Transaction.status == "COMPLETED",
                Transaction.created_at >= start_dt,
            )
        )
        return list(self.db.scalars(stmt).all())


class PurchaseRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, shop_id: str, purchase_id: str) -> Optional[Purchase]:
        stmt = (
            select(Purchase)
            .options(joinedload(Purchase.lines))
            .where(Purchase.shop_id == shop_id, Purchase.id == purchase_id)
        )
        return self.db.scalar(stmt)

    def create(self, purchase: Purchase) -> Purchase:
        self.db.add(purchase)
        self.db.flush()
        return purchase

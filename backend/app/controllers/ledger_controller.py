from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_idempotency_key, get_request_id
from app.db.session import get_db
from app.repositories.shop_repo import AuditRepository
from app.schemas.common import ok_response
from app.schemas.domain import (
    QuickSaleRequest,
    SaleCreateRequest,
    UdharCreateRequest,
    UdharRepaymentRequest,
    WhatsAppReminderRequest,
)
from app.services.ledger_service import LedgerService
from app.services.voice_service import VoiceService


class LedgerController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Dashboard, Ledger, Sales & Udhar"])
        self.router.add_api_route("/dashboard/summary", self.dashboard_summary, methods=["GET"], summary="Get live dashboard summary KPIs, restock list, and profit vs loss")
        self.router.add_api_route("/dashboard/restock", self.dashboard_restock, methods=["GET"], summary="Get items to restock sorted by days left")
        self.router.add_api_route("/ledger/kpis", self.ledger_kpis, methods=["GET"], summary="Get Hisab-Kitab KPIs for today, week, or month")
        self.router.add_api_route("/transactions", self.list_transactions, methods=["GET"], summary="List paginated transactions")
        self.router.add_api_route("/transactions/{tx_id}", self.get_transaction, methods=["GET"], summary="Get transaction details with sale lines")
        self.router.add_api_route("/sales", self.create_sale, methods=["POST"], summary="Record a direct sale")
        self.router.add_api_route("/sales/quick", self.quick_sale, methods=["POST"], summary="Parse quick sale text into a pending confirmation card")
        self.router.add_api_route("/customers/{customer_id}", self.customer_detail, methods=["GET"], summary="Get customer balance and status")
        self.router.add_api_route("/customers/{customer_id}/ledger", self.customer_ledger, methods=["GET"], summary="Get customer udhar timeline with running balance")
        self.router.add_api_route("/udhar", self.create_udhar, methods=["POST"], summary="Record udhar given to a customer")
        self.router.add_api_route("/udhar/repayments", self.create_repayment, methods=["POST"], summary="Record udhar repayment from a customer")
        self.router.add_api_route("/khata/summary", self.khata_summary, methods=["GET"], summary="Get overall Khata summary")
        self.router.add_api_route("/khata/search", self.khata_search, methods=["GET"], summary="Fuzzy search customers for Khata")
        self.router.add_api_route("/reminders/whatsapp", self.whatsapp_reminder, methods=["POST"], summary="Generate prefilled WhatsApp payment reminder link")
        self.router.add_api_route("/undo/last", self.undo_last, methods=["POST"], summary="Undo the latest transaction within the undo window")
        self.router.add_api_route("/transactions/{tx_id}/undo", self.undo_transaction, methods=["POST"], summary="Undo a specific same-day transaction")
        self.router.add_api_route("/audit", self.list_audit, methods=["GET"], summary="List recent immutable audit log entries")

    def dashboard_summary(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_dashboard_summary(ctx.shop.id), request_id)

    def dashboard_restock(self, limit: int = Query(default=4, ge=1, le=50), ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_restock_items(ctx.shop.id, limit=limit), request_id)

    def ledger_kpis(self, range: str = Query(default="today", pattern="^(today|week|month)$"), ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_ledger_kpis(ctx.shop.id, range_name=range), request_id)

    def list_transactions(
        self,
        range: Optional[str] = Query(default=None, pattern="^(today|week|month)$"),
        type: Optional[str] = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(LedgerService(db).list_transactions(ctx.shop.id, range_name=range, tx_type=type, page=page, page_size=page_size), request_id)

    def get_transaction(self, tx_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_transaction(ctx.shop.id, tx_id), request_id)

    def create_sale(
        self,
        body: SaleCreateRequest,
        idem: Optional[str] = Depends(get_idempotency_key),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data, warnings = LedgerService(db).record_sale(ctx.shop.id, ctx.user.id, body, idempotency_key=idem)
        return ok_response(data, request_id, warnings=warnings)

    def quick_sale(self, body: QuickSaleRequest, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = VoiceService(db).interpret(ctx.shop.id, ctx.user.id, body.text, language=body.language, source="typed")
        return ok_response(data, request_id)

    def customer_detail(self, customer_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_customer_detail(ctx.shop.id, customer_id), request_id)

    def customer_ledger(self, customer_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_customer_ledger(ctx.shop.id, customer_id), request_id)

    def create_udhar(
        self,
        body: UdharCreateRequest,
        idem: Optional[str] = Depends(get_idempotency_key),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data, warnings = LedgerService(db).record_udhar(ctx.shop.id, ctx.user.id, body, idempotency_key=idem)
        return ok_response(data, request_id, warnings=warnings)

    def create_repayment(
        self,
        body: UdharRepaymentRequest,
        idem: Optional[str] = Depends(get_idempotency_key),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data, warnings = LedgerService(db).record_repayment(ctx.shop.id, ctx.user.id, body, idempotency_key=idem)
        return ok_response(data, request_id, warnings=warnings)

    def khata_summary(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).get_khata_summary(ctx.shop.id), request_id)

    def khata_search(self, q: str = Query(default=""), ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).search_khata(ctx.shop.id, q), request_id)

    def whatsapp_reminder(self, body: WhatsAppReminderRequest, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).generate_whatsapp_reminder(ctx.shop.id, ctx.shop.name, body), request_id)

    def undo_last(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).undo_last(ctx.shop.id, ctx.user.id), request_id)

    def undo_transaction(self, tx_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(LedgerService(db).undo_transaction(ctx.shop.id, ctx.user.id, tx_id), request_id)

    def list_audit(self, limit: int = Query(default=50, ge=1, le=200), ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        rows = AuditRepository(db).list_recent(ctx.shop.id, limit=limit)
        data = [
            {
                "id": r.id,
                "user_id": r.user_id,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "before_json": r.before_json,
                "after_json": r.after_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
        return ok_response(data, request_id)


router = LedgerController().router

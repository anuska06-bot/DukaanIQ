from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_request_id
from app.core.rate_limit import rate_limiter
from app.db.session import get_db
from app.schemas.common import ok_response
from app.schemas.domain import PurchasePatchRequest
from app.services.purchase_service import PurchaseService


class PurchaseController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Smart Bill Scanner & Purchases"])
        self.router.add_api_route("/bills/scan", self.scan_bill, methods=["POST"], summary="Upload a wholesale bill image/PDF and create a DRAFT purchase via AI OCR")
        self.router.add_api_route("/bills/generate-ai", self.generate_ai_bill, methods=["POST"], summary="Generate a sample wholesale bill PNG and scan it through live AI OCR")
        self.router.add_api_route("/purchases/{purchase_id}", self.get_purchase, methods=["GET"], summary="Get purchase details and line items")
        self.router.add_api_route("/purchases/{purchase_id}", self.patch_purchase, methods=["PATCH"], summary="Edit DRAFT purchase lines and totals")
        self.router.add_api_route("/purchases/{purchase_id}/confirm", self.confirm_purchase, methods=["POST"], summary="Confirm purchase, update stock & cost prices, and record expense")
        self.router.add_api_route("/purchases/{purchase_id}/undo", self.undo_purchase, methods=["POST"], summary="Undo a confirmed purchase")

    async def scan_bill(
        self,
        file: UploadFile = File(...),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        rate_limiter.check("bill_upload", ctx.shop.id, max_requests=10, window_seconds=3600)
        file_bytes = await file.read()
        data = PurchaseService(db).scan_bill(ctx.shop.id, ctx.user.id, file_bytes)
        return ok_response(data, request_id)

    def generate_ai_bill(
        self,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = PurchaseService(db).generate_and_scan_ai_demo_bill(ctx.shop.id, ctx.user.id)
        return ok_response(data, request_id)

    def get_purchase(
        self,
        purchase_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(PurchaseService(db).get_purchase(ctx.shop.id, purchase_id), request_id)

    def patch_purchase(
        self,
        purchase_id: str,
        body: PurchasePatchRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(PurchaseService(db).patch_purchase(ctx.shop.id, ctx.user.id, purchase_id, body), request_id)

    def confirm_purchase(
        self,
        purchase_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(PurchaseService(db).confirm_purchase(ctx.shop.id, ctx.user.id, purchase_id), request_id)

    def undo_purchase(
        self,
        purchase_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(PurchaseService(db).undo_purchase(ctx.shop.id, ctx.user.id, purchase_id), request_id)


router = PurchaseController().router

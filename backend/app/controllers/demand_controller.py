from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_request_id
from app.core.errors import AppError
from app.db.models import RestockRequest
from app.db.session import get_db
from app.schemas.common import ok_response
from app.schemas.domain import (
    BatchRescueApproveRequest,
    DealerRestockCreate,
    DealerRestockPatch,
    MissedDemandCreate,
    MissedDemandResolveRequest,
    OfferCompareRequest,
    ProductBatchCreate,
    SellerCreate,
    SupplierOfferCreate,
)
from app.services.demand_service import DemandService
from app.services.expiry_service import ExpiryRescueService
from app.services.supplier_service import SupplierDiscoveryService


class DemandController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Sellers, Missed Demand & Dealer Requests"])
        self.router.add_api_route("/sellers", self.list_sellers, methods=["GET"], summary="List shop's wholesale sellers with brands and product categories")
        self.router.add_api_route("/sellers", self.create_seller, methods=["POST"], summary="Add a wholesale seller with brands and product categories")
        self.router.add_api_route("/missed-demands", self.list_missed_demands, methods=["GET"], summary="List timestamped out-of-stock requests and aggregated stock recommendations")
        self.router.add_api_route("/missed-demands", self.log_missed_demand, methods=["POST"], summary="Log a customer request for an out-of-stock product with timestamp")
        self.router.add_api_route("/missed-demands/{demand_id}/resolve", self.resolve_missed_demand, methods=["POST"], summary="Mark a missed demand product as STOCKED or DISMISSED")
        self.router.add_api_route("/dealer/requests", self.list_dealer_requests, methods=["GET"], summary="List B2B restock requests")
        self.router.add_api_route("/dealer/requests", self.create_dealer_request, methods=["POST"], summary="Submit a 1-tap restock request to dealer")
        self.router.add_api_route("/dealer/requests/{req_id}", self.update_dealer_request, methods=["PATCH"], summary="Accept or reject a restock request")
        # Expiry Alert & Expiry Rescue
        self.router.add_api_route("/expiry/dashboard", self.expiry_dashboard, methods=["GET"], summary="Get Expiry Rescue dashboard, batches, notifications, and suggestions")
        self.router.add_api_route("/expiry/batches", self.add_expiry_batch, methods=["POST"], summary="Add a product batch with expiry date")
        self.router.add_api_route("/expiry/scan-product", self.scan_product_label, methods=["POST"], summary="OCR product barcode, batch number, MRP, and expiry date from camera photo")
        self.router.add_api_route("/expiry/barcode-lookup", self.lookup_barcode, methods=["GET"], summary="Look up previously stored product & expiry batch defaults by barcode")
        self.router.add_api_route("/expiry/batches/{batch_id}/approve-rescue", self.approve_rescue, methods=["POST"], summary="Shopkeeper approves an Expiry Rescue discount or bundle offer")
        self.router.add_api_route("/expiry/notifications/{notif_id}/read", self.mark_notif_read, methods=["POST"], summary="Mark expiry notification as read")
        # Nearby Suppliers & Offer Comparison
        self.router.add_api_route("/suppliers/nearby", self.nearby_suppliers, methods=["GET"], summary="Search nearby suppliers via geolocation or area/city/PIN")
        self.router.add_api_route("/suppliers/offers", self.create_offer, methods=["POST"], summary="Add a supplier bulk/price offer")
        self.router.add_api_route("/suppliers/offers/compare", self.compare_offers, methods=["POST"], summary="Compare supplier offers fairly with delivery, discount & min qty")
        self.router.add_api_route("/demo/seed-rescue-and-suppliers", self.seed_demo_scenario, methods=["POST"], summary="Seed clearly labelled hackathon demo data for Expiry Rescue & Suppliers")

    def list_sellers(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(DemandService(db).list_sellers(ctx.shop.id), request_id)

    def create_seller(self, body: SellerCreate, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(SupplierDiscoveryService(db).create_supplier(ctx.shop.id, ctx.user.id, body), request_id)

    def expiry_dashboard(self, days: int = Query(default=30, ge=1, le=180), ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(ExpiryRescueService(db).get_expiry_dashboard(ctx.shop.id, days=days), request_id)

    def add_expiry_batch(self, body: ProductBatchCreate, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(ExpiryRescueService(db).add_batch(ctx.shop.id, ctx.user.id, body), request_id)

    async def scan_product_label(
        self,
        file: UploadFile = File(...),
        barcode_hint: Optional[str] = Form(default=None),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        file_bytes = await file.read()
        data = ExpiryRescueService(db).scan_product_label(ctx.shop.id, file_bytes, barcode_hint=barcode_hint)
        return ok_response(data, request_id)

    def lookup_barcode(
        self,
        barcode: str = Query(..., min_length=2, max_length=64),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(ExpiryRescueService(db).lookup_barcode(ctx.shop.id, barcode), request_id)

    def approve_rescue(self, batch_id: str, body: BatchRescueApproveRequest, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(ExpiryRescueService(db).approve_rescue_offer(ctx.shop.id, ctx.user.id, batch_id, body), request_id)

    def mark_notif_read(self, notif_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(ExpiryRescueService(db).mark_notification_read(ctx.shop.id, notif_id), request_id)

    def nearby_suppliers(
        self,
        q: Optional[str] = Query(default=None),
        category: Optional[str] = Query(default=None),
        area: Optional[str] = Query(default=None),
        city: Optional[str] = Query(default=None),
        pin_code: Optional[str] = Query(default=None),
        lat: Optional[float] = Query(default=None),
        lng: Optional[float] = Query(default=None),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(
            SupplierDiscoveryService(db).search_nearby(ctx.shop.id, query=q, category=category, area=area, city=city, pin_code=pin_code, lat=lat, lng=lng),
            request_id,
        )

    def create_offer(self, body: SupplierOfferCreate, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(SupplierDiscoveryService(db).create_offer(ctx.shop.id, ctx.user.id, body), request_id)

    def compare_offers(self, body: OfferCompareRequest, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(SupplierDiscoveryService(db).compare_offers(ctx.shop.id, body), request_id)

    def seed_demo_scenario(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        SupplierDiscoveryService(db).seed_demo_hackathon_scenario(ctx.shop.id)
        return ok_response(ExpiryRescueService(db).get_expiry_dashboard(ctx.shop.id), request_id)

    def list_missed_demands(
        self,
        status: Optional[str] = Query(default="OPEN"),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(DemandService(db).list_missed_demands(ctx.shop.id, status=status), request_id)

    def log_missed_demand(
        self,
        body: MissedDemandCreate,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(DemandService(db).log_missed_demand(ctx.shop.id, ctx.user.id, body), request_id)

    def resolve_missed_demand(
        self,
        demand_id: str,
        body: MissedDemandResolveRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(DemandService(db).resolve_missed_demand(ctx.shop.id, ctx.user.id, demand_id, body), request_id)

    def list_dealer_requests(
        self,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        stmt = select(RestockRequest).order_by(desc(RestockRequest.created_at))
        if ctx.shop.account_role != "dealer":
            stmt = stmt.where(RestockRequest.shop_id == ctx.shop.id)
        rows = list(db.scalars(stmt).all())
        return ok_response([self._serialize_req(r) for r in rows], request_id)

    def create_dealer_request(
        self,
        body: DealerRestockCreate,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        row = RestockRequest(
            shop_id=ctx.shop.id,
            req_code=body.id or f"REQ-{str(ctx.shop.id)[:4].upper()}",
            shop_name=body.shop or ctx.shop.name,
            phone=body.phone or ctx.shop.mobile,
            address=body.address or ctx.shop.city or ctx.shop.address or "Local Market",
            items=body.items,
            amount=body.amount,
            terms=body.terms,
            status=body.status,
        )
        db.add(row)
        db.commit()
        return ok_response(self._serialize_req(row), request_id)

    def update_dealer_request(
        self,
        req_id: str,
        body: DealerRestockPatch,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        row = db.scalar(select(RestockRequest).where((RestockRequest.id == req_id) | (RestockRequest.req_code == req_id)))
        if row is None:
            raise AppError(code="REQUEST_NOT_FOUND", status_code=404, message_en="Restock request not found.")
        row.status = body.status
        if body.eta is not None:
            row.eta = body.eta
        db.commit()
        return ok_response(self._serialize_req(row), request_id)

    @staticmethod
    def _serialize_req(r: RestockRequest) -> dict:
        return {
            "id": r.req_code or r.id,
            "db_id": r.id,
            "shop": r.shop_name,
            "phone": r.phone,
            "address": r.address,
            "items": r.items,
            "amount": r.amount,
            "terms": r.terms,
            "status": r.status,
            "eta": r.eta,
            "time": "Just now",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }


router = DemandController().router

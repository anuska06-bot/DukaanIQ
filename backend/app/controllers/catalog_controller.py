from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_idempotency_key, get_request_id
from app.db.session import get_db
from app.schemas.common import ok_response
from app.schemas.domain import ClearanceApplyRequest, CustomerCreate, ProductCreate, ProductUpdate, StockAdjustRequest
from app.services.catalog_service import CatalogService


class CatalogController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Products & Customers"])
        self.router.add_api_route("/products", self.list_products, methods=["GET"], summary="List active products with optional search/category/low_stock")
        self.router.add_api_route("/products", self.create_product, methods=["POST"], summary="Create a new product with 5-language names")
        self.router.add_api_route("/products/{product_id}", self.update_product, methods=["PATCH"], summary="Update product details")
        self.router.add_api_route("/products/{product_id}", self.delete_product, methods=["DELETE"], summary="Soft-delete product (blocked if stock > 0)")
        self.router.add_api_route("/products/{product_id}/stock", self.adjust_stock, methods=["POST"], summary="Adjust product stock")
        self.router.add_api_route("/products/{product_id}/clearance", self.apply_clearance, methods=["POST"], summary="Apply near-expiry clearance discount or BOGO promo")
        self.router.add_api_route("/inventory/clearance", self.list_clearance, methods=["GET"], summary="List near-expiry products with BOGO/discount suggestions")
        self.router.add_api_route("/inventory/prestock", self.prestock_ready, methods=["GET"], summary="Get Blinkit-style pre-stock ready list (low stock + missed demand)")
        self.router.add_api_route("/products/{product_id}/history", self.product_history, methods=["GET"], summary="Get stock movement history for a product")
        self.router.add_api_route("/customers", self.list_customers, methods=["GET"], summary="List active customers")
        self.router.add_api_route("/customers", self.create_customer, methods=["POST"], summary="Create a new customer")

    def list_products(
        self,
        search: Optional[str] = Query(default=None),
        category: Optional[str] = Query(default=None),
        low_stock: bool = Query(default=False),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).list_products(ctx.shop.id, search=search, category=category, low_stock=low_stock)
        return ok_response(data, request_id)

    def create_product(
        self,
        body: ProductCreate,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).create_product(ctx.shop.id, ctx.user.id, body)
        return ok_response(data, request_id)

    def update_product(
        self,
        product_id: str,
        body: ProductUpdate,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).update_product(ctx.shop.id, ctx.user.id, product_id, body)
        return ok_response(data, request_id)

    def delete_product(
        self,
        product_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).soft_delete_product(ctx.shop.id, ctx.user.id, product_id)
        return ok_response(data, request_id)

    def adjust_stock(
        self,
        product_id: str,
        body: StockAdjustRequest,
        _idem: Optional[str] = Depends(get_idempotency_key),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).adjust_stock(ctx.shop.id, ctx.user.id, product_id, body)
        return ok_response(data, request_id)

    def apply_clearance(
        self,
        product_id: str,
        body: ClearanceApplyRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).apply_clearance(ctx.shop.id, ctx.user.id, product_id, body)
        return ok_response(data, request_id)

    def list_clearance(
        self,
        days: int = Query(default=7, ge=1, le=90),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(CatalogService(db).list_near_expiry_clearance(ctx.shop.id, days=days), request_id)

    def prestock_ready(
        self,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(CatalogService(db).get_prestock_ready_list(ctx.shop.id), request_id)

    def product_history(
        self,
        product_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).get_product_history(ctx.shop.id, product_id)
        return ok_response(data, request_id)

    def list_customers(
        self,
        search: Optional[str] = Query(default=None),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).list_customers(ctx.shop.id, search=search)
        return ok_response(data, request_id)

    def create_customer(
        self,
        body: CustomerCreate,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = CatalogService(db).create_customer(ctx.shop.id, ctx.user.id, body)
        return ok_response(data, request_id)


router = CatalogController().router

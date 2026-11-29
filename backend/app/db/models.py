import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import utcnow
from app.db.session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Shop(TimestampMixin, Base):
    __tablename__ = "shops"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    language_pref: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    shop_type: Mapped[str] = mapped_column(String(80), default="kirana", nullable=False)
    account_role: Mapped[str] = mapped_column(String(20), default="shopkeeper", nullable=False)  # shopkeeper|dealer
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    mobile: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), default="owner", nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class OtpRequest(TimestampMixin, Base):
    __tablename__ = "otp_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    mobile: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)  # login|signup
    payload_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SessionToken(TimestampMixin, Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("shop_id", "name_en", name="uq_products_shop_name_en"),
        Index("ix_products_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    name_bn: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    name_hinglish: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    name_benglish: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    aliases: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="General", nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="piece", nullable=False)
    stock_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0.000"), nullable=False)
    min_threshold: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("5.000"), nullable=False)
    cost_price_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    selling_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    promo_type: Mapped[str] = mapped_column(String(20), default="NONE", nullable=False)  # NONE|PERCENT_OFF|BOGO
    discount_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StockMovement(TimestampMixin, Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_movements_shop_product", "shop_id", "product_id"),
        Index("ix_stock_movements_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    delta_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)  # sale|purchase|undo|adjustment
    ref_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    ref_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("shop_id", "name", name="uq_customers_shop_name"),
        Index("ix_customers_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    language_pref: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Transaction(TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("shop_id", "idempotency_key", name="uq_transactions_shop_idempotency"),
        Index("ix_transactions_shop_created", "shop_id", "created_at"),
        Index("ix_transactions_shop_type_created", "shop_id", "type", "created_at"),
        Index("ix_transactions_shop_customer", "shop_id", "customer_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    customer_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    payment_mode: Mapped[str] = mapped_column(String(20), default="none", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="COMPLETED", nullable=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    undo_of_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True)

    sale_lines: Mapped[List["SaleLine"]] = relationship("SaleLine", back_populates="transaction", cascade="all, delete-orphan")


class SaleLine(TimestampMixin, Base):
    __tablename__ = "sale_lines"
    __table_args__ = (
        Index("ix_sale_lines_shop_product", "shop_id", "product_id"),
        Index("ix_sale_lines_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    selling_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cost_price_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    line_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_cost_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    line_profit_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    transaction: Mapped["Transaction"] = relationship("Transaction", back_populates="sale_lines")


class Purchase(TimestampMixin, Base):
    __tablename__ = "purchases"
    __table_args__ = (
        Index("ix_purchases_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    bill_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    bill_image_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False)
    subtotal_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    gst_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    interest_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    raw_ocr_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    lines: Mapped[List["PurchaseLine"]] = relationship("PurchaseLine", back_populates="purchase", cascade="all, delete-orphan")


class PurchaseLine(TimestampMixin, Base):
    __tablename__ = "purchase_lines"
    __table_args__ = (
        Index("ix_purchase_lines_shop_product", "shop_id", "product_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    purchase_id: Mapped[str] = mapped_column(String(36), ForeignKey("purchases.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    brand_item_text: Mapped[str] = mapped_column(String(255), nullable=False)
    serial_no: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="piece", nullable=False)
    selling_price_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cost_price_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    gst_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    retail_amount_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    revenue_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    interest_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    printed_amount_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    mismatch_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    purchase: Mapped["Purchase"] = relationship("Purchase", back_populates="lines")


class UdharLedger(TimestampMixin, Base):
    __tablename__ = "udhar_ledger"
    __table_args__ = (
        Index("ix_udhar_ledger_shop_customer", "shop_id", "customer_id"),
        Index("ix_udhar_ledger_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(20), nullable=False)  # GIVEN|REPAYMENT|ADVANCE
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    before_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    after_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


class ChatMessage(TimestampMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_messages_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user|assistant
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    intent: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


class ShopSetting(TimestampMixin, Base):
    __tablename__ = "settings"
    __table_args__ = (
        UniqueConstraint("shop_id", "key", name="uq_settings_shop_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(String(255), nullable=False)


class PendingAction(TimestampMixin, Base):
    __tablename__ = "pending_actions"
    __table_args__ = (
        Index("ix_pending_actions_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    intent: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Seller(TimestampMixin, Base):
    __tablename__ = "sellers"
    __table_args__ = (
        UniqueConstraint("shop_id", "name", name="uq_sellers_shop_name"),
        Index("ix_sellers_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    business_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    area: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pin_code: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    brands: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    product_categories: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    delivery_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ProductBatch(TimestampMixin, Base):
    __tablename__ = "product_batches"
    __table_args__ = (
        Index("ix_product_batches_shop_expiry", "shop_id", "expiry_date"),
        Index("ix_product_batches_shop_product", "shop_id", "product_id"),
        Index("ix_product_batches_shop_barcode", "shop_id", "barcode"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="General", nullable=False)
    batch_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    unit: Mapped[str] = mapped_column(String(20), default="packet", nullable=False)
    initial_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    qty_remaining: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    sold_before_expiry_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0.000"), nullable=False)
    purchase_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    selling_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", nullable=False)  # ACTIVE|RESCUED|EXPIRED|DEPLETED
    approved_promo_type: Mapped[str] = mapped_column(String(20), default="NONE", nullable=False)  # NONE|PERCENT_OFF|BUNDLE
    approved_discount_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approved_bundle_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    approved_price_paise: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    approved_below_cost: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rescue_action_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ExpiryNotification(TimestampMixin, Base):
    __tablename__ = "expiry_notifications"
    __table_args__ = (
        UniqueConstraint("shop_id", "batch_id", "stage", name="uq_expiry_notif_shop_batch_stage"),
        Index("ix_expiry_notif_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    batch_id: Mapped[str] = mapped_column(String(36), ForeignKey("product_batches.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)  # 30D|15D|7D|3D|DUE_TODAY|EXPIRED
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    message_hi: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SupplierOffer(TimestampMixin, Base):
    __tablename__ = "supplier_offers"
    __table_args__ = (
        Index("ix_supplier_offers_shop_norm", "shop_id", "normalized_name"),
        Index("ix_supplier_offers_shop_supplier", "shop_id", "supplier_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[str] = mapped_column(String(36), ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False)
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(160), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pack_size: Mapped[str] = mapped_column(String(64), default="1 unit", nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="packet", nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bulk_qty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    discount_amount_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    min_order_qty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    delivery_charge_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    conditions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stock_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MissedDemand(TimestampMixin, Base):
    __tablename__ = "missed_demands"
    __table_args__ = (
        Index("ix_missed_demands_shop_created", "shop_id", "created_at"),
        Index("ix_missed_demands_shop_norm", "shop_id", "normalized_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(160), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    customer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)  # manual|voice|ai_chat
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="OPEN", nullable=False)  # OPEN|STOCKED|DISMISSED


class RestockRequest(TimestampMixin, Base):
    __tablename__ = "restock_requests"
    __table_args__ = (
        Index("ix_restock_requests_shop_created", "shop_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), nullable=False)
    req_code: Mapped[str] = mapped_column(String(32), nullable=False)
    shop_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    items: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[str] = mapped_column(String(64), default="₹0", nullable=False)
    terms: Mapped[str] = mapped_column(String(120), default="COD (Cash/UPI)", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # PENDING|ACCEPTED|REJECTED
    eta: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

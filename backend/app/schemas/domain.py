from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ---- Auth ----
class SignupOtpRequest(BaseModel):
    shop_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    owner_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    mobile: str = Field(min_length=10, max_length=15)
    language: Literal["en", "bn", "hi", "hinglish", "benglish"] = "en"
    shop_type: str = Field(default="kirana", max_length=80)
    shop_category: Optional[str] = Field(default=None, max_length=80)
    role: Literal["shopkeeper", "dealer"] = "shopkeeper"
    dealer_business_name: Optional[str] = Field(default=None, max_length=160)
    dealer_city: Optional[str] = Field(default=None, max_length=120)
    dealer_gstin: Optional[str] = Field(default=None, max_length=32)
    address: Optional[str] = Field(default=None, max_length=500)


class SignupOtpVerify(BaseModel):
    mobile: str = Field(min_length=10, max_length=15)
    otp: str = Field(min_length=4, max_length=10)
    role: Optional[Literal["shopkeeper", "dealer"]] = None


class LoginOtpRequest(BaseModel):
    mobile: str = Field(min_length=10, max_length=15)
    role: Optional[Literal["shopkeeper", "dealer"]] = None


class LoginOtpVerify(BaseModel):
    mobile: str = Field(min_length=10, max_length=15)
    otp: str = Field(min_length=4, max_length=10)
    role: Optional[Literal["shopkeeper", "dealer"]] = None


# ---- Shop & Settings ----
class ShopUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    address: Optional[str] = Field(default=None, max_length=500)
    shop_type: Optional[str] = Field(default=None, max_length=80)


class SettingsUpdate(BaseModel):
    language: Optional[Literal["en", "bn", "hi", "hinglish", "benglish"]] = None
    sound_on: Optional[bool] = None
    undo_window_seconds: Optional[int] = Field(default=None, ge=3, le=120)


# ---- Products ----
ValidUnit = Literal["kg", "g", "l", "ml", "packet", "piece", "box", "bottle", "carton"]


class ProductCreate(BaseModel):
    name_en: str = Field(min_length=1, max_length=160)
    name_hi: Optional[str] = None
    name_bn: Optional[str] = None
    name_hinglish: Optional[str] = None
    name_benglish: Optional[str] = None
    aliases: List[str] = Field(default_factory=list)
    category: str = "General"
    unit: ValidUnit = "piece"
    stock_qty: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    min_threshold: Decimal = Field(default=Decimal("5"), ge=Decimal("0"))
    cost_price_paise: Optional[int] = Field(default=None, ge=0)
    selling_price_paise: int = Field(gt=0)
    expiry_date: Optional[date] = None
    promo_type: Literal["NONE", "PERCENT_OFF", "BOGO"] = "NONE"
    discount_percent: int = Field(default=0, ge=0, le=90)


class ProductUpdate(BaseModel):
    name_en: Optional[str] = Field(default=None, min_length=1, max_length=160)
    name_hi: Optional[str] = None
    name_bn: Optional[str] = None
    name_hinglish: Optional[str] = None
    name_benglish: Optional[str] = None
    aliases: Optional[List[str]] = None
    category: Optional[str] = None
    unit: Optional[ValidUnit] = None
    min_threshold: Optional[Decimal] = Field(default=None, ge=0)
    cost_price_paise: Optional[int] = Field(default=None, ge=0)
    selling_price_paise: Optional[int] = Field(default=None, gt=0)
    expiry_date: Optional[date] = None
    promo_type: Optional[Literal["NONE", "PERCENT_OFF", "BOGO"]] = None
    discount_percent: Optional[int] = Field(default=None, ge=0, le=90)


class ClearanceApplyRequest(BaseModel):
    promo_type: Literal["NONE", "PERCENT_OFF", "BOGO"] = "PERCENT_OFF"
    discount_percent: int = Field(default=25, ge=0, le=90)


class StockAdjustRequest(BaseModel):
    qty: Decimal
    reason: Literal["adjustment", "purchase"] = "adjustment"
    allow_negative: bool = False
    note: Optional[str] = None


# ---- Sales ----
class SaleItemInput(BaseModel):
    product_id: str
    qty: Decimal = Field(gt=Decimal("0"))


class SaleCreateRequest(BaseModel):
    items: List[SaleItemInput] = Field(min_length=1)
    payment_mode: Literal["cash", "upi", "udhar"] = "cash"
    customer_id: Optional[str] = None
    allow_large: bool = False
    description: Optional[str] = None


class QuickSaleRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "auto"


# ---- Customers & Udhar ----
class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=20)
    language_pref: Optional[Literal["en", "bn", "hi", "hinglish", "benglish"]] = None


class UdharCreateRequest(BaseModel):
    customer_id: str
    items: Optional[List[SaleItemInput]] = None
    amount_paise: int = Field(gt=0)
    note: Optional[str] = None
    allow_large: bool = False


class UdharRepaymentRequest(BaseModel):
    customer_id: str
    amount_paise: int = Field(gt=0)
    payment_mode: Literal["cash", "upi"] = "cash"
    confirm_advance: bool = False
    allow_large: bool = False
    note: Optional[str] = None


class WhatsAppReminderRequest(BaseModel):
    customer_id: str
    language: Literal["en", "hi", "bn", "hinglish", "benglish"] = "hi"


# ---- Purchases / Bill Scanner ----
class PurchaseLinePatch(BaseModel):
    id: Optional[str] = None
    product_id: Optional[str] = None
    brand_item_text: Optional[str] = None
    qty: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    unit: Optional[ValidUnit] = None
    selling_price_paise: Optional[int] = Field(default=None, ge=0)
    cost_price_paise: Optional[int] = Field(default=None, ge=0)
    gst_percent: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    interest_paise: Optional[int] = Field(default=None, ge=0)


class PurchasePatchRequest(BaseModel):
    supplier_name: Optional[str] = None
    bill_date: Optional[str] = None
    gst_paise: Optional[int] = Field(default=None, ge=0)
    interest_paise: Optional[int] = Field(default=None, ge=0)
    lines: Optional[List[PurchaseLinePatch]] = None


# ---- Voice & AI ----
class VoiceInterpretRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    language: str = "auto"
    source: Literal["voice", "typed", "ai_chat"] = "voice"


class PendingActionChooseRequest(BaseModel):
    candidate_id: str
    target: Literal["customer", "product"] = "customer"


class PendingActionConfirmRequest(BaseModel):
    confirm_advance: bool = False
    allow_large: bool = False
    customer_id: Optional[str] = None


class AiChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    language: Optional[str] = None
    language_hint: Optional[str] = None
    mode: str = "auto"
    source: str = "typed"
    reply_mode: str = "text"


class DealerRestockCreate(BaseModel):
    id: Optional[str] = None
    shop: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    items: str = Field(min_length=1, max_length=500)
    amount: str = "₹0"
    terms: str = "Voice / 1-Tap Reorder"
    status: Literal["PENDING", "ACCEPTED", "REJECTED"] = "PENDING"


class DealerRestockPatch(BaseModel):
    status: Literal["PENDING", "ACCEPTED", "REJECTED"]
    eta: Optional[str] = None


# ---- Sellers & Missed Demand ----
class SellerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    business_name: Optional[str] = Field(default=None, max_length=180)
    phone: Optional[str] = Field(default=None, max_length=20)
    address: Optional[str] = Field(default=None, max_length=500)
    area: Optional[str] = Field(default=None, max_length=120)
    city: Optional[str] = Field(default=None, max_length=100)
    pin_code: Optional[str] = Field(default=None, max_length=12)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    brands: List[str] = Field(default_factory=list)
    product_categories: List[str] = Field(default_factory=list)
    delivery_available: bool = True
    is_verified: bool = False
    is_demo: bool = False


class ProductBatchCreate(BaseModel):
    product_id: Optional[str] = None
    barcode: Optional[str] = Field(default=None, max_length=64)
    product_name: str = Field(min_length=1, max_length=160)
    category: str = Field(default="General", max_length=80)
    batch_number: Optional[str] = Field(default=None, max_length=64)
    unit: ValidUnit = "packet"
    qty: Decimal = Field(gt=Decimal("0"))
    purchase_date: Optional[date] = None
    expiry_date: date
    purchase_price_paise: int = Field(ge=0)
    selling_price_paise: int = Field(gt=0)
    supplier_name: Optional[str] = Field(default=None, max_length=160)


class BatchRescueApproveRequest(BaseModel):
    promo_type: Literal["PERCENT_OFF", "BUNDLE", "EXCHANGE_CHECK", "NONE"] = "PERCENT_OFF"
    discount_percent: int = Field(default=15, ge=0, le=90)
    bundle_qty: Optional[int] = Field(default=None, ge=2, le=20)
    bundle_price_paise: Optional[int] = Field(default=None, gt=0)
    confirm_below_cost: bool = False
    note: Optional[str] = Field(default=None, max_length=300)


class SupplierOfferCreate(BaseModel):
    supplier_id: str
    product_name: str = Field(min_length=1, max_length=160)
    brand: Optional[str] = Field(default=None, max_length=100)
    pack_size: str = Field(default="1 unit", max_length=64)
    unit: ValidUnit = "packet"
    unit_price_paise: int = Field(gt=0)
    bulk_qty: int = Field(default=1, ge=1)
    discount_amount_paise: int = Field(default=0, ge=0)
    discount_percent: int = Field(default=0, ge=0, le=90)
    min_order_qty: int = Field(default=1, ge=1)
    delivery_charge_paise: int = Field(default=0, ge=0)
    valid_until: Optional[date] = None
    conditions: Optional[str] = Field(default=None, max_length=500)
    stock_available: bool = True
    is_demo: bool = False


class OfferCompareRequest(BaseModel):
    product: str = Field(min_length=1, max_length=160)
    quantity: int = Field(default=10, ge=1, le=100000)
    max_budget_paise: Optional[int] = Field(default=None, gt=0)
    brand: Optional[str] = None
    pack_size: Optional[str] = None


class MissedDemandCreate(BaseModel):
    product_name: str = Field(min_length=1, max_length=160)
    brand: Optional[str] = Field(default=None, max_length=100)
    category: Optional[str] = Field(default=None, max_length=80)
    customer_name: Optional[str] = Field(default=None, max_length=120)
    source: Literal["manual", "voice", "ai_chat"] = "manual"
    requested_at: Optional[datetime] = None


class MissedDemandResolveRequest(BaseModel):
    status: Literal["STOCKED", "DISMISSED"] = "STOCKED"

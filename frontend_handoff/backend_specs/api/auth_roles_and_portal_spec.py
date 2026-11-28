# DukaanIQ — Role-Based Authentication & Access Control Specification
# Source: Stitch Project 8548083111258814323 (screen cfc65d785333449e8196c80ec8b99dd6)
# Target Backend Files: api/models/auth_roles.py & api/routes/auth_portal.py

import enum, uuid, hashlib, secrets
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, validator
from fastapi import APIRouter, HTTPException, Depends, Header, status

router = APIRouter(prefix="/api/v1/auth", tags=["Role Authentication & Portals"])


class UserRole(str, enum.Enum):
    SHOPKEEPER = "shopkeeper"
    DEALER = "dealer"
    ADMIN = "admin"


class AccountStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    SUSPENDED = "SUSPENDED"


class UserRecord(BaseModel):
    id: str
    mobile: str
    role: UserRole
    status: AccountStatus = AccountStatus.ACTIVE
    full_name: str
    language_pref: str = "hi"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_login: Optional[datetime] = None


class ShopProfile(BaseModel):
    id: str
    user_id: str
    shop_name: str
    category: str
    address: Optional[str] = None
    gstin: Optional[str] = None


class DealerProfile(BaseModel):
    id: str
    user_id: str
    business_name: str
    gstin: Optional[str] = None
    city: str
    territories_served: Optional[str] = None
    approval_notes: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None


class AdminInviteRecord(BaseModel):
    id: str
    code_hash: str
    created_by: str
    used_by: Optional[str] = None
    expires_at: datetime
    used_at: Optional[datetime] = None


class AuditLogEntry(BaseModel):
    id: str
    actor_id: str
    actor_role: str
    action: str
    target_entity: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    details: Dict[str, Any] = {}


class SignupOtpRequest(BaseModel):
    role: UserRole
    mobile: str
    full_name: str
    language: str = "hi"
    shop_name: Optional[str] = None
    shop_category: Optional[str] = None
    shop_address: Optional[str] = None
    dealer_business_name: Optional[str] = None
    dealer_gstin: Optional[str] = None
    dealer_city: Optional[str] = None
    dealer_territory: Optional[str] = None
    admin_invite_code: Optional[str] = None

    @validator("mobile")
    def validate_indian_mobile(cls, v):
        clean = v.strip().replace(" ", "").replace("-", "")
        if clean.startswith("+91"):
            clean = clean[3:]
        if not clean.isdigit() or len(clean) != 10 or clean[0] not in "6789":
            raise ValueError("Must be a valid 10-digit Indian phone number starting with 6-9")
        return clean


class SignupOtpVerify(BaseModel):
    mobile: str
    otp: str
    role: UserRole
    full_name: Optional[str] = None
    language: Optional[str] = "hi"
    shop_name: Optional[str] = None
    shop_category: Optional[str] = None
    dealer_business_name: Optional[str] = None
    dealer_city: Optional[str] = None
    dealer_gstin: Optional[str] = None
    invite_code: Optional[str] = None


class LoginOtpRequest(BaseModel):
    role: UserRole
    mobile: str


class LoginOtpVerify(BaseModel):
    mobile: str
    otp: str
    role: UserRole


@router.post("/signup/otp/request")
async def request_signup_otp(req: SignupOtpRequest):
    if req.role == UserRole.ADMIN:
        if not req.admin_invite_code or not req.admin_invite_code.startswith("ADM-"):
            raise HTTPException(
                status_code=400,
                detail="Admin registration requires a valid single-use Admin Invite Code.",
            )
    return {
        "status": "success",
        "message": f"OTP sent to +91 {req.mobile}. Demo OTP: 123456",
        "role": req.role,
    }


@router.post("/login/otp/request")
async def request_login_otp(req: LoginOtpRequest):
    registered_users = {
        "9876543210": {"role": UserRole.SHOPKEEPER, "status": AccountStatus.ACTIVE},
        "9811223344": {"role": UserRole.DEALER, "status": AccountStatus.ACTIVE},
        "9000000000": {"role": UserRole.ADMIN, "status": AccountStatus.ACTIVE},
    }
    user = registered_users.get(req.mobile)
    if user and user["role"] != req.role:
        target_role = user["role"].value.capitalize()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ROLE_MISMATCH",
                "message": f"This number is registered as {target_role}. Switch role to continue.",
                "registered_role": user["role"].value,
            },
        )
    return {"status": "success", "message": "OTP sent. Demo OTP: 123456"}


def require_role(allowed_roles: List[UserRole]):
    def role_checker(x_user_role: Optional[str] = Header(None)):
        if not x_user_role:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
        if x_user_role not in [r.value for r in allowed_roles]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {[r.value for r in allowed_roles]}.",
            )
        return x_user_role
    return role_checker

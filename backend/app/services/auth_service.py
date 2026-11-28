from datetime import timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import expiry_after, expiry_days, generate_token, hash_value, utcnow, verify_hash
from app.db.models import OtpRequest, SessionToken, Shop, User
from app.integrations.otp import get_otp_provider
from app.repositories.shop_repo import AuditRepository, AuthRepository, SettingsRepository
from app.schemas.domain import LoginOtpRequest, LoginOtpVerify, SettingsUpdate, ShopUpdate, SignupOtpRequest, SignupOtpVerify


def _as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AuthRepository(db)
        self.settings_repo = SettingsRepository(db)
        self.audit = AuditRepository(db)
        self.cfg = get_settings()
        self.otp_provider = get_otp_provider()

    def _normalize_mobile(self, mobile: str) -> str:
        digits = "".join(ch for ch in mobile if ch.isdigit())
        if len(digits) < 10:
            raise AppError(
                code="INVALID_MOBILE",
                status_code=400,
                message_en="Please enter a valid 10-digit mobile number.",
                message_hi="Kripya 10 ankon ka sahi mobile number dalein.",
                message_bn="অনুগ্রহ করে একটি সঠিক ১০-অঙ্কের মোবাইল নম্বর দিন।",
            )
        return digits[-10:]

    def _check_resend_and_rate_limit(self, mobile: str, purpose: str) -> None:
        rate_limiter.check("otp_request", mobile, max_requests=3, window_seconds=600)
        latest = self.repo.get_latest_otp(mobile, purpose)
        if latest is not None:
            now = utcnow()
            if latest.locked_until and _as_utc(latest.locked_until) > now:
                raise AppError(
                    code="OTP_LOCKED",
                    status_code=429,
                    message_en="Too many wrong OTP attempts. Please try again after 10 minutes.",
                    message_hi="Bahut zyada galat OTP attempts. Kripya 10 minute baad try karein.",
                    message_bn="অনেকবার ভুল OTP দেওয়া হয়েছে। অনুগ্রহ করে ১০ মিনিট পর আবার চেষ্টা করুন।",
                )
            elapsed = (now - _as_utc(latest.created_at)).total_seconds()
            if latest.consumed_at is None and elapsed < self.cfg.OTP_RESEND_COOLDOWN_SECONDS:
                raise AppError(
                    code="OTP_COOLDOWN",
                    status_code=429,
                    message_en=f"Please wait {self.cfg.OTP_RESEND_COOLDOWN_SECONDS} seconds before requesting a new OTP.",
                    message_hi=f"Naya OTP mangne se pehle {self.cfg.OTP_RESEND_COOLDOWN_SECONDS} second rukien.",
                    message_bn=f"নতুন OTP চাওয়ার আগে {self.cfg.OTP_RESEND_COOLDOWN_SECONDS} সেকেন্ড অপেক্ষা করুন।",
                )

    def request_signup_otp(self, req: SignupOtpRequest) -> Dict[str, Any]:
        mobile = self._normalize_mobile(req.mobile)
        existing_shop = self.repo.get_shop_by_mobile(mobile)
        if existing_shop:
            if existing_shop.account_role != req.role:
                raise AppError(
                    code="ROLE_MISMATCH",
                    status_code=409,
                    message_en=f"This mobile is already registered as {existing_shop.account_role}. Please switch role or login.",
                    message_hi=f"Yeh mobile number pehle se {existing_shop.account_role} ke roop mein registered hai.",
                    message_bn=f"এই মোবাইল নম্বরটি ইতিমধ্যেই {existing_shop.account_role} হিসেবে নিবন্ধিত।",
                    details={"code": "ROLE_MISMATCH", "registered_role": existing_shop.account_role},
                )
            raise AppError(
                code="SHOP_EXISTS",
                status_code=409,
                message_en="A shop is already registered with this mobile number. Please login instead.",
                message_hi="Is mobile number se pehle se dukaan registered hai. Kripya login karein.",
                message_bn="এই মোবাইল নম্বরে ইতিমধ্যেই একটি দোকান নিবন্ধিত আছে। অনুগ্রহ করে লগইন করুন।",
            )
        self._check_resend_and_rate_limit(mobile, "signup")
        code = self.otp_provider.generate_code()
        biz_name = (req.dealer_business_name if req.role == "dealer" else req.shop_name) or req.shop_name or req.dealer_business_name or "My Kirana Store"
        owner = req.full_name or req.owner_name or "Owner"
        cat = req.shop_category or req.shop_type or ("Wholesale Distributor" if req.role == "dealer" else "kirana")
        city = req.dealer_city or req.address
        otp = OtpRequest(
            mobile=mobile,
            code_hash=hash_value(code),
            purpose="signup",
            payload_json={
                "shop_name": biz_name.strip(),
                "owner_name": owner.strip(),
                "language": req.language,
                "shop_type": cat.strip(),
                "role": req.role,
                "city": city.strip() if city else None,
                "gstin": req.dealer_gstin.strip() if req.dealer_gstin else None,
                "address": req.address.strip() if req.address else (city.strip() if city else None),
            },
            expires_at=expiry_after(self.cfg.OTP_EXPIRY_SECONDS),
        )
        self.repo.create_otp(otp)
        self.db.commit()
        self.otp_provider.send_otp(mobile, code, "signup")
        return {
            "mobile": mobile,
            "purpose": "signup",
            "expires_in_seconds": self.cfg.OTP_EXPIRY_SECONDS,
            "provider": self.cfg.OTP_PROVIDER,
            "demo_hint": "Use demo OTP 123456" if self.cfg.OTP_PROVIDER == "demo" else None,
        }

    def _verify_otp_record(self, mobile: str, code: str, purpose: str) -> OtpRequest:
        otp = self.repo.get_latest_otp(mobile, purpose)
        now = utcnow()
        if otp is None or otp.consumed_at is not None:
            raise AppError(
                code="OTP_NOT_FOUND",
                status_code=400,
                message_en="No active OTP found. Please request a new OTP.",
                message_hi="Koi active OTP nahi mila. Kripya naya OTP mangwayein.",
                message_bn="কোনো সক্রিয় OTP পাওয়া যায়নি। অনুগ্রহ করে নতুন OTP অনুরোধ করুন।",
            )
        if otp.locked_until and _as_utc(otp.locked_until) > now:
            raise AppError(
                code="OTP_LOCKED",
                status_code=429,
                message_en="OTP verification is locked for 10 minutes due to wrong attempts.",
                message_hi="Galat attempts ki wajah se OTP 10 minute ke liye lock ho gaya hai.",
                message_bn="ভুল চেষ্টার কারণে OTP ১০ মিনিটের জন্য লক করা হয়েছে।",
            )
        if _as_utc(otp.expires_at) <= now:
            raise AppError(
                code="OTP_EXPIRED",
                status_code=400,
                message_en="OTP has expired. Please request a new one.",
                message_hi="OTP expire ho gaya hai. Kripya naya OTP lein.",
                message_bn="OTP মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে নতুন OTP নিন।",
            )
        if not verify_hash(code.strip(), otp.code_hash):
            otp.attempts += 1
            if otp.attempts >= self.cfg.OTP_MAX_ATTEMPTS:
                otp.locked_until = expiry_after(self.cfg.OTP_LOCK_SECONDS)
            self.db.commit()
            raise AppError(
                code="OTP_INVALID",
                status_code=401,
                message_en="Invalid OTP code.",
                message_hi="Galat OTP code.",
                message_bn="ভুল OTP কোড।",
            )
        otp.consumed_at = now
        return otp

    def _issue_session(self, user: User) -> tuple[str, SessionToken]:
        raw_token = generate_token()
        session = SessionToken(
            user_id=user.id,
            shop_id=user.shop_id,
            token_hash=hash_value(raw_token),
            expires_at=expiry_days(self.cfg.SESSION_TTL_DAYS),
        )
        user.last_login_at = utcnow()
        self.repo.create_session(session)
        return raw_token, session

    def verify_signup_otp(self, req: SignupOtpVerify) -> Dict[str, Any]:
        mobile = self._normalize_mobile(req.mobile)
        otp = self._verify_otp_record(mobile, req.otp, "signup")
        payload = otp.payload_json or {}
        if self.repo.get_shop_by_mobile(mobile):
            raise AppError(
                code="SHOP_EXISTS",
                status_code=409,
                message_en="Shop already exists.",
                message_hi="Dukaan pehle se maujood hai.",
                message_bn="দোকান ইতিমধ্যেই বিদ্যমান।",
            )
        shop = Shop(
            name=payload.get("shop_name", "My Kirana Store"),
            owner_name=payload.get("owner_name", "Owner"),
            mobile=mobile,
            language_pref=payload.get("language", "en"),
            shop_type=payload.get("shop_type", "kirana"),
            account_role=payload.get("role", "shopkeeper"),
            city=payload.get("city"),
            gstin=payload.get("gstin"),
            address=payload.get("address"),
        )
        self.repo.create_shop(shop)
        user = User(shop_id=shop.id, mobile=mobile, role="owner")
        self.repo.create_user(user)
        # Default settings
        self.settings_repo.upsert(shop.id, "language", shop.language_pref)
        self.settings_repo.upsert(shop.id, "sound_on", "true")
        self.settings_repo.upsert(shop.id, "undo_window_seconds", str(self.cfg.UNDO_WINDOW_SECONDS))

        raw_token, session = self._issue_session(user)
        self.audit.add(shop.id, user.id, "SIGNUP", "shop", shop.id, None, {"name": shop.name, "mobile": mobile, "role": shop.account_role})
        self.db.commit()
        return {
            "token": raw_token,
            "expires_at": session.expires_at.isoformat(),
            "shop": self._serialize_shop(shop),
            "user": self._serialize_portal_user(user, shop),
        }

    def request_login_otp(self, req: LoginOtpRequest) -> Dict[str, Any]:
        mobile = self._normalize_mobile(req.mobile)
        user = self.repo.get_user_by_mobile(mobile)
        if user is None:
            raise AppError(
                code="USER_NOT_FOUND",
                status_code=404,
                message_en="No shop found with this mobile number. Please sign up first.",
                message_hi="Is mobile number se koi dukaan nahi mili. Kripya pehle sign up karein.",
                message_bn="এই মোবাইল নম্বরে কোনো দোকান পাওয়া যায়নি। অনুগ্রহ করে আগে সাইন আপ করুন।",
            )
        shop = self.repo.get_shop_by_id(user.shop_id)
        if req.role and shop and shop.account_role != req.role:
            raise AppError(
                code="ROLE_MISMATCH",
                status_code=409,
                message_en=f"This number (+91 {mobile}) is registered as {shop.account_role.title()}. Switch role to continue.",
                message_hi=f"Yeh number (+91 {mobile}) {shop.account_role} ke roop mein registered hai.",
                message_bn=f"এই নম্বরটি (+91 {mobile}) {shop.account_role} হিসেবে নিবন্ধিত।",
                details={"code": "ROLE_MISMATCH", "registered_role": shop.account_role},
            )
        self._check_resend_and_rate_limit(mobile, "login")
        code = self.otp_provider.generate_code()
        otp = OtpRequest(
            mobile=mobile,
            code_hash=hash_value(code),
            purpose="login",
            expires_at=expiry_after(self.cfg.OTP_EXPIRY_SECONDS),
        )
        self.repo.create_otp(otp)
        self.db.commit()
        self.otp_provider.send_otp(mobile, code, "login")
        return {
            "mobile": mobile,
            "purpose": "login",
            "expires_in_seconds": self.cfg.OTP_EXPIRY_SECONDS,
            "provider": self.cfg.OTP_PROVIDER,
            "demo_hint": "Use demo OTP 123456" if self.cfg.OTP_PROVIDER == "demo" else None,
        }

    def verify_login_otp(self, req: LoginOtpVerify) -> Dict[str, Any]:
        mobile = self._normalize_mobile(req.mobile)
        self._verify_otp_record(mobile, req.otp, "login")
        user = self.repo.get_user_by_mobile(mobile)
        if user is None:
            raise AppError(
                code="USER_NOT_FOUND",
                status_code=404,
                message_en="Account not found.",
                message_hi="Account nahi mila.",
                message_bn="অ্যাকাউন্ট পাওয়া যায়নি।",
            )
        shop = self.repo.get_shop_by_id(user.shop_id)
        if req.role and shop and shop.account_role != req.role:
            raise AppError(
                code="ROLE_MISMATCH",
                status_code=409,
                message_en=f"This number is registered as {shop.account_role.title()}.",
                message_hi=f"Yeh number {shop.account_role} ke roop mein registered hai.",
                message_bn=f"এই নম্বরটি {shop.account_role} হিসেবে নিবন্ধিত।",
                details={"code": "ROLE_MISMATCH", "registered_role": shop.account_role},
            )
        raw_token, session = self._issue_session(user)
        self.audit.add(user.shop_id, user.id, "LOGIN", "session", session.id, None, {"user_id": user.id})
        self.db.commit()
        return {
            "token": raw_token,
            "expires_at": session.expires_at.isoformat(),
            "shop": self._serialize_shop(shop),
            "user": self._serialize_portal_user(user, shop),
        }

    def authenticate_token(self, raw_token: str) -> tuple[Shop, User, SessionToken]:
        token_hash = hash_value(raw_token)
        session = self.repo.get_active_session_by_hash(token_hash)
        if session is None:
            raise AppError(
                code="UNAUTHORIZED",
                status_code=401,
                message_en="Session expired or invalid. Please log in again.",
                message_hi="Session khatam ho gaya hai. Kripya dobara login karein.",
                message_bn="সেশনের মেয়াদ শেষ বা অবৈধ। অনুগ্রহ করে আবার লগইন করুন।",
            )
        user = self.repo.get_user_by_id(session.user_id)
        shop = self.repo.get_shop_by_id(session.shop_id)
        if user is None or shop is None:
            raise AppError(
                code="UNAUTHORIZED",
                status_code=401,
                message_en="Invalid session.",
                message_hi="Galat session.",
                message_bn="অবৈধ সেশন।",
            )
        return shop, user, session

    def logout(self, session: SessionToken) -> Dict[str, Any]:
        session.revoked_at = utcnow()
        self.db.commit()
        return {"logged_out": True}

    def get_shop(self, shop: Shop) -> Dict[str, Any]:
        return self._serialize_shop(shop)

    def update_shop(self, shop: Shop, user: User, req: ShopUpdate) -> Dict[str, Any]:
        before = self._serialize_shop(shop)
        if req.name is not None:
            shop.name = req.name.strip()
        if req.address is not None:
            shop.address = req.address.strip()
        if req.shop_type is not None:
            shop.shop_type = req.shop_type.strip()
        after = self._serialize_shop(shop)
        self.audit.add(shop.id, user.id, "UPDATE_SHOP", "shop", shop.id, before, after)
        self.db.commit()
        return after

    def get_settings(self, shop: Shop) -> Dict[str, Any]:
        raw = self.settings_repo.get_all(shop.id)
        return {
            "language": raw.get("language", shop.language_pref),
            "sound_on": raw.get("sound_on", "true").lower() == "true",
            "undo_window_seconds": int(raw.get("undo_window_seconds", str(self.cfg.UNDO_WINDOW_SECONDS))),
        }

    def update_settings(self, shop: Shop, user: User, req: SettingsUpdate) -> Dict[str, Any]:
        before = self.get_settings(shop)
        if req.language is not None:
            self.settings_repo.upsert(shop.id, "language", req.language)
            if req.language in ("en", "hi", "bn"):
                shop.language_pref = req.language
        if req.sound_on is not None:
            self.settings_repo.upsert(shop.id, "sound_on", "true" if req.sound_on else "false")
        if req.undo_window_seconds is not None:
            self.settings_repo.upsert(shop.id, "undo_window_seconds", str(req.undo_window_seconds))
        after = self.get_settings(shop)
        self.audit.add(shop.id, user.id, "UPDATE_SETTINGS", "settings", shop.id, before, after)
        self.db.commit()
        return after

    @staticmethod
    def _serialize_portal_user(user: User, shop: Optional[Shop]) -> Dict[str, Any]:
        return {
            "id": user.id,
            "mobile": user.mobile,
            "role": shop.account_role if shop else "shopkeeper",
            "staff_role": user.role,
            "fullName": shop.owner_name if shop else "Owner",
            "businessName": shop.name if shop else "My Kirana Store",
            "category": shop.shop_type if shop else "kirana",
            "city": (shop.city or shop.address or "New Delhi") if shop else "New Delhi",
            "gstin": (shop.gstin or "") if shop else "",
            "language": shop.language_pref if shop else "en",
        }

    @staticmethod
    def _serialize_shop(shop: Shop) -> Dict[str, Any]:
        return {
            "id": shop.id,
            "name": shop.name,
            "owner_name": shop.owner_name,
            "mobile": shop.mobile,
            "language_pref": shop.language_pref,
            "shop_type": shop.shop_type,
            "role": shop.account_role,
            "city": shop.city,
            "gstin": shop.gstin,
            "address": shop.address,
            "created_at": shop.created_at.isoformat() if shop.created_at else None,
        }

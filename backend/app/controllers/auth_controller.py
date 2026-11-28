from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_request_id
from app.db.session import get_db
from app.schemas.common import ok_response
from app.schemas.domain import (
    LoginOtpRequest,
    LoginOtpVerify,
    SettingsUpdate,
    ShopUpdate,
    SignupOtpRequest,
    SignupOtpVerify,
)
from app.services.auth_service import AuthService


class AuthController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Auth & Shop"])
        self.router.add_api_route("/auth/signup/otp/request", self.signup_otp_request, methods=["POST"], summary="Request OTP for shop signup")
        self.router.add_api_route("/auth/signup/otp/verify", self.signup_otp_verify, methods=["POST"], summary="Verify signup OTP and create shop + owner session")
        self.router.add_api_route("/auth/login/otp/request", self.login_otp_request, methods=["POST"], summary="Request OTP for login")
        self.router.add_api_route("/auth/login/otp/verify", self.login_otp_verify, methods=["POST"], summary="Verify login OTP and issue session token")
        self.router.add_api_route("/auth/logout", self.logout, methods=["POST"], summary="Revoke current session")
        self.router.add_api_route("/auth/me", self.me, methods=["GET"], summary="Get current shop, user, and session details")
        self.router.add_api_route("/shop", self.get_shop, methods=["GET"], summary="Get current shop profile")
        self.router.add_api_route("/shop", self.update_shop, methods=["PATCH"], summary="Update current shop profile")
        self.router.add_api_route("/settings", self.get_settings, methods=["GET"], summary="Get shop settings")
        self.router.add_api_route("/settings", self.update_settings, methods=["PATCH"], summary="Update shop settings")

    def signup_otp_request(self, body: SignupOtpRequest, db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = AuthService(db).request_signup_otp(body)
        return ok_response(data, request_id)

    def signup_otp_verify(self, body: SignupOtpVerify, db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = AuthService(db).verify_signup_otp(body)
        return ok_response(data, request_id)

    def login_otp_request(self, body: LoginOtpRequest, db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = AuthService(db).request_login_otp(body)
        return ok_response(data, request_id)

    def login_otp_verify(self, body: LoginOtpVerify, db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = AuthService(db).verify_login_otp(body)
        return ok_response(data, request_id)

    def logout(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        data = AuthService(db).logout(ctx.session)
        return ok_response(data, request_id)

    def me(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        svc = AuthService(db)
        return ok_response({
            "shop": svc.get_shop(ctx.shop),
            "user": {"id": ctx.user.id, "mobile": ctx.user.mobile, "role": ctx.user.role},
            "language": ctx.shop.language_pref,
            "session_expires_at": ctx.session.expires_at.isoformat(),
        }, request_id)

    def get_shop(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(AuthService(db).get_shop(ctx.shop), request_id)

    def update_shop(self, body: ShopUpdate, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(AuthService(db).update_shop(ctx.shop, ctx.user, body), request_id)

    def get_settings(self, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(AuthService(db).get_settings(ctx.shop), request_id)

    def update_settings(self, body: SettingsUpdate, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db), request_id: str = Depends(get_request_id)):
        return ok_response(AuthService(db).update_settings(ctx.shop, ctx.user, body), request_id)


router = AuthController().router

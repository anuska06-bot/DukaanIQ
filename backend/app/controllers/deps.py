from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, Query, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models import SessionToken, Shop, User
from app.db.session import get_db
from app.services.auth_service import AuthService


@dataclass
class AuthContext:
    shop: Shop
    user: User
    session: SessionToken


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def get_auth_context(
    authorization: Optional[str] = Header(default=None),
    token_query: Optional[str] = Query(default=None, alias="token"),
    db: Session = Depends(get_db),
) -> AuthContext:
    raw_token: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
    elif token_query:
        raw_token = token_query.strip()

    if not raw_token:
        raise AppError(
            code="UNAUTHORIZED",
            status_code=401,
            message_en="Missing Bearer token in Authorization header.",
            message_hi="Authorization header mein Bearer token zaroori hai.",
            message_bn="Authorization হেডারে Bearer টোকেন প্রয়োজন।",
        )
    shop, user, session = AuthService(db).authenticate_token(raw_token)
    return AuthContext(shop=shop, user=user, session=session)


def get_idempotency_key(
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> Optional[str]:
    return idempotency_key.strip() if idempotency_key else None

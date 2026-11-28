from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.models import (
    AuditLog,
    ChatMessage,
    OtpRequest,
    PendingAction,
    SessionToken,
    Shop,
    ShopSetting,
    User,
)


class AuthRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_shop_by_mobile(self, mobile: str) -> Optional[Shop]:
        return self.db.scalar(select(Shop).where(Shop.mobile == mobile))

    def get_shop_by_id(self, shop_id: str) -> Optional[Shop]:
        return self.db.scalar(select(Shop).where(Shop.id == shop_id))

    def get_user_by_mobile(self, mobile: str) -> Optional[User]:
        return self.db.scalar(select(User).where(User.mobile == mobile))

    def get_user_by_id(self, user_id: str) -> Optional[User]:
        return self.db.scalar(select(User).where(User.id == user_id))

    def get_latest_otp(self, mobile: str, purpose: str) -> Optional[OtpRequest]:
        stmt = (
            select(OtpRequest)
            .where(OtpRequest.mobile == mobile, OtpRequest.purpose == purpose)
            .order_by(desc(OtpRequest.created_at))
            .limit(1)
        )
        return self.db.scalar(stmt)

    def create_otp(self, otp: OtpRequest) -> OtpRequest:
        self.db.add(otp)
        self.db.flush()
        return otp

    def create_shop(self, shop: Shop) -> Shop:
        self.db.add(shop)
        self.db.flush()
        return shop

    def create_user(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user

    def create_session(self, session: SessionToken) -> SessionToken:
        self.db.add(session)
        self.db.flush()
        return session

    def get_active_session_by_hash(self, token_hash: str) -> Optional[SessionToken]:
        now = utcnow()
        stmt = select(SessionToken).where(
            SessionToken.token_hash == token_hash,
            SessionToken.revoked_at.is_(None),
            SessionToken.expires_at > now,
        )
        return self.db.scalar(stmt)


class SettingsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_all(self, shop_id: str) -> Dict[str, str]:
        rows = self.db.scalars(select(ShopSetting).where(ShopSetting.shop_id == shop_id)).all()
        return {r.key: r.value for r in rows}

    def upsert(self, shop_id: str, key: str, value: str) -> ShopSetting:
        row = self.db.scalar(
            select(ShopSetting).where(ShopSetting.shop_id == shop_id, ShopSetting.key == key)
        )
        if row is None:
            row = ShopSetting(shop_id=shop_id, key=key, value=value)
            self.db.add(row)
        else:
            row.value = value
        self.db.flush()
        return row


class AuditRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(
        self,
        shop_id: str,
        user_id: Optional[str],
        action: str,
        entity: str,
        entity_id: str,
        before_json: Optional[Dict[str, Any]] = None,
        after_json: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        row = AuditLog(
            shop_id=shop_id,
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before_json=before_json,
            after_json=after_json,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def list_recent(self, shop_id: str, limit: int = 50) -> List[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.shop_id == shop_id)
            .order_by(desc(AuditLog.created_at))
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add_message(
        self,
        shop_id: str,
        role: str,
        text: str,
        language: str,
        intent: Optional[Dict[str, Any]] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            shop_id=shop_id,
            role=role,
            text=text,
            language=language,
            intent=intent,
        )
        self.db.add(msg)
        self.db.flush()
        return msg

    def list_recent(self, shop_id: str, limit: int = 50) -> List[ChatMessage]:
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.shop_id == shop_id)
            .order_by(desc(ChatMessage.created_at))
            .limit(limit)
        )
        rows = list(self.db.scalars(stmt).all())
        rows.reverse()
        return rows

    def clear_history(self, shop_id: str) -> int:
        rows = self.db.scalars(select(ChatMessage).where(ChatMessage.shop_id == shop_id)).all()
        count = len(rows)
        for r in rows:
            self.db.delete(r)
        self.db.flush()
        return count


class PendingActionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, action: PendingAction) -> PendingAction:
        self.db.add(action)
        self.db.flush()
        return action

    def get_by_id(self, shop_id: str, action_id: str) -> Optional[PendingAction]:
        return self.db.scalar(
            select(PendingAction).where(
                PendingAction.shop_id == shop_id,
                PendingAction.id == action_id,
            )
        )

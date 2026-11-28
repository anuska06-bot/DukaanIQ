from typing import Any, Generic, List, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    code: str
    message_en: str
    message_hi: str
    message_bn: str
    details: Optional[dict[str, Any]] = None


class MetaInfo(BaseModel):
    request_id: str


class ApiResponse(BaseModel, Generic[T]):
    ok: bool = True
    data: Optional[T] = None
    error: Optional[ErrorDetail] = None
    warnings: List[str] = Field(default_factory=list)
    meta: MetaInfo


def ok_response(
    data: Any,
    request_id: str,
    warnings: Optional[List[str]] = None,
) -> dict[str, Any]:
    return {
        "ok": True,
        "data": data,
        "error": None,
        "warnings": warnings or [],
        "meta": {"request_id": request_id},
    }


def error_response(
    code: str,
    message_en: str,
    message_hi: str,
    message_bn: str,
    request_id: str,
    warnings: Optional[List[str]] = None,
    details: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {
        "code": code,
        "message_en": message_en,
        "message_hi": message_hi,
        "message_bn": message_bn,
    }
    if details is not None:
        err["details"] = details
    return {
        "ok": False,
        "data": None,
        "error": err,
        "warnings": warnings or [],
        "meta": {"request_id": request_id},
    }

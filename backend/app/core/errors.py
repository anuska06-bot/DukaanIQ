from typing import Any, Dict, List, Optional


class AppError(Exception):
    """Domain/application error rendered into the standard multilingual API envelope."""

    def __init__(
        self,
        code: str,
        status_code: int,
        message_en: str,
        message_hi: Optional[str] = None,
        message_bn: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        warnings: Optional[List[str]] = None,
    ) -> None:
        super().__init__(message_en)
        self.code = code
        self.status_code = status_code
        self.message_en = message_en
        self.message_hi = message_hi or message_en
        self.message_bn = message_bn or message_en
        self.details = details
        self.warnings = warnings or []

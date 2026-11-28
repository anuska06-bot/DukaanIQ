from abc import ABC, abstractmethod
import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class OTPProvider(ABC):
    """Abstract OTP delivery interface so MSG91, Firebase, or Supabase can plug in."""

    @abstractmethod
    def send_otp(self, mobile: str, code: str, purpose: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def generate_code(self) -> str:
        raise NotImplementedError


class DemoOTPProvider(OTPProvider):
    """Demo OTP provider that always uses the configured DEMO_OTP (default 123456)."""

    def __init__(self, demo_code: str = "123456") -> None:
        self.demo_code = demo_code

    def generate_code(self) -> str:
        return self.demo_code

    def send_otp(self, mobile: str, code: str, purpose: str) -> None:
        # Never log the OTP code itself.
        masked = f"******{mobile[-4:]}" if len(mobile) >= 4 else "****"
        logger.info("Demo OTP dispatched for %s purpose=%s (DEMO_PROVIDER)", masked, purpose)


def get_otp_provider() -> OTPProvider:
    settings = get_settings()
    if settings.OTP_PROVIDER.lower() == "demo":
        return DemoOTPProvider(settings.DEMO_OTP)
    # Fallback to demo until external provider is wired
    return DemoOTPProvider(settings.DEMO_OTP)

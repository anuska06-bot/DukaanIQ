from abc import ABC, abstractmethod
from io import BytesIO
from pathlib import Path
import uuid

from PIL import Image

from app.core.config import get_settings
from app.core.errors import AppError

ALLOWED_MIME_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


def detect_mime_from_magic_bytes(data: bytes) -> str | None:
    """Detect file MIME type strictly from magic bytes."""
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 4 and data[:4] == b"%PDF":
        return "application/pdf"
    return None


def strip_exif_if_image(data: bytes, mime_type: str) -> bytes:
    """Strip EXIF metadata from raster images to protect privacy."""
    if mime_type == "application/pdf":
        return data
    try:
        img = Image.open(BytesIO(data))
        clean = Image.new(img.mode, img.size)
        pixels = img.get_flattened_data() if hasattr(img, "get_flattened_data") else list(img.getdata())
        clean.putdata(list(pixels))
        out = BytesIO()
        fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[mime_type]
        if fmt == "JPEG" and clean.mode in ("RGBA", "P"):
            clean = clean.convert("RGB")
        clean.save(out, format=fmt)
        return out.getvalue()
    except Exception:
        return data


class StorageBackend(ABC):
    @abstractmethod
    def save_bill(self, shop_id: str, data: bytes, mime_type: str) -> str:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    """Stores uploads outside the web root with random UUID filenames."""

    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_bill(self, shop_id: str, data: bytes, mime_type: str) -> str:
        ext = ALLOWED_MIME_TYPES.get(mime_type)
        if not ext:
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                status_code=400,
                message_en="Only JPG, PNG, WEBP, or PDF files up to 5 MB are allowed.",
                message_hi="Sirf JPG, PNG, WEBP ya PDF files (5 MB tak) allowed hain.",
                message_bn="শুধুমাত্র JPG, PNG, WEBP বা PDF ফাইল (৫ MB পর্যন্ত) অনুমোদিত।",
            )
        cleaned = strip_exif_if_image(data, mime_type)
        shop_dir = self.base_dir / shop_id
        shop_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{uuid.uuid4().hex}{ext}"
        target = shop_dir / filename
        target.write_bytes(cleaned)
        return f"{shop_id}/{filename}"


def get_storage_backend() -> StorageBackend:
    settings = get_settings()
    return LocalStorageBackend(settings.UPLOAD_DIR)

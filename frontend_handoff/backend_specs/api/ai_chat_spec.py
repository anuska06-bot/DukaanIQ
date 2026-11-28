# DukaanIQ — AI Chat & Multilingual Language Detection Specification
# Source: Stitch Project 8548083111258814323 (screens eb66e381b6024ef2bdc9581c43a3e7c3 & d16e132c87324bb398fbdf9b1444d92d)
# Target Backend File: api/routes/ai_chat.py

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import uuid, re

router = APIRouter(prefix="/api/v1/ai", tags=["AI Assistant"])


class ChatRequest(BaseModel):
    message: str
    language_hint: Optional[str] = "en"   # "en" | "hi" | "bn" | "hinglish" | "benglish"
    mode: str = "auto"                    # "auto" | "shop" | "help"
    source: str = "typed"                 # "typed" | "voice"
    reply_mode: Optional[str] = "text"    # "text" | "voice" | "text_voice"


class ChatResponse(BaseModel):
    reply_text: str
    detected_language: str
    detection_step: str
    audio_lang: str                       # "en-IN" | "hi-IN" | "bn-IN"
    route: str                            # "shop_data" | "app_help" | "action" | "clarify"
    source_label: str                     # "From your shop data" | "From app guide" | "Action Pending"
    intent: Optional[str] = None
    pending_action_id: Optional[str] = None
    action_data: Optional[Dict[str, Any]] = None
    choices: Optional[List[str]] = None
    suggested_chips: Optional[List[str]] = None


HINGLISH_WORDS = {
    "kya", "kitna", "hai", "hain", "kar", "karo", "diye", "liye", "bika", "bikri",
    "rupaye", "maal", "kaise", "mera", "aap", "nahi", "udhar", "jama", "sabse", "batao", "sharma"
}
BENGLISH_WORDS = {
    "koto", "ache", "ki", "koro", "hoyeche", "holo", "nilo", "dilo", "taka", "ami",
    "tumi", "bikri", "dhar", "kemon", "kothay", "achhe", "bolo", "aajke", "ekhon", "laabh"
}
ENGLISH_WORDS = {
    "the", "is", "what", "how", "show", "when", "help", "sales", "stock", "please",
    "today", "profit", "total", "who", "has", "due", "credit"
}


def detect_language(text: str, prev_lang: Optional[str] = None, hint: Optional[str] = "en"):
    cleaned = text.strip()
    words = set(re.findall(r"\b[a-zA-Z]+\b", cleaned.lower()))

    if re.search(r"[\u0900-\u097F]", cleaned):
        return "hi", "script_devanagari", "hi-IN"
    if re.search(r"[\u0980-\u09FF]", cleaned):
        return "bn", "script_bengali", "bn-IN"

    hinglish_count = sum(1 for w in words if w in HINGLISH_WORDS)
    benglish_count = sum(1 for w in words if w in BENGLISH_WORDS)
    english_count = sum(1 for w in words if w in ENGLISH_WORDS)

    if benglish_count > 0 and benglish_count >= hinglish_count and benglish_count >= english_count:
        return "benglish", "roman_markers", "bn-IN"
    if hinglish_count > 0 and hinglish_count >= benglish_count and hinglish_count >= english_count:
        return "hinglish", "roman_markers", "hi-IN"
    if english_count > 0:
        return "en", "roman_markers", "en-IN"

    fallback = prev_lang or (hint if hint in ["en", "hi", "bn", "hinglish", "benglish"] else "en")
    audio = "bn-IN" if fallback in ["bn", "benglish"] else ("hi-IN" if fallback in ["hi", "hinglish"] else "en-IN")
    return fallback, "fallback", audio

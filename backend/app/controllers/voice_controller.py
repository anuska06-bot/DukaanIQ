from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.controllers.deps import AuthContext, get_auth_context, get_idempotency_key, get_request_id
from app.db.session import get_db
from app.events.bus import event_bus
from app.schemas.common import ok_response
from app.schemas.domain import (
    AiChatRequest,
    PendingActionChooseRequest,
    PendingActionConfirmRequest,
    VoiceInterpretRequest,
)
from app.services.voice_service import VoiceService


class VoiceController:
    def __init__(self) -> None:
        self.router = APIRouter(tags=["Voice, AI Hub & Live Events"])
        self.router.add_api_route("/voice/transcribe", self.transcribe_audio, methods=["POST"], summary="Transcribe audio in Auto language mode using Gemini 2.5 Flash")
        self.router.add_api_route("/voice/interpret", self.interpret_voice, methods=["POST"], summary="Interpret voice or typed command into pending action or direct DB answer")
        self.router.add_api_route("/pending-actions/{action_id}", self.get_pending_action, methods=["GET"], summary="Get pending action confirmation card")
        self.router.add_api_route("/pending-actions/{action_id}/confirm", self.confirm_pending_action, methods=["POST"], summary="Confirm and execute a pending voice/chat action")
        self.router.add_api_route("/pending-actions/{action_id}/cancel", self.cancel_pending_action, methods=["POST"], summary="Cancel a pending action")
        self.router.add_api_route("/pending-actions/{action_id}/choose", self.choose_candidate, methods=["POST"], summary="Select a customer or product candidate for an ambiguous pending action")
        self.router.add_api_route("/ai/chat", self.ai_chat, methods=["POST"], summary="Send a message to AI Intelligence Hub")
        self.router.add_api_route("/ai/chat/history", self.ai_chat_history, methods=["GET"], summary="Get recent AI chat messages (up to 50)")
        self.router.add_api_route("/ai/chat/history", self.clear_ai_chat_history, methods=["DELETE"], summary="Clear AI chat history for current shop")
        self.router.add_api_route("/ai/insights", self.ai_insights, methods=["GET"], summary="Get actionable AI business insight cards")
        self.router.add_api_route("/events/stream", self.events_stream, methods=["GET"], summary="Server-Sent Events stream for live shop updates")

    async def transcribe_audio(
        self,
        file: UploadFile = File(...),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        audio_bytes = await file.read()
        mime = file.content_type or "audio/webm"
        data = VoiceService(db).transcribe_audio(ctx.shop.id, audio_bytes, mime)
        return ok_response(data, request_id)

    def interpret_voice(
        self,
        body: VoiceInterpretRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        data = VoiceService(db).interpret(ctx.shop.id, ctx.user.id, body.text, language=body.language, source=body.source)
        return ok_response(data, request_id)

    def get_pending_action(
        self,
        action_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).get_pending_action(ctx.shop.id, action_id), request_id)

    def confirm_pending_action(
        self,
        action_id: str,
        body: Optional[PendingActionConfirmRequest] = None,
        idem: Optional[str] = Depends(get_idempotency_key),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        req = body or PendingActionConfirmRequest()
        data, warnings = VoiceService(db).confirm_pending_action(ctx.shop.id, ctx.user.id, action_id, req, idempotency_key=idem)
        return ok_response(data, request_id, warnings=warnings)

    def cancel_pending_action(
        self,
        action_id: str,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).cancel_pending_action(ctx.shop.id, action_id), request_id)

    def choose_candidate(
        self,
        action_id: str,
        body: PendingActionChooseRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).choose_candidate(ctx.shop.id, action_id, body), request_id)

    def ai_chat(
        self,
        body: AiChatRequest,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        lang = body.language_hint or body.language or "auto"
        return ok_response(VoiceService(db).chat(ctx.shop.id, ctx.user.id, body.message, language=lang), request_id)

    def ai_chat_history(
        self,
        limit: int = Query(default=50, ge=1, le=50),
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).get_chat_history(ctx.shop.id, limit=limit), request_id)

    def clear_ai_chat_history(
        self,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).clear_chat_history(ctx.shop.id), request_id)

    def ai_insights(
        self,
        ctx: AuthContext = Depends(get_auth_context),
        db: Session = Depends(get_db),
        request_id: str = Depends(get_request_id),
    ):
        return ok_response(VoiceService(db).get_insights(ctx.shop.id), request_id)

    async def events_stream(self, ctx: AuthContext = Depends(get_auth_context)):
        return StreamingResponse(
            event_bus.subscribe(ctx.shop.id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )


router = VoiceController().router

"""Hold to talk. The audio is transcribed and thrown away: it is read into memory under a size cap,
sent to the local `yeti-stt` role and never written to a file, a table or a log. The words come
back to the app, which sends them through `POST /v1/chat` like anything typed, so they get their
permissions and data class there. Nothing here approves anything."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from yeti.auth import User, current_user
from yeti.models import STT, TTS

log = logging.getLogger("yeti.voice")

BITRATE = 64_000  # bits a second, mono: what both apps record at
# 60 s, six more for an encoder that runs over, and the container. The bytes hold the limit:
# `duration_ms` is only what the app says.
MAX_BYTES = BITRATE // 8 * 66 + 32 * 1024
MAX_SAY = 600  # a spoken reply is two sentences; this is room to spare
NOT_HERE = "Voice isn't set up here."
TOO_LONG = "That recording is too long. Hold for a minute at most."
UNHEARD = "I couldn't hear that just now. Please try again."


class VoiceState(BaseModel):
    listen: bool
    speak: bool


class Transcript(BaseModel):
    text: str
    duration_ms: int


class SayIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SAY)]


async def capped_body(request: Request) -> bytes:
    """The whole upload, or 413 as soon as it passes the cap. `Content-Length` is not trusted."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES + 4096:  # the multipart wrapping
            raise HTTPException(413, TOO_LONG)
    return bytes(body)


async def read_upload(request: Request) -> tuple[bytes, str, str, int]:
    """(audio, file name, content type, how long the app says it held)."""
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(400, "Send the recording as multipart form data.")
    body = await capped_body(request)

    async def once():
        yield body

    parser = MultiPartParser(request.headers, once(), max_files=1, max_fields=2)
    parser.spool_max_size = len(body) + 1  # Starlette would put anything over 1 MB on disk
    try:
        form = await parser.parse()
    except MultiPartException as exc:
        raise HTTPException(400, "That upload couldn't be read.") from exc
    upload = form.get("audio")
    if not isinstance(upload, UploadFile):
        raise HTTPException(400, "No recording was sent.")
    audio = await upload.read()
    if len(audio) > MAX_BYTES:
        raise HTTPException(413, TOO_LONG)
    held = str(form.get("duration_ms", ""))
    if not held.isdecimal() or len(held) > 6 or int(held) == 0 or not audio:
        raise HTTPException(400, "That recording was empty.")
    kind = upload.content_type or "application/octet-stream"
    return audio, upload.filename or "talk", kind, int(held)


UPLOAD = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["audio", "duration_ms"],
                    "properties": {
                        "audio": {"type": "string", "format": "binary"},
                        "duration_ms": {"type": "integer"},
                    },
                }
            }
        },
    }
}


def make_router(app) -> APIRouter:
    router = APIRouter()
    Signed = Annotated[User, Depends(current_user)]

    async def serves(role: str):
        """The gateway, only when it serves this role: otherwise nothing is sent anywhere."""
        gateway = app.state.chat.models
        return gateway if gateway is not None and await gateway.mapped(role) else None

    @router.get("/v1/voice")
    async def state(user: Signed) -> VoiceState:
        return VoiceState(listen=bool(await serves(STT)), speak=bool(await serves(TTS)))

    @router.post("/v1/voice/transcribe", openapi_extra=UPLOAD)
    async def transcribe(request: Request, user: Signed) -> Transcript:
        if (gateway := await serves(STT)) is None:
            raise HTTPException(503, NOT_HERE)
        audio, name, kind, held = await read_upload(request)
        try:
            text = await gateway.transcribe(audio, name, kind)
        except Exception as exc:  # boundary: the type only, never a body that could hold words
            log.warning("Transcription failed on %s: %s", STT, type(exc).__name__)
            raise HTTPException(502, UNHEARD) from None
        return Transcript(text=text, duration_ms=held)

    @router.post(
        "/v1/voice/speak",
        response_class=Response,
        responses={200: {"content": {"audio/mpeg": {}}}},
    )
    async def speak(body: SayIn, user: Signed) -> Response:
        if (gateway := await serves(TTS)) is None:
            raise HTTPException(503, NOT_HERE)
        try:
            audio = await gateway.speak(body.text)
        except Exception as exc:  # boundary
            log.warning("Speaking failed on %s: %s", TTS, type(exc).__name__)
            raise HTTPException(502, "I couldn't say that just now.") from None
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    return router

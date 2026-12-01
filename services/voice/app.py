from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

try:
    from faster_whisper import WhisperModel
except ImportError:  # pragma: no cover - allows unit tests to mock WhisperModel
    WhisperModel = None  # type: ignore[assignment]

logger = logging.getLogger("bbagent.voice")

MAX_UPLOAD_BYTES = int(os.getenv("VOICE_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_VAD_FILTER = os.getenv("WHISPER_VAD_FILTER", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "").strip() or None
WHISPER_DOWNLOAD_ROOT = os.getenv("WHISPER_DOWNLOAD_ROOT", "").strip() or None

SAMPLE_RATE = 16_000
MAX_AUDIO_SECONDS = 60
MAX_AUDIO_BYTES = SAMPLE_RATE * MAX_AUDIO_SECONDS * 2
MAX_TRANSCRIPT_CHARS = 4_000
ALLOWED_AUDIO_MIMES = frozenset({
    "audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg",
    "audio/mp3", "audio/mp4", "audio/m4a", "audio/flac", "video/webm",
})

@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("HF_HUB_OFFLINE") == "1":
        await run_in_threadpool(get_whisper_model)
    yield


app = FastAPI(title="BBAgent Voice Transcription Service", version="1.0.0", lifespan=lifespan)

_model_lock = threading.Lock()
_transcription_slot = threading.BoundedSemaphore(1)
_model_instance: Any = None


class TranscribeResponse(BaseModel):
    text: str
    language: str
    duration_ms: int


def get_whisper_model() -> Any:
    """Lazily initialize and return the singleton WhisperModel."""
    global _model_instance
    if _model_instance is not None:
        return _model_instance

    with _model_lock:
        if _model_instance is not None:
            return _model_instance
        if WhisperModel is None:
            raise RuntimeError("faster-whisper is not installed")
        kwargs: dict[str, Any] = {
            "device": WHISPER_DEVICE,
            "compute_type": WHISPER_COMPUTE_TYPE,
        }
        if WHISPER_DOWNLOAD_ROOT:
            kwargs["download_root"] = WHISPER_DOWNLOAD_ROOT
        logger.info(
            "Loading Whisper model=%s device=%s compute_type=%s",
            WHISPER_MODEL,
            WHISPER_DEVICE,
            WHISPER_COMPUTE_TYPE,
        )
        _model_instance = WhisperModel(WHISPER_MODEL, **kwargs)
        return _model_instance


def reset_model_cache() -> None:
    """Reset cached model instance (used in tests)."""
    global _model_instance
    with _model_lock:
        _model_instance = None


async def _read_bounded(file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Audio file exceeds maximum size of {max_bytes} bytes",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    return data


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "model": WHISPER_MODEL,
        "device": WHISPER_DEVICE,
        "compute_type": WHISPER_COMPUTE_TYPE,
        "vad_filter": WHISPER_VAD_FILTER,
    }


def _decode_audio(payload: bytes) -> bytes:
    try:
        decoded = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
                "-i", "pipe:0", "-map", "0:a:0", "-threads", "1",
                "-t", str(MAX_AUDIO_SECONDS + 0.05), "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
            ],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(422, "Unable to decode audio") from exc
    if not decoded:
        raise HTTPException(422, "Audio contains no samples")
    if len(decoded) > MAX_AUDIO_BYTES:
        raise HTTPException(422, "Audio exceeds the 60 second limit")
    return decoded


def _transcribe(payload: bytes) -> TranscribeResponse:
    started = time.perf_counter()
    samples = _decode_audio(payload)
    audio = np.frombuffer(samples, dtype="<i2").astype(np.float32) / 32768.0
    try:
        segments, info = get_whisper_model().transcribe(
            audio, vad_filter=WHISPER_VAD_FILTER, language=WHISPER_LANGUAGE
        )
        text = " ".join(segment.text for segment in segments)
        text = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", text).split())
        text = text[:MAX_TRANSCRIPT_CHARS]
        language = info.language or WHISPER_LANGUAGE or "unknown"
    except Exception as exc:
        logger.error("Speech inference failed type=%s", type(exc).__name__)
        raise HTTPException(503, "Speech inference is unavailable") from exc
    duration_ms = len(samples) * 1000 // (2 * SAMPLE_RATE)
    logger.info(
        "Transcribed bytes=%d duration_ms=%d latency_ms=%d",
        len(payload), duration_ms, int((time.perf_counter() - started) * 1000),
    )
    return TranscribeResponse(text=text, language=language, duration_ms=duration_ms)


@app.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(request: Request) -> TranscribeResponse:
    if not _transcription_slot.acquire(blocking=False):
        raise HTTPException(503, "Speech inference is busy")
    try:
        payload = await _parse_audio(request)
        return await run_in_threadpool(_transcribe, payload)
    finally:
        _transcription_slot.release()


class UploadTooLarge(MultiPartException):
    pass


async def _parse_audio(request: Request) -> bytes:
    async def bounded_body():
        length = 0
        async for chunk in request.stream():
            length += len(chunk)
            if length > MAX_UPLOAD_BYTES + 16 * 1024:
                raise UploadTooLarge("Audio upload exceeds limit")
            yield chunk

    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(415, "Expected a multipart audio upload")
    try:
        form = await MultiPartParser(request.headers, bounded_body(), max_files=1, max_fields=0).parse()
    except UploadTooLarge:
        raise HTTPException(413, "Audio upload exceeds limit") from None
    except MultiPartException:
        raise HTTPException(400, "Invalid audio upload") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, "Audio file is required")
        content_type = (file.content_type or "").split(";")[0].strip().lower()
        if content_type not in ALLOWED_AUDIO_MIMES:
            raise HTTPException(415, "Unsupported audio media type")
        return await _read_bounded(file, MAX_UPLOAD_BYTES)
    finally:
        await form.close()

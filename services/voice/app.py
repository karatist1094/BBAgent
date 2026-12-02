from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import subprocess
import threading
import time
import wave
from contextlib import asynccontextmanager, nullcontext
from io import BytesIO
from typing import Any

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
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
VOICE_PROVIDER = os.getenv("VOICE_PROVIDER", "local").strip().lower()
ALLOW_EXTERNAL_SMOKE = os.getenv("VOICE_ALLOW_EXTERNAL_SMOKE", "false").strip().lower() == "true"
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_STT_MODEL = os.getenv("OPENROUTER_STT_MODEL", "openai/whisper-large-v3").strip()
OPENROUTER_TRANSCRIPTIONS_URL = "https://openrouter.ai/api/v1/audio/transcriptions"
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
WHISPER_BEAM_SIZE = int(os.getenv("WHISPER_BEAM_SIZE", "1"))

SAMPLE_RATE = 16_000
MAX_AUDIO_SECONDS = 60
MAX_AUDIO_BYTES = SAMPLE_RATE * MAX_AUDIO_SECONDS * 2
MAX_TRANSCRIPT_CHARS = 4_000
ALLOWED_AUDIO_MIMES = frozenset({
    "audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg",
    "audio/mp3", "audio/mp4", "audio/m4a", "audio/flac", "video/webm",
})

async def warm_model() -> None:
    try:
        await run_in_threadpool(get_whisper_model)
        logger.info("Whisper model is ready")
    except Exception as exc:
        logger.error("Whisper warmup failed type=%s", type(exc).__name__)


def _openrouter_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(65.0, connect=5.0), limits=httpx.Limits(keepalive_expiry=120),
        follow_redirects=False, trust_env=False,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if VOICE_PROVIDER not in {"local", "openrouter"}:
        raise RuntimeError("VOICE_PROVIDER must be local or openrouter")
    if VOICE_PROVIDER == "openrouter":
        if not ALLOW_EXTERNAL_SMOKE:
            raise RuntimeError("External speech recognition requires separate synthetic smoke opt-in")
        if not OPENROUTER_API_KEY or not OPENROUTER_STT_MODEL:
            raise RuntimeError("OpenRouter transcription requires an API key and a model")
        async with _openrouter_client() as client:
            app.state.openrouter_client = client
            try:
                yield
            finally:
                app.state.openrouter_client = None
        return
    warmup = asyncio.create_task(warm_model())
    try:
        yield
    finally:
        if not warmup.done():
            warmup.cancel()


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
    if VOICE_PROVIDER == "openrouter":
        return {"status": "ok", "provider": VOICE_PROVIDER, "model": OPENROUTER_STT_MODEL}
    return {
        "status": "ok",
        "model": WHISPER_MODEL,
        "device": WHISPER_DEVICE,
        "compute_type": WHISPER_COMPUTE_TYPE,
        "vad_filter": WHISPER_VAD_FILTER,
    }


@app.get("/ready")
def readiness():
    if VOICE_PROVIDER == "local" and _model_instance is None:
        raise HTTPException(503, "Speech model is warming up")
    return {"status": "ready"}


def _decode_audio(payload: bytes) -> bytes:
    if payload.startswith(b"RIFF"):
        try:
            with wave.open(BytesIO(payload), "rb") as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, SAMPLE_RATE):
                    frames = wav.getnframes()
                    if frames > SAMPLE_RATE * MAX_AUDIO_SECONDS:
                        raise HTTPException(422, "Audio exceeds the 60 second limit")
                    samples = wav.readframes(frames)
                    if not samples or len(samples) != frames * 2:
                        raise HTTPException(422, "Audio contains no complete samples")
                    return samples
        except (wave.Error, EOFError):
            pass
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
    except OSError as exc:
        logger.error("Audio decoder unavailable type=%s", type(exc).__name__)
        raise HTTPException(503, "Audio decoder is unavailable") from exc
    if not decoded:
        raise HTTPException(422, "Audio contains no samples")
    if len(decoded) > MAX_AUDIO_BYTES:
        raise HTTPException(422, "Audio exceeds the 60 second limit")
    return decoded


def _transcribe_local(samples: bytes):
    audio = np.frombuffer(samples, dtype="<i2").astype(np.float32) / 32768.0
    try:
        segments, info = get_whisper_model().transcribe(
            audio, vad_filter=WHISPER_VAD_FILTER, language=WHISPER_LANGUAGE,
            beam_size=WHISPER_BEAM_SIZE, best_of=WHISPER_BEAM_SIZE,
            without_timestamps=True,
        )
        language = info.language or WHISPER_LANGUAGE or "unknown"
        for segment in segments:
            yield segment.text, language
        yield "", language
    except Exception as exc:
        logger.error("Speech inference failed type=%s", type(exc).__name__)
        raise HTTPException(503, "Speech inference is unavailable") from exc


async def _transcribe_openrouter(samples: bytes, client: httpx.AsyncClient | None) -> tuple[str, str]:
    with BytesIO() as audio:
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            wav.writeframes(samples)
        encoded = base64.b64encode(audio.getvalue()).decode("ascii")

    request_body = {
        "model": OPENROUTER_STT_MODEL,
        "input_audio": {"format": "wav", "data": encoded},
        "provider": {"zdr": True, "data_collection": "deny"},
    }
    if WHISPER_LANGUAGE:
        request_body["language"] = WHISPER_LANGUAGE

    try:
        async with (nullcontext(client) if client is not None else _openrouter_client()) as connection:
            response = await connection.post(
                OPENROUTER_TRANSCRIPTIONS_URL,
                headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
                json=request_body,
            )
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("OpenRouter transcription failed status=%d", exc.response.status_code)
        raise HTTPException(503, "Speech inference is unavailable") from None
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("OpenRouter transcription failed type=%s", type(exc).__name__)
        raise HTTPException(503, "Speech inference is unavailable") from None

    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        logger.warning("OpenRouter transcription returned an invalid response")
        raise HTTPException(503, "Speech inference is unavailable")
    return result["text"], WHISPER_LANGUAGE or "unknown"


def _clean_transcript(text: str) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", text).split())


async def _transcription_events(payload: bytes, client: httpx.AsyncClient | None, show_status: bool = False):
    started = time.perf_counter()
    if show_status:
        yield {"type": "status", "stage": "decoding"}
    samples = await run_in_threadpool(_decode_audio, payload)
    if show_status:
        yield {"type": "status", "stage": "recognizing"}
    text = ""
    language = "unknown"
    if VOICE_PROVIDER == "openrouter":
        part, language = await _transcribe_openrouter(samples, client)
        text = _clean_transcript(part)[:MAX_TRANSCRIPT_CHARS]
    else:
        parts = _transcribe_local(samples)
        while (item := await run_in_threadpool(next, parts, None)) is not None:
            part, language = item
            clean = _clean_transcript(part)
            if not clean:
                continue
            text = f"{text} {clean}".strip()[:MAX_TRANSCRIPT_CHARS]
            if show_status:
                yield {"type": "partial", "text": text}
            if len(text) == MAX_TRANSCRIPT_CHARS:
                break
    duration_ms = len(samples) * 1000 // (2 * SAMPLE_RATE)
    logger.info(
        "Transcribed bytes=%d duration_ms=%d latency_ms=%d",
        len(payload), duration_ms, int((time.perf_counter() - started) * 1000),
    )
    yield {"type": "final", "text": text, "language": language, "duration_ms": duration_ms}


async def _transcribe(payload: bytes, client: httpx.AsyncClient | None) -> TranscribeResponse:
    async for event in _transcription_events(payload, client):
        if event["type"] == "final":
            return TranscribeResponse.model_validate(event)
    raise RuntimeError("Missing final transcript")


async def _stream_transcription(payload: bytes, client: httpx.AsyncClient | None):
    if not _transcription_slot.acquire(blocking=False):
        yield '{"type":"error","code":503}\n'
        return
    try:
        async for event in _transcription_events(payload, client, show_status=True):
            yield json.dumps(event, ensure_ascii=False) + "\n"
    except HTTPException as exc:
        yield json.dumps({"type": "error", "code": exc.status_code}) + "\n"
    finally:
        _transcription_slot.release()


@app.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(request: Request):
    if VOICE_PROVIDER == "openrouter" and (
        not ALLOW_EXTERNAL_SMOKE or request.headers.get("X-BBAgent-Audio-Scope") != "synthetic-smoke"
    ):
        raise HTTPException(503, "Bank recordings require local speech recognition")
    payload = await _parse_audio(request)
    client = getattr(request.app.state, "openrouter_client", None)
    if "application/x-ndjson" in request.headers.get("accept", ""):
        return StreamingResponse(
            _stream_transcription(payload, client),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    if not _transcription_slot.acquire(blocking=False):
        raise HTTPException(503, "Speech inference is busy")
    try:
        return await _transcribe(payload, client)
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

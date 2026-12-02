from __future__ import annotations

import base64
import json
import sys
import wave
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import httpx
import pytest
from fastapi.testclient import TestClient
from numpy import ndarray

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as voice_app


class FakeWhisperModel:
    init_calls: ClassVar[list[tuple[tuple, dict]]] = []
    transcribe_calls: ClassVar[list[tuple[ndarray, dict]]] = []

    def __init__(self, *args, **kwargs):
        self.__class__.init_calls.append((args, kwargs))

    def transcribe(self, audio_path: ndarray, **kwargs):
        self.__class__.transcribe_calls.append((audio_path, kwargs))
        segments = [
            SimpleNamespace(text=" Переведи 500 BYN "),
            SimpleNamespace(text=" на счёт аренды "),
        ]
        info = SimpleNamespace(language="ru")
        return segments, info


@pytest.fixture(autouse=True)
def reset_whisper(monkeypatch):
    FakeWhisperModel.init_calls.clear()
    FakeWhisperModel.transcribe_calls.clear()
    voice_app.reset_model_cache()
    monkeypatch.setattr(voice_app, "WhisperModel", FakeWhisperModel)
    yield
    voice_app.reset_model_cache()


def wav_audio(seconds: int) -> bytes:
    audio = BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0" * (seconds * 32_000))
    return audio.getvalue()


def test_health_endpoint():
    client = TestClient(voice_app.app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["model"] == "small"
    assert data["device"] == "cpu"
    assert data["compute_type"] == "int8"
    assert data["vad_filter"] is True


def test_transcribe_success_and_model_reuse():
    client = TestClient(voice_app.app)
    resp = client.post(
        "/transcribe",
        files={"file": ("voice.wav", wav_audio(1), "audio/wav")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == "Переведи 500 BYN на счёт аренды"
    assert body["language"] == "ru"
    assert isinstance(body["duration_ms"], int)
    assert body["duration_ms"] == 1000

    assert len(FakeWhisperModel.init_calls) == 1
    args, kwargs = FakeWhisperModel.init_calls[0]
    assert args == ("small",)
    assert kwargs["device"] == "cpu"
    assert kwargs["compute_type"] == "int8"
    assert FakeWhisperModel.transcribe_calls[0][1]["vad_filter"] is True
    assert FakeWhisperModel.transcribe_calls[0][0].shape == (16_000,)

    # Second call reuses the cached WhisperModel instance
    resp2 = client.post(
        "/transcribe",
        files={"file": ("voice2.wav", wav_audio(1), "audio/wav")},
    )
    assert resp2.status_code == 200
    assert len(FakeWhisperModel.init_calls) == 1


def test_transcribe_rejects_empty_file():
    client = TestClient(voice_app.app)
    resp = client.post(
        "/transcribe",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )
    assert resp.status_code == 400


def test_transcribe_stream_exposes_segments_and_one_final_transcript():
    client = TestClient(voice_app.app)
    response = client.post(
        "/transcribe",
        headers={"Accept": "application/x-ndjson"},
        files={"file": ("voice.wav", wav_audio(1), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert [json.loads(line) for line in response.iter_lines()] == [
        {"type": "status", "stage": "decoding"},
        {"type": "status", "stage": "recognizing"},
        {"type": "partial", "text": "Переведи 500 BYN"},
        {"type": "partial", "text": "Переведи 500 BYN на счёт аренды"},
        {"type": "final", "text": "Переведи 500 BYN на счёт аренды", "language": "ru", "duration_ms": 1000},
    ]


def test_transcribe_rejects_oversized_file(monkeypatch):
    monkeypatch.setattr(voice_app, "MAX_UPLOAD_BYTES", 16)
    client = TestClient(voice_app.app)
    resp = client.post(
        "/transcribe",
        files={"file": ("big.wav", b"0" * 32, "audio/wav")},
    )
    assert resp.status_code == 413


def test_transcribe_rejects_non_audio_mime():
    client = TestClient(voice_app.app)
    resp = client.post(
        "/transcribe",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 415

def test_rejects_long_or_invalid_audio_before_inference():
    client = TestClient(voice_app.app)
    for payload in (wav_audio(61), b"invalid"):
        response = client.post(
            "/transcribe", files={"file": ("voice.wav", payload, "audio/wav")}
        )
        assert response.status_code == 422
    assert not FakeWhisperModel.init_calls


@pytest.fixture
def openrouter(monkeypatch):
    monkeypatch.setattr(voice_app, "VOICE_PROVIDER", "openrouter")
    monkeypatch.setattr(voice_app, "ALLOW_EXTERNAL_SMOKE", True)
    monkeypatch.setattr(voice_app, "OPENROUTER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(voice_app, "OPENROUTER_STT_MODEL", "openai/whisper-large-v3")
    monkeypatch.setattr(voice_app, "WHISPER_LANGUAGE", "ru")


def test_openrouter_transcribes_only_valid_audio_with_zdr(openrouter, monkeypatch):
    requests = []

    def handle(request):
        requests.append(request)
        assert str(request.url) == "https://openrouter.ai/api/v1/audio/transcriptions"
        assert request.headers["Authorization"] == "Bearer synthetic-test-key"
        body = json.loads(request.content)
        assert body["provider"] == {"zdr": True, "data_collection": "deny"}
        assert body["model"] == "openai/whisper-large-v3"
        assert body["language"] == "ru"
        assert body["input_audio"]["format"] == "wav"
        with wave.open(BytesIO(base64.b64decode(body["input_audio"]["data"])), "rb") as audio:
            assert (audio.getnchannels(), audio.getframerate(), audio.getnframes()) == (1, 16_000, 16_000)
        return httpx.Response(200, json={"text": " Оплата\n счёта "})

    client_class = httpx.AsyncClient
    monkeypatch.setattr(voice_app.httpx, "AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    with TestClient(voice_app.app) as client:
        assert client.get("/ready").status_code == 200
        assert client.get("/health").json()["provider"] == "openrouter"
        headers = {"X-BBAgent-Audio-Scope": "synthetic-smoke"}
        invalid = client.post("/transcribe", headers=headers, files={"file": ("bad.wav", wav_audio(61), "audio/wav")})
        assert invalid.status_code == 422
        assert not requests
        response = client.post("/transcribe", headers=headers, files={"file": ("private-name.wav", wav_audio(1), "audio/wav")})
    assert response.status_code == 200
    assert response.json() == {"text": "Оплата счёта", "language": "ru", "duration_ms": 1000}
    assert b"private-name.wav" not in requests[0].content
    assert len(requests) == 1
    assert not FakeWhisperModel.init_calls


@pytest.mark.parametrize("upstream", [
    httpx.Response(302, headers={"Location": "https://other.invalid"}),
    httpx.Response(404, json={"error": {"message": "No eligible endpoints"}}),
    httpx.Response(200, json={"text": None}),
])
def test_openrouter_fails_closed(openrouter, monkeypatch, upstream):
    urls = []

    def handle(request):
        urls.append(str(request.url))
        return upstream

    client_class = httpx.AsyncClient
    monkeypatch.setattr(voice_app.httpx, "AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    response = TestClient(voice_app.app).post(
        "/transcribe", headers={"X-BBAgent-Audio-Scope": "synthetic-smoke"},
        files={"file": ("voice.wav", wav_audio(1), "audio/wav")},
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "Speech inference is unavailable"}
    assert urls == ["https://openrouter.ai/api/v1/audio/transcriptions"]
    assert not FakeWhisperModel.init_calls


def test_openrouter_requires_credentials_at_startup(openrouter, monkeypatch):
    monkeypatch.setattr(voice_app, "OPENROUTER_API_KEY", "")
    with pytest.raises(RuntimeError, match="requires an API key"), TestClient(voice_app.app):
        pytest.fail("Voice started without credentials")


def test_openrouter_requires_separate_smoke_opt_in(openrouter, monkeypatch):
    monkeypatch.setattr(voice_app, "ALLOW_EXTERNAL_SMOKE", False)
    with pytest.raises(RuntimeError, match="separate synthetic smoke opt-in"), TestClient(voice_app.app):
        pytest.fail("Voice started with external processing enabled")


@pytest.mark.parametrize("headers", [{}, {"X-BBAgent-Audio-Scope": "bank-local"}])
def test_openrouter_rejects_bank_and_unclassified_audio_before_parsing(openrouter, monkeypatch, headers):
    def unexpected_parse(*_args):
        pytest.fail("External voice backend tried to read bank audio")

    monkeypatch.setattr(voice_app, "_parse_audio", unexpected_parse)
    with TestClient(voice_app.app) as client:
        response = client.post("/transcribe", headers=headers, content=b"bank audio")
    assert response.status_code == 503

from __future__ import annotations

import sys
import wave
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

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

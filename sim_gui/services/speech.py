"""Answers read aloud (Settings -> Voice input, "Reading aloud"). There are two ways. The system's
own voices need no server, and the page does that itself. The other is a speech server the user
names: the text goes to it, and only to it, through the app.

The server is an OpenAI-style one: POST to its address with JSON {model, input, voice, speed,
response_format} answers with the sound (Kokoro-FastAPI, openedai-speech, speaches, LocalAI and
the like). The page sends an answer piece by piece, so the first sound comes soon.
"""
from __future__ import annotations

import base64

MAX_TEXT = 4000
MAX_AUDIO = 30 * 1024 * 1024


def synthesize(values, text):
    """{"audio": base64, "mime": ...} for one piece of text."""
    if not values.get("speech_enabled"):
        raise ValueError("Reading aloud is switched off in Settings")
    url = str(values.get("speech_url") or "").strip()
    if not url:
        raise ValueError("Reading aloud: enter the address of the speech server in Settings")
    text = " ".join(str(text or "").split())[:MAX_TEXT]
    if not text:
        raise ValueError("Reading aloud: there is nothing to read")
    import httpx

    body = {"model": str(values.get("speech_model") or "tts-1"), "input": text,
            "voice": str(values.get("speech_voice") or "alloy"), "response_format": "mp3",
            "speed": round(min(200, max(50, int(values.get("speech_rate") or 100))) / 100, 2)}
    try:
        response = httpx.post(url, json=body, timeout=180)
    except httpx.HTTPError as exc:
        raise ValueError(f"Reading aloud: the server at {url} did not answer ({type(exc).__name__})") from exc
    if response.status_code != 200:
        raise ValueError(f"Reading aloud: the server answered {response.status_code}: {response.text[:200]}")
    if not response.content or len(response.content) > MAX_AUDIO:
        raise ValueError("Reading aloud: the server sent no sound, or more than the app takes")
    mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
    return {"audio": base64.b64encode(response.content).decode("ascii"),
            "mime": mime if mime.startswith("audio/") else "audio/mpeg"}

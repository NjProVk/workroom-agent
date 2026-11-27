"""Voice input (Settings -> Voice input): a recording made on the page, as 16 kHz WAV, goes to the
speech recognition server the user names, and only there. Two kinds of server are known:

  whispercpp  whisper.cpp's own server: POST /inference with the file (whisper-server -m model.bin)
  openai      an OpenAI-style one: POST /v1/audio/transcriptions with file and model
              (faster-whisper-server, speaches, LocalAI and the like)
"""
from __future__ import annotations

import base64

MAX_BYTES = 25 * 1024 * 1024


def transcribe(values, audio):
    if not values.get("voice_enabled"):
        raise ValueError("Voice input is switched off in Settings")
    url = str(values.get("voice_url") or "").strip()
    if not url:
        raise ValueError("Voice input: enter the address of the speech recognition server in Settings")
    try:
        data = base64.b64decode(str(audio or ""), validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Voice input: the recording could not be read") from exc
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Voice input: the recording is empty or longer than the server takes")
    import httpx

    language = str(values.get("voice_language") or "").strip()
    fields = {"response_format": "json", "temperature": "0"}
    if language and language != "auto":
        fields["language"] = language
    if values.get("voice_api") == "openai":
        fields["model"] = str(values.get("voice_model") or "whisper-1")
    try:
        response = httpx.post(url, data=fields, files={"file": ("speech.wav", data, "audio/wav")}, timeout=180)
    except httpx.HTTPError as exc:
        raise ValueError(f"Voice input: the server at {url} did not answer ({type(exc).__name__})") from exc
    if response.status_code != 200:
        raise ValueError(f"Voice input: the server answered {response.status_code}: {response.text[:200]}")
    try:
        body = response.json()
        text = body.get("text") if isinstance(body, dict) else None
    except ValueError:
        text = response.text
    return {"text": " ".join(str(text or "").split())}

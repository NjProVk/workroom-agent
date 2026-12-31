"""Answers read aloud (Settings -> Voice input, "Reading aloud"): by the system's own voices, or
by a speech server the user names, which the text reaches through the app and nowhere else."""
from __future__ import annotations

import base64
import json
import re
import struct
from types import SimpleNamespace

import httpx
import pytest

from sim_gui.services import speech
from sim_gui.services.settings import Settings


def silence(seconds=0.05, rate=8000):
    """A short WAV file of silence."""
    samples = int(seconds * rate)
    return (b"RIFF" + struct.pack("<I", 36 + samples * 2) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", samples * 2) + b"\x00\x00" * samples)


def test_the_app_s_own_window_gives_its_page_the_microphone_and_no_more():
    """It opens where there is no Chrome and no Edge, and voice input was refused there by the app itself."""
    window = pytest.importorskip("sim_gui.qt_window")
    from PySide6.QtWebEngineCore import QWebEnginePermission
    kinds, heard, answers = QWebEnginePermission.PermissionType, [], {}
    window.Window.answer_the_page(SimpleNamespace(page=SimpleNamespace(permissionRequested=SimpleNamespace(connect=heard.append)),
                                                  profile=SimpleNamespace(setNotificationPresenter=lambda _present: None)))
    for kind in (kinds.Notifications, kinds.MediaAudioCapture, kinds.MediaVideoCapture, kinds.MediaAudioVideoCapture, kinds.Geolocation):
        heard[0](SimpleNamespace(permissionType=lambda kind=kind: kind, grant=lambda kind=kind: answers.update({kind: True}), deny=lambda kind=kind: answers.update({kind: False})))
    assert list(answers.values()) == [True, True, False, False, False]


def test_the_text_goes_to_the_named_server_as_an_openai_style_request(monkeypatch):
    sent = {}

    def post(url, json=None, **_values):  # noqa: A002
        sent.update(url=url, body=json)
        return httpx.Response(sent.get("status", 200), content=sent.get("content", b"ID3sound"),
                              headers={"content-type": sent.get("type", "audio/mpeg; rate=24000")})
    monkeypatch.setattr(httpx, "post", post)
    values = {"speech_enabled": True, "speech_url": "http://127.0.0.1:8880/v1/audio/speech", "speech_model": "kokoro",
              "speech_voice": "af_heart", "speech_rate": 125}
    result = speech.synthesize(values, "  Hello,\n   world.  ")
    assert result == {"audio": base64.b64encode(b"ID3sound").decode(), "mime": "audio/mpeg"}
    assert sent["url"] == "http://127.0.0.1:8880/v1/audio/speech"
    assert sent["body"] == {"model": "kokoro", "input": "Hello, world.", "voice": "af_heart", "response_format": "mp3", "speed": 1.25}
    # Left empty, the model and the voice are the names every such server knows; a type that is not sound is not trusted.
    sent["type"] = "application/octet-stream"
    assert speech.synthesize({"speech_enabled": True, "speech_url": "http://127.0.0.1:8880/v1/audio/speech"}, "Hi")["mime"] == "audio/mpeg"
    assert sent["body"]["model"] == "tts-1" and sent["body"]["voice"] == "alloy" and sent["body"]["speed"] == 1.0
    for broken, word in (({**values, "speech_enabled": False}, "switched off"), ({**values, "speech_url": " "}, "address"),):
        with pytest.raises(ValueError, match=word):
            speech.synthesize(broken, "Hello")
    with pytest.raises(ValueError, match="nothing to read"):
        speech.synthesize(values, " \n ")
    sent["status"] = 500
    with pytest.raises(ValueError, match="answered 500"):
        speech.synthesize(values, "Hello")
    sent.update(status=200, content=b"")
    with pytest.raises(ValueError, match="no sound"):
        speech.synthesize(values, "Hello")


def test_the_settings_are_off_as_they_come_and_checked_on_save(tmp_path):
    settings = Settings(tmp_path / "data")
    assert settings.values["speech_enabled"] is False and settings.values["speech_engine"] == "system"
    settings.save({"speech_enabled": True, "speech_engine": "server", "speech_url": " http://127.0.0.1:8880/v1/audio/speech ",
                   "speech_voice": " af_heart ", "speech_rate": "150"})
    assert settings.values["speech_url"] == "http://127.0.0.1:8880/v1/audio/speech"
    assert settings.values["speech_voice"] == "af_heart" and settings.values["speech_rate"] == 150
    for bad in ({"speech_engine": "cloud"}, {"speech_url": "ftp://x"}, {"speech_rate": 500}):
        with pytest.raises(ValueError):
            settings.save(bad)


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def test_markdown_becomes_words_to_say_and_pieces_to_send(page):  # noqa: F811
    said = page.evaluate("""() => SpeechOutput.speakable("## Result\\n\\nThe **total** is `42`: see [the docs](https://example.com/a) "
      + "or https://example.com/b.\\n\\n```python\\nprint('never read')\\n```\\n\\n- first\\n- second\\n\\n| a | b |\\n|---|---|\\n"
      + "<think>hidden</think>Done.")""")
    assert "never read" not in said and "example.com" not in said and "hidden" not in said
    assert not re.search(r"[*`#|]", said)
    assert said.split("\n")[:2] == ["Result", "The total is 42 : see the docs or"] or said.startswith("Result\nThe total is 42")
    assert "first" in said and "second" in said and said.rstrip().endswith("Done.")
    parts = page.evaluate("""() => SpeechOutput.pieces("One. Two! Three? " + "word ".repeat(120) + ". Last.", 100)""")
    assert parts[0] == "One. Two! Three?" and all(len(part) <= 100 for part in parts) and parts[-1].endswith("Last.")
    assert " ".join(parts).count("word") == 120  # nothing is dropped where a long sentence is cut


def test_an_answer_is_read_by_the_speech_server_and_a_second_press_stops(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    answer = page.locator('.message.assistant').first
    answer.hover()
    expect(answer.locator('[data-action="message-speak"]')).to_have_count(0)  # off as it comes
    page.evaluate("sound => { window.__fixture.sound = sound; }", base64.b64encode(silence(1.5)).decode())
    setting(page, speech_enabled=True, speech_engine="server", speech_url="http://127.0.0.1:8880/v1/audio/speech")
    page.evaluate("window.__fixture.emit()")
    answer.hover()
    button = answer.locator('.message-actions [data-action="message-speak"]')
    expect(button).to_have_attribute('title', 'Прочитать вслух')
    button.click()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'speech_synthesize')")
    asked = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'speech_synthesize')[0].args.text")
    assert asked and "```" not in asked and "**" not in asked
    # While it reads, the same button stops it.
    expect(answer.locator('.message-actions [data-action="message-speak"]')).to_have_attribute('title', 'Остановить чтение')
    answer.hover()
    answer.locator('.message-actions [data-action="message-speak"]').click()
    expect(answer.locator('.message-actions [data-action="message-speak"]')).to_have_attribute('title', 'Прочитать вслух')
    assert not [row for row in page.evaluate("window.__fixture.errors || []")]


def test_an_answer_that_has_just_ended_is_read_when_asked_to(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("sound => { window.__fixture.sound = sound; }", base64.b64encode(silence(0.05)).decode())
    setting(page, speech_enabled=True, speech_engine="server", speech_url="http://127.0.0.1:8880/v1/audio/speech", speech_auto=True)
    page.evaluate("window.__fixture.send('attention', { kind: 'finished', id: 'another-chat', title: 'x' })")
    page.wait_for_timeout(200)
    assert not page.evaluate("window.__fixture.calls.some((row) => row.method === 'speech_synthesize')")  # not the open chat
    page.evaluate("window.__fixture.send('attention', { kind: 'finished', id: 'fixture-session', title: 'x' })")
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'speech_synthesize')")
    # Once the sound has ended, the button is the reading one again.
    answer = page.locator('.message.assistant').last
    answer.hover()
    expect(answer.locator('.message-actions [data-action="message-speak"]')).to_have_attribute('title', 'Прочитать вслух')


def test_a_system_voice_is_used_only_when_it_speaks_on_this_computer(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => {
      window.__spoken = [];
      window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };  // the real one takes only real voices
      const voices = [{ name: 'Online Natural', lang: 'ru-RU', localService: false }, { name: 'Local Irina', lang: 'ru-RU', localService: true }];
      Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: {
        getVoices: () => window.__voices || voices, cancel() {},
        speak(utterance) { window.__spoken.push({ text: utterance.text, voice: utterance.voice.name, rate: utterance.rate });
          setTimeout(() => utterance.onend && utterance.onend(), 20); } } });
    }""")
    setting(page, speech_enabled=True, speech_engine="system", speech_rate=150)
    page.evaluate("window.__fixture.emit()")
    answer = page.locator('.message.assistant').first
    answer.hover()
    answer.locator('.message-actions [data-action="message-speak"]').click()
    page.wait_for_function("window.__spoken.length > 0")
    spoken = page.evaluate("window.__spoken")
    assert {row["voice"] for row in spoken} == {"Local Irina"} and spoken[0]["rate"] == 1.5
    assert not page.evaluate("window.__fixture.calls.some((row) => row.method === 'speech_synthesize')")  # nothing left the page
    # With only online voices there is nothing to read with, and the app says so.
    page.wait_for_timeout(100)
    page.evaluate("window.__voices = [{ name: 'Online Natural', lang: 'ru-RU', localService: false }]")
    answer.hover()
    answer.locator('.message-actions [data-action="message-speak"]').click()
    expect(page.locator('.toast')).to_be_visible()


def test_the_voice_page_has_the_settings_for_reading_aloud(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="voice"]').click()
    expect(page.locator('#toggle-speech_enabled')).not_to_be_checked()
    page.locator('#toggle-speech_enabled').check()
    page.locator('#setting-speech_engine').select_option('server')
    page.locator('#setting-speech_url').fill('http://127.0.0.1:8880/v1/audio/speech')
    page.locator('#setting-speech_voice').fill('af_heart')
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'save_settings').pop().args")
    assert saved["speech_enabled"] is True and saved["speech_engine"] == "server" and saved["speech_voice"] == "af_heart"
    assert json.dumps(saved["speech_rate"]) in ("100", '"100"')

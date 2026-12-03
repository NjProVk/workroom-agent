"""Optional OCR through the built-in Windows.Media.Ocr engine (pip extra ``ocr``)."""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from PIL import Image

from ...errors import DesktopError, ErrorCode
from ...geometry import Rect
from ..base import OcrBackend

log = logging.getLogger(__name__)


class WindowsOcr(OcrBackend):
    name = "windows.media.ocr"

    def __init__(self) -> None:
        self._ok: bool | None = None
        self._languages: list[str] = []

    def available(self) -> bool:
        if self._ok is None:
            try:
                from winrt.windows.media.ocr import OcrEngine  # noqa: F401

                langs = OcrEngine.available_recognizer_languages
                self._languages = [langs.get_at(i).language_tag for i in range(langs.size)]
                self._ok = bool(self._languages)
            except Exception as exc:  # ImportError or WinRT failure
                log.debug("Windows OCR unavailable: %s", exc)
                self._ok = False
        return bool(self._ok)

    @property
    def languages(self) -> list[str]:
        self.available()
        return list(self._languages)

    def recognize(self, image: Image.Image, languages: list[str] | None = None) -> list[dict[str, Any]]:
        if not self.available():
            raise DesktopError(
                ErrorCode.UNSUPPORTED,
                "Windows OCR is not available (install the 'ocr' extra and an OCR language pack)",
            )
        result: dict[str, Any] = {}

        def runner() -> None:
            try:
                result["lines"] = asyncio.run(self._recognize(image, languages))
            except BaseException as exc:  # noqa: BLE001
                result["error"] = exc

        t = threading.Thread(target=runner, name="ocr", daemon=True)
        t.start()
        t.join(30)
        if t.is_alive():
            raise DesktopError(ErrorCode.TIMEOUT, "OCR timed out")
        if "error" in result:
            exc = result["error"]
            raise DesktopError(ErrorCode.INTERNAL_ERROR, f"OCR failed: {exc}") from exc
        return result["lines"]

    async def _recognize(self, image: Image.Image, languages: list[str] | None) -> list[dict[str, Any]]:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter

        img = image.convert("RGBA")
        max_dim = int(OcrEngine.max_image_dimension)
        k = 1.0
        if max(img.size) > max_dim:
            k = max_dim / max(img.size)
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
        data = img.tobytes("raw", "BGRA")
        writer = DataWriter()
        writer.write_bytes(data)
        buf = writer.detach_buffer()
        bmp = SoftwareBitmap.create_copy_from_buffer(
            buf, BitmapPixelFormat.BGRA8, img.width, img.height, BitmapAlphaMode.PREMULTIPLIED
        )
        engine = None
        if not languages:
            # Non-Latin engines (e.g. 'ru') also read Latin text well, the 'en' engine turns Cyrillic
            # into garbage - so prefer an installed non-English recognizer by default.
            languages = sorted(self.languages, key=lambda t: t.lower().startswith("en"))
        for tag in languages:
            try:
                lang = Language(tag)
                if OcrEngine.is_language_supported(lang):
                    engine = OcrEngine.try_create_from_language(lang)
                    break
            except Exception:
                continue
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise DesktopError(ErrorCode.UNSUPPORTED, "no OCR language available")
        res = await engine.recognize_async(bmp)
        inv = 1.0 / k
        lines: list[dict[str, Any]] = []
        for line in res.lines:
            words = []
            rect: Rect | None = None
            for word in line.words:
                br = word.bounding_rect
                r = Rect(int(br.x * inv), int(br.y * inv), max(1, int(round(br.width * inv))), max(1, int(round(br.height * inv))))
                rect = r if rect is None else rect.union(r)
                words.append({"text": word.text, "rect": r})
            if rect is not None:
                lines.append({"text": line.text, "rect": rect, "words": words})
        return lines

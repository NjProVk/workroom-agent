"""Full tool output storage with bounded previews, Unicode pagination and raster media."""
from __future__ import annotations

import base64
import ast
import json
import re
from pathlib import Path
import uuid

from .check_commands import heard

COMMANDS = {"run_command", "terminal_run", "ssh_run_command"}
PREVIEW = 4000
MAX_MEDIA = 12 * 1024 * 1024


class Outputs:
    def __init__(self, runtime: Path, project: Path | None = None):
        self.root = Path(runtime).resolve() / "outputs"
        self.project = Path(project).resolve() if project else None
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, identifier: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}\.(txt|png|jpg|webp|gif)", identifier):
            raise ValueError("Invalid output identifier")
        return self.root / identifier

    def raster(self, raw: bytes) -> dict | None:
        if len(raw) > MAX_MEDIA:
            return None
        extension, mime = "", ""
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            extension, mime = "png", "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            extension, mime = "jpg", "image/jpeg"
        elif raw.startswith((b"GIF87a", b"GIF89a")):
            extension, mime = "gif", "image/gif"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            extension, mime = "webp", "image/webp"
        if not extension:
            return None
        identifier = uuid.uuid4().hex + "." + extension
        self.path(identifier).write_bytes(raw)
        return {"id": identifier, "mime": mime, "bytes": len(raw)}

    def capture(self, payload: dict) -> dict:
        result = dict(payload)
        content = result.get("content", "")
        if isinstance(content, str) and content.startswith("<persisted-output>"):
            match = re.search(r"Full output .*? saved to: ([^\r\n]+)", content)
            if match:
                try:
                    full_path = Path(match.group(1).strip()).resolve()
                    if full_path.is_relative_to(self.root.parent) and full_path.is_file() and full_path.stat().st_size <= 64 * 1024 * 1024:
                        content = full_path.read_text(encoding="utf-8")
                except OSError:
                    pass
        media, text = [], []

        def inspect(value, depth=0):
            if depth > 7:
                return
            if isinstance(value, list):
                for item in value[:100]:
                    inspect(item, depth + 1)
            elif isinstance(value, dict):
                if value.get("is_vision_content") and value.get("screenshot_base64"):
                    try:
                        image = self.raster(base64.b64decode(value["screenshot_base64"], validate=True))
                        if image:
                            media.append(image)
                    except (ValueError, TypeError):
                        pass
                # The adapter of the MCP client calls it base64, the protocol itself data.
                if value.get("type") == "image" and (picture := value.get("base64") or value.get("data")):
                    try:
                        image = self.raster(base64.b64decode(picture, validate=True))
                        if image:
                            media.append(image)
                    except (ValueError, TypeError):
                        pass
                for key, item in value.items():
                    if key in {"file_path", "screenshot_path", "path"} and isinstance(item, str):
                        try:
                            path = Path(item).resolve()
                            allowed = path.is_relative_to(self.root.parent) or (self.project and path.is_relative_to(self.project))
                            if allowed and path.is_file() and path.stat().st_size <= MAX_MEDIA:
                                image = self.raster(path.read_bytes())
                                if image:
                                    media.append(image)
                        except OSError:
                            pass
                    elif key == "text" and isinstance(item, str) and item.lstrip().startswith(("{", "[")):
                        try:
                            inspect(json.loads(item), depth + 1)
                        except ValueError:
                            pass
                    elif isinstance(item, (dict, list)):
                        inspect(item, depth + 1)

        structured = content
        if isinstance(content, str) and content.lstrip().startswith(("{", "[")):
            try:
                structured = json.loads(content)
            except ValueError:
                # Some core versions emit str(ToolMessage.content), a Python
                # literal list of MCP blocks instead of JSON. Never use eval.
                if len(content) <= 16 * 1024 * 1024:
                    try:
                        structured = ast.literal_eval(content)
                    except (ValueError, SyntaxError, RecursionError, MemoryError):
                        pass
        inspect(structured)
        if isinstance(structured, dict) and structured.get("is_vision_content"):
            content = "[Image: " + str(structured.get("url", "image")) + "]"
        # An MCP tool's result is a list of blocks: shown as their text, each line on its own, not as
        # the list itself (quotes, "\n" for line breaks, the blocks' ids).
        blocks = isinstance(structured, list) and bool(structured) and all(
            isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str) for item in structured)
        if blocks or (isinstance(structured, list) and any(isinstance(item, dict) and item.get("type") == "image" for item in structured)):
            for item in structured:
                if isinstance(item, dict) and item.get("type") == "image":
                    text.append("[Image]")
                else:
                    text.append(item.get("text", json.dumps(item, ensure_ascii=False)) if isinstance(item, dict) else str(item))
            content = "\n".join(text)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, default=str)
        if result.get("name") in COMMANDS:
            result["heard"] = heard(content)  # its end is not in the chat when it is long
        result.update(content=content[:PREVIEW], result_chars=len(content), result_bytes=len(content.encode("utf-8")))
        if len(content) > PREVIEW:
            identifier = uuid.uuid4().hex + ".txt"
            self.path(identifier).write_text(content, encoding="utf-8", newline="")
            result["output"] = {"id": identifier, "chars": len(content), "bytes": len(content.encode("utf-8")), "preview_chars": PREVIEW}
        if media:
            result["media"] = media[:12]
        return result

    def read(self, identifier: str, offset=0, limit=24000) -> dict:
        path = self.path(identifier)
        if path.suffix != ".txt":
            raise ValueError("This output is not text")
        text = path.read_text(encoding="utf-8")
        offset, limit = max(0, int(offset)), min(48000, max(1, int(limit)))
        chunk = text[offset:offset + limit]
        end = offset + len(chunk)
        return {"text": chunk, "offset": offset, "next_offset": end, "chars": len(text),
                "remaining_chars": max(0, len(text) - end), "remaining_bytes": len(text[end:].encode("utf-8"))}

    def media(self, identifier: str) -> str:
        path = self.path(identifier)
        if path.suffix == ".txt" or path.stat().st_size > MAX_MEDIA:
            raise ValueError("Invalid image output")
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}[path.suffix]
        return "data:" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")

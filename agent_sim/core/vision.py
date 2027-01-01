"""Image messages and tool results shared by every OpenAI-compatible agent."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import mimetypes
from pathlib import Path
import re

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

IMAGE_TYPES = {"image", "image_url", "input_image"}
VISION_UNAVAILABLE = (
    "Image viewing is unavailable for the current model/server in this session. "
    "It does not support image input, its vision encoder is unavailable, or vision_enabled=false. "
    "Image contents have NOT been inspected. Do not call view_image again in this session. "
    "Continue using available text, DOM, accessibility or file tools; if visual inspection is "
    "essential, explain the limitation to the user. Do not guess what the image contains."
)


@dataclass
class VisionState:
    # A mutable object keeps capability state shared by shallow LangChain model copies.
    unavailable: bool = False
    enabled_override: bool | None = None


def is_vision_unsupported_error(exc: Exception) -> bool:
    """Do not turn bad images, context limits, auth or unrelated 400s into capability errors."""
    if getattr(exc, "status_code", None) not in (400, 422):
        return False
    detail = str(exc).casefold()
    patterns = (
        r"without (?:the |a )?(?:vision|image) encoder",
        r"(?:vision|image) encoder.{0,60}(?:not (?:loaded|available|enabled)|unavailable|disabled|missing)",
        r"(?:does not|doesn't) support.{0,45}(?:image|vision)",
        r"(?:model|server).{0,40}(?:cannot|can't|does not|doesn't) (?:process|read|accept) images\b",
        r"(?:image(?:_url| input| inputs| content)?|vision|multimodal).{0,50}(?:not supported|unsupported|not enabled|disabled)",
        r"image_url is only supported by certain models",
        r"(?:does not|doesn't) have.{0,30}(?:vision|image) (?:capabilities|support|encoder)",
        r"text[- ]only (?:model|server)",
    )
    return any(re.search(pattern, detail) for pattern in patterns)


def _vision_data(message):
    if not isinstance(message, ToolMessage) or not isinstance(message.content, str):
        return None
    # Avoid parsing every text tool result (or interpreting arbitrary JSON as an image).
    if '"is_vision_content"' not in message.content:
        return None
    try:
        data = json.loads(message.content)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) and data.get("is_vision_content") else None


def has_images(messages) -> bool:
    return any(_vision_data(message) is not None or (
        isinstance(message.content, list) and any(
            isinstance(block, dict) and block.get("type") in IMAGE_TYPES
            for block in message.content)) for message in messages)


def is_picture(data: str) -> bool:
    """Whether these letters are a picture that models' servers make out, whatever its type is called: PNG, JPEG, GIF, BMP or WebP."""
    try:
        head = base64.b64decode(data.strip()[:24])
    except ValueError:
        return False
    return head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF8", b"BM")) or head[:4] == b"RIFF" and head[8:12] == b"WEBP"


def _untaken(block) -> str:
    """What is said in place of a block of a result that no model's server takes: a file, a drawing, a picture at an address that only
    its own computer knows. Nothing for words and pictures. One such block in a chat made every later request of it fail."""
    kind = block.get("type") if isinstance(block, dict) else ""
    if kind not in IMAGE_TYPES | {"file"}:
        return ""
    link = block.get("image_url") or block.get("url") or ""
    link, mime = str(link.get("url") or "") if isinstance(link, dict) else str(link), str(block.get("mime_type") or block.get("mimeType") or "")
    if kind != "file" and "svg" not in mime + link[:20] and (not link or link.startswith(("http:", "https:", "data:"))):
        return ""
    facts = ", ".join(filter(None, (mime, "" if link.startswith("data:") else link)))
    return f"[{'File' if kind == 'file' else 'Picture'}{': ' + facts if facts else ''}, not sent to the model]"


def _as_url(block) -> dict:
    """A picture's block, in whichever of its shapes, as the one that every server with vision reads."""
    if block.get("image_url"):
        url = block["image_url"]
        return {"type": "image_url", "image_url": url if isinstance(url, dict) else {"url": url}}
    data = block.get("base64") or block.get("data")
    mime = block.get("mime_type") or block.get("mimeType") or "image/png"
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}" if data else str(block.get("url") or "")}}


def _with_pictures(message) -> bool:
    return isinstance(message, ToolMessage) and isinstance(message.content, list) and any(
        isinstance(block, dict) and block.get("type") in IMAGE_TYPES for block in message.content)


def prepare_vision_messages(messages, *, enabled: bool):
    """Never mutate graph history; strip old images as well as the latest attachment."""
    output, attachments = [], []
    for message in messages:
        # Keep all tool replies adjacent, ahead of the generated image/user message.
        if not isinstance(message, ToolMessage) and attachments:
            output.append(HumanMessage(content=attachments))
            attachments = []
        if isinstance(message, ToolMessage) and isinstance(message.content, list) and any(map(_untaken, message.content)):
            message = message.model_copy(update={"content": [{"type": "text", "text": _untaken(block)} if _untaken(block) else block
                                                             for block in message.content]})
        data = _vision_data(message)
        if data is not None:
            path = str(data.get("url") or "")
            b64 = data.get("screenshot_base64")
            if enabled and isinstance(b64, str) and b64:
                mime = data.get("mime_type") or mimetypes.guess_type(path)[0] or "image/png"
                output.append(message.model_copy(update={"content": "Image attached for inspection."}))
                attachments.extend([
                    {"type": "text", "text": f"Attached image: {path}"},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ])
            else:
                notice = VISION_UNAVAILABLE if not enabled else "Image attachment is missing image data."
                output.append(message.model_copy(update={
                    "content": f"{notice}\nFile: {path}", "status": "error"}))
            continue
        if enabled and _with_pictures(message):
            # A server's screenshot: most take a picture only from the user, and some refuse the whole request
            # over one inside a tool's result. It follows the results of its step, as view_image's does.
            pictures = [block for block in message.content if isinstance(block, dict) and block.get("type") in IMAGE_TYPES]
            words = [block.get("text", "") if isinstance(block, dict) else str(block) for block in message.content if block not in pictures]
            output.append(message.model_copy(update={"content": "\n".join([*filter(None, words), "[The picture follows the results of this step.]"])}))
            attachments.extend([{"type": "text", "text": f"The picture that {message.name or 'the tool'} returned:"}, *map(_as_url, pictures)])
            continue
        if not enabled and isinstance(message.content, list):
            content = [block if not isinstance(block, dict) or block.get("type") not in IMAGE_TYPES
                       else {"type": "text", "text": "[Image omitted: vision is unavailable; contents were not inspected.]"}
                       for block in message.content]
            message = message.model_copy(update={"content": content})
        output.append(message)
    if attachments:
        output.append(HumanMessage(content=attachments))
    if not enabled:
        # Override stale instructions that insist on using view_image after a screenshot.
        index = 0
        while index < len(output) and isinstance(output[index], SystemMessage):
            index += 1
        output.insert(index, SystemMessage(content=VISION_UNAVAILABLE))
    return output


def remove_vision_tools(payload, names=None):
    names = {"view_image"} if names is None else names
    tools = payload.get("tools")
    if not isinstance(tools, list):
        return
    remaining = [tool for tool in tools if not (
        isinstance(tool, dict) and tool.get("function", {}).get("name") in names)]
    if len(remaining) == len(tools):
        return
    if remaining:
        payload["tools"] = remaining
        choice = payload.get("tool_choice")
        if isinstance(choice, dict) and choice.get("function", {}).get("name") in names:
            payload["tool_choice"] = "auto"
    else:
        for key in ("tools", "tool_choice", "parallel_tool_calls"):
            payload.pop(key, None)


def create_view_image_tool(llm):
    """A disabled viewer returns useful text without opening or encoding the file."""
    from langchain_core.tools import StructuredTool
    from agent_sim.core.permissions import file_access_call, resolve_file_path

    @file_access_call
    def view_image(file_path: str) -> str:
        if not llm.vision_available:
            return f"{VISION_UNAVAILABLE}\nFile: {file_path}"
        try:
            path = resolve_file_path(file_path, operation="read")
            data = path.read_bytes()
            mime = mimetypes.guess_type(path.name)[0] or "image/png"
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif data.startswith(b"\xff\xd8\xff"):
                mime = "image/jpeg"
            elif data.startswith((b"GIF87a", b"GIF89a")):
                mime = "image/gif"
            elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
                mime = "image/webp"
            return json.dumps({"is_vision_content": True,
                               "screenshot_base64": base64.b64encode(data).decode("ascii"),
                               "mime_type": mime, "url": file_path})
        except OSError as exc:
            return f"Error reading image: {exc}"

    return StructuredTool.from_function(
        func=view_image, name="view_image",
        description=("View an image file on disk if the model/server supports image input. "
                     "If image viewing is unavailable, use available text/DOM tools instead. "
                     "Never guess image contents. Argument file_path: absolute path to the image."),
    )

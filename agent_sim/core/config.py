"""
Configuration for agent_sim.

Sources, the first one wins:
1. AGENT_SIM_* environment variables
2. config.ini (agent_sim/config.ini or ~/.agent_sim/config.ini)
3. The defaults
"""
import configparser
import difflib
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Any, Literal, get_args

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from typing import Annotated

from . import claude, hosts

# Where config.ini is looked for (the first one found is used)
CONFIG_PATHS = [
    Path(__file__).resolve().parent.parent / "config.ini",
    Path.home() / ".agent_sim" / "config.ini",
]
EXAMPLE = Path(__file__).resolve().parent.parent / "config.ini.example"
SECTION = "agent_sim"


class SettingsError(ValueError):
    """config.ini, or an AGENT_SIM_ variable, that cannot be taken as it stands: what is wrong, in the reader's words."""


class Settings(BaseSettings):
    """Agent Sim settings."""

    # Ollama / OpenAI-compatible host (llama-server, OpenRouter, …)
    ollama_host: str = "http://localhost:11434"
    api_provider: Literal["auto", "llamacpp", "strata", "openrouter", "ollama", "anthropic", "openai"] = "auto"
    reasoning_effort: Literal["low", "medium", "high"] = "medium"
    # OpenRouter: how it picks the company that serves the model. sort: "" (its own balance),
    # "throughput", "price" or "latency"; order: provider tags to try first; fallbacks: whether others
    # may serve when those cannot. Sent as the request's `provider` object (build_chat_extra_body).
    openrouter_sort: str = ""
    openrouter_order: Annotated[list[str], NoDecode] = []
    openrouter_fallbacks: bool = True
    # Cache marks for Claude and Qwen through OpenRouter, the models that cache only where they are
    # told (agent_sim/core/prompt_cache.py).
    prompt_cache_marks: bool = False
    vision_enabled: bool = True  # Auto-fallback on unsupported images; false skips image requests
    language: str = ""  # The console's interface language (agent_sim/locales); empty: the system's
    ui_mode: Literal["classic", "tui"] = "classic"
    model: str = "llama3.2"
    embed_model: str = "nomic-embed-text"
    embed_host: str = ""  # Independent Ollama embedding endpoint; no /v1 suffix
    api_key: str = ""  # OpenRouter (and other remote hosts); unused for local llama
    api_key_host: str = ""  # the server api_key was given for, when the app knows it
    use_think: bool = False  # Extended thinking mode (not all models support it)
    plan_read: bool = False  # Agent planning may call read-only file tools

    # Context
    context_window: int = 10  # Legacy option; history is compacted by tokens now
    model_context_tokens: int = 200_000  # Used when the server does not say (or context_auto is off)
    context_auto: bool = True  # Ask the server for the context it runs with (/props, /slots, /api/show)
    # How long the model may send nothing (reading a long prompt, thinking) before a step is given
    # up, in seconds; 0 waits forever. LangChain's own 120 s cut long prompts off on local servers.
    model_silence_timeout: int = 600

    # Generation parameters; empty (None) leaves the server's own default.
    temperature: float | None = 0.6
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    repetition_penalty: float | None = None
    presence_penalty: float | None = None
    frequency_penalty: float | None = None
    max_tokens: int | None = None
    seed: int | None = None
    sampling_extra: str = ""  # Any other request fields, as a JSON object (for example {"typical_p": 0.9})
    context_compression_enabled: bool = False  # Automatic summaries and large-result file previews
    # Agent mode: keep a finished turn whole in the history (tool calls and their results), not only
    # its final answer. The next turn sees everything; the context grows faster. Off, a model that
    # sees only "done" answers in its history starts to answer "done" without calling a tool.
    keep_turn_tools: bool = True
    full_tools_and_skills: bool = True  # Full tool schemas and complete skill descriptions
    external_access_mode: Literal["ask", "allow", "deny"] = "ask"
    compact_trigger_tokens: int = 0  # 0 = compact_trigger_ratio of live model context
    compact_trigger_ratio: float = 0.8  # Share of the context at which automatic compaction starts
    compact_keep_tokens: int = 0
    compact_summary_tokens: int = 0  # 0 = 5% of the context, 2048-12000 tokens
    max_tool_concurrency: int = 10
    deferred_tools_enabled: bool = False  # Full schemas preserve local-model tool calling by default
    command_default_timeout_ms: int = 120_000
    command_max_timeout_ms: int = 600_000
    file_checkpoint_limit: int = 100
    file_checkpointing_enabled: bool = True
    files_sandbox_enabled: bool = True
    skills_catalog_context_tokens: int = 200_000
    skills_catalog_budget_percent: float = 0.01
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0

    # Paths
    files_base_path: str = ""  # Sandbox for file tools; empty = project root
    chroma_path: str = ""  # Empty = ~/.agent_sim/chroma/

    # RAG
    rag_chunk_size: int = 1000
    rag_chunk_overlap: int = 200
    rag_search_k: int = 6
    rag_max_context_chars: int = 16000
    model_info_timeout: float = 1.0

    # WEB
    web_max_chars: int = 120000
    web_max_pre_chars: int = 120000
    web_max_pre_blocks: int = 120000
    web_include_pre_blocks: bool = True

    # Skills (Cursor-compatible SKILL.md packs)
    skills_enabled: bool = True
    skills_path: str = ""  # Extra skills directory; empty = none

    model_config = SettingsConfigDict(env_prefix="AGENT_SIM_")

    @field_validator("ollama_host", "embed_host", mode="before")
    @classmethod
    def _with_a_scheme(cls, value):
        """127.0.0.1:8080/v1 is an address to everybody who writes it."""
        address = str(value or "").strip()
        if not address or re.match(r"[a-z][a-z0-9+.-]*://", address, re.I):
            return address
        plain = hosts.is_local("http://" + address) or re.match(r"[^/]+:(?!443(?:/|$))\d+", address)
        return ("http://" if plain else "https://") + address

    @field_validator("openrouter_order", mode="before")
    @classmethod
    def _names(cls, value):
        """DeepInfra, Together; or a JSON list."""
        if not isinstance(value, str):
            return value
        text = value.strip()
        return json.loads(text) if text.startswith("[") else [name.strip() for name in text.split(",") if name.strip()]

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings,
                                   dotenv_settings, file_secret_settings):
        # INI values are constructor arguments; env must still take priority.
        return env_settings, init_settings, dotenv_settings, file_secret_settings


def _text_of(path: Path) -> str:
    """The file as text, whatever editor saved it (Notepad and PowerShell put a mark before the first line, or write UTF-16)."""
    from agent_sim.core.i18n import t
    data = path.read_bytes()
    try:
        return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise SettingsError(t("settings.encoding", file=path)) from None


def _line_of(text: str, key: str) -> int:
    found = re.search(rf"^[ \t]*{re.escape(key)}[ \t]*[=:]", text, re.I | re.M)
    return text.count("\n", 0, found.start()) + 1 if found else 0


def written_language() -> str:
    """The language line of a config.ini that cannot be read as a whole: its faults are told in that language too."""
    path = get_config_path()
    found = path and re.search(rb"^[ \t]*language[ \t]*=[ \t]*([A-Za-z_-]+)", path.read_bytes(), re.I | re.M)
    return found[1].decode("ascii") if found else ""


def _load_ini_values() -> dict[str, Any]:
    """The values of config.ini, as they are written there."""
    from agent_sim.core.i18n import t
    path = get_config_path()
    if path is None:
        return {}
    text = _text_of(path)
    # Only settings and no [section] line: it is clear what is meant.
    bare = not re.search(r"^[ \t]*\[", text, re.M)
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(f"[{SECTION}]\n{text}" if bare else text)
    except configparser.DuplicateOptionError as error:
        raise SettingsError(t("settings.bad", file=path) + "\n  " + t("settings.twice", line=error.lineno - bare, name=error.option)) from None
    except configparser.DuplicateSectionError as error:
        raise SettingsError(t("settings.bad", file=path) + "\n  " + t("settings.twice", line=error.lineno, name=f"[{error.section}]")) from None
    except configparser.MissingSectionHeaderError:
        raise SettingsError(t("settings.noSection", file=path, name=f"[{SECTION}]")) from None
    except configparser.ParsingError as error:
        lines = text.splitlines()
        rows = [t("settings.notASetting", line=line - bare, text=lines[line - bare - 1].strip()) for line, _ in error.errors]
        raise SettingsError(t("settings.bad", file=path) + "".join("\n  " + row for row in rows)) from None
    if not parser.has_section(SECTION):
        raise SettingsError(t("settings.noSection", file=path, name=f"[{SECTION}]"))
    values: dict[str, Any] = {}
    for key, value in parser[SECTION].items():
        value = re.sub(r"\s+;\s.*$", "", value.strip()).strip()  # a comment after the value
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        field = Settings.model_fields.get(key)
        if not value and field is not None and field.annotation is not str:
            # An empty line: no value of its own. For a generation parameter that says "as the server has it".
            if type(None) not in get_args(field.annotation):
                continue
            value = None
        values[key] = value
    return values


def _in_words(faults: list[tuple[str, Any, str]]) -> str:
    """Every value that cannot be taken, with its line, what stands there and what may stand there. faults: the setting, its
    value and what is expected of it; nothing expected: there is no such setting."""
    from agent_sim.core.i18n import t
    path = get_config_path()
    text = _text_of(path) if path is not None else ""
    rows, in_file = [], False
    for key, value, expected in faults:
        name = next((name for name in os.environ if name.upper() == "AGENT_SIM_" + key.upper()), "")
        line = 0 if name else _line_of(text, key)
        in_file = in_file or bool(line)
        place = t("settings.line", line=line, name=key) if line else name or key
        if expected:
            rows.append((line, f"{place} = {value}: " + t("settings.expected", values=expected)))
            continue
        near = difflib.get_close_matches(key, Settings.model_fields, 1)
        rows.append((line, f"{place}: " + t("settings.unknown") + (" " + t("settings.near", name=near[0]) if near else "")))
    title = t("settings.bad", file=path) if in_file else t("settings.badEnvironment")
    return title + "".join("\n  " + row for _, row in sorted(rows, key=lambda row: row[0]))


def _expected(key: str, told: str) -> str:
    from agent_sim.core.i18n import t
    field = Settings.model_fields.get(key)
    if field is None:
        return ""
    kinds = [kind for kind in (get_args(field.annotation) or (field.annotation,)) if kind is not type(None)]
    if all(isinstance(kind, str) for kind in kinds):
        return ", ".join(kinds)
    return ("true, false" if bool in kinds else t("settings.whole") if int in kinds else t("settings.number") if float in kinds else told)


def get_config_path() -> Path | None:
    """The config.ini in use, or None."""
    for path in CONFIG_PATHS:
        if path.is_file():
            return path
    return None


def get_chroma_path() -> Path:
    """Resolve ChromaDB storage path."""
    s = get_settings()
    if s.chroma_path:
        return Path(s.chroma_path).resolve()
    return Path.home() / ".agent_sim" / "chroma"


def get_files_base_path() -> Path:
    """The folder the agent works in: the setting (/set-project changes it for this console), else the
    folder the console was started from. Never the engine's own: the agent would be editing itself."""
    s = get_settings()
    return Path(s.files_base_path).expanduser().resolve() if s.files_base_path else Path.cwd().resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings instance: config.ini and the environment (the environment wins)."""
    ini = _load_ini_values()
    try:
        settings = Settings(**ini)
    except ValidationError as error:
        raise SettingsError(_in_words([(str(fault["loc"][0]), fault["input"], _expected(str(fault["loc"][0]), fault["msg"]))
                                       for fault in error.errors()])) from None
    from agent_sim.core import sampling
    faults = [(key, value, f"{low}–{high}") for key, (_, low, high) in sampling.FIELDS.items()
              if (value := getattr(settings, key)) is not None and not low <= value <= high]
    try:
        sampling.extra(settings.sampling_extra)
    except ValueError as error:
        faults.append(("sampling_extra", settings.sampling_extra, f'{{"typical_p": 0.9}} ({error})'))
    if faults:
        raise SettingsError(_in_words(faults))
    return settings


def use_full_tool_schemas(settings=None) -> bool:
    settings = settings if settings is not None else get_settings()
    # Keep the previous explicit deferred opt-in compatible with existing configs.
    return bool(getattr(settings, "full_tools_and_skills", True) and
                not getattr(settings, "deferred_tools_enabled", False))


def is_openrouter_host(host: str | None = None) -> bool:
    """True when ollama_host points at OpenRouter."""
    if host is None:
        host = get_settings().ollama_host
    return "openrouter.ai" in (host or "").lower()


def get_api_provider(host: str | None = None) -> str:
    """The server dialect. With "auto": Anthropic, OpenRouter and the known clouds by address, an
    address without a version (/v1) is Ollama. Any other server is asked once what it is (Strata,
    llama.cpp); one that does not say is llama.cpp's kind at home and a plain OpenAI API elsewhere."""
    settings = get_settings()
    if settings.api_provider != "auto":
        return settings.api_provider
    resolved = (host or settings.ollama_host).rstrip("/")
    if claude.is_anthropic(resolved):
        return "anthropic"
    if is_openrouter_host(resolved):
        return "openrouter"
    if hosts.is_cloud(resolved):
        return "openai"
    if not hosts.has_version(resolved):
        return "ollama"
    from agent_sim.core.server_probe import cached_provider
    found = cached_provider(resolved, getattr(settings, "api_key", "") or "")
    return found or ("llamacpp" if hosts.is_local(resolved) else "openai")


def llm_base_url() -> str:
    return hosts.api_base(get_settings().ollama_host)


def embedding_base_url() -> str:
    settings = get_settings()
    if settings.embed_host:
        return settings.embed_host.rstrip("/")
    if get_api_provider() in ("strata", "openrouter", "anthropic", "openai"):
        return "http://localhost:11434"
    return settings.ollama_host.rstrip("/")


def llm_api_key(host: str | None = None) -> str:
    """The configured key, for every server that asks for one. llama.cpp gets it only when it is
    known to be its own (api_key_host): config.ini may hold another server's key."""
    settings = get_settings()
    resolved = settings.ollama_host if host is None else host
    provider = get_api_provider(resolved)
    if provider == "anthropic" and not (settings.api_key or "").strip():
        raise ValueError("Anthropic (Claude) requires an API key")
    own = bool(settings.api_key_host) and settings.api_key_host.rstrip("/") == (resolved or "").rstrip("/")
    if own or provider in ("openrouter", "strata", "anthropic", "openai"):
        return (settings.api_key or "").strip() or "sk-no-key-required"
    return "sk-no-key-required"


def openrouter_provider(settings: Any = None) -> dict[str, Any]:
    """The request's `provider` object for OpenRouter, or {} for its own choice: the companies to
    try first (in that order), only those when fallbacks are off, and how to sort the rest."""
    settings = settings or get_settings()
    provider: dict[str, Any] = {}
    order = [str(tag).strip() for tag in (getattr(settings, "openrouter_order", None) or []) if str(tag).strip()]
    if order:
        provider["order"] = order
        if getattr(settings, "openrouter_fallbacks", True) is False:
            provider["allow_fallbacks"] = False
    sort = str(getattr(settings, "openrouter_sort", "") or "")
    if sort in ("throughput", "price", "latency"):
        provider["sort"] = sort
    return provider


def build_chat_extra_body(
    use_think: bool,
    host: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Keep each server's thinking controls separate (Strata uses reasoning_effort)."""
    provider = get_api_provider(host)
    if provider == "anthropic":
        return claude.thinking(get_settings().reasoning_effort) if use_think else claude.no_thinking()
    if provider == "strata":
        return {"reasoning_effort": get_settings().reasoning_effort if use_think else "none"}
    if provider == "openai":
        # Models that do not reason refuse the field; refused_fields.py leaves it out for them.
        return {"reasoning_effort": get_settings().reasoning_effort} if use_think else {}
    if provider == "openrouter":
        settings = get_settings()
        extra_body: dict[str, Any] = {"usage": {"include": True}}
        if use_think:
            # The chosen depth (it was always "high", whatever Settings said).
            extra_body["reasoning"] = {"effort": settings.reasoning_effort or "medium"}
        else:
            extra_body["reasoning"] = {"enabled": False}
        routing = openrouter_provider(settings)
        if routing:
            extra_body["provider"] = routing
        sid = (session_id or "").strip()
        if sid:
            extra_body["session_id"] = sid
            extra_body["prompt_cache_key"] = sid
        return extra_body

    extra_body: dict[str, Any] = {
        "top_k": 20,
        "min_p": 0.0,
        "repetition_penalty": 1.0,
    }
    if use_think:
        extra_body["reasoning"] = True
        extra_body["reasoning_format"] = "none"
        extra_body["chat_template_kwargs"] = {
            "enable_thinking": True,
            "reasoning_effort": "xhigh",
        }
    else:
        extra_body["chat_template_kwargs"] = {
            "enable_thinking": False,
            "reasoning_effort": "none",
        }
    return extra_body

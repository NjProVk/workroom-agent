"""Choose one of the server's models (arrow keys, Enter)."""
from agent_sim.core.i18n import t

from typing import Optional

import httpx

from agent_sim.core import claude, get_settings
from agent_sim.core.config import get_api_provider, llm_base_url, llm_api_key


def fetch_ollama_models() -> list[str]:
    """The models of an Ollama or OpenAI-compatible server (the old name is kept)."""
    settings = get_settings()
    try:
        ollama = get_api_provider() == "ollama"
        url = f"{settings.ollama_host.rstrip('/')}/api/tags" if ollama else f"{llm_base_url()}/models"
        headers = {} if ollama else {"Authorization": f"Bearer {llm_api_key()}"}
        if claude.is_anthropic(url):
            headers = claude.model_headers(llm_api_key())
        r = httpx.get(url, headers=headers, timeout=5.0)
        r.raise_for_status()
        data = r.json()
        models = data.get("models") or data.get("data") or []
        names = []
        for m in models:
            name = (m.get("id") or m.get("name") or m.get("model")) if isinstance(m, dict) else getattr(m, "name", None) or getattr(m, "model", None)
            if name:
                names.append(name)
        return sorted(set(names))
    except Exception:
        return []


def pick_model_interactive() -> Optional[str]:
    """
    A menu of the server's models (arrow keys, Enter). The chosen model, or None when cancelled.
    """
    try:
        import questionary
    except ImportError:
        print(t("picker.installQuestionary"))
        return None

    models = fetch_ollama_models()
    if not models:
        print(t("picker.noModels"))
        return None

    choice = questionary.select(
        t("picker.chooseModel"),
        choices=models,
        use_arrow_keys=True,
        use_indicator=True,
    ).ask()

    return choice

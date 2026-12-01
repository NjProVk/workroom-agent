"""Discover names without importing every model and its optional dependencies."""
import importlib
from pathlib import Path

_MODELS_DIR = Path(__file__).resolve().parent
_REGISTRY = {}


def list_models() -> list[str]:
    return sorted(p.name for p in _MODELS_DIR.iterdir()
                  if p.is_dir() and not p.name.startswith("_") and (p / "run.py").is_file())


def get_model(name: str):
    if name not in list_models():
        raise KeyError(f"Unknown model: {name}. Available: {list_models()}")
    if name not in _REGISTRY:
        from .base import BaseModel

        mod = importlib.import_module(f"agent_sim.models.{name}.run")
        cls = getattr(mod, "MODEL_CLASS", None)
        if not isinstance(cls, type) or not issubclass(cls, BaseModel):
            raise TypeError(f"Model {name!r} must export a BaseModel subclass as MODEL_CLASS")
        _REGISTRY[name] = cls
    return _REGISTRY[name]


def get_model_dir(name: str) -> Path:
    if name not in list_models():
        raise KeyError(f"Model folder not found: {name}")
    return _MODELS_DIR / name


def __getattr__(name):
    if name in ("BaseModel", "load_prompt_from_model_dir"):
        return getattr(importlib.import_module(".base", __name__), name)
    raise AttributeError(name)


__all__ = ["BaseModel", "load_prompt_from_model_dir", "list_models", "get_model", "get_model_dir"]

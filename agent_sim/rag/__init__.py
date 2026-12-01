"""RAG APIs with no database or embedding imports until first use."""
from importlib import import_module

__all__ = ["RAGManager", "load_document"]


def __getattr__(name):
    module = {"RAGManager": ".manager", "load_document": ".loaders"}.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value

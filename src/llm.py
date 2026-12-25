"""The only place in this project that talks to Ollama.

Why one module: two features need the local model (hints and question
generation). Keeping the client code here means a change in the Ollama package
is fixed once, not twice.

Everything is local: no API key, no account, no internet needed after the model
has been downloaded.
"""

from __future__ import annotations

from typing import Any, Sequence

from src.config import OLLAMA_MODEL


class LLMUnavailable(Exception):
    """Raised when the local model cannot be used at all.

    This is expected, not a bug: the app must keep working with Ollama off.
    """


def _import_ollama() -> Any:
    """Import the ollama package late, so a missing package cannot break startup."""
    try:
        import ollama
    except ImportError as exc:
        raise LLMUnavailable(
            "The 'ollama' package is not installed. Fix it with: "
            "python -m pip install ollama"
        ) from exc
    return ollama


def _as_mapping(item: Any) -> dict[str, Any]:
    """Return a dict, whether the library gave us a dict or a model object."""
    if isinstance(item, dict):
        return item
    data: dict[str, Any] = {}
    for key in ("name", "model", "content"):
        value = getattr(item, key, None)
        if value is not None:
            data[key] = value
    return data


def _reply_text(response: Any) -> str:
    """Read the answer text from either shape ollama-python can return.

    Older versions of the library return a plain dict; newer ones return an
    object with .message.content. Supporting both costs a few lines and means a
    library upgrade cannot break the tool.
    """
    try:
        message = response["message"]
    except (TypeError, KeyError, IndexError):
        message = getattr(response, "message", None)

    if message is None:
        return ""
    if isinstance(message, dict):
        return str(message.get("content") or "").strip()
    return str(getattr(message, "content", "") or "").strip()


def _model_names(listed: Any) -> list[str]:
    """Pull the model names out of ollama.list(), whatever shape it has."""
    try:
        items: Sequence[Any] = listed["models"]
    except (TypeError, KeyError):
        items = getattr(listed, "models", None) or []
    names = []
    for item in items:
        data = _as_mapping(item)
        if "name" in data:
            names.append(str(data["name"]))
        elif "model" in data:
            names.append(str(data["model"]))
    return names


def check_available(model: str = OLLAMA_MODEL) -> tuple[bool, str]:
    """Return (is_ready, message) for a status line in the interface."""
    try:
        ollama = _import_ollama()
    except LLMUnavailable as exc:
        return False, str(exc)

    try:
        listed = ollama.list()
    except Exception as exc:  # noqa: BLE001 - any failure means "not usable"
        return False, (
            f"Ollama is not reachable ({exc}). Start the server with: ollama serve"
        )

    names = _model_names(listed)
    # ollama.list() reports "llama3.2:latest" while we asked for "llama3.2",
    # so compare on the part before the colon.
    if any(name == model or name.split(":")[0] == model for name in names):
        return True, f"Ollama is ready (model: {model})."
    installed = ", ".join(names) if names else "none"
    return False, (
        f"Ollama is running but the model '{model}' is not downloaded. "
        f"Run: ollama pull {model}   (installed: {installed})"
    )


def chat(prompt: str, model: str = OLLAMA_MODEL) -> str:
    """Send one prompt and return the reply text.

    Raises LLMUnavailable if the package is missing or the server is not
    running, so callers can show a friendly message instead of crashing.
    """
    ollama = _import_ollama()
    try:
        response = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as exc:  # noqa: BLE001 - connection errors, missing model, ...
        raise LLMUnavailable(
            f"Could not get a reply from Ollama ({exc}). "
            "Check that 'ollama serve' is running and the model is pulled."
        ) from exc
    return _reply_text(response)

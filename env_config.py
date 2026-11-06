"""Read API keys and model settings from the environment or a local .env file (standard library only).

Order: real environment variables win; otherwise KEY=VALUE lines from `.env` next to this file
(or the path in FIELDNOTE_ENV_FILE). `.env` is git-ignored. Values are never logged or returned
to the browser; callers expose only booleans such as `enabled("OPENAI_API_KEY")`.
"""
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_cache = None


def _env_file():
    return Path(os.environ.get("FIELDNOTE_ENV_FILE") or _ROOT / ".env")


def _load():
    global _cache
    if _cache is None:
        values = {}
        path = _env_file()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip().removeprefix("export ").strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if key:
                values[key] = value
        _cache = values
    return _cache


def get(name, default=None):
    """Value of a setting, or default. Environment variables override .env."""
    value = os.environ.get(name)
    if value:
        return value
    return _load().get(name) or default


def enabled(name):
    """True when the setting has a non-empty value (safe to show to the frontend)."""
    return bool(get(name))


def reload():
    """Forget the cached .env contents (used by tests)."""
    global _cache
    _cache = None

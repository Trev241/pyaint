"""English-keyed translation catalogue.

Every interface string is written in English at the call site and wrapped in
:func:`tr`; the catalogue maps that English text to the chosen language. A key
missing from a catalogue falls back to the English text, so a partial
translation never breaks the interface.
"""

from __future__ import annotations

import ast
import json
import locale
import os
from typing import Dict, Set

DEFAULT_LANGUAGE = "en"

#: Language code -> native name, in the order the selector shows them.
LANGUAGES: Dict[str, str] = {
    "en": "English",
    "pt": "Português",
    "ru": "Русский",
}

#: ``locale`` names on Windows and Linux -> our codes.
_SYSTEM_CODES = {
    "pt": "pt",
    "portuguese": "pt",
    "ru": "ru",
    "russian": "ru",
}

_language = DEFAULT_LANGUAGE
_catalog: Dict[str, str] = {}


def _catalog_path(code: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales", f"{code}.json")


def _load_catalog(code: str) -> Dict[str, str]:
    """Read ``locales/<code>.json``; ``{}`` when missing or invalid."""
    try:
        with open(_catalog_path(code), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def set_language(code: str) -> None:
    """Select a language and load its catalogue (unknown codes mean English)."""
    global _language, _catalog
    _language = code if code in LANGUAGES else DEFAULT_LANGUAGE
    _catalog = _load_catalog(_language)


def current_language() -> str:
    return _language


def tr(text: str, **values) -> str:
    """Translate ``text``; keep English and fill ``{placeholders}`` on miss."""
    translated = _catalog.get(text) or text
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):
        # A translation with a lost or renamed placeholder must not crash.
        return translated


def system_language() -> str:
    """Best guess from the OS locale, limited to the supported languages."""
    try:
        name = locale.getlocale()[0]
    except Exception:  # noqa: BLE001 - locale can fail on odd platforms
        return DEFAULT_LANGUAGE
    if not name:
        return DEFAULT_LANGUAGE
    return _SYSTEM_CODES.get(name.split("_")[0].lower(), DEFAULT_LANGUAGE)


def collect_keys(directory: str) -> Set[str]:
    """Every literal first argument of a ``tr(...)`` call under ``directory``.

    Walks ``*.py`` recursively. Only ``tr("literal")`` counts: f-strings and
    values passed through variables are invisible here on purpose, because a
    catalogue key must be a stable English sentence. Tests that need those
    wrapped use a function per branch instead.
    """
    keys: Set[str] = set()
    for root, _dirs, files in os.walk(directory):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read(), path)
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                func = node.func
                callee = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                if callee != "tr":
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    keys.add(first.value)
    return keys

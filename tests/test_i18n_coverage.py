"""Every user-visible literal must go through tr(), so the catalogue can reach it."""

import ast
import os

#: Constructor/method name -> indexes of the positional arguments that carry text.
UNWRAPPED_TEXT_CALLS = {
    "QLabel": (0,),
    "QPushButton": (0,),
    "PaperButton": (0,),
    "CheckBox": (0,),
    "Section": (0, 1),
    "CollapsibleSection": (0,),
    "setText": (0,),
    "setToolTip": (0,),
    "setPlaceholderText": (0,),
    "setWindowTitle": (0,),
    "setAccessibleName": (0,),
    "setAccessibleDescription": (0,),
    "addItem": (0,),
    "set_placeholder": (0,),
    "_start_task": (0,),
    "pick_points": (2,),
    "show_notice": (0, 2),
    "emit": (0,),
    "warning": (1, 2),
    "critical": (1, 2),
    "information": (1, 2),
    "question": (1, 2),
    # Caption, then the name filter. The globs stay; only the words translate.
    "getOpenFileName": (1, 3),
}

#: Proper nouns and product names that stay as they are.
ALLOWED = {"Pyaint", "MS Paint", "skribbl.io", "Openverse", "Wikimedia Commons"}

UI_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pyaint", "ui"
)

MODULES = tuple(sorted(name for name in os.listdir(UI_DIR) if name.endswith(".py")))


def _call_name(node):
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _is_wrapped(node):
    return isinstance(node, ast.Call) and _call_name(node) == "tr"


def _has_words(node):
    """True for string literals and f-strings that carry actual words."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and any(c.isalpha() for c in node.value)
    if isinstance(node, ast.JoinedStr):
        text = "".join(
            part.value
            for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
        return any(c.isalpha() for c in text)
    return False


def _unwrapped_in(path):
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node)
        indexes = UNWRAPPED_TEXT_CALLS.get(name)
        if indexes is None:
            continue
        for index in indexes:
            if index >= len(node.args):
                continue
            arg = node.args[index]
            if not _has_words(arg):
                continue
            if isinstance(arg, ast.Constant) and arg.value in ALLOWED:
                continue
            found.append((name, index, getattr(arg, "lineno", node.lineno)))
    return found


def test_every_visible_literal_is_wrapped():
    offenders = []
    for name in MODULES:
        for entry in _unwrapped_in(os.path.join(UI_DIR, name)):
            offenders.append((name,) + entry)
    assert offenders == []


def test_both_catalogues_define_every_collected_key():
    import json

    from pyaint.i18n import collect_keys

    keys = collect_keys(UI_DIR)
    locales = os.path.join(os.path.dirname(UI_DIR), "locales")
    for code in ("pt", "ru"):
        with open(os.path.join(locales, f"{code}.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        missing = sorted(keys - set(data))
        assert missing == [], f"{code} is missing: {missing}"

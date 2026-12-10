"""Unit tests for the translation catalogue (headless, no Qt)."""

import locale
import os

import pytest

from pyaint import i18n


@pytest.fixture(autouse=True)
def reset_language():
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def test_unknown_key_falls_back_to_english():
    assert i18n.tr("No such key here") == "No such key here"


def test_values_are_interpolated():
    assert i18n.tr("Drawing {done}/{total}", done=3, total=9) == "Drawing 3/9"


def test_set_language_uses_the_catalogue(monkeypatch):
    monkeypatch.setattr(
        i18n, "_load_catalog", lambda code: {"Find the canvas": "Encontrar a tela"}
    )
    i18n.set_language("pt")
    assert i18n.current_language() == "pt"
    assert i18n.tr("Find the canvas") == "Encontrar a tela"


def test_missing_key_in_catalogue_still_falls_back(monkeypatch):
    monkeypatch.setattr(i18n, "_load_catalog", lambda code: {"a": "b"})
    i18n.set_language("ru")
    assert i18n.tr("Find the canvas") == "Find the canvas"


def test_unknown_language_selects_english(monkeypatch):
    monkeypatch.setattr(i18n, "_load_catalog", lambda code: {"a": "b"})
    i18n.set_language("de")
    assert i18n.current_language() == "en"


@pytest.mark.parametrize(
    "system,expected",
    [
        (("pt_BR", "cp1252"), "pt"),             # what Windows Python returns
        (("Portuguese_Brazil", "1252"), "pt"),   # verbose spelling, tolerated
        (("ru_RU", "cp1251"), "ru"),
        (("Russian_Russia", "1251"), "ru"),
        (("German_Germany", "1252"), "en"),
        ((None, None), "en"),
    ],
)
def test_system_language_maps_to_a_supported_code(monkeypatch, system, expected):
    monkeypatch.setattr(locale, "getlocale", lambda: system)
    assert i18n.system_language() == expected


def test_collect_keys_reads_tr_calls_only(tmp_path):
    module = tmp_path / "sample.py"
    module.write_text(
        'from pyaint.i18n import tr\n\n'
        'A = tr("Wrapped text")\n'
        'B = "Bare text"\n'
        'C = tr(f"Dynamic {A}")\n',
        encoding="utf-8",
    )
    assert i18n.collect_keys(str(tmp_path)) == {"Wrapped text"}


def test_every_language_has_a_catalogue_file():
    for code in i18n.LANGUAGES:
        path = os.path.join(os.path.dirname(i18n.__file__), "locales", f"{code}.json")
        assert os.path.exists(path) or code == "en"

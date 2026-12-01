"""Parser poleceń zmiany planu (C1: „plan da się zmienić prostym poleceniem”)."""
import pytest

from backend.commands import parse


@pytest.mark.parametrize("text, expected", [
    ("coś bliżej", [{"op": "near"}]),
    ("Bez wieczoru", [{"op": "set_to", "time": "18:00"}]),
    ("taniej", [{"op": "cheaper"}]),
    ("za darmo proszę", [{"op": "free"}]),
    ("zamień 2", [{"op": "replace", "target": "2"}]),
    ("zamień drugi punkt", [{"op": "replace", "target": "2"}]),
    ("usuń pierwszy", [{"op": "remove", "target": "1"}]),
    ("usuń ostatni", [{"op": "remove", "target": "-1"}]),
    ("od 14", [{"op": "set_from", "time": "14:00"}]),
    ("do 19:30", [{"op": "set_to", "time": "19:30"}]),
    ("tylko wieczór", [{"op": "kind", "kind": "evening"}]),
    ("dodaj coś", [{"op": "add"}]),
    ("od nowa", [{"op": "reset"}]),
])
def test_polish_commands(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize("text, op", [
    ("something closer", "near"),
    ("no evening", "set_to"),
    ("cheaper", "cheaper"),
    ("ближче", "near"),
    ("дешевше", "cheaper"),
])
def test_english_and_ukrainian(text, op):
    assert parse(text)[0]["op"] == op


def test_replace_by_title_fragment():
    assert parse("zamień jazz jam na coś innego") == [{"op": "replace", "target": "jazz jam"}]


def test_combined_commands():
    ops = [o["op"] for o in parse("coś bliżej i taniej")]
    assert ops == ["near", "cheaper"]


def test_unknown_command_gives_no_ops():
    assert parse("xyz") == []
    assert parse("") == []

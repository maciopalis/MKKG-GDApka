"""Parser prostych poleceń zmiany planu (PL / UA / EN) -> lista operacji.

Celowo bez LLM: deterministyczne reguły na słowach kluczowych. Ten sam format operacji
przyjmuje endpoint modify_plan, więc agent głosowy (ElevenLabs) może wysyłać `ops` wprost.

Operacje:
  {"op": "near"}                       – coś bliżej (zaostrza limit dojazdu od punktu startu)
  {"op": "set_to", "time": "18:00"}    – koniec okna (np. „bez wieczoru”, „do 19”)
  {"op": "set_from", "time": "14:00"}  – początek okna („od 14”, „później”)
  {"op": "cheaper"}                    – taniej
  {"op": "free"}                       – tylko darmowe
  {"op": "kind", "kind": "evening"|"day"}
  {"op": "remove", "target": "2"|"fragment tytułu"}
  {"op": "replace", "target": ...}     – zamień X na coś innego w tym samym czasie
  {"op": "add"}                        – dodaj coś w wolny czas
  {"op": "reset"}
  {"op": "fit_budget"}                 – ułóż plan w budżecie (planer sam pomija najdroższe)
"""
from __future__ import annotations

import re
import unicodedata

ORDINALS = {
    "pierwsz": 1, "drug": 2, "trzeci": 3, "czwart": 4, "piat": 5, "szost": 6,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "перш": 1, "друг": 2, "трет": 3, "четвер": 4, "п'ят": 5,
    "ostatni": -1, "last": -1, "останн": -1,
}


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.replace("ł", "l")


def _has(t: str, *words: str) -> bool:
    return any(w in t for w in words)


def _target(rest: str) -> str | None:
    rest = rest.strip(" :,.!?\"'„”")
    if not rest:
        return None
    m = re.search(r"\b(\d{1,2})\b", rest)
    if m:
        return m.group(1)
    for k, v in ORDINALS.items():
        if k in rest:
            return str(v)
    rest = re.sub(r"^(punkt|punktu|wydarzenie|nr|numer|item|event|пункт)\s*", "", rest)
    return rest or None


def _hour(s: str) -> str:
    h, _, m = s.partition(":")
    return f"{int(h):02d}:{int(m or 0):02d}"


def parse(command: str) -> list[dict]:
    t = norm(command)
    ops: list[dict] = []

    if _has(t, "od nowa", "reset", "przywroc", "cofnij wszystko", "start over", "спочатку", "скинути"):
        return [{"op": "reset"}]

    # zamień / usuń konkretny punkt – sprawdzamy najpierw, bo zawierają nazwy wydarzeń
    m = re.search(r"(zamien|wymien|podmien|replace|swap|замін\w*|змін\w*)\s+(.*)", t)
    if m:
        rest = re.split(r"\s+(na|for|with|на)\s+", m.group(2))[0]
        ops.append({"op": "replace", "target": _target(rest)})
        return ops
    m = re.search(r"(usun|skresl|wyrzuc|remove|delete|drop|прибер\w*|видал\w*)\s+(.*)", t)
    if m:
        ops.append({"op": "remove", "target": _target(m.group(2))})
        return ops

    if _has(t, "blizej", "blisko", "mniej chodzenia", "mniej jezdzenia", "closer", "nearer", "ближче", "поблизу"):
        ops.append({"op": "near"})
    if _has(t, "bez wieczoru", "no evening", "not in the evening", "без вечора", "wroce wczesniej", "wczesniej do domu"):
        ops.append({"op": "set_to", "time": "18:00"})
    if _has(t, "tylko wieczor", "na wieczor", "wieczorem", "evening only", "only evening", "ввечері", "тільки вечір"):
        ops.append({"op": "kind", "kind": "evening"})
    if _has(t, "caly dzien", "na caly dzien", "whole day", "all day", "весь день", "цілий день"):
        ops.append({"op": "kind", "kind": "day"})
    if _has(t, "za darmo", "darmow", "bezplat", "free", "безкошт"):
        ops.append({"op": "free"})
    elif _has(t, "taniej", "tansze", "cheaper", "less money", "дешевше"):
        ops.append({"op": "cheaper"})

    m = re.search(r"\b(od|from|after|po|з|після)\s+(\d{1,2}(?::\d{2})?)\b", t)
    if m:
        ops.append({"op": "set_from", "time": _hour(m.group(2))})
    elif _has(t, "pozniej", "later", "пізніше"):
        ops.append({"op": "set_from", "time": "+120"})
    m = re.search(r"\b(do|until|till|before|przed|до)\s+(\d{1,2}(?::\d{2})?)\b", t)
    if m:
        ops.append({"op": "set_to", "time": _hour(m.group(2))})

    if _has(t, "dodaj", "wiecej", "cos jeszcze", "add", "more", "додай", "більше"):
        ops.append({"op": "add"})

    if _has(t, "bez deszczu", "slonce", "no rain", "sunny", "без дощу"):
        ops.append({"op": "rain", "value": False})
    elif _has(t, "deszcz", "pada", "plan b", "pod dachem", "rain", "indoor", "дощ", "приміщ"):
        ops.append({"op": "rain", "value": True})
    return ops

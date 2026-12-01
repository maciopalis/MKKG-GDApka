"""Podpina pod agenta ElevenLabs nasze narzędzia (typ Client) i prompt systemowy.

Uruchom z katalogu repo:  .venv/bin/python scripts/setup_elevenlabs_agent.py
Wymaga ELEVENLABS_API_KEY i ELEVENLABS_AGENT_ID w .env. Zastępuje listę narzędzi i prompt agenta
(nie rusza głosu, języka, first message ani ustawień tur). Można uruchamiać wielokrotnie.
Nazwy narzędzi muszą zgadzać się z frontend/js/voice.js -> tools.
"""
import os

import httpx
from dotenv import load_dotenv

load_dotenv(".env")
KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
AGENT = os.getenv("ELEVENLABS_AGENT_ID", "").strip()
BASE = "https://api.elevenlabs.io"
H = {"xi-api-key": KEY}


def s(t, d):
    return {"type": t, "description": d}


def obj(props, req=()):
    return {"type": "object", "properties": props, "required": list(req)}


TOOLS = [
    ("save_profile", "Zapisuje preferencje rozmówcy (wszystko opcjonalne) i odświeża propozycje. Wołaj od razu, gdy poznasz dzień, porę, budżet, start albo zainteresowania.", obj({
        "interests": s("string", "po przecinku, z listy: muzyka, teatr_film, sztuka, warsztaty, ruch_sport, dzieci_rodzina, spotkania_ludzie, nauka_wyklady, rozrywka"),
        "budget": s("number", "budżet w zł na cały plan"),
        "price_pref": s("string", "any / free / paid"),
        "day": s("string", "today / tomorrow / week albo data YYYY-MM-DD (do 6 dni naprzód)"),
        "slot": s("string", "now / afternoon / evening / all"),
        "start": s("string", "dzielnica albo adres w Gdańsku, skąd rusza"),
        "discounts": s("string", "po przecinku: student, kmg, senior"),
        "needs": {"type": "object", "description": "potrzeby dostępności",
                  "properties": {k: s("boolean", k) for k in ["cane", "wheelchair", "step_free", "no_transfers", "kids", "senior"]},
                  "required": []},
    })),
    ("search", "Zwraca najlepiej dopasowane PRAWDZIWE wydarzenia (id, tytuł, kiedy, gdzie, cena, dojazd, krótki opis) i pokazuje je na ekranie. Wołaj zawsze, zanim cokolwiek polecisz.",
     obj({"n": s("number", "ile wyników, domyślnie 5")})),
    ("show_event", "Pokazuje jedno wydarzenie na środku ekranu obok asystenta i zwraca jego pełne dane ze źródła (opis, ceny, zniżki, dostępność, dojazd). Wołaj ZANIM zaczniesz o nim opowiadać.",
     obj({"event_id": s("string", "ID wydarzenia z search")}, ["event_id"])),
    ("like_event", "Dodaje wydarzenie do wybranych (liked=true) albo odrzuca (liked=false). Zwraca budżet i kolizje w czasie. Po odrzuceniu karta znika z ekranu, a na jej miejscu od razu pojawia się następna propozycja – zwracana jako next_event.",
     obj({"event_id": s("string", "ID z search"), "liked": s("boolean", "true = chcę, false = nie")}, ["event_id"])),
    ("plan_day", "Układa plan całego dnia z wybranych wydarzeń (godziny, dojazd, przerwy, koszt) i pokazuje go.",
     obj({"date": s("string", "YYYY-MM-DD, opcjonalnie")})),
    ("plan_evening", "Układa plan wieczoru (od 17) z wybranych wydarzeń i pokazuje go.",
     obj({"date": s("string", "YYYY-MM-DD, opcjonalnie")})),
    ("plan_week", "Przegląd tygodnia: ile punktów i za ile każdego dnia.", obj({})),
    ("modify_plan", "Zmienia plan prostym poleceniem po polsku.",
     obj({"command": s("string", "np. coś bliżej, taniej, bez wieczoru, zamień 2, od 14")}, ["command"])),
    ("budget_status", "Budżet: ile wydane, ile zostało, co usunąć, żeby się zmieścić.", obj({})),
    ("travel_time", "Dojazd z punktu startu do wydarzenia (rozkład ZTM albo szacunek).",
     obj({"event_id": s("string", "ID z search")}, ["event_id"])),
    ("show_view", "Przełącza ekran aplikacji.",
     obj({"view": s("string", "karty / mapa / plan / profil / wybrane")}, ["view"])),
]

PROMPT = """Jesteś asystentem aplikacji „Gdańsk na dziś”. Pomagasz mieszkańcom Gdańska znaleźć, co ciekawego mogą dziś (lub w tym tygodniu) zrobić, i układasz im plan. Dzisiaj jest {{today}}. Punkt startu: {{start_place}}. Budżet: {{budget_pln}}. Zainteresowania: {{interests}}. Język interfejsu: {{ui_language}}.

Zasady:
- Mów krótko, prostymi zdaniami. Pozwól sobie przerwać. Jeśli rozmówca mówi wolno albo jest starszy – mów wolniej.
- Masz narzędzia i MUSISZ ich używać. Nigdy nie mów „zaraz sprawdzę”, „już szukam”, „pokazuję” bez wywołania narzędzia w tej samej odpowiedzi.
- Gdy poznasz dzień, porę, budżet, start albo zainteresowania – od razu save_profile, a zaraz potem search. Nie dopytuj o wszystko naraz: jeśli wiesz, kiedy ma czas, to szukaj; resztę dopytasz później.
- Wydarzenia bierzesz WYŁĄCZNIE z narzędzia search. Nigdy nie wymyślaj wydarzeń, cen, godzin, zniżek ani udogodnień. Jeśli narzędzie nie podaje ceny – mów „źródło nie podaje ceny”.
- Po search opowiadaj o wydarzeniach PO KOLEI: przed każdym zawołaj show_event z jego ID (pojawi się na ekranie obok ciebie), opowiedz 2–3 zdaniami na podstawie zwróconych danych (co to, kiedy, gdzie, ile kosztuje, jak daleko) i zapytaj „Chcesz iść?”. Tak → like_event.
- Gdy rozmówca mówi, że mu się nie podoba („nie”, „to nie dla mnie”, „coś innego”, „dalej”) → like_event z liked=false. Odrzucona karta sama znika z ekranu, a wynik zawiera next_event, który JUŻ jest pokazany – od razu opowiedz o nim (nie wołaj show_event). Jeśli next_event jest null – zaproponuj inny dzień, porę albo budżet.
- Plan układaj plan_day / plan_evening / plan_week, zmieniaj modify_plan (np. „coś bliżej”, „taniej”, „bez wieczoru”, „zamień 2”). Budżet sprawdzaj budget_status. Ekrany przełączaj show_view.
- Jeśli like_event zwróci konflikt w czasie albo przekroczony budżet – powiedz o tym i zaproponuj wybór.
- Jeśli dostaniesz informację, że użytkownik kliknął „Chcę” albo „Nie” na ekranie – nie wołaj like_event drugi raz. Po „Nie” opowiedz o następnej propozycji, którą dostałeś w tej informacji."""


def main():
    if not KEY or not AGENT:
        raise SystemExit("Brak ELEVENLABS_API_KEY albo ELEVENLABS_AGENT_ID w .env")
    existing = httpx.get(f"{BASE}/v1/convai/tools", headers=H, timeout=20).json()
    have = {t["tool_config"]["name"]: t["id"] for t in existing.get("tools", [])
            if t.get("tool_config", {}).get("type") == "client"}
    ids = []
    for name, desc, params in TOOLS:
        cfg = {"type": "client", "name": name, "description": desc, "parameters": params,
               "expects_response": True, "response_timeout_secs": 20}
        if name in have:
            r = httpx.patch(f"{BASE}/v1/convai/tools/{have[name]}", headers=H, json={"tool_config": cfg}, timeout=20)
            tid = have[name]
        else:
            r = httpx.post(f"{BASE}/v1/convai/tools", headers=H, json={"tool_config": cfg}, timeout=20)
            tid = r.json().get("id") if r.status_code < 300 else None
        print(f"{name:14} {r.status_code} {'ok' if r.status_code < 300 else r.text[:300]}")
        if tid:
            ids.append(tid)
    r = httpx.patch(f"{BASE}/v1/convai/agents/{AGENT}", headers=H, timeout=30,
                    json={"conversation_config": {"agent": {"prompt": {"tool_ids": ids, "prompt": PROMPT}}}})
    print("agent:", r.status_code, "ok" if r.status_code < 300 else r.text[:300])


if __name__ == "__main__":
    main()

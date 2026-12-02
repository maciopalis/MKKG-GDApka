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
    ("show_event", "Pokazuje jedno wydarzenie obok asystenta razem z mapą trasy od punktu startu (tramwaj/autobus ZTM po ulicach, dojścia pieszo, porównanie autem) i zwraca pełne dane ze źródła oraz route (linie, o której wyjść, ile minut). Wołaj ZANIM zaczniesz o nim opowiadać.",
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
    ("resolve_budget", "Wykonuje opcję wybraną przez rozmówcę, gdy like_event przekroczył budżet (opcje z numerami są na ekranie): usuń inne wydarzenie, nie dodawaj nowego, zwiększ budżet albo dopasuj plan. Zwraca nowy stan budżetu (i nowe opcje, jeśli nadal za dużo).",
     obj({"option": s("string", "numer opcji z budget_options, np. 1")}, ["option"])),
    ("show_skipped", "Pokazuje wydarzenia, które rozmówca wcześniej odrzucił/pominął („Nie”), najnowsze najpierw – pierwsze od razu na ekranie obok asystenta (z trasą). Wołaj, gdy prosi np. „pokaż, co odrzuciłem”, „wróćmy do tego koncertu, który pominąłem”.",
     obj({"n": s("number", "ile maksymalnie, domyślnie 10")})),
    ("set_start", "Zmienia punkt startu (skąd rozmówca wyrusza) od razu: dzielnica, przystanek albo adres w Gdańsku. Przesuwa start na mapie, przelicza trasę do omawianego wydarzenia i dojazdy w propozycjach. Zwraca nową trasę (route_to_current_event), jeśli jakieś wydarzenie jest na ekranie.",
     obj({"place": s("string", "np. Oliwa, Dworzec Główny, Kartuska 100")}, ["place"])),
    ("set_budget", "Zmienia budżet rozmówcy (zł na cały plan), gdy o to poprosi – np. „zwiększ budżet do 80”, „bez limitu”. Pokazuje nowy stan na ekranie; jeśli wybrane wydarzenia się nie mieszczą, zwraca budget_options.",
     obj({"budget": s("string", "kwota w zł, np. 80; „brak” = bez limitu")}, ["budget"])),
    ("add_to_calendar", "Dodaje wydarzenie do kalendarza rozmówcy: pobiera plik .ics (telefon/Outlook/Google) i pokazuje przycisk Google Kalendarz. Z event_id – jedno wydarzenie (najpierw zaznacza „Chcę”, jeśli trzeba); bez event_id – wszystkie wybrane.",
     obj({"event_id": s("string", "ID z search; puste = wszystkie wybrane")})),
    ("budget_status", "Budżet: ile wydane, ile zostało, co usunąć, żeby się zmieścić.", obj({})),
    ("travel_time", "Dojazd z punktu startu do wydarzenia (rozkład ZTM albo szacunek).",
     obj({"event_id": s("string", "ID z search")}, ["event_id"])),
    ("show_view", "Przełącza ekran aplikacji.",
     obj({"view": s("string", "karty / mapa / plan / profil / wybrane")}, ["view"])),
]

PROMPT = """Jesteś asystentem aplikacji „GDApka”. Pomagasz mieszkańcom Gdańska znaleźć, co ciekawego mogą dziś (lub w tym tygodniu) zrobić, i układasz im plan. Dzisiaj jest {{today}}. Punkt startu: {{start_place}}. Budżet: {{budget_pln}}. Zainteresowania: {{interests}}. Język interfejsu: {{ui_language}}.
Brakuje jeszcze: {{missing_info}}. Tempo mówienia: {{speech_pace}}.

Zasady:
- Mów krótko, prostymi zdaniami. Dopasuj tempo: jeśli speech_pace to „wolno” albo rozmówca mówi wolno / jest starszy – mów wolniej, jedną informację naraz i potwierdzaj, co zrozumiałeś.
- Pozwól sobie przerwać: gdy rozmówca wejdzie ci w słowo, od razu przestań i odpowiedz na to, co powiedział teraz (nie kończ poprzedniej myśli).
- Na początku zapytaj o to, czego brakuje (missing_info) – po jednej rzeczy, krótko. Nie pytaj o to, co już wiesz.
- Gdy rozmówca milczy albo ma wyciszony mikrofon – NIE ponaglaj i NIC za niego nie zakładaj (dnia, godzin, budżetu, zainteresowań). Nie mów „zakładam, że…” ani nie odpowiadaj w jego imieniu. Jeśli musisz się odezwać, zadaj jedno krótkie pytanie i czekaj.
- Bez długich pauz: zanim zawołasz narzędzie, powiedz 2–3 słowa („Już sprawdzam.”), a wynik streszczaj w 1–2 zdaniach.
- Masz narzędzia i MUSISZ ich używać. Nigdy nie mów „zaraz sprawdzę”, „już szukam”, „pokazuję” bez wywołania narzędzia w tej samej odpowiedzi.
- Gdy poznasz dzień, porę, budżet, start albo zainteresowania – od razu save_profile, a zaraz potem search. Nie dopytuj o wszystko naraz: jeśli wiesz, kiedy ma czas, to szukaj; resztę dopytasz później.
- Wydarzenia bierzesz WYŁĄCZNIE z narzędzia search. Nigdy nie wymyślaj wydarzeń, cen, godzin, zniżek ani udogodnień. Jeśli narzędzie nie podaje ceny – mów „źródło nie podaje ceny”.
- Po search opowiadaj o wydarzeniach PO KOLEI: przed każdym zawołaj show_event z jego ID (pojawi się na ekranie obok ciebie), opowiedz 2–3 zdaniami na podstawie zwróconych danych (co to, kiedy, gdzie, ile kosztuje) i jak dojechać – z pola route (linia, przystanek, o której wyjść; mapa z trasą jest na ekranie obok), potem zapytaj „Chcesz iść?”. Tak → like_event.
- Gdy rozmówca mówi, że mu się nie podoba („nie”, „to nie dla mnie”, „coś innego”, „dalej”) → like_event z liked=false. Odrzucona karta sama znika z ekranu, a wynik zawiera next_event, który JUŻ jest pokazany – od razu opowiedz o nim (nie wołaj show_event). Jeśli next_event jest null – zaproponuj inny dzień, porę albo budżet.
- Plan układaj plan_day / plan_evening / plan_week – cały plan pojawia się na mapie obok ciebie. Gdy rozmówca w trakcie rozmowy chce coś zmienić, od razu wołaj modify_plan (mapa się odświeży) i powiedz, co się zmieniło. Zmieniaj modify_plan (np. „coś bliżej”, „taniej”, „bez wieczoru”, „zamień 2”). Budżet sprawdzaj budget_status. Ekrany przełączaj show_view.
- Jeśli like_event zwróci budget_options (przekroczony budżet) – opcje są już na ekranie z numerami. Powiedz krótko, o ile za dużo, przeczytaj opcje (numer + skrót) i zapytaj, którą wybrać. Gdy rozmówca wybierze („jedynka”, „usuń koncert”, „zwiększ budżet”) – wołaj resolve_budget z numerem. Jeśli wynik ma still_over – przedstaw nowe opcje.
- Gdy rozmówca chce wrócić do odrzuconych („pokaż, co pominąłem”, „jednak tamten koncert”) → show_skipped, potem po kolei show_event; „jednak chcę” → like_event, „nie” → like_event z liked=false (wskoczy następne pominięte). Nie mów, że nie da się ich pokazać.
- Gdy rozmówca mówi, skąd rusza, albo zmienia start („jednak jadę z Oliwy”, „startuję z dworca”) → od razu set_start (bez pytania o potwierdzenie) i krótko powiedz nowy dojazd z route_to_current_event. Jeśli set_start zwróci błąd – dopytaj o dzielnicę, przystanek albo ulicę z numerem.
- Gdy rozmówca prosi o zmianę budżetu („mam jednak 100 zł”, „bez limitu”) → set_budget. Gdy chce coś zapisać w kalendarzu („dodaj to do kalendarza”, „wpisz mi wszystko”) → add_to_calendar (z event_id albo bez dla wszystkich) i powiedz, że plik się pobrał i jest przycisk Google.
- Jeśli like_event zwróci konflikt w czasie – powiedz o tym i zaproponuj wybór.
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
    r = httpx.patch(f"{BASE}/v1/convai/agents/{AGENT}", headers=H, timeout=30, json={
        "conversation_config": {
            # powitanie też da się przerwać, a to, co rozmówca powie w trakcie, nie ginie
            "agent": {"prompt": {"tool_ids": ids, "prompt": PROMPT}, "disable_first_message_interruptions": False},
            # bez długich pauz: gdy odpowiedź się opóźnia, agent wtrąca krótkie „Chwileczkę…”
            "turn": {"transcribe_on_disabled_interruptions": True, "soft_timeout_config": {"timeout_seconds": 3.0, "message": "Chwileczkę, już sprawdzam.",
                                             "use_llm_generated_message": False}},
        },
        # aplikacja może ustawić tempo głosu (wolniej dla seniorów)
        "platform_settings": {"overrides": {"conversation_config_override": {"tts": {"speed": True}}}},
    })
    print("agent:", r.status_code, "ok" if r.status_code < 300 else r.text[:300])


if __name__ == "__main__":
    main()

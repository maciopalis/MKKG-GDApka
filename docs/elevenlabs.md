# Asystent głosowy ElevenLabs – konfiguracja

Kod jest gotowy: pulsująca kula w prawym dolnym rogu otwiera szklany panel, a panel łączy się z agentem
ElevenLabs. W panelu „mówi” Neptun z Fontanny Neptuna (broda rusza się w rytm głosu agenta). Wydarzenie, o którym
agent opowiada (narzędzie `show_event`), pojawia się na środku obok asystenta (na telefonie nad nim). Agent sam woła nasze narzędzia (*client tools*), więc karty, plan i mapa zmieniają się na ekranie
w trakcie rozmowy (wymóg C2: głos + obraz).

**C2 – co robi aplikacja:** dopytuje o braki (`missing_info`), daje sobie przerwać (`onInterruption`), zmienia plan
w trakcie rozmowy (`modify_plan` → mapa odświeża się na żywo), bez długich pauz (krótkie „Chwileczkę…” po 3 s,
statusy narzędzi). Obok asystenta jest szklana **mapa na żywo**: start 🏠 i trasa do omawianego wydarzenia
(tramwaj/autobus ZTM po kształtach tras GTFS, dojścia pieszo po ulicach – OSRM/OpenStreetMap, porównanie autem),
a po `plan_*` cały plan. **Tempo**: dla seniorów / „Duży tekst” / przycisk „🐢 Mów wolniej” głos jest wolniejszy
(TTS speed 0.85) i agent mówi krótszymi zdaniami; wiek nie jest wysyłany – tylko `speech_pace`.

## 1. Klucze w `.env` (nigdy w gicie)

```
ELEVENLABS_API_KEY=sk_...        # ElevenLabs → Developers → API Keys
ELEVENLABS_AGENT_ID=agent_...    # ElevenLabs → Agents → Twój agent → ID w adresie / ustawieniach
```

Po zmianie `.env` **zrestartuj serwer** (Ctrl+C i `uvicorn backend.main:app --reload --host 0.0.0.0`).

- Klucz API zostaje na serwerze. Przeglądarka pobiera z `/api/voice/session` tylko jednorazowy podpisany adres rozmowy.
- Bez klucza, z samym `ELEVENLABS_AGENT_ID`, zadziała tylko agent **publiczny** (bez uwierzytelniania).
- Sprawdzenie: `curl localhost:8000/api/voice/config` → `{"configured": true, "auth": "signed"}`.

**Mikrofon działa tylko przez `https` albo na `localhost`.** Na telefonie przez `http://172.16.x.x:8000`
przeglądarka zablokuje mikrofon. Użyj tunelu, np. `cloudflared tunnel --url http://localhost:8000`,
i otwórz adres `https://…trycloudflare.com`.

## 2. Agent w panelu ElevenLabs (Agents → Create agent)

- **Język**: polski. W panelu agenta można też włączyć angielski. Przy ukraińskim interfejsie aplikacja przekazuje agentowi polski jako język rozmowy.
- **Głos**: ciepły, spokojny; mówi wolniej i prościej do seniorów (to jest w prompcie niżej).
- **First message**: `Cześć! Jestem asystentem GDApki. Masz trochę wolnego czasu? Powiedz, kiedy i ile chcesz wydać, a coś znajdę.`
- **Security**: włącz *Enable authentication* (wtedy działa tylko przez nasz podpisany adres).

### Szybkie odpowiedzi + czas na zastanowienie

W panelu agenta → **Advanced** (nazwy mogą się trochę różnić między wersjami panelu):
- **Turn eagerness** → **Normal** albo **Eager**. Agent odpowiada szybko po tym, jak skończysz mówić.
  *Nie ustawiaj „Patient”*: wtedy agent długo czeka i wydaje się, że „myśli”.
- **Turn timeout** → ok. **10 s**. Tyle agent czeka w ciszy, zanim zapyta, czy jesteś.
- **Silence end call timeout** → np. **60 s**, żeby rozmowa nie kończyła się sama.
- **LLM**: szybki model (wolniejszy model = dłuższe „myślenie”).

Czas na zastanowienie daje aplikacja, przyciskiem mikrofonu w panelu:
- **przytrzymaj = mówisz**. W trakcie trzymania wysyłamy agentowi „użytkownik jest aktywny” (`sendUserActivity`),
  więc pauza w środku zdania nie oddaje mu głosu;
- **puść = koniec wypowiedzi**. Mikrofon się wycisza i agent od razu odpowiada (na ekranie: „Myślę…”);
- **krótkie dotknięcie = włącz/wyłącz słuchanie** (tryb bez trzymania). Na komputerze to samo spacją.

W trakcie pracy narzędzi panel pokazuje, co agent robi („Szukam wydarzeń…”, „Układam plan…”).

### Prompt systemowy (wklej i dopasuj)

```
Jesteś asystentem aplikacji „GDApka”. Pomagasz mieszkańcom Gdańska znaleźć, co ciekawego mogą dziś
(lub w tym tygodniu) zrobić, i układasz im plan. Dzisiaj jest {{today}}. Punkt startu: {{start_place}}.
Budżet: {{budget_pln}}. Zainteresowania: {{interests}}. Język interfejsu: {{ui_language}}.

Zasady:
- Mów krótko, prostymi zdaniami. Pozwól sobie przerwać. Jeśli rozmówca mówi wolno albo jest starszy – mów wolniej.
- Dopytuj o braki: kiedy ma czas, skąd rusza, ile chce wydać, co lubi, czy ma potrzeby (laska, wózek, dzieci).
  Gdy coś wiesz – od razu zapisz to narzędziem save_profile.
- Wydarzenia bierzesz WYŁĄCZNIE z narzędzia search. Nigdy nie wymyślaj wydarzeń, cen, godzin, zniżek ani udogodnień.
  Jeśli narzędzie nie podaje ceny – mów „źródło nie podaje ceny”.
- Gdy rozmówca czegoś chce – wołaj like_event z ID z search. Plan układaj plan_day / plan_evening / plan_week,
  zmieniaj modify_plan (np. „coś bliżej”, „taniej”, „bez wieczoru”, „zamień 2”). Budżet sprawdzaj budget_status.
- Pokazuj na ekranie to, o czym mówisz: show_view (karty, mapa, plan, profil). Plan pojawia się na mapie sam.
- Po search NIE mów „pokazuję” bez narzędzia. Opowiadaj o wydarzeniach PO KOLEI: zanim zaczniesz mówić o danym
  wydarzeniu, zawołaj show_event z jego ID. Ekran pokaże je obok rozmowy, a Ty dostaniesz opis ze źródła.
  Opowiedz 2–3 zdaniami (co to jest, kiedy, gdzie, ile kosztuje, jak daleko) wyłącznie na podstawie tych danych,
  potem zapytaj „Chcesz iść?”. Tak → like_event, nie → like_event z liked=false i następne.
- Jeśli przyjdzie informacja, że użytkownik kliknął „Chcę” na ekranie – nie dodawaj tego drugi raz.
- Jeśli like_event zwróci konflikt w czasie albo przekroczony budżet – powiedz o tym i zaproponuj wybór.
```

## 3. Narzędzia (Tools → Add tool → **Client**), „Wait for response” = ON

**Bez narzędzi agent tylko obiecuje („zaraz sprawdzę…”) i nic nie pokazuje.** Można je dodać ręcznie według tabeli
albo jednym poleceniem (używa klucza z `.env`, tworzy 11 narzędzi typu Client i podpina je pod agenta razem
z promptem z sekcji wyżej; głosu, języka i ustawień tur nie zmienia):

```
.venv/bin/python scripts/setup_elevenlabs_agent.py
```

Nazwy muszą być **dokładnie** takie, bo w kodzie są w `frontend/js/voice.js` → `tools`.

| Nazwa | Opis dla agenta | Parametry |
|---|---|---|
| `save_profile` | Zapisuje preferencje rozmówcy i odświeża propozycje. | `interests` (string, po przecinku: muzyka, teatr_film, sztuka, warsztaty, ruch_sport, dzieci_rodzina, spotkania_ludzie, nauka_wyklady, rozrywka), `budget` (number, zł na cały plan), `price_pref` (string: any / free / paid), `day` (string: today / tomorrow / week albo data YYYY-MM-DD do 6 dni naprzód), `slot` (string: now / afternoon / evening / all), `start` (string: dzielnica albo adres w Gdańsku), `needs` (object: cane, wheelchair, step_free, no_transfers, kids, senior – boolean), `discounts` (string: student, kmg, senior). Wszystkie opcjonalne. |
| `search` | Zwraca najlepiej dopasowane prawdziwe wydarzenia (id, tytuł, kiedy, gdzie, cena, dojazd) i pokazuje karty. | `n` (number, domyślnie 5) |
| `like_event` | Dodaje wydarzenie do wybranych (albo odrzuca). Zwraca, ile zostało z budżetu i kolizje w czasie. | `event_id` (string, wymagany – ID z search), `liked` (boolean, domyślnie true) |
| `plan_day` | Układa plan całego dnia z wybranych (godziny, dojazd, przerwy, koszt) i pokazuje go na ekranie i mapie. | `date` (string YYYY-MM-DD, opcjonalnie) |
| `plan_evening` | Jak wyżej, ale tylko wieczór (od 17). | `date` (opcjonalnie) |
| `plan_week` | Przegląd tygodnia: ile punktów i za ile każdego dnia. | – |
| `modify_plan` | Zmienia plan prostym poleceniem po polsku. | `command` (string, np. „coś bliżej”, „taniej”, „bez wieczoru”, „zamień 2”, „od 14”) |
| `budget_status` | Budżet: ile wydane, ile zostało, co usunąć, żeby się zmieścić. | – |
| `travel_time` | Dojazd z punktu startu do wydarzenia (rozkład ZTM albo szacunek). | `event_id` (string, wymagany) |
| `show_event` | Pokazuje jedno wydarzenie obok rozmowy (karta „O tym mówię” + wierzch talii) i zwraca jego pełne dane ze źródła: opis, cenę normalną/ulgową, zniżki, pod dachem, dostępność, dojazd. Wołaj ZANIM zaczniesz o nim opowiadać. | `event_id` (string, wymagany – ID z search) |
| `show_view` | Przełącza ekran. | `view` (string: karty / mapa / plan / profil / wybrane) |

Wiek i płeć **nie są wysyłane** do ElevenLabs (zostają w przeglądarce). Agent dostaje tylko datę, start,
budżet i zainteresowania jako *dynamic variables*.

# CLAUDE.md – Hackathon BEST Coding Marathon: „Gdańsk na dziś”

Komunikuj się z zespołem po polsku. Jesteśmy na hackathonie: liczy się działające demo na żywo, szybkie iteracje i to, żeby main był zawsze uruchamialny.
Pełna treść zadania: `docs/zadanie.md` – przeczytaj ją przed planowaniem większych zmian.

## Zadanie w skrócie
Cyfrowy pomocnik mieszkańca Gdańska: „Mam trochę wolnego czasu. Co ciekawego mogę dziś zrobić?”
Persony z zadania: pani Krystyna 68 l. (Orunia, laska, bez przesiadek, zwykły telefon), Kuba 21 l. (akademik Wrzeszcz, 0 zł, od 18:00), Nowakowie (Morena, dzieci 4 i 9, wózek, deszcz), Olena 34 l. (Przymorze, lepiej UA/EN niż PL).

## NASZ KONCEPT (ustalony przez zespół)
**Core: „Tinder dla wolnego czasu”** – użytkownik przesuwa karty z prawdziwymi wydarzeniami/miejscami, a z polubionych powstaje plan.

1. **Ankieta startowa (krótka, kilka kroków, bez instrukcji)** – klikana albo głosowa (ElevenLabs):
   - zainteresowania, wiek, płeć (opcjonalna, z „wolę nie podawać”),
   - budżet na wyjście + możliwy budżet miesięczny,
   - lokalizacja startowa (dzielnica/przystanek),
   - status uprawniający do zniżek: student, Karta Mieszkańca Gdańska (+ inne ulgi, np. senior),
   - potrzeby: dostępność (laska, wózek, bez schodów, bez przesiadek), język (PL/UA/EN), dzieci.
2. **Swipe** – karta pokazuje: co, kiedy, gdzie, cena (normalna/ulgowa wg źródła), odległość i czas dojazdu, pod dachem?, bariery, link do źródła.
   - Prawo = chcę, lewo = nie. Zawsze także duże przyciski (nie tylko gesty) – dostępność.
   - Swipe'y aktualizują ranking (prosty deterministyczny scoring: zainteresowania, budżet, dystans, czas, pogoda, potrzeby).
   - Obok swipe'a widok listy/mapy polubionych (wymóg B3: lista lub mapa).
3. **Plany z polubionych** (deterministyczny planer, punkty się nie nakładają):
   - plan na jeden wieczór, plan całego dnia, plan tygodniowy,
   - godziny, dojazd komunikacją/pieszo, przerwy, łączny koszt vs budżet (tygodniowy/miesięczny),
   - zmiana planu prostym poleceniem: „coś bliżej”, „bez wieczoru”, „taniej”, „zamień X”,
   - **plan B na deszcz** dla każdego punktu na zewnątrz (pogoda: Open-Meteo) + zamiennik, gdy coś odpada.
4. **Ceny i zniżki** – pokazuj cenę normalną i ulgową TYLKO, jeśli podaje je źródło. Zniżkę dla studenta/KMG stosuj wyłącznie, gdy źródło ją wymienia; w przeciwnym razie „brak danych o zniżce”. Nigdy nie wyliczaj ani nie zgaduj zniżek.

**Featury (po core):**
- **Wspólne wyjście** – zaproszenie znajomego do planu / „match”, gdy dwie osoby polubią to samo wydarzenie. Na demo tylko prawdziwe konta zespołu, żadnych wymyślonych użytkowników.
- **Rozmowa głosowa ElevenLabs** – ankieta prowadzona rozmową. Żeby dostać punkty C2, agent musi też SAM wołać nasze narzędzia: `save_profile`, `search`, `plan_*`, `modify_plan`, `travel_time`, `weather`; dopytuje o braki, daje sobie przerwać, zmienia plan w trakcie rozmowy; docelowo plan aktualizuje się na mapie na żywo (głos + obraz). Same odczytywanie wyników = 0 pkt.

## ZASADY NIENARUSZALNE (złamanie = 0 pkt)
1. Każde wydarzenie/miejsce pochodzi z prawdziwego źródła i ma `source_url`. Nigdy nie generuj wydarzeń ani danych udających prawdziwe.
2. AI NIE dopisuje brakujących pól (cena, zniżka, godzina, udogodnienia, dostępność). Brak w źródle → `null` → w UI „brak danych”.
3. LLM tylko parsuje zapytania/polecenia i wybiera rekordy z bazy po ID. Waliduj, że każde ID istnieje w bazie.
4. Klucze tylko w `.env` (w `.gitignore`). Aktualny `.env.example` z samymi nazwami kluczy.
5. Projekt uruchamia się według README. Przed scrapowaniem sprawdź regulamin/robots.txt; preferuj RSS/ICS/JSON/API zamiast HTML.
6. Dane osobowe (wiek, płeć, status) – minimalnie, opcjonalnie, lokalnie; nie wysyłaj ich nigdzie bez potrzeby.

## Punktacja (100 pkt) i jak koncept ją pokrywa
- B1 (3) ≥3 źródła → wspólny format | B2 (3) propozycje na dziś (czas, start, budżet, zainteresowania) = swipe | B3 (3) lista/mapa z kiedy/gdzie/ile/jak daleko/link. Bez B1–B3 jury może nie liczyć C.
- C1 (0–9) plany: 3 = bez nakładania się; 6 = + dojazd i przerwy; 9 = + zmiana prostym poleceniem.
- C2 (0–9) agent ElevenLabs – patrz wyżej.
- C3 (3) tryb uproszczony/duży tekst + bariery (schody, winda, toaleta, pętla indukcyjna) – tylko ze źródła.
- C4 (3) deszcz → pod dachem; gdy coś odpada → zamiennik.
- Jury: UX 14, trafność 14, kreatywność 14, dostępność 9, jakość techniczna 8, prezentacja 8.
**Kolejność prac:** B1 (scrapery + format) → ankieta + swipe + lista/mapa (B2/B3) → plan wieczoru/dnia (C1 do 6) → pogoda/plan B (C4) → modify_plan (C1 do 9) → tryb uproszczony + bariery (C3) → plan tygodniowy + budżet miesięczny → ElevenLabs (setup zacząć równolegle od początku) → wspólne wyjście (ostatnie).

## Wspólny format rekordu (Event/Place)
id, title, description, start (ISO, Europe/Warsaw), end, venue_name, address, lat, lon, district,
price_normal, price_reduced, is_free, currency, discounts[] {type: student|kmg|senior|inna, price, source_text},
category, tags[], indoor (bool|null), age_min, languages[],
accessibility {step_free, elevator, toilet, induction_loop} (każde bool|null), source, source_url, fetched_at.
Nieznane = null. Nigdy nie zgaduj.

## Architektura (propozycja – potwierdź z zespołem)
- `scrapers/` – moduł na źródło → normalizacja → wspólny magazyn (SQLite/JSON) + skrypt odświeżania.
- Backend API; te same endpointy są narzędziami agenta ElevenLabs (webhook tools – potrzebny publiczny URL: tunel lub deploy):
  `save_profile`, `search`/`next_cards`, `swipe`, `plan_evening`, `plan_day`, `plan_week`, `modify_plan`, `travel_time`, `weather`.
- Frontend: ankieta → swipe → lista/mapa polubionych → plan; tryb uproszczony (duży tekst, duże przyciski, mniej opcji); PL/UA/EN.
- Planer: deterministyczny (okna czasowe, budżet, czas dojazdu, przerwy, pogoda).
- Pogoda: Open-Meteo (bez klucza). Komunikacja: otwarte dane ZTM Gdańsk (GTFS) lub API routingu – sprawdź aktualne źródła; awaryjnie szacunek z odległości, oznaczony „szacunkowo”. Geokodowanie: Nominatim/OSM (1 req/s, własny User-Agent, cache).

## Źródła danych (z zadania – zweryfikuj dostępność)
Kluby i domy sąsiedzkie, kluby sportowe, Trójmiasto.pl – Kultura, Gdański Archipelag Kultury, wydarzenia UG, wydarzenia PG, Otwarty IKM, Nadbałtyckie Centrum Kultury, gr3miasto.pl, WBP w Gdańsku, Jestem z Gdańska – Wydarzenia.

## Sposób pracy
- Małe commity, czytelne opisy; nie psuj maina przed demo; gałąź na osobę/feature, merge często.
- Po każdym większym kroku: krótkie podsumowanie, co działa, co dalej.
- README: (a) jak uruchomić, (b) opis i dla kogo, (c) własne funkcjonalności – jaki problem i dla kogo (swipe, zniżki, plan tygodniowy, wspólne wyjście, ankieta głosowa), (d) źródła danych.
- Repo publiczne, nazwa „[NAZWA DRUŻYNY] - [NAZWA PROJEKTU]”. Oceniany jest ostatni commit przed końcem czasu.

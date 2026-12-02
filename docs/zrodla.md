# Źródła danych GDApki

Aktywne źródła i ich rolę w aplikacji zestawiono także w [README](../README.md#d-źródła-danych).

| Źródło | Dostęp | robots / regulamin | Co realnie podaje | Status |
|---|---|---|---|---|
| Trójmiasto.pl /imprezy | HTML listingu dziennego `dzien,YYYY-MM-DD,miasto,gdańsk.html` (2 strony bez AJAX-a) + schema.org Event w JSON-LD; filtry `wstepwolny`, `dladzieci` i listingi kategorii | `/imprezy/` dozwolone; zablokowane `/_ajax/`, `/ajax/`, `/*.ical`, `/bilety_online/`. `Content-Signal: search=yes, ai-input=yes, ai-train=no`. [Regulamin portalu](https://www.trojmiasto.pl/regulaminy/Regulamin-Portalu-Trojmiasto-pl-reg8.html) | tytuł, data, godziny (także kilka seansów), miejsce, adres z kodem (LD), cena lub zakres („bilety 109 - 139 zł”), kategoria i typy. ceny i ulgi ze stron szczegółów, jeśli podaje je źródło | ✅ `scrapers/trojmiasto.py` |
| GAK gak.gda.pl | HTML `/kalendarz-wydarzen/` (miesiąc) + strona wydarzenia: data, godzina, wstęp, adres z dzielnicą, „dla kogo” | brak ograniczeń (Yoast) | jw.; wydarzenia cykliczne mają zakres dat bez listy dni (wtedy „sprawdź dni w źródle”). REST `wp/v2/placowki` = domy kultury | ✅ `scrapers/gak.py` |
| gdansk.pl/wydarzenia | HTML listy (~48) + szczegóły: Data, Godzina, Miejsce, Organizator, opis | dozwolone. API `api2.multimediagdansk.pl` wymaga JWT z ciasteczka → **nie używamy** | brak ceny w polu (tylko w opisie → bierzemy wyłącznie „wstęp wolny/bezpłatny” z tekstu); miejsce to nazwa, bez adresu | ✅ `scrapers/gdansk_pl.py` |
| Otwarty IKM (sprawdzone 1.12.2026: brak nadchodzących wydarzeń, treści UA z 2023) | WP REST `/wp-json/wp/v2/theevent` (103), `theactivities`, `theucraine` | dozwolone | data i miejsce tylko w treści HTML, dużo archiwum | ⏳ kandydat (treści UA dla Oleny) |
| PG pg.edu.pl/wydarzenia | HTML: lista + strona wydarzenia; daty w `<time datetime>`, godziny w nagłówku, JSON-LD Event | dozwolone (robots: blokady tylko /admin, /search, /user) | ~7 wydarzeń/mies.; wykłady, warsztaty, konferencje; JSON-LD zawsze z adresem uczelni (adres z opisu ma pierwszeństwo); brak cen | ✅ `scrapers/pg.py` |
| WBP | WP REST, wydarzenia jako wpisy | dozwolone | brak struktury | ✖ |
| NCK nck.org.pl | HTML [kalendarza](https://www.nck.org.pl/pl/kalendarium) | kalendarz dostępny dla scraperów | daty, godziny, miejsca i linki do wydarzeń w Gdańsku | ✅ `scrapers/nck.py` |
| UG | `/wydarzenia` → 404 | – | – | ✖ |
| gr3miasto.pl | brak sekcji wydarzeń | – | – | ✖ |
| jestemzgdanska.pl | program Karty Mieszkańca (pakiety ulg) | – | źródło zniżek KMG, nie wydarzeń | ⏳ |
| OpenStreetMap (Nominatim / Overpass) | geokodowanie; tagi `wheelchair`, `toilets:wheelchair` | polityka: 1 req/s, User-Agent, cache | współrzędne, dzielnica; dostępność miejsc (C3) | ✅ geokodowanie i dostępność na podstawie tagów OSM |

Żadne źródło wydarzeń nie podaje w strukturze dostępności (schody, winda, toaleta, pętla) ani tego, czy wydarzenie jest pod dachem → `null` / „brak danych”, dopóki nie wzbogacimy miejsc danymi z OSM (z linkiem do obiektu OSM jako źródłem).

| ZTM Gdańsk – rozkład GTFS (CKAN `tristar`) | zip 21 MB, aktualizowany codziennie; `calendar_dates`, `trips` (z `wheelchair_accessible`), `stop_times`, `stops`, `routes`, `shapes` | licencja CC-BY, `/dataset/` dozwolone w robots.txt (zablokowane tylko `/api/`) | linie 10 tramwajowych + 83 autobusowe, 15 dni do przodu, niskopodłogowość kursu | ✅ `backend/transit.py` |

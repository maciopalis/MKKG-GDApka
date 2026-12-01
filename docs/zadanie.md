# V Edycja Best Coding Marathon – SmartApp: Gdańsk na dziś

## 1. Wprowadzenie

Gdańsk oferuje mieszkańcom bardzo wiele możliwości spędzania czasu wolnego: koncerty, spektakle, wystawy, warsztaty, zajęcia sportowe, spotkania i wydarzenia rodzinne, a także zajęcia w domach kultury, bibliotekach, muzeach i klubach sąsiedzkich.

Informacje o nich są jednak rozproszone. Każda instytucja publikuje je na swojej stronie, w swoim kalendarzu i swoimi kanałami. Wielu z nas ma wolny czas, ale nie ma ochoty przekopywać się przez to wszystko. A nawet gdy coś znajdziemy, okazuje się, że jest za daleko, za drogo albo nie dla nas.

## 2. Zadanie

Stwórzcie codziennego cyfrowego pomocnika mieszkańca, który zamiast kolejnej listy wydarzeń odpowiada na jedno proste pytanie:

**„Mam trochę wolnego czasu. Co ciekawego mogę dziś zrobić w Gdańsku?”**

Odpowiedź ma uwzględniać, ile ktoś ma czasu, skąd rusza, ile może wydać, co lubi i czego potrzebuje. Tematyka aktywności jest dowolna, od sportu i muzyki po imprezy i rękodzieło.

Rozwiązanie ma być dla każdego mieszkańca Gdańska, nie tylko dla seniorów. Dużym atutem będzie jednak uwzględnienie potrzeb osób 60+, osób o niższych kompetencjach cyfrowych i osób ze szczególnymi potrzebami.

### Plan całego dnia

Najbardziej czekamy na pomocnika, który ułoży cały dzień. Użytkownik mówi, skąd rusza, ile ma czasu i pieniędzy, a dostaje gotowy plan z godzinami, dojazdem i pomysłem na wypadek deszczu.

Przykład: *„Mieszkam na Zaspie, mam wolne od 12 do 20, chcę wydać maksymalnie 50 zł, lubię muzykę i chcę się trochę poruszyć.”* Aplikacja proponuje wtedy np. zajęcia ruchowe w pobliżu, przejazd tramwajem, obiad i warsztaty albo koncert wieczorem, z godzinami, kosztami i planem B na deszcz.

### Przykładowi użytkownicy

Projektujcie z myślą o konkretnych ludziach. Kilka przykładów, ale nie musicie się do nich ograniczać:

| Persona | Kim jest | Jej pytanie |
|---|---|---|
| Pani Krystyna, 68 lat | mieszka sama na Oruni, ma zwykły telefon komórkowy, chodzi o lasce i nie lubi przesiadek | „Co mogę dziś po południu zrobić niedaleko domu, żeby nie siedzieć sama?” |
| Kuba, 21 lat | student, mieszka w akademiku we Wrzeszczu, budżet 0 zł | „Mam wolne od 18, nie mam kasy. Co się dzieje?” |
| Rodzina Nowaków | Morena, dwoje dzieci (4 i 9 lat), wózek, wolna sobota | „Gdzie spędzić sobotę z dziećmi, jeśli ma padać?” |
| Olena, 34 lata | od roku w Gdańsku, Przymorze, lepiej mówi po ukraińsku i angielsku niż po polsku | „Chcę poznać ludzi i miasto. Gdzie mogę pójść w tym tygodniu?” |

## 3. Wymagania

Każdemu wymaganiu odpowiada liczba punktów. Jeśli rozwiązanie nie spełnia któregoś z wymagań podstawowych, jury może nie przyznać punktów za funkcjonalności zaawansowane. Za wymagania jest łącznie 33 pkt.

Po zrealizowaniu wymagań rozwijajcie projekt według własnej wizji. Najbardziej zależy nam na waszych pomysłach i przemyślanym projekcie.

Swoje funkcjonalności opiszcie w README i pokażcie na prezentacji. Napiszcie, jaki problem rozwiązują i dla kogo. Ocenimy je w kryteriach Kreatywność oraz Trafność i przydatność (sekcja 4).

### A. Wymagania ogólne

- Forma rozwiązania jest dowolna: aplikacja webowa, mobilna, desktopowa lub inna.
- Propozycje pochodzą z prawdziwych danych. Każde wydarzenie lub miejsce ma link do źródła. Za wymaganie, w którym rozwiązanie podsuwa wydarzenia wymyślone przez AI, przyznajemy 0 pkt. AI nie może też dopisywać brakujących informacji, np. ceny, godziny czy udogodnień. Jeśli źródło ich nie podaje, pokażcie „brak danych”.
- Pierwszą propozycję da się dostać w kilku krokach, bez czytania instrukcji.

### B. Podstawowe funkcjonalności

| | Funkcjonalność | Pkt |
|---|---|---:|
| B1 Dane z wielu źródeł | Wydarzenia i aktywności z co najmniej 3 źródeł sprowadzone do wspólnego formatu: co, kiedy, gdzie, ile kosztuje, kategoria, link. | 3 |
| B2 Propozycje na dziś | Odpowiedź na pytanie „co mogę dziś zrobić?”, która uwzględnia co najmniej: dostępny czas, punkt startu, budżet i zainteresowania. | 3 |
| B3 Czytelna prezentacja | Propozycje na liście lub mapie, przy każdej: kiedy, gdzie, ile kosztuje, jak daleko i link do źródła. | 3 |

### C. Zaawansowane funkcjonalności

| | Funkcjonalność | Pkt |
|---|---|---:|
| C1 Plan całego dnia | Po podaniu, skąd użytkownik rusza (wystarczy dzielnica lub przystanek), w jakich godzinach i za ile, rozwiązanie układa harmonogram dnia. 3 pkt: harmonogram z kolejnością i godzinami, w którym punkty się nie nakładają. 6 pkt: dodatkowo dojście lub dojazd komunikacją i przerwy. 9 pkt: dodatkowo plan da się zmienić prostym poleceniem, np. „coś bliżej” albo „bez wieczoru”. | 0–9 |
| C2 Asystent głosowy ElevenLabs | Agent oparty na ElevenLabs Agents rozmawia z użytkownikiem i sam korzysta z waszych narzędzi (wyszukiwanie, plan dnia, dojazd). Samo odczytywanie wyników na głos to 0 pkt. 3 pkt: agent prowadzi rozmowę po polsku i wywołuje co najmniej jedno wasze narzędzie. 6 pkt: dodatkowo dopytuje o brakujące informacje, zmienia plan w trakcie rozmowy, daje sobie przerwać i odpowiada bez długich pauz. 9 pkt: dodatkowo łączy głos z obrazem (np. pokazuje plan na mapie w trakcie rozmowy), a głos i sposób mówienia agenta są dopasowane do rozmówcy. | 0–9 |
| C3 Dostępność | Z rozwiązania skorzysta osoba bez sprawności cyfrowej, np. przez tryb uproszczony lub duży tekst. Propozycje zawierają informacje o barierach, np. schody, winda, toaleta, pętla indukcyjna. | 3 |
| C4 Plan B | Rozwiązanie bierze pod uwagę pogodę i zmiany: przy deszczu proponuje aktywności pod dachem, a gdy coś odpada, podsuwa zamiennik. | 3 |

## 4. Ocena rozwiązania

| Kryterium | Pkt | Najniżej | Pośrodku | Najwyżej |
|---|---:|---|---|---|
| Projekt i doświadczenie użytkownika: jak przemyślana jest droga od pytania do gotowej propozycji | 14 | trzeba instrukcji, łatwo się zgubić | poprawne, ale typowe | od pytania do planu w kilku krokach, przemyślane dla różnych użytkowników |
| Trafność i przydatność: czy propozycje naprawdę pasują do człowieka | 14 | przypadkowe propozycje | sensowne, ale pomijają część potrzeb, np. budżet lub dojazd | użytkownik naprawdę by z nich skorzystał |
| Kreatywność: jak nieszablonowe jest podejście | 14 | kolejna lista wydarzeń | ciekawe pomysły w szczegółach | podejście, którego nie widzieliśmy |
| Dostępność i inkluzywność | 9 | tylko dla osób sprawnych cyfrowo | częściowo uwzględnia różne potrzeby | skorzysta z niego też senior czy osoba słabo znająca polski |
| Jakość techniczna | 8 | demo się sypie | działa z drobnymi błędami | działa stabilnie na żywo, na aktualnych danych |
| Prezentacja i obrona | 8 | nieczytelna, drużyna nie umie wyjaśnić rozwiązania | czytelna, część odpowiedzi niepewna | jasna pod każdym aspektem |

Łącznie można zdobyć 100 pkt: 33 pkt za wymagania i 67 pkt za kryteria.

Przy remisie decyduje jury.

## 5. Korzystanie z AI

Możecie korzystać z narzędzi AI, takich jak ChatGPT, Claude czy Copilot, zarówno przy pisaniu kodu, jak i w samym rozwiązaniu.

- Jeśli używacie modelu językowego w aplikacji, propozycje muszą pochodzić z zebranych danych. Model nie może sam wymyślać wydarzeń ani dopisywać cen i godzin, których nie ma w źródle. Jury sprawdzi linki do źródeł.

## 6. Przydatne materiały

Możecie korzystać z dowolnych ogólnodostępnych źródeł danych. Przed pobieraniem danych ze strony sprawdźcie jej regulamin. Linki podane będą również na serwerze discord.

**Wydarzenia i aktywności przykładowe:**

- Kluby i domy sąsiedzkie
- Kluby sportowe
- Trójmiasto.pl – Kultura
- Gdański Archipelag Kultury
- Najbliższe wydarzenia – Uniwersytet Gdański
- Wydarzenia – Politechnika Gdańska
- Otwarty IKM
- Nadbałtyckie Centrum Kultury
- gr3miasto.pl
- Wojewódzka Biblioteka Publiczna w Gdańsku
- Jestem z Gdańska – Wydarzenia

## 7. Instrukcja przesyłania

1. Na początku wydarzenia załóżcie repozytorium na GitHubie w formacie `[NAZWA DRUŻYNY] - [NAZWA PROJEKTU]`.
2. Klucze, np. do ElevenLabs, trzymajcie w pliku `.env` dodanym do `.gitignore`.
3. Projekt powinien dać się uruchomić według README. Oceniamy go jednak na podstawie demo na żywo i kodu w repozytorium. Dodajcie plik `.env.example` z nazwami potrzebnych kluczy, bez ich wartości. Klucze do testów wyślijcie jury na kanale waszej drużyny na Discordzie i usuńcie je po wydarzeniu. Jeśli możecie, dodajcie też wersję online albo gotowy plik do uruchomienia, np. w zakładce Releases na GitHubie.
4. Dodajcie README, a w nim:

   - a. jak uruchomić projekt,
   - b. krótki opis rozwiązania i dla kogo jest,
   - c. wasze własne funkcjonalności, z opisem, jaki problem rozwiązują i dla kogo,
   - d. z jakich źródeł danych korzystacie.

5. Do końca czasu na pracę wyślijcie link do repozytorium na kanale waszej drużyny na Discordzie oraz upewnijcie się, że repozytorium jest publiczne. Oceniamy ostatni commit sprzed tej godziny.

## 8. Kredyty ElevenLabs

Każdy uczestnik dostaje od ElevenLabs miesiąc planu Creator za darmo. Kod odbieracie przez ich serwer na Discordzie:

1. Dołączcie do serwera ElevenLabs na Discordzie.
2. Wejdźcie na kanał #coupon-codes i kliknijcie „Start Redemption”.
3. Wybierzcie nasze wydarzenie i podajcie e-mail, którego użyliście przy zapisie na hackathon.
4. Bot wyśle wam kod.

Szczegóły, film z instrukcją i linki do dokumentacji są w Hacker Guide ElevenLabs, który znajdziecie też na naszym Discordzie. Z problemami technicznymi piszcie na kanał #hackathon-support na serwerze ElevenLabs.

## 9. Prezentacja rozwiązań

Drużyny przedstawiają projekty podczas prezentacji. Po każdej jury ma czas na pytania.

- Zwycięzców wyłaniamy na podstawie punktów przyznanych przez jury.

Prezentacje wyślijcie na oliwia.pawledzio@best.gdansk.pl (link/slajdy).
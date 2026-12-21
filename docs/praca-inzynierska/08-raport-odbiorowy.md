# 8. Odbiór wersji demonstracyjnej

21 grudnia 2026 r. · kod aplikacji z backendu `1ba5844` i Fluttera `2cc2f0e`. Zmiany etapu 8 obejmują test integracyjny, skrypty odtworzenia środowiska oraz dokumentację. Brak zmian funkcji użytkowych, algorytmów, schematu w kodzie i sekretów.

**Decyzja.** Można zamrozić kod do prezentacji na danych syntetycznych. Ocenę odniesiono do [wymagań odtworzonych z opisu autorki i implementacji](01-wymagania.md). Nie dysponowano oryginałem APD do formalnego porównania punkt po punkcie. Zapis aktywności i samopoczucia, analiza zależności oraz propozycje wykorzystujące quiz, przyjemność i zmiany nastroju są zaimplementowane. Dowody dotyczą działania na kontrolowanych danych. Nie wykazują skutku zdrowotnego ani subiektywnej trafności dla populacji. Zobacz [walidację algorytmów](06-testy-i-wyniki.md), [ograniczenia ochrony danych](07-prywatnosc-i-cykl-zycia-konta.md) i [instrukcję pokazu](08-demonstracja-ios.md).

## Protokół prób

| Próba | Wynik | Warunki i interpretacja |
|---|---|---|
| Backend | 255 zaliczonych, 0 pominiętych, 5 ostrzeżeń | PostgreSQL 16.14 i lokalny Mailpit. Pierwszy przebieg 25,30 s, odtworzenie skryptem 103,25 s. Te same przypadki. Ostrzeżenia dotyczą TestClient/httpx i konfiguracji path_separator Alembica. |
| Flutter | 68 zaliczonych w 20 s | Czysty eksport Git, zależności offline, flutter test --no-pub -r expanded. Analiza flutter analyze --no-pub --no-fatal-infos zgłosiła 23 uwagi informacyjne bez ostrzeżeń i błędów. |
| iOS, pierwotny test | FAIL po 43 min 38 s | Ostatni odczyt B zwrócił 401 zamiast 200. Serwer odświeżył sesję aplikacji A, usunął A z 204 i odrzucił jego tokeny. Po długiej przerwie test używał pierwotnego tokenu dostępowego B o ważności 10 minut. Nie sprawdzał wtedy odświeżenia B. |
| iOS, niezmieniony test | PASS w 60 s | Powtórzenie na czystym środowisku przeszło wszystkie kroki, w tym odczyt B po usunięciu A. |
| iOS, rozszerzony test | PASS w 1 min 45 s, test `c1582ba` | Sprawdzenie odświeżenia A i B, identyfikatora B i historii. |
| Przygotowanie pokazu | PASS | Test --check potwierdził migrację, import, rejestrację, wiadomość, logowanie, 6 wpisów i wyniki analizy oraz dostępność zależności. |

**Osobna próba rozruchu.** Dwa pierwsze uruchomienia skryptu prezentacji zakończyły się przed kompilacją klienta. W drugiej próbie zarejestrowano błąd wyszukiwania Simulator.app. W lokalnym Xcode 27.1 jest dostępny DeviceHub. Po uruchomieniu urządzenia skrypt otwiera je przez DeviceHub. Po poprawce potwierdzono ponownie dane, kompilację Xcode, połączenie flutter run z urządzeniem i zakończenie przez q z kodem 0. Nie oceniano wizualnie okna DeviceHub ani nie przeprowadzano ręcznej prezentacji. Pełne interakcje testowano oddzielnie przez integration_test.

Próby E2E iOS stanowią kolejne wykonania jednego scenariusza na symulatorze iPhone 17 Pro z iOS 26.2. Brak pominiętych przypadków w zestawach automatycznych. Nie badano dostarczania poczty zewnętrznej, logowania rzeczywistym Google ani działania na telefonie fizycznym. Dla ochrony danych i powtarzalności testowano lokalną pocztę i symulowanego dostawcę OAuth w testach komponentowych.

**Powtórzenie backendu.** Z katalogu activity_app_backend uruchomić `bash docs/praca-inzynierska/regresja-postgres.sh` po przygotowaniu .venv, zależności i obrazów wymienionych w instrukcji pokazu. [Skrypt](regresja-postgres.sh) kopiuje bieżące źródła i testy bez .env. W kopii tymczasowej zamienia starsze połączenia SQLite na osobne bazy PostgreSQL, usuwa opcje SQLite i PRAGMA, przenosi wyzwalacz testu uszkodzenia danych do PL/pgSQL i toleruje różnice wielkości liter komunikatów naruszeń ograniczeń. Nie zmienia repozytorium i nie filtruje testów. Uruchomienie zwykłego pytest nie daje identycznego środowiska. Przy zmianach w testach zależnych od SQLite należy sprawdzić te przekształcenia. Wynik jest w pliku results w wypisanym prywatnym katalogu.

**Powtórzenie iOS.** W repozytorium activity_app zastosować tool/e2e/README.md z opcją `--dart-define=STAGE_DELETE=true`. Warunkiem jest wolny port 18762. Test tworzy odrębne API, Mailpit, PostgreSQL w pamięci i nowy symulator. Nie włączać trybu uśpienia. W kroku 17 stary token B sprawdzany jest dodatkowo, gdy do jego wygaśnięcia pozostało ponad 5 s. Zawsze wymagane są odrzucenie odświeżenia A i pomyślne odświeżenie B wraz z ponownym odczytem. Zapobiega to myleniu utraty sesji z wygaśnięciem krótkiego tokenu. Dokładna przyczyna wydłużenia pierwszego przebiegu nie została ustalona.

## Odbiór interfejsu i funkcji

| Zakres | Dowód i wynik |
|---|---|
| Rejestracja i prywatność | Otworzono przewijany projekt przed rejestracją i w ustawieniach, sprawdzono powrót. Mailpit i potwierdzenie linku przez HTTP pozwoliły wejść do quizu automatycznie. |
| Quiz i katalog | Cztery preferencje odczytano przez API. Z katalogu 168 aktywności wyszukano „Spacer parkowymi alejkami”. |
| Dziennik i historia | Po zapisie potwierdzono powiązanie katalogowe, emocje, oceny 2 → 4 i przyjemność 5. Zmiana na 5 została odczytana z serwera. Po usunięciu wpis zwrócił 404, a sześć innych wpisów pozostało. |
| Statystyki | Dwa rodzaje aktywności, sześć popraw, średnia i mediana +2. Otwarto uzasadnienie pełnego wzorca „6 z 6 pełnych pomiarów”. Dane do wzorca utworzono przez API. |
| Propozycje i lista | Trzy propozycje z trzech zgodne z kryterium sport lub przyroda. Dwie pierwsze serie bez wspólnych pozycji. Zapisany pomysł wykluczony z następnej serii UI oraz pięciu serii API. |
| Sesje i izolacja | Ponowne logowanie zachowało wpisy, quiz i pomysł. Cztery próby dostępu B do danych A zakończyły się 404. Usunięcie z ustawień przywróciło logowanie i wyczyściło magazyn sesji. |
| Utrata połączenia | Testy z symulowanym błędem klienta HTTP sprawdziły ponowienie historii, błąd statystyk, wznowienie rejestracji, odświeżanie sesji, niepewny wynik usuwania i brak automatycznego powtórzenia POST po przekroczeniu czasu. Nie rozłączano sieci systemowej w trakcie pokazu. |

**Blokery pokazu.** w sprawdzonej ścieżce nie stwierdzono blokującego błędu aplikacji. Korekta dotyczyła wiarygodności testu sesji. Przejrzano obsługę przycisków, komunikaty i polskie etykiety w kodzie oraz przejścia wykonywane w testach. Nie jest to przegląd wizualny każdego układu ani audyt dostępności.

**Ograniczenia poza ścieżką pokazu.** Regulamin pozostaje ekranem zastępczym. Informacja o prywatności jest projektem. Bez zatwierdzonego kontaktu nie można wysłać wiadomości z aplikacji. Przycisk Google może być widoczny mimo braku konfiguracji w demonstracji. Należy używać lokalnej rejestracji i hasła. Nie uzupełniano treści prawnych danymi zastępczymi. Przed udostępnieniem ludziom obowiązują decyzje i procedury z rozdziału 7.

## Główna baza i plan aktualizacji wymagający zgody

W dniu 21.12.2026 główny kontener PostgreSQL 16.14 był zdrowy na rewizji 20261209_15. Mailpit projektu był zatrzymany. Aktywna publikacja PostgreSQL obejmuje 0.0.0.0 i [::] na porcie 5432. To szerszy zakres od zamierzonego, faktyczna osiągalność z innej maszyny zależy też od zapory i sieci. Do czasu zmiany nie używać niezaufanej sieci. Docelowy Compose przeszedł kontrolę konfiguracji. Przewiduje 127.0.0.1 dla 5432 oraz Mailpita na 1025 i 8025. Dostęp Fluttera odbywa się przez HTTP do API w trybie debug, bez bezpośredniego połączenia z bazą.

Lokalny DATABASE_URL wskazuje główną bazę na pętli zwrotnej i standardowym porcie. W pliku środowiska ustawiono Mailpit i adres linków HTTPS. Nie potwierdzono działania tego adresu w aktualnej sieci. Samo uruchomienie lokalnego Uvicorna na 8000 lub 8001 z innym adresem Fluttera nie gwarantuje działania linków. Demonstracja stosuje wspólny adres dla ACCOUNT_LINK_ORIGIN i API_BASE_URL, prywatny Mailpit i porty wybrane niezależnie od .env. Usługa Google nie ma w niej konfiguracji. Nie zmieniano sekretów.

### Stan odtworzenia

- Poza repozytoriami utworzono prywatny katalog Activity-App-Etap8-LoaqaA0V (0700). Zawiera pre16.dump (87 087 bajtów, 0600) i SHA256SUMS. Użyto pg_dump -Fc z domyślną transakcją tylko do odczytu. Spis pg_restore i shasum -a 256 -c SHA256SUMS przeszły kontrolę. To lokalna kopia logiczna, bez osobnego szyfrowania pliku lub kopii ról całego klastra.
- Cztery archiwa 0644 ograniczono do 0600. Dwa wcześniejsze prywatne archiwa pozostawiono na 0600. Sumy wszystkich siedmiu plików były takie same przed i po kontroli uprawnień. Zachowano właściciela i ścieżki.
- Do nowego kontenera PostgreSQL 16 na losowym porcie 127.0.0.1, z katalogiem danych w tmpfs i wyłączonym logowaniem Dockera, odtworzono kopię przez pg_restore --exit-on-error --single-transaction --no-owner --no-acl. Porównano liczebności we wszystkich 23 tabelach public, w tym alembic_version, oraz rewizję 15. Nie wyświetlano treści rekordów. Zgodność liczebności nie jest porównaniem każdego pola ani testem oryginalnych uprawnień.
- W tej kopii wykonano alembic upgrade 20261220_16 i alembic check. Dotychczasowe liczebności pozostały zgodne. Jedyną nową tabelą jest pusta consent_events. Brak różnic wykrywalnych przez Alembic. Kontener zakończył pracę. Nie uruchamiano na tej kopii scenariuszy użytkownika, wysyłki, importów ani retencji.

### Kolejność czynności dla operatora

Poniższy plan nie został wykonany na środowisku głównym. Pokaz nie wymaga tych operacji.

1. Uzyskać osobną zgodę na przerwę i migrację oraz odrębną na odtworzenie kontenera z zachowaniem wolumenu. Ustalić osobę decyzyjną i kryteria przerwania. Przed dostępem ludzi rozstrzygnąć kwestie z [rozdziału 7](07-prywatnosc-i-cykl-zycia-konta.md). Nie łączyć wersji demonstracyjnej z bazą rzeczywistą.
2. Ustalić projekt Compose, obraz, faktyczną nazwę i punkt podłączenia wolumenu postgres_data. Zapisać wersje API i klienta, sprawdzić wolne miejsce, brak konfliktów portów oraz dostęp właściciela do kopii. Wstrzymać zapisy klientów i zadania tła. Potwierdzić na połączeniu operatora current_database() = activity_app oraz jeden wiersz alembic_version = 20261209_15. Przy innej rewizji zatrzymać procedurę.
3. Po zatrzymaniu zapisów wykonać świeży pg_dump -Fc do nowego prywatnego katalogu z umask 077. Nie nadpisywać poprzedniej kopii. Zapisać i sprawdzić SHA-256, odtworzyć do nowej wydzielonej instancji, porównać liczebności, wykonać tam próbę migracji i kontrolę modelu. Nie kontynuować po rozbieżności.
4. Tylko po zgodzie na odtworzenie kontenera wykonać w zweryfikowanym projekcie `docker compose up -d --no-deps --force-recreate db` z tym samym wolumenem i obrazem. Bez usuwania wolumenu. Potwierdzić healthcheck, identyczny wolumen, wersję, liczebności, połączenie z hosta i wynik `docker compose port db 5432` równy 127.0.0.1:5432. W razie braku zgody pominąć zmianę kontenera i zgłosić pozostawioną ekspozycję.
5. Tylko po zgodzie na zmianę schematu ponownie potwierdzić cel połączenia używanego przez Alembic, `python -m alembic current` oraz `python -m alembic heads`. Z backendu i właściwego środowiska wykonać `python -m alembic upgrade 20261220_16`. Nie wykonywać importu ani czyszczenia.
6. Sprawdzić current, `python -m alembic check`, liczebności, pustą tabelę consent_events, jej FK do users z ON DELETE CASCADE oraz indeks ix_consent_owner_scope_id. Uruchomić zatwierdzoną wersję API, sprawdzić /health, dokument, połączenie z bazą i konfigurację poczty. Nie testować kasowania na danych głównych. Wznowić ruch po akceptacji wyniku.
7. W przypadku błędu utrzymać blokadę zapisów. Po anulowanej transakcji potwierdzić faktyczną rewizję i spójność. Po skutecznej migracji nie wykonywać automatycznego downgrade, który usuwa dowody decyzji. Zachować źródłowy wolumen. Przy konieczności przywrócenia odtworzyć ostatnią sprawdzoną kopię do osobnego środowiska, odtworzyć uprawnienia, uzgodnić późniejsze usunięcia i wycofania, sprawdzić dane i uzyskać zgodę na przełączenie. Nie nadpisywać źródła.

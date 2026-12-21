# 10. Konfiguracja użytkowa Activity App

**Stan na 21.12.2026.** Kod obsługuje dwa jawne warianty. Dokumenty pozostają projektami. Nie skonfigurowano ani nie uruchomiono publicznej usługi. Instrukcja zastępuje wcześniejszy opis domyślnego trybu w [rozdziale 7](07-prywatnosc-i-cykl-zycia-konta.md) i aktualizuje [plan z etapu 9](09-gotowosc-uzytkownikow.md).

## 1. Co wymusza aplikacja

| Zmienna lub warunek | Demonstracja | Użytkownicy |
|---|---|---|
| APP_ENV | demo | user |
| PRIVACY_MODE | synthetic | approved |
| PRIVACY_CONFIG | Zmienna nieustawiona, nawet pusty tekst jest błędem | Ścieżka do kompletnego pliku JSON |
| DATABASE_URL | Lokalny PostgreSQL na 127.0.0.1 bez parametrów zapytania. Nazwa activity_defense, stage2_e2e albo synthetic. SQLite w pamięci pozostaje dostępne dla starszych testów. | PostgreSQL, nazwa spoza trzech zarezerwowanych, bez nadpisywania dbname w parametrach |
| Dokumenty i zgody | Oznaczone projekty, operacja zapisu zgody odrzucona | Oba dokumenty zatwierdzone. Dziennik i analizy wymagają zgody journal, rekomendacje obu zgód |

Brak pary ustawień lub niezgodność zatrzymuje import app.main. Wyłączenie PRIVACY_CONFIG nie przełącza serwera do demonstracji. Nawet przy zmianie obydwu trybów docelowa nazwa bazy jest niedozwolona dla demo. Kontrola nazwy nie sprawdza zawartości bazy. Odebrać środowisku testowemu poświadczenia i dostęp sieciowy do środowiska użytkowego. Nie korzystać z aliasów przekierowujących bazę demonstracyjną do rzeczywistych danych.

**Demo.** W katalogu backendu wykonać `bash docs/praca-inzynierska/demo-ios.sh` według [instrukcji](08-demonstracja-ios.md). Skrypt sam ustawia tryby i przekazuje Flutterowi `--dart-define=SYNTHETIC_DEMO=true` dla oznaczenia ekranu powitalnego. Ta flaga nie steruje uprawnieniami API. Nie używać jej w wydaniu użytkowym.

[Źródło treści i walidacja](../../app/core/privacy.py) są wspólne dla GET /auth/privacy przed rejestracją i GET /auth/consents po zalogowaniu. Flutter wyświetla przewijane sekcje z nagłówkami i pozwala skopiować regulamin z wersją, datą i oznaczeniem projektu, jeśli dotyczy. Odczyt i kopiowanie nie zapisują zgody ani akceptacji umowy. Klient poza debug sprawdza zatwierdzenie obu dokumentów przed wysłaniem rejestracji i rozpoczęciem logowania Google. W razie błędu pobrania użytkownik może ponowić próbę.

## 2. Co musi zatwierdzić właścicielka z administratorem i usługodawcą

[Informacja o prywatności](informacja-o-prywatnosci-projekt.md) i [regulamin](regulamin-projekt.md) są odpisami do recenzji. Aplikacja nie czyta Markdown. Skopiować [pusty szablon](konfiguracja-dokumentow.szablon.json) poza repozytorium. Zastąpić wszystkie wartości null. Pola treści są tekstami publicznymi. Nie umieszczać w tym pliku poświadczeń, kluczy, tokenów ani prywatnych notatek.

| Pola | Wymagane ustalenia |
|---|---|
| controller, controller_address, contact, dpo | Tożsamość i adres administratora, monitorowana skrzynka, kontakt do IOD lub jednoznaczna informacja, że go nie wyznaczono. Wspólny adres dla wniosków, pomocy i reklamacji musi być właściwy dla wszystkich trzech celów. |
| account_basis, security_basis, correspondence_basis | Podstawy, cele i niezbędność danych konta, quizu, zapisów, ochrony dostępu, korespondencji, reklamacji i wniosków. Podać konkretne uzasadnione interesy, jeżeli dotyczą. |
| recipients, transfers | Faktyczni odbiorcy i dostawcy, role, regiony, transfery poza EOG, podstawa i dostęp do informacji o zabezpieczeniach albo potwierdzony brak transferów. |
| retention, consent_evidence | Terminy lub kryteria dla poszczególnych celów, poczty, logów i kopii. Oddzielnie podstawa oraz retencja dowodów decyzji. Obecnie decyzje pozostają do usunięcia konta. |
| health_basis, withdrawal | Tylko po pozytywnej ocenie prawnej obsługiwane są wartości explicit_consent oraz erase. Przy odmiennych ustaleniach zatrzymać wdrożenie. |
| terms.provider, terms.address, terms.eligibility | Tożsamość usługodawcy, wymagane oznaczenia rejestrowe i podatkowe stosownie do statusu, adres, krąg odbiorców i warunki udziału. |
| terms.requirements, terms.contract, terms.fees | Wspierane systemy i wymagania techniczne, sposób i moment zawarcia umowy, czas trwania, odpłatność lub jej brak. Nie wskazywać nieistniejącego potwierdzenia w interfejsie. |
| terms.termination, terms.complaints, terms.changes | Rozwiązanie umowy przez obie strony i skutki, sposób i termin odpowiedzi na reklamacje, przyczyny zmian, zawiadomienie i prawa odbiorcy. |
| version, published, approved oraz te same trzy pola w terms | Dla każdego dokumentu odrębna etykieta od 1 do 46 znaków ASCII (litery, cyfry, kropka, podkreślenie lub łącznik), data ISO YYYY-MM-DD nie późniejsza niż dzień uruchomienia. Dopiero po recenzji obie flagi ustawić na logiczne true. |

Walidator odrzuca m.in. brakujące i nadmiarowe pola, puste wartości, znane oznaczenia zastępcze, nieprawidłowe daty i adresy oraz domeny example.com, example.net i example.org. Nie potwierdzi prawdziwości dowolnego tekstu, umocowania zatwierdzającego ani dostarczalności wiadomości. Właścicielka powinna sprawdzić finalny tekst z API w środowisku kontrolowanym, w tym zgodność opisu poczty i Google z faktyczną usługą.

**Wersje.** Przy starcie API utrwala konfigurację w pamięci procesu. Etykietę uzupełnia 16 znaków skrótu SHA-256 treści. Do decyzji trafia pełna wersja informacji zwrócona przez API. Zmiana samego regulaminu nie unieważnia zgód. Zmiana informacji lub oświadczeń wymaga ponownego udzielenia zgody. Żądanie ze starą wersją zwraca 409. Wycofanie personalizacji usuwa serie. Wycofanie dziennika usuwa też wpisy i wyłącza zależną zgodę. Usunięcie konta kasuje również decyzje. Przed zmianą zachować odpisy każdej wydanej wersji. Wymienić konfigurację i zrestartować wszystkie procesy w jednym oknie bez mieszania wersji. Nie reaktywować dawnej wersji bez oceny skutków dla wcześniejszych zgód.

**Podstawy do oceny.** Projekt uwzględnia art. 5–8 [ustawy o świadczeniu usług drogą elektroniczną](https://eli.gov.pl/api/acts/DU/2002/1204/text/U/D20021204Lj.pdf), w tym możliwość utrwalenia regulaminu przed zawarciem umowy. Faktyczny model usługi i ewentualne prawa konsumenckie należy zweryfikować przed zatwierdzeniem. Wariant zgód zachowuje założenia [RODO, art. 6, 7, 9 i 12–14](https://eur-lex.europa.eu/eli/reg/2016/679/oj/pol) z etapu 7. Sprawdzić dobrowolność przy wyłączeniu podstawowej funkcji po odmowie według [wytycznych EROD 05/2020](https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_202005_consent_pl.pdf). Flagi konfiguracji nie rozstrzygają tych ocen.

## 3. Co musi zapewnić operator

1. Python 3.11+ z requirements.txt, wydzielony PostgreSQL (sprawdzony na 16) na rewizji 20261220_16, katalog aktywności, ograniczona rola API i kontrolowane kopie. Sprawdzić alembic current i alembic check. Nie importować danych demonstracyjnych. Zmiana głównej bazy i odtworzenie jej kontenera pozostają odrębnymi operacjami z [planu etapu 8](08-raport-odbiorowy.md).
2. Prywatne połączenie z bazą, stały AUTH_RECOVERY_KEY lub AUTH_RECOVERY_KEY_FILE, publiczny adres API z zaufanym HTTPS, certyfikat, kontrola logów i nadzorowany proces. Dla jednego procesu działają limity w pamięci. Przy wielu procesach trzeba zapewnić wspólne limity. Skonfigurować zaufane proxy i poprawne rozpoznawanie IP.
3. Dla istniejącej wysyłki zewnętrznej ustawić MAIL_PROVIDER=resend, MAIL_FROM, RESEND_API_KEY i ACCOUNT_LINK_ORIGIN z adresem HTTPS. Lokalny Mailpit jest wyłącznie do testów. Jeśli oferowane jest Google, sprawdzić GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, GOOGLE_OAUTH_REDIRECT_URI i powrót z przeglądarki. Bez konfiguracji Google nie obiecywać tej ścieżki.
4. Przekazać zmienne przez konfigurację usługi i magazyn sekretów. Plik dokumentów zamontować tylko do odczytu. Przykład kontroli w już przygotowanym środowisku, z katalogu backendu i z ustawioną zmienną DOCUMENTS_FILE wskazującą rzeczywisty plik:

```bash
export PYTHON_DOTENV_DISABLED=1 APP_ENV=user PRIVACY_MODE=approved
export PRIVACY_CONFIG="${DOCUMENTS_FILE:?Brak pliku dokumentów}"
python -c 'from app.main import app' &&
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Ten wariant nasłuchuje lokalnie za terminatorem TLS. Przy --no-proxy-headers limity IP widzą adres proxy. Przed otwarciem ruchu zapewnić limity na wejściu lub skonfigurować zaufanie wyłącznie do własnego proxy. Sam start nie sprawdza infrastruktury ani aktywnej rewizji bazy.

5. Zbudować podpisany klient Flutter w trybie release z `--dart-define=API_BASE_URL="$PUBLIC_API_HTTPS"` i `--dart-define=SUPPORT_EMAIL="$PUBLIC_CONTACT"`. Adres awaryjny w kompilacji powinien odpowiadać contact. Nie przekazywać sekretów w kompilacji. Sprawdzić na urządzeniu dostęp do obu dokumentów, schowka i klienta poczty.
6. Przed zaproszeniem użytkowników przejść na kontrolowanych kontach próbę rejestracji, dostawy, resetu, odmowy, wycofania, zmiany wersji, izolacji i usunięcia. Zweryfikować skrzynkę, retencję i odtworzenie kopii z uwzględnieniem usunięć według rozdziału 7. Nie wdrażać przy niezgodności projektów z zatwierdzonymi zasadami.

## 4. Weryfikacja etapu 10

| Próba | Wynik i granice |
|---|---|
| Backend w izolacji | 260 zaliczonych, 0 pominiętych, 5 ostrzeżeń zależności TestClient/httpx i Alembic. Uruchomienie `bash docs/praca-inzynierska/regresja-postgres.sh` na tymczasowym PostgreSQL 16 z Mailpitem. Skrypt adaptuje starsze testy SQLite w kopii zgodnie z opisem etapu 8. |
| Konfiguracja | W ramach backendu 75 kombinacji trybu środowiska, trybu dokumentów i obecności ścieżki, brakujące pola obu dokumentów, błędne zatwierdzenia, daty, adresy, projekty, błędny plik i nazwy baz. Osobny proces sprawdza start API i odmowę niebezpiecznych zestawień. |
| Dane konta | Zmiana treści bez zmiany etykiety, zgodność endpointów, odmowa i wycofanie, usunięcie po haśle i symulacji Google, kaskady zależnych rekordów, zachowanie katalogu i drugiego konta oraz wycofanie błędnej transakcji. To kontrola aktywnej bazy, bez kasowania kopii czy wiadomości dostawcy. |
| Flutter | 70 zaliczonych w `flutter test --no-pub`. Analizator zgłosił 23 uwagi informacyjne. Testy widgetów sprawdziły m.in. oba wejścia do dokumentów, odróżnienie projektu od zatwierdzenia, mały ekran, schowek i symulację udanego otwarcia oraz błędu mailto. |
| iOS | Scenariusz tool/e2e/README.md z STAGE_DELETE=true przeszedł w 62 s na iPhone 17 Pro, iOS 26.2. Potwierdzono ekran demo, dokumenty przed rejestracją i w ustawieniach, kopiowanie regulaminu, Mailpit, quiz, dziennik, statystyki, rekomendacje, listę, usunięcie A i zachowanie sesji B. |
| Kontakt na iOS | W dodatkowej próbie na tymczasowej kopii scenariusza skonfigurowano syntetyczny adres. Pierwsze dotknięcie przycisku zasłonił komunikat schowka. Po odczekaniu, aż zniknie, potwierdzono zawartość schowka i komunikat awaryjny po rzeczywistym wywołaniu mailto bez dostępnego klienta. Pełny przebieg zaliczony. Nie wysłano wiadomości. |

W pierwszej iteracji trzy testy backendu wykryły błędne odrzucanie dat ISO przez walidator. Pierwszą kompilację Fluttera przerwała składnia rzutowania nullable. Obie usterki poprawiono przed końcowymi przebiegami. Próby dotyczą danych syntetycznych. Nie sprawdzano podpisanego wydania na fizycznym telefonie ani dostarczalności wiadomości do administratora. Nie uruchomiono operacji na głównej bazie, migracji produkcyjnej ani publicznej usługi.

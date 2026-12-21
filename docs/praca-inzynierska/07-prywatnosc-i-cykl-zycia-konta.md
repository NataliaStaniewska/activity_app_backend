# 7. Prywatność i cykl życia konta

> Stan historyczny. Od etapu 10 nie ma domyślnego trybu synthetic. Obowiązuje [instrukcja uruchomienia i dokumentów](10-konfiguracja-uzytkowa.md).

**Stan opracowania · 21.12.2026 · etap 7.** Punktem wyjścia były backend `058d56f` i Flutter `f7d3294`. Rozdział aktualizuje stan opisany w rozdziałach 1–6. Dotyczy prototypu badawczego w Polsce. Nie potwierdza zgodności organizacji z RODO. [Analiza prawna i inwentaryzacja danych](../analiza-prawna-ochrona-danych.md) zawiera szersze uzasadnienie.

## 7.1. Cele i ocena prawna

Aplikacja wiąże dziennik z kontem, oblicza zestawienia i ocenia preferencje. Identyfikator UUID nie czyni historii anonimową. Ograniczanie danych, ochrona domyślna i możliwość wykazania decyzji wynikają z art. 5, 24–25 i 32 [RODO](https://eur-lex.europa.eu/eli/reg/2016/679/oj/pol). Dla każdego celu administrator musi określić podstawę z art. 6. Do obsługi konta można rozważyć ust. 1 lit. b w zakresie obiektywnie koniecznym do wykonania umowy. Dla ochrony przed nadużyciami można rozważyć lit. f po teście równowagi i sprawdzeniu stosowalności. Te decyzje pozostają otwarte.

Pojedyncza ocena przyjemności nie przesądza o informacji o zdrowiu. Pomiary nastroju, emocje, serie zmian, wnioski o stanie psychicznym i opis terapii w notatce mogą jednak ujawniać stan zdrowia w rozumieniu art. 4 pkt 15 i motywu 35. Notatka może też dotyczyć osoby trzeciej lub innych kategorii z art. 9. Zgoda właściciela nie daje samodzielnie podstawy do przetwarzania danych takiej osoby. Ocenie powinny podlegać także pochodne, w tym uzasadnienia propozycji. Wektor nie korzysta z tekstu notatek.

**Wariant warunkowy.** Przyjęto do implementacji jeden możliwy model, wymagający odrębnego zatwierdzenia. Dla dziennika z jego analizą oraz osobno dla spersonalizowanych propozycji administrator może rozważyć zgodę z art. 6 ust. 1 lit. a oraz, gdy dane ujawniają zdrowie, wyraźną zgodę z art. 9 ust. 2 lit. a. Wymaga to oceny art. 7 i [wytycznych EROD 05/2020](https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_202005_consent_pl.pdf). Odmowa pierwszego celu wyłącza zasadniczą funkcję dziennika, statystyki i rekomendacje. Pozostawienie konta, quizu i pomysłów nie jest równoważną alternatywą. Należy udokumentować swobodę wyboru, konieczność powiązania dziennika z analizą i brak negatywnych konsekwencji, szczególnie przy zależności student–uczelnia. Gdy nie da się tego wykazać, wariantu nie wolno włączać. Nie przewidziano zgody na marketing, badania z udziałem uczestników ani inne wykorzystanie przez dostawców.

Automatyczna ocena preferencji jest profilowaniem z art. 4 pkt 4. Sugestie nie determinują praw, leczenia ani dostępu do świadczeń. Obecnie nie ustalono przesłanek art. 22 ust. 1. Przed zmianą celu należy wrócić do tej oceny. Samo odczytanie informacji nie stanowi zgody.

## 7.2. Dokument, adres kontaktowy i tryby

Jedynym źródłem treści w obu widokach jest [funkcja notice i model Policy](../../app/core/privacy.py). [Projekt do recenzji](informacja-o-prywatnosci-projekt.md) to wygenerowany odpis tej funkcji dla trybu syntetycznego. Aktualizację należy zaczynać od źródła. Wersja projektu to `projekt-1`, data 2026-12-20. Publiczny GET `/auth/privacy` jest dostępny bez poświadczeń. Flutter pokazuje link nad polami logowania i rejestracji, także przed wyborem Google. Po zalogowaniu dokument otwiera się przez Ustawienia → Prywatność i regulamin → Polityka prywatności. Widok jest przewijany. Wymaga połączenia z API. Przy braku odpowiedzi można ponowić pobranie.

| Tryb | Konfiguracja i zachowanie |
|---|---|
| Syntetyczny, domyślny | Brak PRIVACY_CONFIG i brak PRIVACY_MODE lub wartość synthetic. Wyświetla oznaczony projekt z polami do uzupełnienia. Nie zbiera zgód, zapis decyzji zwraca 409. Pozwala wykonywać dotychczasowe eksperymenty bez zgody na fikcyjne dane. Wyłącznie dla oddzielnego środowiska testowego. |
| Zatwierdzony | PRIVACY_MODE=approved oraz PRIVACY_CONFIG ze ścieżką do poprawnego pliku JSON poza repozytorium. Niekompletna konfiguracja w tym trybie uniemożliwia uruchomienie. Trybu nie włączono na głównym środowisku. |

Wdrożenie z ludźmi musi jawnie wymagać trybu approved oraz migracji 20261220_16. Procedura wdrożeniowa powinna przerwać wydanie, jeśli GET informacji nie podaje approved=true i oczekiwanej wersji. Usunięcie **obu** ustawień oznacza powrót do domyślnego trybu bez blokad zgody. Nie wolno podłączać takiego trybu do bazy uczestników. Przed przejściem ze starszej wersji ustalić osobny los wcześniejszych danych. Nie importować danych rzeczywistych jako danych syntetycznych.

**Jawne pola pliku JSON** są wymagane w całości. Nie należy umieszczać w nim sekretów. Treść jest publiczna.

| Klucze | Decyzja wymagana przed publikacją |
|---|---|
| approved, version, published | Zatwierdzenie true, niepowtarzalna wersja do 64 znaków, data ISO. Każda zmiana treści lub zakresu wymaga nowej wersji. Zachować zatwierdzone egzemplarze do odtworzenia treści decyzji. |
| controller, contact, dpo | Tożsamość i adres administratora, działający e-mail, kontakt do IOD lub informacja o niestosowaniu. |
| account_basis, security_basis | Cele i podstawy konta, quizu, listy i bezpieczeństwa, w tym interesy, gdy mają zastosowanie. |
| recipients, transfers | Odbiorcy, role dostawców, regiony, faktyczne transfery, podstawa i dostęp do informacji o zabezpieczeniach. |
| retention, consent_evidence | Terminy lub kryteria dla poszczególnych celów i kopii. Oddzielna podstawa i okres dla dowodów decyzji po wycofaniu. |
| health_basis, withdrawal | Obsługiwane wyłącznie explicit_consent oraz erase. Wariant wymaga zatwierdzenia usuwania danych przetwarzanych wyłącznie na tej podstawie. Inna podstawa lub obowiązek zachowania części danych wymaga ponownego projektu przed wdrożeniem. |

Informacja realizuje techniczny kanał przejrzystości z art. 12–13. Przy pozyskiwaniu danych od Google ocenić także art. 14. W ustawieniach „Pomoc i kontakt” i pod dokumentem użytkownik może otworzyć mailto albo skopiować adres. Aplikacja nie dołącza danych dziennika, nie wysyła automatycznie wiadomości i nie prowadzi skrzynki. Brak klienta pocztowego powoduje wyświetlenie wskazówki. Przy braku adresu nie ma fikcyjnego kontaktu. W testach opcjonalny SUPPORT_EMAIL może pochodzić z serwera albo parametru Fluttera. Ewentualny adres awaryjny w kompilacji powinien być zgodny z adresem zatwierdzonym. Regulamin pozostaje odrębnym widokiem zastępczym.

## 7.3. Decyzje i kontrola dostępu

[Migracja 20261220_16](../../alembic/versions/20261220_16_consent_events.py) rozszerza 20261209_15 o tabelę [consent_events](../../app/models/consent.py). Model obejmuje teraz 23 tabele aplikacyjne. Relacja users 1 → 0..n consent_events ma FK user_id z ON DELETE CASCADE. Kolumny to liczbowy PK id, UUID user_id, zakres scope, wersja version, decyzja decision i czas serwera created_at ze strefą. Indeks (user_id, scope, id) wspiera odczyt ostatniej decyzji. Zapisy nie zawierają treści notatek. Cofnięcie migracji usuwa dowody, więc nie jest neutralnym sposobem wyłączania mechanizmu.

| Operacja [API](../../app/api/routes/privacy.py) | Znaczenie |
|---|---|
| GET /auth/consents | Odczyt dokumentu i decyzji właściciela z czasem, wersją i stanem aktywności. |
| POST /auth/consents | Pola scope (journal albo recommendations), decision (grant, refuse lub withdraw) i version. Wymagany Bearer. Sukces 204. Nieprawidłowa wersja lub kolejność daje 409. |
| POST /auth/account/delete | Potwierdzenie DELETE i current_password. Identyfikator właściciela jest brany z sesji. |
| POST /auth/google/delete/start | Nowe wyzwanie provider_reauth dla operacji delete_account związane z kontem i sesją urządzenia. |
| POST /auth/google/delete/finish | Potwierdzenie DELETE, attempt_id, proof i handoff. Po wymianie kodu sprawdzana jest powiązana tożsamość Google. |

Brak wstępnego zaznaczenia. Pod konkretnym celem są osobne działania zgody i odmowy. Powtórzenie niezmienionej decyzji nie mnoży wpisów. Liczy się ostatnia decyzja dla celu w bieżącej wersji. Po zmianie wersji wcześniejsza zgoda nie odblokowuje operacji. Nadal można ją wycofać. W trybie zatwierdzonym routery dziennika i statystyk wymagają zgody journal. Generacja i ponowienie serii wymagają obu zgód. Weryfikacja pod blokadą wiersza konta poprzedza operację. Brak zgody daje 403. Użytkownik może nadal dostać się do ustawień, kontaktu i usunięcia konta.

Wycofanie wymaga potwierdzenia skutku. Wycofanie personalizacji usuwa serie, pozostawiając dziennik. Wycofanie zgody na dziennik usuwa wpisy z powiązaniami i serie oraz wycofuje zależną zgodę. Zapis decyzji i usunięcie odbywają się w jednej transakcji. Wycofanie przebudowuje widok klienta. Pozostają konto, quiz i osobno zapisane pomysły, dla których model wymaga ustalenia własnej podstawy. Dowody decyzji pozostają do usunięcia konta. Jeśli zatwierdzona retencja dowodów będzie inna, trzeba ją wdrożyć przed użyciem. Nie ma automatycznej migracji podstawy prawnej.

## 7.4. Usuwanie konta

1. Ekran „Usuń konto” wyjaśnia zakres i nieodwracalność operacji. Wymaga zaznaczenia potwierdzenia oraz dodatkowego dowodu. Można anulować przed wysłaniem.
2. Przy haśle serwer ponownie sprawdza bieżące poświadczenie z limitem prób. Przy Google sprawdza nowy przebieg OAuth, zgodność sesji, celu, nonce i tożsamości według wystawcy i subject. Nie wystarcza zgodność adresu e-mail. Google może wykorzystać swoją aktywną sesję. Aplikacja nie gwarantuje ponownego wpisania hasła u dostawcy. Nie usuwa zewnętrznego konta.
3. Po blokadzie konta i weryfikacji serwer synchronizuje zmiany wyzwania, usuwa wpisy oraz próby rejestracji powiązane przez verified_user_id lub nieprzypisane do konta próby z aktualnym adresem. Następnie usuwa użytkownika. PostgreSQL kaskadowo usuwa m.in. relacje tagów, poświadczenia, zewnętrzne powiązania, obie generacje sesji, tokeny, wyzwania zależne, preferencje, pomysły, serie i decyzje. Samodzielna próba logowania Google bez FK jest zużywana przy udanym logowaniu. Niepowiązanych prób nie przypisuje się arbitralnie do konta.
4. Dopiero po zatwierdzeniu transakcji API odpowiada 204. Błąd przed zatwierdzeniem pozwala wycofać zmiany. Operacja dotyczy danych w bazie aplikacji. Nie ustalono szczególnego wyjątku wymagającego zachowania części tych rekordów. W razie wystąpienia takiego obowiązku przed wdrożeniem trzeba określić zakres, podstawę, ograniczenie dostępu i termin.
5. Flutter kończy odświeżanie, czyści lokalne klucze próby i sesji oraz wraca do logowania. Błąd sieci lub serwera oznacza niepewny wynik. Aplikacja nie potwierdza usunięcia i nie ponawia automatycznie operacji po utracie odpowiedzi. Po ponownym uruchomieniu weryfikuje zachowaną sesję. Samo 401 oznacza nieważną sesję, nie jest dowodem usunięcia. Przy braku pewności wymagany jest kontakt.



## 7.5. Retencja i odtwarzanie

Termin techniczny ogranicza możliwość użycia danych. Samo jego upłynięcie nie usuwa wiersza i nie ustala okresu prawnego. [Narzędzie retencji](../../scripts/privacy_retention.py) nie ma harmonogramu ani wbudowanych decyzji administratora.

| Klucz reguły | Moment techniczny, od którego liczona jest dodatkowa zwłoka | Zakres |
|---|---|---|
| challenges | expires_at, dla Google 5 minut od rozpoczęcia | Wygasłe wyzwania e-mail i OAuth, także wykorzystane, jeśli pozostały w bazie |
| registrations | expires_at próby rejestracji | Próby bez pozostałych wyzwań |
| legacy | expires_at starszej sesji | Sesje bez wyzwań |
| access | expires_at, zwykle po 10 minutach | Tokeny dostępowe |
| recovery | recovery_until po 60 sekundach | Wyzerowanie zaszyfrowanej odpowiedzi ponowienia, bez utraty historii rotacji tokenów |
| devices | Odwołanie lub 90 dni bez odświeżenia od ostatniego odświeżenia albo utworzenia | Sesje urządzeń bez wyzwań wraz z rodziną tokenów access i refresh |
| batches | 7 dni od utworzenia serii | Wygasła historia rotacji, niezależnie od porządkowania przy generacji |

**Instrukcja operatora.** Najpierw zatwierdzić zakres, skutki kaskad i zwłokę dla każdej reguły. W osobnym pliku JSON podać approval_id wskazujący zapis decyzji, database równą dokładnej nazwie bazy i days_after_expiry jako obiekt z wybranymi kluczami i całkowitą nieujemną liczbą dni dla każdego z nich. Nie wpisywać zera bez decyzji. Przy zależnościach umieścić challenges przed registrations, legacy i devices. Brak klucza pomija bezpośrednią operację, ale usunięcie rodziny usuwa również jej tokeny. W przypadku konfliktu z ich retencją pominąć devices. Narzędzie sprawdza nazwę bazy i obecność identyfikatora, nie weryfikuje prawdziwości decyzji ani tożsamości serwera.

W wydzielonym środowisku ze zweryfikowanym DATABASE_URL uruchomić `python -m scripts.privacy_retention reguly.json`. Symulacja wykonuje operacje w transakcji i wycofuje je, może więc zakładać blokady. Liczniki dotyczą bezpośrednich operacji, nie wszystkich kaskad. Po kontroli liczników i zatwierdzeniu celu dopiero dodanie `--apply` utrwala wynik. W etapie 7 nie uruchamiano czyszczenia głównej bazy. Reguły należy weryfikować na odizolowanym PostgreSQL. Osobno ustalić terminy dla nieaktywnych kont, historii, dowodów, pamięci mechanizmu limitowania prób, logów API i infrastruktury, Mailpita, dostawców i skrzynki kontaktowej. Wyłączyć rejestrowanie treści, parametrów wrażliwych, linków weryfikacyjnych i tokenów. Ograniczyć dostęp, rotować i kontrolować usuwanie logów.

**Kopie.** Kontrola spisów pg_restore --list sześciu archiwów wykazała pozycje TABLE DATA dla activities w sześciu, dla users i auth_sessions w czterech. Spis nie potwierdza liczby rekordów ani tożsamości osób. Nie odczytywano notatek i nie zmieniano archiwów. Cztery pliki miały tryb 0644 w katalogu 0755, dwa 0600 w katalogu 0700. Pierwsza grupa wymaga sprawdzenia efektywnych uprawnień, w tym katalogów nadrzędnych i ACL, oraz ograniczenia dostępu po uzgodnieniu.

1. Objąć kopie ewidencją, szyfrowaniem i kontrolą dostępu. Wyłączyć wykorzystanie bieżące. Zatwierdzić cykl wygaszania wszystkich replik i archiwów.
2. Przed udziałem ludzi zapewnić niezależny od odtwarzanej bazy minimalny rejestr usunięć i wycofań z identyfikatorem konta, zakresem i czasem. Ustalić podstawę, zabezpieczenia i termin ograniczony do potrzeby odtworzenia. Taki rejestr nie powstaje obecnie automatycznie.
3. Odtwarzać bez ruchu użytkowników i wysyłki poczty. Po uzgodnieniu schematu ponownie zastosować usunięcia, wycofania, ograniczenia i reguły retencji. Nie identyfikować nowego właściciela po ponownie wykorzystanym adresie e-mail. Unieważnić odtworzone sesje, próby i linki.
4. Sprawdzić brak usuniętych danych, integralność i izolację kont. Udokumentować wynik przed wznowieniem ruchu. Przy braku wiarygodnej historii zmian wstrzymać udostępnienie kopii. Procedura wymaga próby odtworzeniowej.

## 7.6. Obsługa żądań

Procedura ręczna opiera się na art. 7, 12 i 15–21 [RODO](https://eur-lex.europa.eu/eli/reg/2016/679/oj/pol). Administrator musi wyznaczyć opiekuna i zastępstwo dla rzeczywistej skrzynki.

1. Zarejestrować datę wpływu, zakres i termin. Przy uzasadnionych wątpliwościach potwierdzić tożsamość proporcjonalnie, np. przez uwierzytelniony kanał powiązany z kontem. Nie żądać hasła, notatek ani rutynowej kopii dokumentu.
2. Sprawdzić podstawy, odbiorców, kopie i wyjątki dla każdego celu. Ograniczyć dostęp personelu do niezbędnego zakresu. Chronić prawa osób trzecich.
3. Odpowiedzieć bez zbędnej zwłoki, zasadniczo w ciągu miesiąca od wpływu. Ze względu na złożoność lub liczbę żądań możliwe są dwa kolejne miesiące po poinformowaniu w pierwszym miesiącu o przedłużeniu i przyczynach. Przy odmowie podać powód, możliwość skargi do [Prezesa UODO](https://uodo.gov.pl/) i sądowej ochrony praw w terminie z art. 12 ust. 4.
4. Przekazywać kopię po weryfikacji odbiorcy przez zabezpieczony kanał, np. zaszyfrowane archiwum z kluczem przekazanym osobno. Zachować tylko niezbędny dowód realizacji przez zatwierdzony okres.

| Żądanie | Postępowanie |
|---|---|
| Dostęp | Potwierdzić przetwarzanie, przekazać kopię danych i informacje z art. 15, w tym o celach, źródłach, odbiorcach, retencji i odpowiedniej logice profilowania. |
| Sprostowanie | Skorygować lub uzupełnić dane, sprawdzić dane pochodne. |
| Usunięcie | Sprawdzić przesłanki i wyjątki art. 17, uwzględnić systemy poza aplikacją i cykl kopii. Samoobsługa obejmuje bazę aplikacji. |
| Ograniczenie | Zweryfikować art. 18. Odseparować wskazane dane od zwykłego użycia i obliczeń, dopuścić tylko dozwolone operacje. Uprzedzić o zniesieniu ograniczenia. Brak osobnej flagi w aplikacji wymaga procedury operacyjnej przed wdrożeniem. |
| Przenoszenie | Dla automatycznego przetwarzania na podstawie umowy lub zgody przekazać dane dostarczone przez osobę w formacie np. JSON lub CSV, bez automatycznego włączania wywnioskowanych ocen. Gdy możliwe technicznie, przekazać bezpośrednio drugiemu administratorowi na żądanie. |
| Sprzeciw | Dla art. 6 ust. 1 lit. e lub f ocenić szczególną sytuację i zaprzestać przetwarzania, chyba że zachodzą przesłanki dalszego działania z art. 21. |
| Wycofanie | Zapewnić możliwość w ustawieniach i pomoc kontaktową. Zatrzymać operacje zależne, wykonać ustalone usunięcia oraz potwierdzić skutek. |

O sprostowaniu, usunięciu i ograniczeniu powiadomić odbiorców zgodnie z art. 19, chyba że jest to niemożliwe lub wymaga niewspółmiernego wysiłku. Na żądanie wskazać ich osobie.

## 7.7. Weryfikacja

| Warstwa | Wynik | Co potwierdzono |
|---|---|---|
| Backend, PostgreSQL 16.14 | 255 zaliczonych, 0 pominiętych, 5 ostrzeżeń o wycofywanych interfejsach | W tym 9 [testów etapu 7](../../tests/test_privacy.py), regresja statystyk i rekomendacji. Migracja od pustej bazy do 20261209_15, wstawienie użytkownika syntetycznego i zachowanie go po aktualizacji do 20261220_16. |
| Zgody i retencja | W ramach wyniku backendu | Projekt publiczny, odrzucenie niepełnej konfiguracji, odmowa, wersje, blokady 403 i 409, wycofanie i usuwanie zależnych danych. Przesunięty zegar, zachowanie aktywnych sesji, wygasłe próby i odpowiedzi, powtórzenie czyszczenia. |
| Usunięcie | W ramach wyniku backendu | Hasło, błędny dowód, brak sesji, próba wskazania innego konta, Google z symulowanym dostawcą, inne subject i sesja, wycofanie transakcji po błędzie, brak dostępu przez poprzednie tokeny i hasło, ponowna rejestracja, zachowanie drugiego konta i katalogu. |
| Flutter | 68 zaliczonych, w tym 9 w test/privacy_test.dart | Obie ścieżki dokumentu, mały ekran, kontakt z symulacją otwarcia i błędu mailto, decyzje, anulowanie, błędy i ponowny start. Analizator zgłosił 23 uwagi informacyjne, bez błędów i ostrzeżeń. |
| iOS → Uvicorn → PostgreSQL i Mailpit | 1 scenariusz zaliczony, 58 s w ostatnim przebiegu | Symulator iPhone 17 Pro, iOS 26.2. Odczyt projektu przed podaniem danych i w ustawieniach, rejestracja, dziennik, statystyki, rekomendacje, drugi użytkownik, usunięcie hasłem, przejście do logowania, brak klucza sesji, odpowiedzi 401 dla dwóch tokenów, nadal dostępne konto B. |
| Docker Compose | Połączenie potwierdzone | Konfiguracja publikuje 127.0.0.1:5432:5432. W odrębnym projekcie na dynamicznym porcie pętli lokalnej wykonano migrację i zapytanie logowania FastAPI dla nieistniejącego konta z oczekiwanym 401. Nie restartowano głównego kontenera. Zmiana publikacji wymaga odtworzenia kontenera z zachowaniem wolumenu. |

**Metoda i powtarzalność.** Testy używały danych syntetycznych i wydzielonych instancji PostgreSQL. Pełny przebieg backendu wykonano w tymczasowej kopii bez lokalnego .env. Starsze testy SQLite skierowano w niej do świeżych baz PostgreSQL. Usunięto opcje połączenia SQLite i PRAGMA, przełożono wyzwalacz corrupt_emotions na PL/pgSQL i dostosowano sprawdzanie wielkości liter komunikatów UNIQUE i FOREIGN KEY. Adaptacje środowiska nie weszły do repozytorium. Zwykłe uruchomienie pytest bez tych zmian nie odtwarza pełnego przebiegu wyłącznie na PostgreSQL.

Dla nowych testów przygotować pustą, jednorazową bazę PostgreSQL na 127.0.0.1 o nazwie zaczynającej się od activity_privacy_test_. W osobnym środowisku testowym ustawić DATABASE_URL i PRIVACY_TEST_DATABASE_URL na jej adres i uruchomić `python -m pytest -q tests/test_privacy.py`. Bez drugiej zmiennej testy są pomijane. Do kolejnego przebiegu użyć nowej bazy. W repozytorium klienta wykonać `flutter test --no-pub` po przygotowaniu zależności. Dla iOS zastosować tool/e2e/README.md z `--dart-define=STAGE_DELETE=true` wyłącznie wobec jednorazowego API i katalogu testowego.

Nie weryfikowano rzeczywistej dostawy poczty, konta Google u zewnętrznego dostawcy ani odbioru wniosku przez administratora. Testy nie stanowią audytu bezpieczeństwa wdrożenia.

## 7.8. Warunki dopuszczenia

**Demonstracja syntetyczna jest możliwa** w odizolowanym środowisku po migracji, z projektem informacji i Mailpitem. **Udostępnienie rzeczywistym użytkownikom pozostaje wstrzymane.** Przed nim administrator powinien udokumentować następujące decyzje według [RODO](https://eur-lex.europa.eu/eli/reg/2016/679/oj/pol) i wskazówek [EROD](https://www.edpb.europa.eu/).

- Ustalić administratora, role uczelni i dostawców, IOD, grupę uczestników oraz działający kontakt. Zatwierdzić cele, minimalny zakres danych, podstawy i dobrowolność, wersję informacji i jej archiwizację.
- Ocenić obowiązek rejestru czynności z art. 30. Wyjątek dla małych organizacji nie obejmuje m.in. przetwarzania niesporadycznego lub szczególnych kategorii. Ocenić ryzyko profilowania i danych wrażliwych według art. 35. Przy prawdopodobnym wysokim ryzyku wykonać DPIA przed rozpoczęciem, a przy utrzymującym się wysokim ryzyku przeprowadzić konsultację z art. 36.
- Zweryfikować umowy powierzenia z art. 28, faktyczne przepływy, dalszych dostawców i ewentualne transfery poza EOG wraz z mechanizmem z art. 44 i nast. Samo użycie nazwy usługi nie rozstrzyga o transferze.
- Zatwierdzić retencję i obsługę wyjątków. Przećwiczyć ograniczenie przetwarzania, realizację praw, odtwarzanie kopii, reakcję i ocenę obowiązku zgłoszeń naruszeń z art. 33–34. Zweryfikować TLS, uprawnienia, ochronę sekretów, logi, dostępność skrzynki i wymuszenie zatwierdzonego trybu na docelowej infrastrukturze.

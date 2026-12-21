# Activity App — analiza prawna i ochrona danych osobowych

**Etap 5 · Zadanie 3 APD · 20 grudnia 2026 r.**
Analizę początkową przeprowadzono na backendzie `7d0e922` i Flutterze `cec71e3`. **Aktualizacja etapu 7** uwzględnia zmiany względem backendu `058d56f` i klienta `f7d3294`. [Rozdział 7](praca-inzynierska/07-prywatnosc-i-cykl-zycia-konta.md) opisuje mechanizmy, testy i ograniczenia po wdrożeniu. Wyniki w sekcji 8 pozostają historycznym protokołem etapu 5.

## 1. Cel, zakres i granica wniosku

Celem jest ustalenie, jakie dane są potrzebne do prowadzenia dziennika, analizy zależności i personalizacji propozycji oraz jak system je chroni. Przyjęto kontekst polski i unijny. Ocena odnosi się do zadania APD opisanego przez autorkę. Jest materiałem do rozdziału pracy, nie certyfikatem zgodności, opinią o konkretnym wdrożeniu ani pełną oceną skutków dla ochrony danych (DPIA).

**Wniosek dla pracy.** Demonstracja na danych syntetycznych może korzystać z projektu dokumentu, izolowanej bazy i Mailpita. Wdrożono usunięcie konta, warunkową kontrolę zgód, obsługę kontaktu oraz narzędzie retencji. Zatwierdzenie treści, danych administratora, podstaw prawnych, czasów retencji i kwalifikacji DPIA pozostaje poza zakresem decyzji programisty.

| Sytuacja | Znaczenie prawne i praktyczne |
|---|---|
| Fikcyjne osoby, wygenerowane historie, wydzielona baza, lokalny Mailpit | Dane niewiążące się z możliwą do zidentyfikowania osobą nie są danymi osobowymi. Odrębnie ocenić rzeczywiste adresy, identyfikatory kont dostawców, IP, logi, kopie i metadane. Podstawa oceny wynika z art. 4 pkt 1 i motywu 26 [RODO](https://eur-lex.europa.eu/eli/reg/2016/679/oj?locale=PL). |
| Lokalny prototyp z własnym dziennikiem lub kontem Google | Lokalność sama nie wyłącza RODO. Wyjątek z art. 2 ust. 2 lit. c i motywu 18 dotyczy czynności osoby fizycznej o charakterze wyłącznie osobistym lub domowym. Nie należy rozciągać go automatycznie na badanie uczelniane, udostępnienie danych czy dostawcę usług. |
| Pilotaż z uczestnikami lub udostępnienie aplikacji | Przed zebraniem danych ustalić administratora, cele, podstawy i zabezpieczenia. Nawet zamknięty pilotaż może podlegać RODO. Skala wpływa m.in. na ryzyko, DPIA i obowiązek wyznaczenia IOD. Użycie UUID zamiast adresu w tabeli aktywności jest co najwyżej pseudonimizacją, jeśli możliwe jest powiązanie konta z osobą. |

Nie badano zawartości głównej bazy, prywatnych notatek, skrzynek, zrzutów ani wartości z pliku środowiskowego. Analizowano modele, migracje, walidatory API, klienta, konfigurację deklaratywną, instrukcje i testy syntetyczne. Schemat oznacza możliwości systemu. Nie przesądza, czy dane kiedykolwiek wprowadzono, gdzie faktycznie działa serwer ani kto ma dostęp administracyjny.

## 2. Inwentaryzacja danych i przepływ

Dane wprowadza się w aplikacji Flutter. API FastAPI identyfikuje użytkownika, weryfikuje wejście i przez SQLAlchemy komunikuje się z PostgreSQL. Lokalny Compose przewiduje trwały wolumen bazy. Obliczenia statystyk, wzorców i rekomendacji wykonuje backend. Określenie „wymagane” w tabeli dotyczy danej operacji API. Nie oznacza samoistnego uzasadnienia prawnego.

| Cel i źródło | Wymagane lub generowane | Opcjonalne lub warunkowe | Miejsce i istotne ograniczenie |
|---|---|---|---|
| Konto | UUID, e-mail, status, czas powstania, stan ukończenia wprowadzenia | Data weryfikacji, zależna od etapu i ścieżki | PostgreSQL, model [User](../app/models/user.py). Nie ma wymogu nazwiska, PESEL, daty urodzenia ani numeru telefonu. |
| Rejestracja hasłem i odzyskiwanie dostępu | E-mail i hasło przy rejestracji, skrót hasła, identyfikator próby, terminy i stan | Skrót sekretu urządzenia, powiązanie z kontem, adres docelowy, jednorazowe wyzwania | [Modele uwierzytelniania](../app/models/account_auth.py). Hasło jawne przechodzi przez formularz i API. W modelu przechowuje się skrót również przy oczekującej rejestracji. |
| Google | Przy wyborze tej ścieżki dostawca, wystawca, identyfikator sub, e-mail konta, czas powiązania | Ostatnie użycie, zaszyfrowany kod i skróty dowodów autoryzacji | PostgreSQL i Google. Hasło Google nie trafia do aplikacji. Model kolejki Apple nie dowodzi aktywnej integracji. |
| Sesja | Identyfikator sesji, właściciel, skróty tokenów, terminy, generacja | Odświeżenia, unieważnienie, skrót próby, zaszyfrowana odpowiedź odzyskiwania, sesje starszego typu | PostgreSQL oraz chroniony magazyn klienta. Klucze klienta rozróżniają adresy API. |
| Wpis dziennika | Nazwa, data i czas ze strefą, ≥1 kategoria, typ miejsca i towarzystwa, samopoczucie po i przyjemność w skali 1–5, ≥1 emocja, właściciel aktywnego wpisu | Samopoczucie przed 1–5, ID katalogowe, tagi, co się podobało i nie podobało po 200 znaków, notatka do 300 | [Schemat wejścia](../app/schemas/activity.py) i [model](../app/models/activity.py). Czas normalizowany do UTC. Miejsce to rodzaj otoczenia, bez współrzędnych GPS. Towarzystwo nie wymaga nazwisk. |
| Quiz | Stan przejścia lub pominięcia | Wybrane tagi, kategoria, miejsce, towarzystwo. Można pominąć quiz. | Preferencje powiązane z użytkownikiem. Katalog i słowniki same w sobie są wspólne. |
| Na później | Właściciel, nazwa, ID pozycji zapisu, flaga pochodzenia | Kategoria, odwołanie do katalogu, klucz nazwy ręcznej | [SavedActivity](../app/models/saved_activity.py). Własna nazwa może zawierać dane osoby trzeciej. |
| Statystyki i rekomendacje | Obliczone agregaty, obserwacje i profil cech. Przy generowaniu serii także UUID żądania, użytkownik, czas, lista wyników i flaga powtórki | Nazwy, kategorie, ID i uzasadnienia zwróconych pozycji, możliwość pustej serii | Wektor i agregaty obliczane na żądanie. [RecommendationBatch](../app/models/recommendation_batch.py) utrwala odpowiedź, która może ujawniać zainteresowania i wcześniejszą poprawę samopoczucia. |
| Decyzje o zgodach | W trybie zatwierdzonym właściciel, zakres, wersja, decyzja i czas | Brak wpisu oznacza brak zgody | [ConsentEvent](../app/models/consent.py). Odrębnie uzasadnić przechowywanie dowodów po wycofaniu. Usuwane z kontem. |
| Dane techniczne | Adres klienta odczytywany przy limitowaniu, klucze liczników prób | Logi serwera i proxy, poczta, archiwa, ewentualne kopie urządzeń | Liczniki aplikacji w pamięci procesu. Nie ustalono treści ani retencji rzeczywistych logów infrastruktury. |

**Przepływ do odbiorców.** [Logowanie Google](../app/services/google_identity.py) kieruje przeglądarkę do dostawcy z identyfikatorem klienta, adresem powrotu, zakresem openid email oraz parametrami state, nonce i PKCE. Dostawca obsługuje logowanie, widzi typowe metadane połączenia, a serwer wymienia kod na token i weryfikuje tożsamość. [Obsługa poczty](../app/services/account_mail.py) domyślnie używa lokalnego Mailpita. Opcjonalny Resend otrzymuje przez HTTPS nadawcę, adresata, temat i tekst z jednorazowym odnośnikiem. Dostęp do wiadomości daje dostęp do odnośnika. Lokalny Mailpit nie jest usługą wysyłki do rzeczywistych odbiorców.

W sprawdzonych ścieżkach nie stwierdzono wysyłania dziennika ani notatek do Google, Resend lub zewnętrznego modelu rekomendacyjnego. Nie wykonywano analizy ruchu sieciowego na urządzeniu. Flutter pozwala otworzyć aplikację pocztową lub skopiować skonfigurowany adres. Treść wiadomości i jej wysłanie kontroluje użytkownik. Nie potwierdzono aktywacji usług w rzeczywistej instalacji.

**Profilowanie.** [Usługa](../app/services/catalog_recommendations.py) łączy quiz, historię cech, oceny i różnicę samopoczucia z pełnych par. Wykorzystuje podobieństwo cosinusowe, różnicowanie MMR, wykluczenia zapisanych pozycji i historię serii. Teksty notatek, adres e-mail, emocje oraz pola opisowe upodobań nie wchodzą bezpośrednio do wektora. [Wyniki walidacji](walidacja-rekomendacji.md) potwierdzają zmianę rankingu przy zmianie sygnałów. Opisowe statystyki nie zawsze są profilowaniem. Automatyczna ocena preferencji i przewidywanie dopasowania dla identyfikowalnej osoby odpowiadają art. 4 pkt 4 RODO. Dobrowolna propozycja nie wiąże użytkownika, nie decyduje o leczeniu, uprawnieniach ani dostępie do usług. W obecnym celu brak przesłanek równie znaczącego skutku z art. 22 ust. 1. Zmiana celu wymaga ponownej oceny według [wytycznych WP251rev.01 zatwierdzonych przez EROD](https://www.edpb.europa.eu/endorsed-wp29-guidelines_en).

## 3. Wymagania prawne i decyzje przed rzeczywistym użyciem

Podstawą poniższych odesłań jest [RODO w EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj?locale=PL). Prawne obowiązki odróżniono od proponowanego sposobu ich wykonania.

### 3.1. Cele, minimalizacja i dane dotyczące zdrowia

Art. 5, 24 i 25 wymagają zgodnego z prawem, przejrzystego i celowego przetwarzania, minimalizacji, prawidłowości, ograniczenia przechowywania, ochrony i możliwości wykazania zgodności. Należy uzasadnić każde pole. Pominięcie quizu, opcjonalność pomiaru przed, brak GPS i ograniczenie tekstów zmniejszają zakres. Obowiązkowość emocji, miejsca i towarzystwa trzeba uzasadnić konkretnym celem analizy. Jeśli pole jest jedynie przydatne, należy rozważyć dobrowolność. Unikać identyfikacji innych osób w notatkach. Do pracy i publikacji wykorzystywać dane syntetyczne, bez zrzutów rzeczywistych kont.

**Ocena warunkowa na podstawie art. 4 pkt 15, motywu 35 i art. 9.** Pojedyncza ocena przyjemności nie przesądza o informacji o zdrowiu. Długotrwały ciąg emocji, zmian nastroju i wniosków może ujawniać stan zdrowia psychicznego. Notatka może wprost ujawnić diagnozę, terapię lub inną kategorię z art. 9, także dotyczącą innej osoby. Decydują treść, kontekst i możliwe wnioski. Brak etykiety medycznej nie rozstrzyga sprawy. Dziennik warto domyślnie chronić jako wysoce prywatny. Przed pilotażem ocenić zamierzony zakres i ryzyko wnioskowania. Jeżeli dane ujawniają zdrowie, potrzebne są łącznie podstawa z art. 6 i wyjątek od zakazu z art. 9 ust. 2. Sama umowa ani uzasadniony interes tego zakazu nie znoszą.

| Cel | Możliwa podstawa do rozważenia | Warunek |
|---|---|---|
| Prowadzenie konta, wysyłka operacyjna i dziennik | Art. 6 ust. 1 lit. b | Istnienie umowy lub kroki na żądanie osoby przed umową i obiektywna niezbędność dla zamówionej usługi. Sam zapis w regulaminie nie wystarcza. |
| Quiz, analiza i rekomendacje | Lit. b, jeśli stanowią niezbędną część zamówionej funkcji, albo lit. a dla rzeczywiście dobrowolnego celu | Ocenić oddzielnie cele, w tym zapis historii rotacji. Przed wyborem podstawy uwzględnić [wytyczne EROD 2/2019](https://www.edpb.europa.eu/system/files/documents/files/file1/edpb_guidelines-art_6-1-b-adopted_after_public_consultation_en.pdf). |
| Ochrona konta i zapobieganie nadużyciom | Np. art. 6 ust. 1 lit. f po teście interesu, konieczności i równowagi | Ograniczyć zakres i czas logów. Lit. f nie dotyczy organów publicznych przy wykonywaniu ich zadań. |
| Dane ujawniające zdrowie | Możliwa wyraźna zgoda z art. 9 ust. 2 lit. a, dodatkowo właściwa podstawa art. 6 | Zgoda dobrowolna, konkretna, świadoma, wyraźna, udokumentowana i łatwa do wycofania. Oddzielić ją od akceptacji regulaminu, zweryfikować skutki odmowy i art. 7 ust. 4. Bez właściwego wyjątku nie zbierać takich danych. [EROD 05/2020](https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_202005_consent_pl.pdf). |
| Badanie z udziałem ludzi, wtórne wykorzystanie | Odrębna ocena celu i podstawy art. 6, ewentualnie zgoda lub zadanie w interesie publicznym oparte na prawie | Art. 89 przewiduje zabezpieczenia, sam nie jest podstawą. Art. 9 ust. 2 lit. j wymaga podstawy w prawie UE lub krajowym i zabezpieczeń. Status pracy dyplomowej nie daje automatycznego wyjątku. |

Nie wybrano podstaw prawnych za przyszłego administratora. Nie potwierdzono istnienia umowy, zgód, regulacji uczelni ani planu badania. Jeśli uczestnikami miałyby być dzieci, konieczna jest dodatkowa ocena m.in. art. 8 przy zgodzie na bezpośrednio oferowane usługi społeczeństwa informacyjnego.

### 3.2. Informowanie, dostęp i usuwanie

- **Art. 12–14.** Przy zbieraniu danych od osoby przekazać jasną informację najpóźniej przy ich pozyskaniu, także przed rejestracją i wprowadzeniem danych dziennika. Podać administratora, kontakt i IOD, jeśli dotyczy, cele, podstawy i ewentualne interesy, odbiorców, transfery i zabezpieczenia, okresy lub kryteria retencji, prawa i skargę do Prezesa UODO, wycofanie zgody, obowiązkowość pól i skutki odmowy. Dla danych otrzymanych pośrednio, np. od dostawcy tożsamości, ocenić art. 14, kategorie, źródło, terminy i wyjątki. Co do zasady najpóźniej w ciągu miesiąca, wcześniej przy pierwszym kontakcie lub ujawnieniu, jeśli następuje wcześniej. Wytłumaczyć profilowanie prostym językiem. Szczególne informacje o logice, znaczeniu i przewidywanych konsekwencjach z art. 13 ust. 2 lit. f, 14 ust. 2 lit. g i 15 ust. 1 lit. h dotyczą w szczególności decyzji wskazanych w art. 22. Regulamin nie zastępuje informacji o danych.
- **Art. 12, 15–21.** Zapewnić osiągalny kanał kontaktu i proporcjonalną weryfikację tożsamości. Odpowiedzieć bez zbędnej zwłoki, co do zasady w miesiąc. Dopuszczalne wydłużenie o dwa miesiące ze względu na złożoność lub liczbę żądań wymaga informacji i uzasadnienia w pierwszym miesiącu. Odmowa wymaga wyjaśnienia i pouczenia. Dostęp obejmuje potwierdzenie, informacje i kopię danych, także dotyczących preferencji, profilu i historii rekomendacji w zakresie przetwarzania. Chronić prawa innych osób. Widok dziennika nie wyczerpuje tego prawa.
- **Sprostowanie i pozostałe prawa.** Uwzględnić korektę, ograniczenie przetwarzania, zawiadamianie odbiorców w warunkach art. 19 oraz sprzeciw z art. 21 m.in. dla podstaw e lub f, także przy powiązanym profilowaniu. Wycofanie zgody powinno być równie łatwe jak jej udzielenie. Przenoszenie z art. 20 dotyczy przetwarzania automatycznego na zgodzie lub umowie i danych dostarczonych przez osobę. Nie obejmuje automatycznie każdego wywnioskowanego wyniku. [Poradnik EROD o prawach](https://www.edpb.europa.eu/sme/be-compliant/respect-individuals-rights_en).
- **Art. 17.** Ustalić przesłankę usunięcia, np. zbędność lub wycofanie zgody bez innej podstawy. Sprawdzić wyjątki ust. 3, np. niezbędność dla roszczeń. Sam badawczy charakter projektu nie wystarcza do odmowy. Prawo można obsłużyć procedurą ręczną, jeżeli jest skuteczna, terminowa i bezpieczna. Sam brak przycisku nie dowodzi naruszenia.

### 3.3. Rozliczalność, dostawcy i ryzyko

Administrator to podmiot faktycznie wyznaczający cele i sposoby przetwarzania (art. 4 pkt 7). Ustalić rolę autorki i uczelni przed rekrutacją, ewentualne współadministrowanie uregulować zgodnie z art. 26. Nie można przypisać roli wyłącznie na podstawie autorstwa kodu. Udokumentować decyzje i uprawnienia, prowadzić rejestr czynności, gdy wymagany. Wyjątek z art. 30 ust. 5 dla podmiotów poniżej 250 osób nie wystarcza przy regularnym przetwarzaniu lub art. 9. Sprawdzić przesłanki IOD z art. 37, w tym status podmiotu publicznego i skalę operacji. Sam prototyp nie wymaga tworzenia osobnego stanowiska.

Dla hostingu, poczty i logowania zbadać rzeczywiste role w konkretnym celu. Powierzenie wymaga odpowiednich gwarancji i umowy według art. 28. Nie każdy dostawca jest procesorem. Ustalić regiony, dostęp serwisowy, dalszych dostawców i przepływy poza EOG. Jeśli dochodzi do transferu, zastosować rozdział V, np. właściwą decyzję stwierdzającą odpowiedni stopień ochrony z art. 45 albo zabezpieczenia z art. 46 wraz z wymaganą oceną ich skuteczności. Nie przesądzono transferu na podstawie nazwy firmy.

**DPIA.** Przed pracą na rzeczywistych dziennikach ocenić art. 35 i [polski wykaz Prezesa UODO, M.P. 2019 poz. 666](https://eli.gov.pl/api/acts/MP/2019/666/text/I/M20190666.pdf). Występuje ocena preferencji, a historia może być wysoce osobista lub ujawniać zdrowie. Przy zbiegu tych dwóch kryteriów należy co do zasady przygotować DPIA. Jedno kryterium też może wystarczyć. Nie potwierdzono dużej skali, ciągłego monitorowania sensorami ani decyzji o doniosłym skutku. Udokumentować kwalifikację w odniesieniu do planowanego pilotażu i wykonać DPIA przed rozpoczęciem przy prawdopodobnym wysokim ryzyku lub objęciu wykazem. Uwzględnić opis operacji, niezbędność, proporcjonalność, zagrożenia i zabezpieczenia. W razie utrzymującego się wysokiego ryzyka stosuje się uprzednie konsultacje z art. 36.

Art. 32 wymaga zabezpieczeń odpowiadających ryzyku, w tym poufności, integralności, dostępności, odtworzenia i regularnego sprawdzania skuteczności. Zgodnie z art. 33–34 dokumentować naruszenia. Administrator zgłasza je organowi bez zbędnej zwłoki, w miarę możliwości do 72 godzin od stwierdzenia, chyba że wystąpienie ryzyka jest mało prawdopodobne. Przy wysokim ryzyku zawiadamia też osoby bez zbędnej zwłoki z uwzględnieniem wyjątków. Procesor informuje administratora bez zbędnej zwłoki. [Wskazówki EROD dotyczące bezpieczeństwa](https://www.edpb.europa.eu/sme/be-compliant/secure-personal-data_en).

## 4. Macierz mechanizmów i luk

Ocena „test” oznacza zaliczony scenariusz na danych sztucznych. „Kod” oznacza analizę statyczną. Brak dowodu wdrożenia nie oznacza stwierdzenia incydentu.

| Obszar | Dowód i wynik | Luka lub ograniczenie |
|---|---|---|
| Rejestracja i logowanie, art. 25 i 32 | **Test.** [Rejestracja i zmiana danych](../app/api/routes/account_email.py), [logowanie](../app/api/routes/auth.py). Link, potwierdzenie urządzenia, reset hasła, odpowiedzi ograniczające ujawnianie kont, brak zwracania haseł w błędach walidacji. Logowanie 20 prób/min na IP, 5/min na parę IP i e-mail. | Liczniki są lokalne dla procesu. Przy wielu instancjach oraz proxy sprawdzić skuteczność limitów i źródło IP. Weryfikacja adresu nie dokumentuje zgody na przetwarzanie danych o zdrowiu. |
| Hasła | **Test i pomiar.** Przy rejestracji w badanej wersji 12–128 znaków. Obecnie 15–128 dla nowych haseł, zob. [aktualizacja](praca-inzynierska/poprawki-interfejsu.md). pwdlib w badanej instalacji generuje Argon2id v19, 65 536 KiB, t=3, p=4. Sprawdzono na wygenerowanym ciągu. | Parametry pochodzą z bieżącej wersji biblioteki. Nie sprawdzano skrótów rzeczywistych kont. Kopia skrótu pozostaje także w rekordzie rejestracji. |
| Google | **Test z atrapami.** [Przepływ](../app/api/routes/google_auth.py) obejmuje state, nonce, PKCE S256, kontrolę podpisu, odbiorcy i czasu, szyfrowanie kodu. Powiązanie wymaga dodatkowego sprawdzenia. | Nie testowano zewnętrznego konta ani konfiguracji konsoli. Wykluczyć kody i parametry callback z logów jak w [instrukcji](google-sign-in.md). |
| Sesje i tokeny | **Test.** [Sesje urządzeń](../app/services/device_auth.py), losowe tokeny, skróty SHA-256, rotacja, wykrycie ponownego użycia, odzyskanie identycznej próby, wylogowanie jednej lub wszystkich sesji, unieważnienie po resecie. Odpowiedź odzyskiwania szyfrowana Fernet. | Aktywna sesja odnawiana może działać bez stałego końca. Starsze sesje akceptowane do wygaśnięcia. Ochrona klucza odzyskiwania oraz usuwanie starych rekordów wymagają obsługi operacyjnej. |
| Klient Flutter | **Test i kod.** FlutterSecureStorage dla sesji, próby odświeżenia i rejestracji. iOS Keychain z unlocked_this_device, Android allowBackup=false. Testy obejmują zmianę konta, 401 i odświeżanie. | Nie potwierdzono zachowania każdej wersji systemu, kopii urządzeń ani ochrony ekranów na urządzeniu odblokowanym. |
| Izolacja danych | **Test.** [Wpisy](../app/api/routes/activities.py), statystyki, preferencje, pomysły i [serie](../app/api/routes/recommendations.py) są wiązane z właścicielem sesji. Kontrola odczytu i modyfikacji cudzych danych. | To kontrola aplikacyjna. Nie potwierdza ograniczeń konta DBA ani zasad dostępu do zrzutów. |
| HTTPS | **Test klienta i kod.** Flutter w lib/services/api_transport.dart dopuszcza poświadczenia przez HTTPS. HTTP tylko w debug dla localhost, 127.0.0.1, ::1 i 10.0.2.2. Sprawdzono odrzucenie zdalnego HTTP i obsługę błędu TLS. | Kontrola klienta nie dowodzi konfiguracji serwera. Przed dostępem spoza komputera sprawdzić certyfikat, zaufanie urządzenia, zakończenie TLS i brak publicznego wejścia HTTP do API. |
| Baza i sieć | [Compose](../compose.yaml) wiąże port PostgreSQL z 127.0.0.1. Sprawdzono klienta FastAPI na osobnym projekcie z portem dynamicznym i tymczasową bazą. | Zmiana pliku nie zmienia uruchomionego kontenera. Głównego kontenera nie odtwarzano. Nadal konieczna jest ocena uprawnień, nośnika i TLS przy dostępie zdalnym. |
| Poczta | **Test.** Rejestracja i reset z prawdziwym lokalnym Mailpitem w izolacji. Porty 1025 i 8025 Compose wiąże z pętlą zwrotną. Token umieszczany po znaku # w odnośniku, potwierdzenie przez POST. Adapter Resend testowany z atrapą. | Wiadomości zawierają sekrety jednorazowe. Lokalny SMTP bez TLS wyłącznie do prób. Nie potwierdzono retencji dostawcy, dostarczalności ani ochrony realnej skrzynki. |
| Sekrety | **Metadane i kod.** Lokalny .env jest ignorowany przez Git i ma tryb 0600. Klucz odzyskiwania może pochodzić ze środowiska lub pliku. | Nie oceniano zawartości ani rotacji kluczy, całej historii Git lub dostępu do hosta. Nie publikować konfiguracji, logów i certyfikatów prywatnych. |
| Kopie | Odczytano spisy sześciu zrzutów. Wszystkie mają sekcję danych activities, cztery również users i auth_sessions. Cztery pliki 0644 leżą w katalogu 0755, dwa 0600 w prywatnych katalogach 0700. | Sprawdzić dostęp do plików i ograniczyć go po uzgodnieniu. Nie sprawdzano zawartości rekordów, kompletności ani możliwości odtworzenia. |
| Usuwanie i dostęp | **Test.** Dostęp do własnych wpisów i transakcyjne usunięcie konta po potwierdzeniu hasłem lub powiązaną tożsamością Google. | Ręczna obsługa kopii i innych praw nadal wymaga ustalenia odpowiedzialności, kanału i weryfikacji procesu po odtworzeniu. |
| Informacja i kontakt | **Test.** Wspólny projekt informacji przed rejestracją i w ustawieniach, otwieranie poczty i kopiowanie adresu po konfiguracji. | Potrzebne są rzeczywiste dane, zatwierdzenie treści i dostępna skrzynka. Regulamin nadal jest widokiem zastępczym. |

## 5. Retencja i możliwość wykonania żądania

**Termin ważności nie oznacza fizycznego usunięcia.** W etapie 7 powstało [narzędzie retencji](../scripts/privacy_retention.py) z wycofaniem transakcji jako trybem domyślnym. Nie wprowadzono harmonogramu ani arbitralnych okresów. Udana wymiana kodu przy logowaniu Google usuwa wykorzystane wyzwanie w tej samej transakcji.

| Zasób | Faktyczny warunek działania | Minimalna decyzja dla wdrożenia |
|---|---|---|
| Oczekująca rejestracja i linki | Próba 24 h, link 30 min, próba Google 5 min | Usuwać zbędne dane po zakończeniu lub wygaśnięciu i niezbędnym okresie rozliczenia operacji. Uwzględnić e-mail i powielony skrót hasła. |
| Sesje | Dostęp 10 min, bezczynność 90 dni, odzyskanie odpowiedzi przez 60 s. Kolejna rotacja lub unieważnienie czyści zaszyfrowaną odpowiedź w odpowiednich ścieżkach. | Ustalić czyszczenie odpowiedzi po oknie i okres zachowania rekordów potrzebnych do wykrywania ponownego użycia. |
| Serie rekomendacji | Do 49 wcześniejszych serii młodszych niż 7 dni, po dodaniu do 50. Usuwanie starszych następuje przy nowej generacji danego konta. | Bez kolejnego żądania rekordy mogą pozostawać dłużej. Nie obiecywać usunięcia po 7 dniach bez niezależnej realizacji takiej reguły. |
| Konto, dziennik, quiz, pomysły | Nie zidentyfikowano automatycznego końca przechowywania. Wpis można usunąć indywidualnie. | Określić cel utrzymania historii, zasady nieaktywności, koniec pilotażu oraz procedurę usuwania. Po usunięciu wpisu sprawdzić także wcześniejsze uzasadnienia rekomendacji. |
| Logi, poczta, archiwa i kopie | Brak potwierdzonego wspólnego terminu | Określić okresy i właściciela procesu, ograniczyć dostęp, usuwać zbędne zbiory testowe zgodnie z uzgodnioną polityką, kontrolować wygaśnięcie kopii i ponowne zastosowanie usunięć po odtworzeniu. |

**Dlaczego samo usunięcie użytkownika z tabeli nie wystarczy.** [Migracja własności](../alembic/versions/20261121_05_isolate_activities.py) wiąże aktywne wpisy z użytkownikiem bez ON DELETE CASCADE. Istniejące powiązania mogą blokować usunięcie konta. Archiwizacja bez właściciela nie gwarantuje anonimowości treści. [Migracja rejestracji](../alembic/versions/20261207_12_registration_device_proof.py) ustawia verified_user_id na NULL po usunięciu użytkownika, pozostawiając potencjalnie e-mail i skrót. Kaskady obejmują m.in. zwykłe poświadczenia, tożsamości, sesje urządzeń i ich tokeny, preferencje, pomysły oraz serie. Wyjątki i powiązania pośrednie wymagają osobnej weryfikacji.

**Weryfikacja po etapie 7.** Operacja usuwa wpisy oraz powiązane próby rejestracji przed usunięciem użytkownika. W izolacji potwierdzono usunięcie danych A, pozostawienie konta B i katalogu, odwołanie sesji i wycofanie nieudanej transakcji. Nadal trzeba sprawdzić organizacyjny proces wydawania kopii, obsługę odbiorców i ponowne zastosowanie usunięć po odtworzeniu archiwum.

## 6. Ocena ryzyka dla osób

Ocena jakościowa dotyczy wariantu z ludźmi przed potwierdzeniem zabezpieczeń wdrożeniowych. Priorytet wynika z możliwej szkody i warunków ekspozycji. Nie jest oszacowaniem liczby incydentów.

| Zdarzenie i szkoda | Priorytet i uzasadnienie | Minimalne ograniczenie |
|---|---|---|
| Ujawnienie stanu psychicznego, rutyny lub danych osób trzecich | Wysoki ze względu na możliwość powiązania czasu, tekstu i konta | Ograniczyć pola, wyjaśnić zakres, unikać danych innych osób, kontrolować dostęp i podstawy z art. 9. |
| Nieuprawniony odczyt bazy, kopii, logu OAuth lub poczty | Wysoki skutek, faktyczna dostępność nieustalona | Sprawdzić interfejsy, zaporę, uprawnienia, TLS, szyfrowanie kopii i redakcję logów. |
| Przejęcie sesji lub ujawnienie cudzych danych | Wysoki skutek, prawdopodobieństwo ograniczone przez testowane zabezpieczenia | Zachować testy izolacji, rotację i wylogowanie. Chronić klucz odzyskiwania. |
| Pozostawienie danych po wygaśnięciu lub żądaniu usunięcia | Wysoki skutek w razie odtworzenia starej kopii lub niewdrożenia retencji | Zatwierdzić reguły i harmonogram, sprawdzić wykonanie procedury odtwarzania. |
| Niezrozumienie profilowania lub potraktowanie korelacji jako porady | Umiarkowany przy dobrowolnych sugestiach | Wyjaśnić źródła i ograniczenia rekomendacji. Nie przedstawiać obserwacji jako diagnozy ani gwarancji poprawy. |
| Utrata historii po awarii | Umiarkowany do wysokiego zależnie od czasu prowadzenia dziennika | Weryfikować odtworzenie i dostępność na odizolowanym środowisku. |

## 7. Minimalny zakres dalszych działań

### A. Do realizacji zadania APD w wariancie syntetycznym

1. W rozdziale pracy przedstawić przepływ danych, rolę identyfikatorów, podstawy prawne warunkowe, profilowanie, macierz zabezpieczeń, luki i wyniki testów. Wyraźnie wskazać syntetyczność materiału i granice badania.
2. Do demonstracji stosować fikcyjne adresy i świeże środowisko z Mailpitem oraz odseparowanym magazynem sesji. Nie pokazywać rzeczywistych dzienników, poczty, tokenów i zrzutów. Upewnić się, że działająca lokalna baza nie jest niepotrzebnie osiągalna z sieci, zwłaszcza na współdzielonym Wi-Fi.
3. Jeżeli w istniejącej instalacji są już dane rzeczywistych osób, ustalić ich cel i odpowiedzialność odrębnie już teraz. Prowadzenie eksperymentu syntetycznego nie rozstrzyga tej sytuacji. Nie ma podstaw do żądania nowego ekranu wyłącznie w celu udokumentowania analizy prawnej.

### B. Przed pozyskaniem danych od uczestników lub uruchomieniem usługi

1. Uzgodnić administratora i zakres z uczelnią, w razie potrzeby z IOD. Ustalić podstawy według celu, kwalifikację art. 9, minimalizację, ocenę DPIA i warunki udziału. Jeśli nie można wykazać dopuszczalności, nie uruchamiać danego przetwarzania.
2. Dostarczyć informację przed zbieraniem danych, zapewnić kontakt, ewentualny mechanizm zgody i jej wycofania oraz przetestowaną obsługę praw. Nie przedstawiać nieaktywnych kontrolek jako działającej procedury.
3. Wdrożyć i sprawdzić retencję, usunięcie, kontrolę dostępu, odtwarzanie kopii, obsługę incydentów i bezpieczeństwo sieci. Zweryfikować role i umowy tylko dla faktycznie wybranych dostawców. Dla małego pilotażu część działań może być ręczna.
4. Jeżeli planowane jest publiczne świadczenie usługi, odrębnie ustalić obowiązki związane z jej warunkami, dystrybucją i dostępem do urządzenia. Analiza RODO sama nie rozstrzyga obowiązku regulaminu w innych reżimach.

### C. Usprawnienia bez wykazanej konieczności dla obecnej pracy

Samoobsługowy eksport, panel zgłoszeń i dodatkowe metody logowania nie są potrzebne do demonstracji syntetycznej. Usuwanie własnego konta wdrożono na osobne polecenie w etapie 7.

## 8. Dowody i ograniczenia weryfikacji

- **Backend** — 79 zaliczonych, 0 pominiętych w końcowym przebiegu, jedno ostrzeżenie o przyszłej zmianie TestClient/httpx. Uruchomiono pliki test_account_email, test_auth, test_device_sessions, test_google_auth, test_activity_isolation, test_saved_activities, test_interests, test_catalog_recommendations_api, test_analytics i test_activity_updates z katalogu [tests](../tests/). Kopia kodu z Git bez .env, SQLite w pamięci, jednorazowy Mailpit z losowymi portami loopback, adresy syntetyczne. Pierwszy przebieg bez Mailpita pomijał jeden test. Nie sumowano przebiegów.
- **Flutter** — 29 zaliczonych testów z activities_api_test.dart, auth_test.dart, google_auth_test.dart oraz session_refresh_test.dart w kopii repozytorium z zależnościami offline. To testy klienta i widżetów. Nie potwierdzają konfiguracji urządzenia ani publicznego serwera.
- **Materiały etapów 2–4** — sprawdzono 21 plików pod kątem ścieżek prywatnych, sekretów, identyfikatorów i adresów, pochodzenia scenariuszy oraz poprawności strukturalnej CSV, JSON i SVG. Wskazania dotyczyły m.in. dynamicznych poświadczeń testowych, adresów przykładowych, sumy kontrolnej katalogu i przestrzeni nazw SVG. Nie stwierdzono rzeczywistych danych uczestników ani utrwalonych sekretów. Kontrola wzorców i kodu nie gwarantuje wykrycia każdej informacji prywatnej.
- Nie wykonywano operacji na głównej bazie, migracji, odtwarzania kopii, testu dostępu z sieci, testów penetracyjnych ani audytu dostawców. Nie potwierdzono stanu usług uruchomionych poza repozytorium. Obowiązki prawne należy zweryfikować dla faktycznego modelu udostępnienia.

## 9. Źródła do rozdziału

1. [Rozporządzenie (UE) 2016/679, tekst polski, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj?locale=PL) — zwłaszcza motywy 18, 26 i 35, art. 2–9, 12–22, 24–26, 28, 30, 32–37, 44–49 i 89.
2. [Komunikat Prezesa UODO z 17 czerwca 2019 r., M.P. poz. 666](https://eli.gov.pl/eli/MP/2019/666/ogl/pol) — krajowy wykaz dotyczący DPIA.
3. [EROD, zatwierdzone wytyczne Grupy Roboczej Art. 29](https://www.edpb.europa.eu/endorsed-wp29-guidelines_en) — profilowanie WP251rev.01, przejrzystość WP260 rev.01, przenoszenie WP242 rev.01 i DPIA WP248 rev.01.
4. [EROD, wytyczne 05/2020 o zgodzie](https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_202005_consent_pl.pdf) oraz [wytyczne 2/2019 dotyczące niezbędności wykonania umowy](https://www.edpb.europa.eu/system/files/documents/files/file1/edpb_guidelines-art_6-1-b-adopted_after_public_consultation_en.pdf).
5. [EROD, prawa osób](https://www.edpb.europa.eu/sme/be-compliant/respect-individuals-rights_en) i [bezpieczeństwo danych](https://www.edpb.europa.eu/sme/be-compliant/secure-personal-data_en) — materiały pomocnicze. Akty prawne są podstawą obowiązków, wytyczne wspierają interpretację.
6. [Docker, publikowanie portów](https://docs.docker.com/engine/network/port-publishing/), kod i testy wskazane w tabelach oraz [walidacja statystyk](walidacja-statystyk.md) i [walidacja rekomendacji](walidacja-rekomendacji.md) — źródła techniczne.

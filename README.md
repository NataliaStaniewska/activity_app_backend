# Activity App Backend

> Od etapu 10 samo ustawienie DATABASE_URL nie wystarcza do uruchomienia API. Przed poniższymi poleceniami wybierz [jawny tryb i konfigurację dokumentów](docs/praca-inzynierska/10-konfiguracja-uzytkowa.md). Do demonstracji stosuj [skrypt izolowany](docs/praca-inzynierska/08-demonstracja-ios.md). Nie kieruj trybu demo do bazy głównej.

Backend aplikacji Activity App oparty na FastAPI, SQLAlchemy 2.x i PostgreSQL.
Migracje schematu bazy danych są zarządzane przez Alembic.

## Wymagania

- Python 3.11 lub nowszy
- Docker Desktop (jeśli PostgreSQL nie jest już uruchomiony lokalnie)

## Konfiguracja i uruchomienie na macOS

W terminalu VS Code, w katalogu backendu:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edytuj lokalny `.env` i ustaw hasło dla lokalnej bazy. Plik `.env` jest ignorowany
przez Git. `DATABASE_URL` powinien zawierać te same dane logowania, co zmienne
`POSTGRES_USER`, `POSTGRES_PASSWORD` i `POSTGRES_DB`; przykładowo:

```dotenv
DATABASE_URL=postgresql+psycopg://activity_app:twoje-lokalne-haslo@localhost:5432/activity_app
POSTGRES_DB=activity_app
POSTGRES_USER=activity_app
POSTGRES_PASSWORD=twoje-lokalne-haslo
```

Nie zapisuj rzeczywistych danych dostępowych w repozytorium.

### Uruchom PostgreSQL

Jeśli PostgreSQL nie działa już lokalnie, uruchom go przez Docker Compose:

```bash
docker compose up -d db
```

Compose zapisuje dane w nazwanym wolumenie `postgres_data`.

### Zastosuj migracje

```bash
source .venv/bin/activate
alembic upgrade head
alembic current
```

Oczekiwana rewizja bieżącej aplikacji to `20261209_14 (head)`. Przed
aktualizacją istniejącej bazy wykonaj zweryfikowaną kopię i sprawdź na jej
odtworzeniu przejście przez brakujące rewizje. Instrukcje poniżej opisują
osobno migracje słownika i właścicieli wpisów.

### Przygotuj katalog

**Nowa baza z pustym katalogiem.** Po migracjach załaduj bieżący zestaw
168 pozycji:

```bash
python -m scripts.import_catalog
```

**Istniejąca baza z zaimportowanym katalogiem.** Jeżeli zawiera starszą
wersję katalogu, użyj procedury [aktualizacji istniejącego katalogu](#aktualizacja-istniejącego-katalogu).
Świeży import bieżącego zestawu nie wymaga uruchamiania skryptu rewizji.

### Uruchom API

```bash
python -m uvicorn app.main:app --reload
```

API: <http://127.0.0.1:8000>, dokumentacja Swagger UI: <http://127.0.0.1:8000/docs>.
Endpointy `GET /` i `GET /health` są dostępne bez odpytywania bazy.

## Migracja kategorii i emocji na identyfikatory

Rewizja `20261120_03` aktualizuje wyłącznie listy `categories` i `emotions`.
Sprawdza wszystkie rekordy przed zapisem, zachowuje kolejność elementów i
weryfikuje liczbę rekordów, ich ID oraz obie listy przed zatwierdzeniem transakcji.
Nieznana wartość, pusta lista lub duplikat po normalizacji przerywa migrację.
Ponowne uruchomienie pomija wartości już zapisane jako identyfikatory.

### Kopia przed uruchomieniem

Zatrzymaj aplikację i inne procesy zapisujące do bazy. Poniższe polecenia
uruchom w `activity_app_backend` dla lokalnej bazy Docker Compose, gdy
`DATABASE_URL` w `.env` wskazuje na tę samą bazę co usługa `db`.

```bash
umask 077
BACKUP_DIR=$(mktemp -d ../postgres-backup.XXXXXXXX)
BACKUP="$BACKUP_DIR/pre-vocabulary.dump"

docker compose exec -T db sh -ec '
  export PGPASSWORD="$POSTGRES_PASSWORD" PGOPTIONS="-c default_transaction_read_only=on"
  exec pg_dump -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom
' > "$BACKUP" &&
docker compose exec -T db pg_restore --list < "$BACKUP" > "$BACKUP_DIR/archive-list.txt" &&
docker compose exec -T db pg_restore --file=/dev/null < "$BACKUP" &&
shasum -a 256 "$BACKUP"
```

Kontynuuj po pomyślnym zakończeniu wszystkich poleceń. Kopia zawiera dane
użytkownika. Przechowuj ją poza repozytorium. Zachowaj wynik poniższej
kontroli liczności i wersji przed migracją:

```bash
docker compose exec -T db sh -ec '
  export PGPASSWORD="$POSTGRES_PASSWORD" PGOPTIONS="-c default_transaction_read_only=on"
  exec psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 \
    -c "SELECT count(*) AS activity_count FROM activities" \
    -c "SELECT version_num FROM alembic_version"
'
```

### Uruchomienie i kontrola

```bash
source .venv/bin/activate
unset DATABASE_URL
python -m alembic current
python -m alembic upgrade 20261120_03
python -m alembic current
```

Polecenia wczytają adres z `.env`. Przed uruchomieniem spodziewana rewizja
to `20261115_02`, a po udanym uruchomieniu `20261120_03`. Powtórz kontrolę
liczności z poprzedniego kroku. Liczba wpisów ma być identyczna. Migracja
sama sprawdza pełną zgodność list ze słownikiem i zachowanie wszystkich ID.
Przy błędzie sprawdź wskazany rekord przed ponowieniem.

### Odtworzenie kopii

Po zamianie aliasów na ID Alembic nie może odtworzyć ich oryginalnej pisowni.
Aby odzyskać dane sprzed migracji, odtwórz kopię w nowej bazie. Ustaw
`BACKUP` na ścieżkę do pliku kopii, jeśli pracujesz w nowej sesji terminala.
Nazwa `activity_app_pre_vocabulary` musi być wolna, a rola musi mieć prawo
tworzenia baz.

```bash
docker compose exec -T db sh -ec '
  export PGPASSWORD="$POSTGRES_PASSWORD"
  exec createdb -h 127.0.0.1 -U "$POSTGRES_USER" activity_app_pre_vocabulary
' &&
docker compose exec -T db sh -ec '
  export PGPASSWORD="$POSTGRES_PASSWORD"
  exec pg_restore -h 127.0.0.1 -U "$POSTGRES_USER" -d activity_app_pre_vocabulary \
    --single-transaction --exit-on-error
' < "$BACKUP"
```

Odtworzona baza jest osobnym punktem przywracania. Jeżeli od czasu wykonania
kopii dodano lub edytowano wpisy, uwzględnij je przed przełączeniem aplikacji
na odtworzoną bazę.

## Rejestracja i logowanie lokalne

Rewizja `20261120_04` dodaje tabele `users` i `auth_sessions`. Nie przypisuje
istniejących aktywności do kont. Jeśli baza jest jeszcze przed `20261120_03`,
zwykłe `upgrade` uruchomi też wcześniejszą migrację słownika. Do testu kont
użyj osobnej bazy, żeby zachować istniejące rekordy demonstracyjne.

### Mailpit i osobna baza testowa

Uruchom lokalną skrzynkę poleceniem `docker compose up -d mailpit`.
Panel jest dostępny na Macu pod `http://127.0.0.1:8025`, a SMTP
pod `127.0.0.1:1025`. Oba porty są wystawione tylko na pętli zwrotnej.
Mailpit nie wysyła wiadomości do rzeczywistych odbiorców.

W terminalu backendu ustaw `DATABASE_URL` na nową, pustą bazę testową.
Nie uruchamiaj tego przepływu na bazie z danymi użytkowników. Domyślne
ustawienia mailowe są podane w `.env.example`.

```bash
source .venv/bin/activate
export MAIL_PROVIDER=mailpit
export ACCOUNT_LINK_ORIGIN=http://127.0.0.1:8001
python -m alembic upgrade head &&
python -m alembic current &&
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Na symulatorze iOS uruchom Fluttera z
`--dart-define=API_BASE_URL=http://127.0.0.1:8001`. Na fizycznym iPhonie
skieruj istniejący zaufany lokalny proxy HTTPS na port 8001. Ustaw jego
adres HTTPS zarówno w `ACCOUNT_LINK_ORIGIN` przed uruchomieniem backendu,
jak i w `API_BASE_URL` przy uruchomieniu Fluttera. Proxy ma obsługiwać
ścieżki `/auth/email/action/*` i `/auth/email/action.js`. Panel Mailpit
pozostaje dostępny tylko na Macu. Link można otworzyć na Macu albo
przenieść w całości na iPhone'a i otworzyć w Safari.

1. Zarejestruj fikcyjny adres i hasło od 12 do 128 znaków. Spróbuj
   zalogować się przed potwierdzeniem. Logowanie powinno się nie udać.
2. Otwórz wiadomość z Mailpit. Samo otwarcie strony niczego nie zapisuje.
   Kliknij „Potwierdź adres e-mail”, jeśli rejestracja była Twoja. Wróć
   do aplikacji inicjującej rejestrację. Po wykryciu potwierdzenia aplikacja
   loguje automatycznie i otwiera quiz. Na innym urządzeniu zaloguj się hasłem.
   „Wyślij link ponownie” na ekranie oczekiwania dotyczy tej samej próby.
   Próba automatycznego logowania jest ważna maksymalnie 24 godziny.
3. Na ekranie logowania wybierz „Nie pamiętam hasła”. Otwórz nową
   wiadomość z Mailpit, ustaw nowe hasło i zaloguj się nim. Poprzednie
   hasło i tokeny wszystkich urządzeń powinny przestać działać.
4. W ustawieniach konta zgłoś zmianę adresu. Otwórz wiadomość dla nowej
   skrzynki i potwierdź zmianę obecnym hasłem. Nie wylogowuj się przed
   potwierdzeniem. Wróć do ustawień i wybierz „Odśwież aktualny adres”.

Linki są ważne 30 minut i działają jednokrotnie. Dotychczasowe konta
zachowują możliwość logowania, ale reset hasła przez e-mail wymaga
potwierdzonego adresu. Istniejący użytkownik może zweryfikować adres przez
„Wyślij ponownie link potwierdzający” i podanie obecnego hasła na stronie.

### Sesje urządzeń

Przed uruchomieniem backendu ustaw `AUTH_RECOVERY_KEY_FILE` na ścieżkę do
pliku z kluczem Fernet poza repozytorium lub ustaw `AUTH_RECOVERY_KEY`
z magazynu sekretów. Używaj tego samego klucza po restarcie i we wszystkich
procesach jednego środowiska. Wygeneruj go raz, z ograniczonym dostępem do
pliku. Brak lub błąd klucza blokuje wydawanie i odnowienie nowych sesji.

```bash
umask 077
export AUTH_RECOVERY_KEY_FILE="$(mktemp /tmp/activity-app-recovery.XXXXXXXX)"
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > "$AUTH_RECOVERY_KEY_FILE"
```

Access token wygasa po 10 minutach. Flutter trzyma go w pamięci, a w
bezpiecznym magazynie zapisuje refresh token i identyfikator trwającej
próby odnowienia. Każde skuteczne odnowienie przesuwa granicę 90 dni
nieaktywności. Pary wydaje logowanie hasłem, wymiana dowodu rejestracji
i `POST /auth/refresh`. Serwer może zwrócić dokładnie poprzednią
odpowiedź w ciągu 60 sekund wyłącznie dla tej samej próby i nadal
aktualnego następcy. Niedozwolone ponowne użycie odwołuje sesję urządzenia.
Zakodowana odpowiedź odzyskiwania jest przechowywana w postaci
zaszyfrowanej i czyszczona przy kolejnej rotacji lub odwołaniu rodziny.

Dotychczasowe tokeny Bearer wydane przed wdrożeniem działają do
pierwotnego wygaśnięcia. Przy następnym logowaniu użytkownik otrzyma
sesję urządzenia. Wylogowanie ze wszystkich urządzeń oraz zmiana lub
reset hasła odwołują także te starsze tokeny.

### Logowanie Google

[Konfiguracja Google Cloud i test na iPhonie](docs/google-sign-in.md).

### Resend

Ustaw `MAIL_PROVIDER=resend`, `MAIL_FROM` w zweryfikowanej domenie,
`ACCOUNT_LINK_ORIGIN` z osiągalnym HTTPS oraz `RESEND_API_KEY` w magazynie
sekretów środowiska. Wyłącz śledzenie kliknięć dla wiadomości z linkami
dotyczącymi konta. [Konfiguracja domeny w Resend](https://resend.com/docs/dashboard/domains/introduction)

Odpowiedź `202` oznacza przyjęcie żądania. Wysyłka działa w tle jednego
procesu, bez trwałej kolejki. Przy błędzie dostarczenia można ponowić
żądanie z aplikacji. Limity prób również działają w pamięci procesu.

## Migracja właścicieli aktywności

Rewizja `20261121_05` ma poprzednika `20261120_04`. Zachowuje wszystkie
dotychczasowe wpisy z ich ID i treścią, oznaczając je jako archiwalne
(`is_archived = true`, `user_id = NULL`). Nowe wpisy z API otrzymują ID
użytkownika z sesji. Importer demo tworzy wpisy archiwalne. Archiwum jest
pomijane we wszystkich trasach dostępnych dla użytkowników.

1. Zatrzymaj API, importer i inne procesy zapisujące. Zrób świeżą, zweryfikowaną
   kopię według sekcji „Kopia przed uruchomieniem” powyżej. Zanotuj rewizję,
   liczbę wpisów i ich ID. Przy 41 wpisach oczekiwane jest 41 w archiwum.
2. Najpierw przećwicz kroki na kopii bazy. Do wykonania samej rewizji izolacji
   baza musi być na `20261120_04`. Na starszej rewizji polecenie `upgrade`
   wykona także migracje pośrednie, w tym normalizację słownika, jeśli
   `20261120_03` jeszcze nie zastosowano. Zdecyduj o tym osobno przed zmianą
   bazy z istniejącymi danymi.
3. W katalogu backendu wskaż właściwą bazę w `DATABASE_URL` i uruchom:

   ```bash
   source .venv/bin/activate
   python -m alembic current
   python -m alembic upgrade 20261121_05
   python -m alembic current
   ```

4. Przed ponownym uruchomieniem API sprawdź, czy rewizja to `20261121_05`
   oraz czy zgadzają się liczność i ID. W PostgreSQL wykonaj:

   ```sql
   SELECT count(*) AS total,
          count(*) FILTER (WHERE is_archived AND user_id IS NULL) AS archived,
          count(*) FILTER (WHERE NOT is_archived AND user_id IS NOT NULL) AS owned
   FROM activities;
   ```

   Bezpośrednio po migracji `total` i `archived` mają być równe liczbie
   sprzed migracji, a `owned` ma wynosić 0.
5. Uruchom backend i Fluttera z tej samej wersji zmian. Przetestuj dwa nowe
   konta i potwierdź, że oba startują z pustą historią. Po dodaniu wpisu
   z A sprawdź listę i statystyki B. Przy problemie zatrzymaj API i
   odtwórz kopię w osobnej bazie. Rewizja blokuje downgrade usuwający
   właścicieli. Nie uruchamiaj starej, otwartej wersji API na bazie
   zawierającej wpisy przypisane do kont.

## API aktywności

- `POST /activities` — utworzenie aktywności (odpowiedź `201`).
- `GET /activities` — lista od najnowszej aktywności.
- `GET /activities/{id}` — szczegóły albo `404`.
- `PUT /activities/{id}` — aktualizacja własnego wpisu (odpowiedź `200`) albo `404`.
- `DELETE /activities/{id}` — usunięcie (odpowiedź `204`) albo `404`.
- `GET /catalog/activities` — aktywne pozycje katalogu; obsługuje parametry
  `q` (wyszukiwanie po nazwie) i `category` (identyfikator kategorii lub jej
  polska nazwa). Wyszukiwanie nie rozróżnia wielkości liter ani polskich znaków.

Trasy wymagają tokenu Bearer. Pozycja katalogowa zawiera kategorie, tagi,
dostępne lokalizacje i rodzaje towarzystwa, orientacyjny czas oraz informację
o grupie wariantów. `POST /activities` nadal przyjmuje dotychczasowe dane;
opcjonalne `catalogActivityId` wiąże wpis z aktywną pozycją katalogu, a
`tagIds` przypisuje tagi słownika do aktywności własnej. Wpis zachowuje
podaną nazwę, oceny i kontekst wykonania.

Aktualizacja wymaga tych samych pól obowiązkowych co utworzenie wpisu.
Pominięcie pola opcjonalnego zachowuje jego wartość. Wyślij `null`, aby
wyczyścić pole tekstowe, ocenę samopoczucia przed aktywnością lub powiązanie
z katalogiem. Pusta lista `tagIds` usuwa tagi. Wpis może zachować
powiązanie z wycofaną pozycją. Nowe powiązanie wymaga aktywnej pozycji.

Daty wejściowe muszą zawierać strefę czasową i nie mogą wskazywać przyszłości;
wartości są przechowywane jako daty ze strefą czasową.
`rating`, `moodAfter` oraz opcjonalne `moodBefore` przyjmują wartości 1–5.
Kategorie i emocje są wymagane i nie mogą być puste. `activityName` ma limit
100 znaków, `likes` i `dislikes` 200, a `notes` 300.

### Przykładowy POST w Swagger UI

Otwórz <http://127.0.0.1:8000/docs>, rozwiń `POST /activities`, wybierz
**Try it out**, wklej przykładowy JSON i wybierz **Execute**:

```json
{
  "activityName": "Spacer",
  "date": "2025-03-08T14:30:00+01:00",
  "categories": ["Ruch", "Relaks"],
  "locationType": "outdoor",
  "companyType": "alone",
  "moodBefore": 2,
  "moodAfter": 4,
  "rating": 5,
  "emotions": ["spokój", "radość"],
  "likes": "Świeże powietrze",
  "dislikes": null,
  "notes": "Spacer w parku"
}
```

Formularz Fluttera wysyła `rating`, `emotions`, `companyType` i
`locationType`. Wartości lokalizacji to `indoor`, `outdoor`, `mixed`,
a wartości towarzystwa to `alone`, `withOthers`.

## Preferencje quizu zainteresowań

Chronione przez Bearer endpointy `GET` i `PUT /users/me/interest-preferences`
obsługują odpowiedzi quizu jako pary `{kind, value}`. Przykładowy zapis:

```json
{
  "features": [
    {"kind": "tag", "value": "nature"},
    {"kind": "category", "value": "physical_activity"},
    {"kind": "location", "value": "outdoor"},
    {"kind": "company", "value": "withOthers"}
  ]
}
```

`features: null` oznacza pominięcie quizu: kończy onboarding bez zmian
preferencji. Pusta lista jawnie czyści odpowiedzi quizu. Zapis zastępuje tylko
wartości reprezentowane przez 15 odpowiedzi; pozostałe historyczne tagi i
preferencje cechowe pozostają zachowane. Migracja `20261122_08` przenosi dawne
`at_home`, `fresh_air` i `social` odpowiednio do preferencji lokalizacji i
towarzystwa.

## Rekomendacje katalogowe

`POST /recommendations/generate` wymaga tokenu Bearer i zwraca od zera do
trzech pozycji z aktywnego katalogu na podstawie historii i preferencji
bieżącego konta, w tym odpowiedzi quizu kategorii, tagów, miejsca i
towarzystwa. Zwracane pola to `name`, `category` (angielski identyfikator
kategorii), `reason` oraz `catalogActivityId`. Pusty katalog zwraca
`200` z `{"recommendations":[]}`. Trasa korzysta z katalogu i preferencji użytkownika
w schemacie z rewizji `20261122_08`.

### Aktualizacja istniejącego katalogu

Nie używaj importera do aktualizacji zmienionej treści istniejących pozycji.
Do zatwierdzonej rewizji służy osobny skrypt, który nie czyta `.env`, wymaga
jawnego adresu PostgreSQL, blokuje tabele katalogu i wykonuje zmiany w jednej
transakcji. Aktualizuje istniejące rekordy bez zmiany ich ID, zachowuje
historyczne powiązania, oznacza wycofane pozycje jako nieaktywne i dodaje
zamienniki z nowymi kodami. Stan niezgodny z bazową lub już zastosowaną rewizją
jest odrzucany bez zmian.

Przed zastosowaniem wykonaj i zweryfikuj kopię zapasową bazy. Najpierw sprawdź
stan. Uruchom tryb `--apply`, gdy kontrola zwróci `ready`. Stan
`already_applied` oznacza, że aktualizacja została już wykonana:

```bash
python -m scripts.revise_catalog --database-url "$CATALOG_REVISION_DATABASE_URL" --check
python -m scripts.revise_catalog --database-url "$CATALOG_REVISION_DATABASE_URL" --apply
python -m scripts.revise_catalog --database-url "$CATALOG_REVISION_DATABASE_URL" --check
```

`CATALOG_REVISION_DATABASE_URL` ustaw lokalnie na docelową bazę; nie zapisuj
adresu ani poświadczeń w repozytorium. Rewizja nie wymaga migracji schematu.

W Swagger UI wybierz „Authorize” i użyj tokenu z `POST /auth/login`.

## Zapisane pomysły

`GET /saved-activities` zwraca pomysły bieżącego konta. Aby zapisać własny
pomysł, wyślij `POST /saved-activities` z polem `name`. Dla rekomendacji
podaj także `catalogActivityId` i opcjonalnie `category`. Powtórzenie zapisu
tej samej pozycji katalogowej zwraca istniejący pomysł. Usuń pomysł przez
`DELETE /saved-activities/{id}`. Wszystkie trasy wymagają tokenu Bearer.

## Analiza historii

- `GET /statistics` — liczby wpisów i unikalnych aktywności/kategorii, statystyki
  aktywności, kategorii i kontekstów, rozkład `moodAfter` oraz średnia zmiana
  nastroju `moodAfter - moodBefore` dla uwierzytelnionego użytkownika.

Każda średnia ma pola `mean` i `observations`. Przy braku obserwacji `mean` ma
wartość `null`, a zbiory są puste. Kategorie wielokrotnego wyboru są liczone
osobno dla każdej kategorii w danym wpisie. Rozkład `moodAfter` zawiera tylko
zaobserwowane wartości. Obliczenia opisują zaobserwowane zależności, ale nie
dowodzą, że aktywność spowodowała zmianę samopoczucia.

Przykładowa odpowiedź `GET /statistics`:

```json
{
  "totalEntries": 3,
  "distinctActivities": 1,
  "distinctCategories": 2,
  "activityOccurrences": [
    {
      "activityName": "Spacer",
      "count": 3,
      "meanMoodAfter": {"mean": 4.0, "observations": 3},
      "meanRating": {"mean": 4.33, "observations": 3}
    }
  ],
  "moodAfterDistribution": [
    {"value": 3, "count": 1},
    {"value": 4, "count": 2}
  ],
  "categories": [
    {
      "name": "Relaks",
      "count": 2,
      "meanMoodAfter": {"mean": 4.5, "observations": 2},
      "meanRating": {"mean": 4.5, "observations": 2}
    },
    {
      "name": "Ruch",
      "count": 2,
      "meanMoodAfter": {"mean": 3.5, "observations": 2},
      "meanRating": {"mean": 4.0, "observations": 2}
    }
  ],
  "locationTypes": [
    {
      "name": "outdoor",
      "count": 3,
      "meanMoodAfter": {"mean": 4.0, "observations": 3},
      "meanRating": {"mean": 4.33, "observations": 3}
    }
  ],
  "companyTypes": [
    {
      "name": "alone",
      "count": 3,
      "meanMoodAfter": {"mean": 4.0, "observations": 3},
      "meanRating": {"mean": 4.33, "observations": 3}
    }
  ],
  "diversity": {"uniqueActivities": 1, "uniqueCategories": 2},
  "meanMoodChange": {"mean": 1.0, "observations": 2}
}
```

### Dane demonstracyjne

Importer dodaje 40 syntetycznych wpisów w jednej transakcji. Nie uruchamia się
automatycznie, nie usuwa aktywności, a rejestr importu w osobnej tabeli zapobiega
duplikatom przy ponownym uruchomieniu:

```bash
alembic upgrade head
python -m scripts.import_demo_data
```

## Testy

Testy CRUD, analizy, walidacji i idempotencji importera działają bez PostgreSQL
(na SQLite w pamięci):

```bash
pytest
```

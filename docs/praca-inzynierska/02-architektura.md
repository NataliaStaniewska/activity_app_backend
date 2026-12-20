# 2. Architektura i komunikacja komponentów

[Wymagania](01-wymagania.md) · [Model danych](03-model-danych.md) · [Źródło rysunku w Mermaid](diagramy/01-architektura.mmd)

![Architektura aplikacji, serwera i usług zewnętrznych](diagramy/01-architektura.svg)

**Rysunek 1.** Komponenty i kierunki komunikacji. Strzałka do PostgreSQL od strony Alembic przedstawia zarządzanie schematem poza obsługą żądań. Opracowanie własne na podstawie obu repozytoriów.

## 2.1. Podział odpowiedzialności

Activity App ma architekturę klient–serwer. Flutter komunikuje się z jednym backendem FastAPI, w którym wydzielono moduły funkcjonalne. REST API stanowi kontrakt między procesami. SQLAlchemy działa wewnątrz serwera, a klient mobilny nie potrzebuje poświadczeń PostgreSQL. Za pośrednictwem API użytkownicy korzystają ze wspólnego katalogu i prywatnych danych swoich kont.

| Repozytorium i położenie | Odpowiedzialność |
|---|---|
| Flutter, `lib/main.dart`, `lib/screens/` | Utworzenie klienta i magazynu, bramka sesji, nawigacja, formularze i prezentacja danych. |
| Flutter, `lib/models/`, `lib/enums/` | Reprezentacja wpisów, statystyk i preferencji oraz odwzorowanie identyfikatorów na etykiety. |
| Flutter, `lib/services/` | AuthApi obsługuje konto, ActivitiesApi zasoby dziennika i analityki. SessionRefresh koordynuje odnowienie, SavedActivitiesStore aktualizuje listę pomysłów. |
| Flutter, `test/`, `tool/e2e/` | Testy jednostkowe i widżetów oraz procedura integracyjna dla tymczasowej kopii projektu na iOS. |
| Backend, [app/main.py](../../app/main.py) i [app/api/routes](../../app/api/routes/) | Aplikacja ASGI obsługiwana przez Uvicorn, rejestracja routerów, zależności uwierzytelniania i obsługa operacji HTTP. |
| Backend, [app/schemas](../../app/schemas/) i [app/core](../../app/core/) | Walidatory i modele odpowiedzi Pydantic, konfiguracja dostępu, dopuszczalne cechy quizu, parametry rekomendacji. |
| Backend, [app/services](../../app/services/) | Sesje, tożsamość Google, wysyłka wiadomości, obliczenia statystyczne, selekcja wzorców i rekomendacje. |
| Backend, [app/db](../../app/db/) i [app/models](../../app/models/) | Silnik, sesje SQLAlchemy, mapowanie relacyjne i ograniczenia. Routery także wykonują zapytania bezpośrednio przez sesję ORM. |
| Backend, [alembic/versions](../../alembic/versions/) i [scripts/catalog_data](../../scripts/catalog_data/) | Ewolucja schematu oraz wersjonowane źródła słownika i katalogu. Utworzenie tabel i wypełnienie katalogu są osobnymi operacjami. |
| Backend, [tests](../../tests/) i [docs/experiments](../experiments/) | Testy aplikacji oraz skrypty walidacyjne uruchamiane niezależnie od API. |

## 2.2. Przepływ żądania

1. Ekran tworzy dane wejściowe lub zleca pobranie zasobu. Klient buduje adres na podstawie parametru kompilacji `API_BASE_URL`. W przypadku zasobów prywatnych dodaje nagłówek `Authorization: Bearer …`.
2. Uvicorn przekazuje żądanie do FastAPI. Zależności udostępniają sesję SQLAlchemy i ustalają bieżące konto. Pydantic sprawdza typy, zakresy i słowniki. W kontrakcie dziennika występują aliasy takie jak `moodAfter`, a odpowiedź sesji zawiera m.in. `access_token`. Klient uwzględnia format konkretnej trasy.
3. Router odczytuje lub modyfikuje rekordy. Przy zapisie wpisu zatwierdza transakcję i odświeża obiekt. Przy generowaniu rekomendacji blokuje wiersz właściciela, aby uporządkować równoległe operacje na historii jego serii.
4. Model odpowiedzi wyznacza zestaw pól przekazywanych klientowi w JSON. Flutter aktualizuje stan odpowiedniego ekranu. Kod 204 nie zawiera treści. Po błędzie sieci wynik operacji zapisu może pozostać nieznany, dlatego klient nie powiela automatycznie każdego zapisu.

Na urządzeniu część czynności, np. filtrowanie pobranej historii, działa lokalnie. Dane trwałe konta znajdują się w PostgreSQL. Stan listy w otwartym widoku może różnić się od bazy po operacji wykonanej w innej sesji.

## 2.3. Tożsamość i cykl sesji

Dla rejestracji hasłem serwer przechowuje skrót Argon2id i wystawia jednorazowe wyzwanie. Potwierdzenie adresu i odebranie sesji przez urządzenie są oddzielnymi operacjami. Alternatywny przepływ Google wykorzystuje przeglądarkę oraz serwerową wymianę kodu z PKCE i sprawdzeniem tokenu tożsamości. Obie ścieżki kończą się wydaniem sesji aplikacji.

Serwer przechowuje skróty losowych tokenów. Dostęp jest ważny 10 minut. Aktywność sesji urządzenia podlega limitowi 90 dni bezczynności, liczonemu od odświeżenia lub utworzenia. Weryfikacja obejmuje ważność tokenu, stan sesji i aktywność konta. Starsze sesje Bearer mogą być odczytywane do wygaśnięcia. Wylogowanie dotyczy jednej sesji lub wszystkich sesji konta.

Flutter przechowuje dane odświeżenia i próbę rejestracji w FlutterSecureStorage. Dla iOS ustawiono dostępność Keychain po odblokowaniu na bieżącym urządzeniu. Odświeżenie zużywa poprzedni token i wystawia następną parę. Przez 60 sekund powtórzenie tej samej próby z ważnym, niewykorzystanym następcą pozwala odzyskać zaszyfrowaną odpowiedź. Niezgodne ponowne użycie zużytego tokenu unieważnia rodzinę sesji. Szczegóły zawierają [device_auth.py](../../app/services/device_auth.py) oraz [analiza mechanizmów ochrony](../analiza-prawna-ochrona-danych.md).

## 2.4. Granice przetwarzania

- **Analityka.** Backend pobiera wpisy właściciela, tworzy grupy i agregaty, wyznacza kandydatów na obserwacje oraz formatuje uzasadnienia. Flutter wybiera okres i prezentuje odpowiedź.
- **Rekomendacje.** Backend buduje profil z historii i quizu, szereguje aktywne pozycje, zapisuje serię i przekazuje wybrane pola. Wektor jest obliczany na żądanie. Baza utrwala wcześniejsze serie. Nie ma oddzielnej usługi trenowania modelu.
- **Integracje.** Lokalny Mailpit przechwytuje pocztę testową. Opcjonalnym dostawcą wysyłki jest Resend. Google uczestniczy w uwierzytelnianiu. W badanych ścieżkach obliczenia na dzienniku odbywają się na własnym serwerze.
- **Transport.** Dla poświadczeń klient wymaga HTTPS z wyjątkiem lokalnych adresów pętli zwrotnej i adresu hosta emulatora Androida w trybie debug. Nie jest to dowód wdrożenia TLS na publicznym serwerze.

Opis uruchamiania na macOS, zależności od bazy i odrębnej konfiguracji poczty zawiera [README backendu](../../README.md). [Konfiguracja Google](../google-sign-in.md) dotyczy wyłącznie opcjonalnej ścieżki logowania. Dokumentacja nie zawiera wartości sekretów.

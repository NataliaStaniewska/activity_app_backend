# Poprawki interfejsu i obsługi konta

**Zakres.** Wersja po etapie 10. Aktualizacja dotyczy interfejsu oraz obsługi poświadczeń. Bez migracji, zmian obliczeń statystycznych i algorytmu rekomendacji. Zrzuty przedstawiają symulator iPhone 17 Pro z iOS 26.2 oraz dane syntetyczne.

## Ekrany

- Logowanie i rejestracja mają wspólną kartę, wyśrodkowany nagłówek, pola z ikonami oraz ciemniejszy róż przycisku głównego. Pod formularzem znajdują się „Polityka prywatności” i „Regulamin”. Skrypt demonstracji dodaje oznaczenie danych syntetycznych przez SYNTHETIC_DEMO. Zwykła kompilacja nie pokazuje tego podpisu.
- „Potwierdź swój adres e-mail” wskazuje adres i kolejne czynności. Wiadomość potwierdzająca zawiera wersję tekstową i HTML, odsyłacz z tym samym sekretem we fragmencie adresu i informację o ważności przez 30 minut. Samo otwarcie strony nie potwierdza konta. Użytkownik potwierdza operację w przeglądarce i wraca do aplikacji. Strony potwierdzenia i resetu korzystają z lokalnego arkusza stylów.
- Pusta historia i ekran główny pokazują „Nie masz jeszcze żadnych wpisów”. Brak wyników filtrowania ma oddzielny komunikat. Ustawienia zachowują adres konta i stan wylogowania, a zbędne podpisy akcji usunięto.
- „Pomoc i kontakt” wyjaśnia odzyskiwanie hasła, oczekiwanie na wiadomość i obsługę zgód. W demonstracji bez adresu opisuje brak skrzynki i nieaktywne zgody. Dla skonfigurowanego adresu zachowano mailto i kopiowanie.

## Uwierzytelnianie i bezpieczeństwo

**Zmiana w ustawieniach.** Konto z hasłem musi mieć ważną sesję i podać aktualne hasło. Serwer sprawdza je w `_reauthenticate`. Brak pola zwraca 422, błędna wartość 403. Sama sesja nie wystarcza. Nowy formularz objaśnia wymagania i konieczność ponownego logowania.

**Odzyskiwanie.** „Nie pamiętam hasła” inicjuje oddzielną procedurę. Odpowiedź 202 i tekst „Jeśli reset jest możliwy, otrzymasz link ważny 30 minut.” nie rozstrzygają, czy konto istnieje. Reset wymaga jednorazowego linku wysłanego na potwierdzony adres konta z hasłem. Nie wymaga podania zapomnianego hasła. Po udanej zmianie i po resecie wcześniejsze sesje są unieważniane.

**Uzasadnienie.** Weryfikacja adresu podczas rejestracji nie stanowi drugiego czynnika przy kolejnych logowaniach. Dotychczasowe 12 znaków było poniżej minimum 15 dla hasła używanego samodzielnie według [NIST SP 800-63B-4, sekcja 3.1.1.2](https://pages.nist.gov/800-63-4/sp800-63b.html#passwordver) i [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html). Porównaj [OWASP Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) dla neutralnej odpowiedzi i odrębnej procedury resetu.

- Nowe hasła przy rejestracji, zmianie i resecie muszą mieć 15–128 punktów kodowych Unicode. Pozostawiono spacje i polskie litery, bez obowiązkowych klas znaków. Login oraz sprawdzanie starego hasła pozostają zgodne z istniejącymi kontami. Nie zmieniano zapisanych skrótów.
- Lokalna kontrola porównuje cały proponowany sekret z ograniczoną listą przewidywalnych wartości, powtarzanych sekwencji i danych związanych z kontem. Nie przesyła hasła do zewnętrznej usługi. Nie jest pełną bazą ujawnionych haseł ani certyfikacją zgodności z NIST. Zachowano Argon2id i limity prób.

## Informacja i zgody

W obu trybach można otworzyć dokumenty przed podaniem danych. Zarejestrowanie konta oraz odczyt dokumentu nie tworzą zgody. W demo/synthetic próba zapisania decyzji zwraca 409. W user/approved decyzje podejmuje się po zalogowaniu w Ustawienia → Prywatność i regulamin → Polityka prywatności. Odmowa i brak zgody blokują zależne operacje. Pierwsza zgoda dotyczy dziennika i analiz. Do personalizacji potrzebna jest również druga. Serwer rejestruje właściciela, cel, decyzję, wersję i czas. Po wycofaniu stosuje reguły usuwania z [instrukcji konfiguracji](10-konfiguracja-uzytkowa.md). Weryfikacja trybu zatwierdzonego używała wyłącznie izolowanych danych testowych.


## Weryfikacja zmian

| Zakres | Wynik | Co sprawdzono |
|---|---|---|
| Backend na odizolowanym PostgreSQL 16 | 262 zaliczone, 0 pominiętych, 5 ostrzeżeń o przestarzałych ustawieniach lub interfejsach | Rejestracja, wiadomość tekstowa i HTML w Mailpit, ważność i jednorazowość linków, reset, zmiana hasła, granice długości, starsze hasła, zgody z odczytem bazy, usuwanie konta, statystyki i rekomendacje |
| Ponowna kontrola konta i prywatności po ostatniej zmianie komunikatu resetu | 27 zaliczonych, 1 ostrzeżenie o przestarzałym interfejsie | Dla hasła krótkiego i 129-znakowego formularz wskazuje długość hasła. Po obu błędach można użyć tego samego linku do skutecznego resetu. To podzbiór pełnej regresji. |
| Flutter | 72 zaliczone | Formularze, walidacja, komunikaty, dokumenty, kontakt, historia i regresja funkcji głównych |
| Analiza statyczna Fluttera | 23 uwagi informacyjne, bez błędów i ostrzeżeń | Analiza z opcją `--no-fatal-infos` |
| iOS + API | Jeden scenariusz zaliczony ponownie po korekcie kontrastu | Dokumenty przed rejestracją, potwierdzenie przez Mailpit, automatyczne logowanie, quiz, katalog, dziennik, statystyki, rekomendacje, zapis pomysłu, ponowne logowanie, izolacja, pomoc, formularz zmiany hasła i usunięcie konta |

W scenariuszu iOS po usunięciu edytowanego wpisu pozostało sześć pomiarów. Średnie przed i po wyniosły 2 i 4. Wszystkie pomiary wykazały poprawę, średnia i mediana zmiany wyniosły +2. Dwie pierwsze serie rekomendacji nie miały wspólnych pozycji. Zapisany pomysł nie wrócił w następnej serii w aplikacji ani w pięciu dodatkowych seriach z API.

Test iOS łączył obsługę interfejsu z przygotowaniem danych i asercjami po stronie API. Potwierdzenie z Mailpit wykonano przez HTTP. Zmianę i reset hasła zweryfikowano oddzielnie. Nie testowano zewnętrznej dostarczalności wiadomości ani rzeczywistej skrzynki odbiorcy. Wynik neutralnego komunikatu nie przesądza o identycznym czasie odpowiedzi.

Do powtórzenia służą [skrypt regresji backendu](regresja-postgres.sh), `flutter test` w repozytorium mobilnym oraz `tool/e2e/README.md` z opcją `--dart-define=STAGE_DELETE=true`. Przebieg przed zapisem zmian korzystał z roboczych kopii źródeł. Zrzuty wykonano dodatkowo przez simctl w tymczasowej kopii scenariusza. Testy nie wykorzystywały głównej bazy.

## Materiały do pracy

[Logowanie](ekrany-konta/01-logowanie.png) · [Rejestracja](ekrany-konta/02-rejestracja.png) · [Potwierdzenie](ekrany-konta/03-potwierdzenie.png) · [Ekran główny](ekrany-konta/04-start.png) · [Ustawienia](ekrany-konta/05-ustawienia.png) · [Pomoc](ekrany-konta/06-pomoc.png) · [Zmiana hasła](ekrany-konta/07-haslo.png)

W pracy należy podmienić ilustracje zmienionych widoków i uwzględnić zasady nowych haseł w opisie bezpieczeństwa. Wyniki badań algorytmów, ERD i migracje pozostają aktualne. Wyników regresji nie należy dodawać do liczebności wcześniejszych zestawów testowych.

## Decyzje właścicielki

Demonstracja syntetyczna nie wymaga dodatkowych decyzji. Przed obsługą rzeczywistych danych pozostaje zatwierdzenie treści, danych administratora, kontaktu i nadawcy oraz uruchomienie infrastruktury według [instrukcji](10-konfiguracja-uzytkowa.md). Warto również ustalić źródło aktualizacji lokalnej listy popularnych haseł.

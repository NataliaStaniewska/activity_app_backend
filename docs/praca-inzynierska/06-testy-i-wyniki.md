# 6. Metody testowania i wyniki walidacji

[Wymagania](01-wymagania.md) · [Algorytmy](05-algorytmy.md)

## 6.1. Podstawa i środowisko

Zestawienie dotyczy wyników etapów 1–5 dla wersji opisanych w [rozdziale 1](01-wymagania.md). W etapie 6 zweryfikowano materiały i zgodność opisów z kodem. Nie uruchamiano ponownie scenariuszy modyfikujących dane. Jednostkami oceny są zależnie od etapu punkty scenariusza użytkownika, testy automatyczne, historie syntetyczne lub serie. Zbiory testów częściowo się pokrywają, dlatego nie podaje się łącznej liczby unikalnych przypadków.

| Etap | Metoda i środowisko | Wynik i zakres dowodu |
|---|---|---|
| 1 · infrastruktura | PostgreSQL 16.14, Alembic, backend FastAPI | Według informacji przekazanej po etapie 1 środowisko zweryfikowano pomyślnie, rewizja 20261209_15. Brak odrębnego pełnego protokołu tego etapu w sprawdzonych materiałach. Nie przypisano liczby testów ani wyniku migracji konkretnej kopii. |
| 2 · przebieg użytkownika | macOS, iPhone 17 Pro w symulatorze iOS 26.2, Flutter integration_test, Uvicorn, wydzielony PostgreSQL 16.14, Mailpit | 15/15 punktów jednego scenariusza, potwierdzonych w różnym zakresie przez interfejs, HTTP i SQL. Powtórzenie scenariusza na nowym symulatorze zakończyło się powodzeniem. |
| 3 · statystyki | Python 3.13.13, SQLAlchemy 2.0.51 według protokołu, SQLite i PostgreSQL 16.14, obliczenia referencyjne | 56/56 oczekiwanych zestawów po korekcie jednego oczekiwania. Dodatkowo 53 zaliczone testy backendu i 8 testów widżetów. Wyłączono jeden test importera demonstracyjnego. |
| 4 · rekomendacje | Python 3.13.13, SQLAlchemy 2.1.8, SQLite w pamięci, izolowany PostgreSQL 16.14 | 21 profili, 8 wariantów, 8 serii na profil oraz 2 dodatkowe konta w długiej próbie. 28 testów regresji zaliczonych, w tym test współbieżności. |
| 5 · ochrona danych | Kopie repozytoriów bez lokalnego .env, SQLite w pamięci, jednorazowy Mailpit, testy Fluttera offline | W końcowym przebiegu 79 zaliczonych testów backendu i 29 klienta. Pierwszej próby bez dedykowanego Mailpita nie doliczano. |

## 6.2. Spójność przebiegu użytkownika

Źródłem jest lokalny protokół `Activity-App-Etap2-20261220-35ZWY6h5/Raport.md` z katalogu projektu poza repozytorium backendu. Zawiera odwołania do dzienników Flutter, HTTP, PostgreSQL oraz porównania profili. Odtworzenie opisano w repozytorium Flutter, w `tool/e2e/README.md` i `tool/e2e/journey_test.dart.in` z commitu `f7d3294`. Próba wykorzystywała 168 aktywnych pozycji katalogu.

| Punkty | Sposób sprawdzenia | Zaobserwowany rezultat |
|---|---|---|
| 1–3 | Formularz, Mailpit przez HTTP, odpytywanie sesji i quiz | Przejście z 202 do 200, automatyczne wejście do quizu, zachowanie czterech cech. Nie sprawdzano ręcznego naciśnięcia przycisku w przeglądarce. |
| 4–8 | Wyszukanie spaceru, zapis, historia, edycja, usunięcie i odczyt przez API | Oceny 2→4, przyjemność 5. Edycja zmieniła ocenę po na 5, pozostałe pola zachowano. Po DELETE 204 odczyt dał 404, pozostało sześć przygotowanych wpisów. |
| 9–10 | Trzy marsze i trzy biegi z ocenami 2→4. Porównanie UI, API i SQL | Średnia i mediana zmian +2, 6 popraw, pełna obserwacja dla ruchu. Uzasadnienie na ekranie dotyczyło 6 z 6 par. |
| 11–14 | Sprawdzenie cech katalogowych, porównanie serii oraz zapis propozycji | Pierwsze 3/3 pasowały do przyrody lub ruchu. Druga trójka była rozłączna. Zapisany kod nie pojawił się w 18 kolejnych pozycjach sprawdzonych w UI i API. |
| 15 | Wylogowanie, ponowny dostęp i porównanie z wcześniejszym stanem | Zachowane wpisy, preferencje i zapisany pomysł. |

Poza głównym przebiegiem potwierdzono brak dostępu drugiego konta do wpisu i pomysłu pierwszego (404), rozłączne wyniki dwóch pojedynczych zainteresowań oraz powtarzalność odpowiedzi dla tego samego klucza w obrębie konta. Próba pomocnicza ujawniła też ograniczenie. Po równoległym dodaniu rekordów przez API otwarty ekran historii nie pobrał ich samoczynnie. SQL potwierdził obecność wpisów mimo chwilowo pustego widoku.

## 6.3. Walidacja obliczeń i wrażliwość progów

[Raport statystyczny](../walidacja-statystyk.md) obejmuje 56 historii kontrolnych K, 25 wcześniejszych H i 302 wygenerowane G. W 383 historiach znalazło się 4315 wpisów, w tym 2543 pełne pary. Dla 3787 grup porównywano miary z obliczeniami referencyjnymi. W 56 scenariuszach K sprawdzano również oczekiwaną kolejność i rodzaj komunikatów. W 24 prawidłowym wynikiem była pusta lista. W K53 początkowo pominięto trzeci dopuszczalny komunikat. Po analizie nakładania grup skorygowano wzorzec odpowiedzi, zachowując algorytm. Pierwszy wynik wynosił 55/56.

| Minimalna liczebność | Historie z obserwacją | Kandydaci | Wyświetlone obserwacje |
|---|---:|---:|---:|
| 4 | 197 | 553 | 211 |
| 5, konfiguracja bieżąca | 187 | 535 | 201 |
| 6 | 179 | 523 | 191 |
| 8 | 163 | 486 | 171 |

Podwyższenie progu ograniczyło liczbę komunikatów, zmieniając również zakres kwalifikacji wstępnej. Wariant bieżący dał 150 pełnych obserwacji zmiany, 19 przyjemności, 12 nastroju po i 20 wstępnych. Łącznie 16 konfiguracji na 383 historiach dało 6128 przebiegów na silnik. Sześć plików wynikowych SQLite i PostgreSQL było identycznych. [Scenariusze](../validation/scenarios.csv) · [Analiza wrażliwości](../validation/sensitivity.csv) · [Skrypt](../experiments/validate_statistics.py).

## 6.4. Jakość rekomendacji

[Raport rekomendacji](../walidacja-rekomendacji.md) porównuje osiem wariantów dla katalogu 168 aktywności, 30 tagów i 19 grup. Tabela obejmuje wszystkie osiem wariantów. Precision@3 to udział trafień w trzech miejscach według ręcznie określonych list kodów dla 16 profili. Cos17 to średni cosinus z pełnym profilem na wspólnym zbiorze 17 profili. ILD jest średnią odległością 1 − cosinus między parami pozycji w seriach z co najmniej dwoma wynikami.

| Wariant | Precision@3 | Cos17 | ILD |
|---|---:|---:|---:|
| B · stała kolejność bazowa | 10,42% | 0,168 | 0,853 |
| Q · quiz | 47,92% | 0,422 | 0,603 |
| P · oceny przyjemności | 60,42% | 0,566 | 0,480 |
| H · oceny i zmiana nastroju | 70,83% | 0,620 | 0,436 |
| F · wszystkie kanały, ranking cosinusowy | 81,25% | 0,695 | 0,368 |
| L · reguły wyboru, λ = 1 | 81,25% | 0,643 | 0,429 |
| M · reguły wyboru, λ = 0,6 | 60,42% | 0,622 | 0,534 |
| R · MMR z rotacją | 71,35% | 0,537 | 0,555 |

Warianty B–M obliczono raz i powielono jako stały punkt odniesienia. Tylko R generował osiem kolejnych serii z zapisem stanu. Przy przejściu P→H przybyło pięć trafień na 48 miejsc w statycznej rundzie, pochodzących z trzech profili. L→M zwiększyło ILD w 17 z 19 niepustych profili, obniżając zgodność z etykietami w 10 z 16 oznaczonych. W R zwrócono 456 propozycji, a 16 ze 168 serii było pustych dla dwóch profili z samymi ujemnymi sygnałami.

W rundach 2–8 liczba powtórzeń względem poprzedniej serii wyniosła 0/399, względem dowolnej wcześniejszej 8/399. W osobnej próbie po 52 serie na konto zapisany pomysł nie wrócił w żadnej z 51 nowych serii. Na koncie kontrolnym powrócił w dziewiątej. Wyniki obu silników poza czasem były identyczne. Dla 168 sekwencyjnych wywołań funkcji endpointu na PostgreSQL mediana wyniosła 12,09 ms, a percentyl 95 wyniósł 14,83 ms. Pomiar zawiera operacje SQL i zatwierdzenie, pomija HTTP, uwierzytelnienie i interfejs.

[Zestawienie CSV](../recommendations/summary.csv) · [Wykres wariantów](../recommendations/variants.svg) · [Wykres rotacji](../recommendations/rotation.svg) · [Skrypt](../experiments/validate_recommendations.py)

## 6.5. Bezpieczeństwo i interpretacja

W etapie 5 sprawdzono m.in. potwierdzenie adresu i reset z lokalnym serwerem pocztowym, wygasanie dostępu, odświeżanie, odwołanie sesji, separację kont oraz odrzucanie niezabezpieczonego zdalnego HTTP przez klienta. Google i Resend sprawdzono z atrapami. [Raport ochrony danych](../analiza-prawna-ochrona-danych.md) rozróżnia wyniki testów, inspekcji kodu i niezweryfikowane właściwości infrastruktury. Nie przeprowadzono audytu publicznego wdrożenia ani pełnej próby usuwania konta.

Wyniki uzasadniają opis mechanizmów dziennika, analizy zależności i personalizacji na danych kontrolowanych. Brakuje niezależnych ocen uczestników oraz pomiarów po wykonaniu faktycznie wybranych rekomendacji. Skale są samoopisowe, scenariusze celowe, a poszczególne konfiguracje wykorzystują te same dane. Nie można z nich wyprowadzić skutku przyczynowego, poziomu zadowolenia populacji, optymalności progów ani gwarancji wydajności pod obciążeniem.

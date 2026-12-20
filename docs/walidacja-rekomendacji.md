# Activity App · Walidacja rekomendacji

**Etap 4 · 20.12.2026 · backend 7d0e922 · Flutter cec71e3**

## Cel i wynik

Sprawdzono wymaganie APD podane w zadaniu. Propozycje mają uwzględniać zainteresowania, wcześniejsze aktywności i samopoczucie. **Tak, implementacja realizuje tę personalizację i wyniki pozwalają opisać ją w pracy jako zweryfikowany mechanizm regułowy oparty na treści.** Zmiana każdego źródła sygnału wpływała na ranking w kontrolowanych porównaniach. Zidentyfikowano granicę działania przy historii wyłącznie negatywnej. Eksperyment nie ustala subiektywnej użyteczności ani skutku zdrowotnego.

## Algorytm w badanej wersji

Źródłami są [konfiguracja](../app/core/catalog_recommendation_config.py), [usługa](../app/services/catalog_recommendations.py), [endpoint](../app/api/routes/recommendations.py) i [model serii](../app/models/recommendation_batch.py).

1. Wektor zawiera pary rodzaju i kodu cechy. Aktywność katalogowa korzysta ze swoich cech i tagów. Dla wpisu historii używane są znormalizowane kategorie, miejsce, towarzystwo i suma zbiorów tagów wpisu oraz powiązanej pozycji. Każda z k różnych wartości niepustego bloku ma współrzędną √(w/k). Wagi w wynoszą 2 dla kategorii, 2 dla tagów oraz po 0,5 dla miejsca i towarzystwa. Nie występują tu czas trwania ani tekst notatek.
2. Wektor quizu Q powstaje z dozwolonych tagów oraz preferencji cech. [Słownik](../app/core/interest_preferences.py) obejmuje 10 tagów, kategorię ruchu, miejsce wewnątrz lub na zewnątrz i towarzystwo. Z historii konta pobierane są wszystkie niearchiwalne wpisy bez zaniku w czasie. Dla wektora wpisu x oblicza się **u = Q + średnia[x · (ocena − 3)/2] + 0,5 · średnia[x · (po − przed)/4]**. Pierwsze dwie wagi wynoszą 1. Druga średnia obejmuje wyłącznie pary pomiarów. Brak próbek daje zerowy składnik. Ocena 3 daje zerowy wkład do licznika, pozostaje w mianowniku. Jeden kompletny pomiar może więc zaważyć nawet przy wielu niepełnych. Wagi nie są udziałami procentowymi.
3. Dopasowanie r to iloczyn skalarny u i wektora pozycji podzielony przez iloczyn norm, ograniczony do [−1, 1]. Dla zerowej normy usługa zwraca 0. Aktywne pozycje zapisane przez właściciela są wykluczane po ID katalogowym. Sam tytuł pomysłu bez ID nie pozwala na takie wykluczenie.
4. Endpoint przekazuje mapę ostatnich wystąpień, początkowo pustą. Wymaga r ≥ 0,4 maksimum katalogu po wykluczeniach oraz r > 0 dla niezerowego profilu. Przy zerowym profilu przyjmuje zera. Pierwszeństwo mają niewidziane, potem widziane. W każdej części najpierw trafiają pozycje niewykonane, później wykonane. Wywołanie usługi z recent_ranks=None ma inne reguły, m.in. dopuszcza neutralne uzupełnienia. Nie służyło za wzorzec produkcyjny.
5. Przy doborze kolejnych pozycji algorytm preferuje r ≥ 0,4 początkowego maksimum danej puli i redundancję ≤ 0,75. Gdy zabraknie kandydatów, odpuszcza najpierw ograniczenie redundancji, potem lokalny próg jakości. Globalny próg pozostaje. W dodatniej puli preferuje niepokryte kategorie, następnie tagi o sile większej niż 0,1 maksimum w danym bloku. Dla kategorii premiuje największe pokrycie tagów historycznych z dodatnią oceną znormalizowaną lub poprawą samopoczucia.
6. Zachłanny wybór maksymalnie trzech pozycji maksymalizuje **0,6 r − 0,4 d − kara**. d oznacza największy cosinus z już wybraną pozycją, początkowo 0. Wspólna niepusta grupa podnosi podobieństwo co najmniej do 0,75. Kara wynosi 0 dla niewidzianych i 0,25/j dla widzianych, gdzie j=1 oznacza ostatnią serię, a liczy się najnowsze wystąpienie. Przy remisie wyniku liczy się większe r, potem kod rosnąco. Wynik i r są porównywane po zaokrągleniu do 12 miejsc. Wszystkie wagi, progi i kary są heurystyczne.
7. POST /recommendations/generate blokuje wiersz użytkownika. Tabela recommendation_batches przechowuje identyfikatory konta i żądania, czas, JSON odpowiedzi oraz flagę ponownego użycia. Uwzględnia do 49 poprzednich serii młodszych niż 7 dni. Po nowym zapisie pozostaje najwyżej 50. Powtórzenie zachowanego klucza zwraca wcześniejszą serię po odfiltrowaniu zapisanych i nieaktywnych, bez uzupełnienia. Uzasadnienie wskazuje dodatnią cechę i jej źródło, preferując nowo pokryte cechy i tagi. Może sygnalizować powtórzenie lub znaną grupę. Jest wybiórcze i nie określa efektu przyczynowego.

## Protokół

W izolowanej bazie utworzono schemat z metadanych SQLAlchemy i załadowano katalog z repozytorium (168 aktywności, 30 tagów, 19 grup). Użyto 21 syntetycznych profili po 0–2 wpisy oraz dwóch dodatkowych kont w próbie długiej. [Plan i dane](recommendations/design.json) zawierają quiz, historię w kolejności kod, przyjemność, przed, po, następnie oznaczenie intencji i zapisane kody. Wpisy są samodzielne, rower na zewnątrz, pozostałe wewnątrz. Zastosowano stałe ID, datę historii i porządek kodów. Czas utworzenia serii pochodzi z zegara serwera. Wszystkie serie danego konta mieszczą się w oknie 7 dni.

Przed obliczeniem wyników przypisano ręcznie listy akceptowanych kodów na podstawie opisów. M oznacza ruch, C spokojny odpoczynek, R lekturę, A prace plastyczne, N kontakt z naturą. W dwóch profilach o odwróconych zmianach nastroju za cel przyjęto rodzinę aktywności, po której nastąpiła poprawa. To jawne założenie sprzyja zgodności z mechanizmem. Etykiety nie pochodzą z rankingu, ale korzystają z tego samego katalogu i zastępują ocenę uczestnika przyjętą regułą. Lista jest restrykcyjna, np. audiobook i oddanie książki nie liczą się jako lektura. Bez jednoznacznego celu pozostawiono start, neutral, minus, spadek i konflikt.

- **Precision@3** to liczba kodów z listy celu podzielona przez trzy, również przy niepełnej serii. Średnia dla 16 profili i 8 serii ma 384 miejsca. Każdy profil waży tyle samo. Powtórzenia tej samej konfiguracji nie są niezależnymi próbami.
- **Cos17** to średni cosinus z tym samym pełnym profilem, najpierw w serii, potem po seriach. Wspólny zbiór 17 profili pomija dwa zerowe i dwa bez wyników w produkcji. Kolumna cos w CSV wykorzystuje wszystkie dostępne niezerowe profile danego wariantu. Miara jest wewnętrzna.
- **ILD** to średnia z 1 − cosinus dla każdej pary w serii, bez korekty grupy, potem średnia serii z co najmniej dwiema pozycjami. Dla B–F jest ich 168, dla L–R 152. Porównanie L z M ma identyczną populację.
- Powtórzenia dotyczą ID w poprzedniej serii lub w dowolnej wcześniejszej serii tego konta, względem liczby zwróconych pozycji w seriach 2–8. Puste odpowiedzi raportowano osobno.

## Porównanie wariantów

B to stały porządek rosnący SHA-256 z tekstu „42/” i kodu, bez personalizacji. Q, P, H i F wybierają trzy największe cosinusy, przy zerowym profilu korzystają z B. Q pozostawia quiz, P oceny przyjemności, H oceny i zmiany nastroju, F wszystkie kanały. L włącza produkcyjne filtry, pierwszeństwo i pokrycie, z λ=1 wyłącznie w eksperymencie. M stosuje λ=0,6. Oba korzystają z pustej mapy wyświetleń. L nadal uwzględnia próg podobieństwa par, więc L→M izoluje składnik punktowy MMR. R uruchamia funkcję endpointu z rzeczywistym zapisem kolejnych serii. B–M policzono raz i powielono w ośmiu rundach jako stały punkt odniesienia. Zapisane kody odfiltrowano wszędzie.

| Wariant | P@3 | P@3 przy quizie i historii¹ | Cos17 | ILD | Powtórki względem poprzedniej | Śr. różnych kodów na konto |
|---|---:|---:|---:|---:|---:|---:|
| B baza | 10,42% | 11,11% | 0,168 | 0,853 | 441/441 | 3,00 |
| Q quiz | 47,92% | 77,78% | 0,422 | 0,603 | 441/441 | 3,00 |
| P przyjemność | 60,42% | 72,22% | 0,566 | 0,480 | 441/441 | 3,00 |
| H historia | 70,83% | 83,33% | 0,620 | 0,436 | 441/441 | 3,00 |
| F pełny | 81,25% | 77,78% | 0,695 | 0,368 | 441/441 | 3,00 |
| L reguły wyboru | 81,25% | 83,33% | 0,643 | 0,429 | 399/399 | 2,71 |
| M z MMR | 60,42% | 61,11% | 0,622 | 0,534 | 399/399 | 2,71 |
| R z rotacją | 71,35% | 68,06% | 0,537 | 0,555 | 0/399 | 21,33 |

¹ Sześć oznaczonych profili z oboma źródłami, 144 miejsca. Ta podgrupa ogranicza wpływ zastępowania brakującego kanału przez B. Sama historia w tej podgrupie wyprzedziła pełny ranking F. Nie ma podstaw do tezy, że dodanie quizu zawsze poprawia trafność.

![Porównanie wariantów](recommendations/variants.svg)

## Próby kontrolne i interpretacja

| Profile | Oczekiwanie lub pytanie kontrolne | Obserwacja w produkcyjnej ścieżce |
|---|---|---|
| start, neutral | Brak preferencji, żadnego przypisania dodatniego efektu | Ten sam początek, architecture_walk, gift_ideas i shared_music. Uzasadnienie informuje o braku wyraźnych preferencji. |
| ruchQ, ciszaQ | Różne trójki dla rozłącznych deklaracji | Brak wspólnej pozycji w pierwszej serii. Uzasadnienia wskazały odpowiednio ruch i spokojne tempo. |
| lekturaQ, naturaQ | Dopasowanie tagu może być szersze od intencji | Pierwsza seria odpowiednio 0/3 i 2/3 według ręcznych list. Wszystkie trzy propozycje lektury mają tag reading, w tym oddanie książki. |
| plus, minus | Identyczna przejażdżka, ocena 5 lub 1, przeciwny znak dopasowania podobnego treningu | Cosinus home_workout +0,57071 i −0,57071. Trzy propozycje po ocenie 5, zero po ocenie 1. |
| poprawa, spadek | Ocena 3, nastrój 1→5 lub 5→1, odwrócenie kierunku | Bez nastroju oba cosinusy treningu równe 0. Z nastrojem +0,57071 i −0,57071. Trzy wyniki albo zero. |
| brak1, brak5 | Przy tej samej ocenie 4 i braku „przed” sama ocena „po” nie powinna przesądzać o kierunku | Identyczna pierwsza trójka, jak dla plus. Cosinus nie rozróżnia dodatniego przeskalowania jednego wektora. |
| historia, rysunek | Pozytywna historia bez quizu ma wystarczyć | 2/3 w pierwszej serii dla obu. Po szkicu pojawiły się m.in. lettering i fabric_pattern. |
| ruch, spokoj | Różne zestawy po zgodnym quizie i historii | 22/24 oraz 14/24 trafień. Żaden wspólny kod w pierwszej trójce. |
| konflikt | Czy ślady obu źródeł są widoczne? | Quiz daje na początku audiobook_pause, historia bike_ride. M wybiera orientation_stroll, reading_nook i park_walk. Brak obiektywnego zwycięzcy konfliktu. |
| mieszany, odwrotny | Stałe zainteresowania i oceny 4, odwrócone zmiany nastroju mają zmienić relację rower–lektura | P daje dla obu 0,702 i 0,770. Pełny profil daje 0,705 i 0,255 wobec 0,199 i 0,705. Pierwsze propozycje zmieniają się z evening_stroll na hallway_route. |
| czesciowy | Zachowanie wkładu jednej pełnej pary przy drugiej niepełnej | Cosinus książki wzrasta z 0,596 w P do 0,868 w H przy wyłączonym quizie. Trafność R tylko 6/24. |
| zapis | Żaden zapisany kod nie wraca | W profilu ruch walk i park_walk wystąpiły w seriach 5 i 7. Przy tych samych wejściach i zapisanych pomysłach oba zniknęły z 24 propozycji. |

**Samopoczucie.** Przy przejściu P→H liczba trafień na 48 miejsc w statycznej rundzie wzrosła z 29 do 34. Trzy dodatkowe trafienia pochodzą z profilu poprawa, po jednym z mieszany i odwrotny. Wynik opiera się więc na trzech konstrukcjach. Zmiana cosinusów w kontrolowanej parze potwierdza wykorzystanie pomiarów niezależnie od sposobu etykietowania.

**Różnorodność.** Przy L→M ILD wzrosła w 17 z 19 niepustych profili, w dwóch pozostała stała. P@3 zmalała w 10 z 16 oznaczonych, w sześciu nie zmieniła się. W pierwszej serii oznacza to 29 zamiast 39 trafień na 48 miejsc. Czysty ranking F może ponownie zalecić właśnie wykonaną aktywność. Nie premiujemy w P@3 samej nowości.

**Rotacja.** R uzyskał 274/384 trafień. Względem dowolnej wcześniejszej serii danego konta powtórzyło się 8/399 pozycji (2,01%), sześć u naturaQ i dwie u ciszaQ. Dla M byłoby to 399/399. Między pierwszą a ósmą rundą średni cosinus spadł z 0,622 do 0,471, a P@3 wyniosła odpowiednio 60,42% i 70,83%. Średnia utrata cosinusa wobec M przez osiem rund wyniosła 0,085. Nie ustalono użytkowego progu akceptacji takiej straty. Brak podstaw, by uznać ją za nieodczuwalną.

![Przebieg rotacji](recommendations/rotation.svg)

**Długa próba.** Dwa konta z quizem reading wykonały po 52 generacje. Po pierwszej serii jedno zapisało audiobook_pause. Ponowienie tego samego klucza zwróciło dwie pozostałe pozycje. Zapisany kod nie wrócił w żadnej z 51 nowych serii, a na koncie kontrolnym wrócił w dziewiątej. Na obu kontach liczba rekordów była równa minimum z numeru rundy i 50. Rotacja nie gwarantuje bezterminowej unikalności.

**Pokrycie.** W R zwrócono 456 pozycji na 504 miejsca. 152 serie były pełne, 16 pustych. Wszystkie puste serie dotyczą minus i spadek. Profil ma wówczas tylko niedodatnie współrzędne, wektory katalogowe są nieujemne, więc r > 0 jest niemożliwe. To konsekwencja reguły kwalifikacji. Flutter ma komunikat „Brak rekomendacji” w recommendations_screen.dart. Nie badano interfejsu na urządzeniu w tym etapie. Jeżeli wymagane byłoby zapewnienie co najmniej jednej propozycji w każdej sytuacji, ten warunek nie jest spełniony.

## Stabilność i odtwarzanie

Python 3.13.13, SQLAlchemy 2.1.8, PostgreSQL 16.14 w tymczasowym kontenerze bez wolumenów hosta. Na 168 bezpośrednich wywołań funkcji endpointu z obsługą SQL i zatwierdzeniem transakcji mediana wyniosła **12,09 ms**, percentyl 95 metodą najbliższej rangi **14,83 ms**. Pomiary sekwencyjne obejmują puste serie i używają tej samej sesji ORM. Nie obejmują HTTP, uwierzytelnienia, Fluttera ani próby obciążeniowej. Czas zależy od maszyny. Wszystkie pliki wynikowe poza time.csv były identyczne dla SQLite w pamięci i PostgreSQL. Pierwsze serie endpointu zgadzały się z M dla 21/21 profili, ponowienie klucza nie dodało serii.

Trzy pliki testowe test_catalog_recommendations.py, test_catalog_recommendations_api.py i test_recommendation_rotation.py dały **28 zaliczonych testów**, w tym izolację użytkowników, wygaśnięcie historii oraz współbieżną rotację na osobnym PostgreSQL. Trzy ostrzeżenia dotyczą TestClient/httpx i ustawienia path_separator w Alembic.

W katalogu activity_app_backend z zainstalowanymi zależnościami projektu i testów można użyć poniższych poleceń. Druga komenda wymaga uruchomionego Dockera i lokalnego obrazu postgres:16. Opcja --tests uruchamia testy z osobnym pustym kontenerem do próby współbieżności. Eksperyment nie przyjmuje zewnętrznego URL bazy. Wyjście kierujemy do nowych katalogów, aby zachować pierwotne pomiary.

```bash
.venv/bin/python -B docs/experiments/validate_recommendations.py --out /tmp/activity-recs-sqlite
.venv/bin/python -B docs/experiments/validate_recommendations.py --postgres --tests --out /tmp/activity-recs-pg
diff -qr -x time.csv /tmp/activity-recs-sqlite /tmp/activity-recs-pg
```

[Skrypt](experiments/validate_recommendations.py) · [Podsumowanie](recommendations/summary.csv) · [Serie i uzasadnienia](recommendations/series.csv) · [Wpływ kanałów](recommendations/signals.csv) · [Rundy](recommendations/trend.csv) · [Długa próba](recommendations/stress.csv) · [Czasy](recommendations/time.csv)

## Granice wniosku

Profile dobrano celowo, kilka przypadków powiela ten sam kierunek preferencji. Zbiór jest mały i nadreprezentuje ruch. Jedna stała baza porównawcza nie wyznacza rozkładu wyników losowych. Etykiety są umowne i nie stanowią odłożonej historii rzeczywistych wyborów. Brakuje niezależnych ocen uczestników, obserwacji realizacji propozycji i pomiarów porównawczych ich późniejszego samopoczucia. Wyniki uzasadniają opis działania personalizacji, kosztu różnorodności i mechanizmu rotacji. Nie uzasadniają wyboru optymalnych wag, skuteczności klinicznej ani wniosku, że wykonanie rekomendacji poprawia nastrój. Parametrów produkcyjnych nie zmieniano.

# Activity App — walidacja statystyk i wykrywania wzorców

**Etap 3 • 20 grudnia 2026 • Backend 7d0e922 • Flutter cec71e3**

## 1. Ocena i zakres

**Tak, w zakresie przedstawionego celu analitycznego.** Aplikacja rejestruje oceny, zestawia dane o aktywnościach i samopoczuciu oraz rozpoznaje powtarzalne zależności według jawnych reguł. Wyniki można wykorzystać w pracy jako walidację poprawności obliczeń i realizacji reguł. Nie znaleziono błędu blokującego ten zakres. Oryginał wpisu APD nie był dostępny. Formalne potwierdzenie zgodności z każdym punktem zgłoszenia wykracza poza ten wynik.

**56 z 56 scenariuszy** dało oczekiwane typy obserwacji, grupy i kolejność po udokumentowanym skorygowaniu jednego oczekiwania. W 24 z tych scenariuszy poprawnym wynikiem był brak komunikatu. Podstawowe testy obejmują 383 historie syntetyczne. Na tej samej próbie oceniono konfigurację bieżącą i 15 wariantów. Wyniki sześciu plików CSV i JSON były identyczne bajtowo dla SQLite i PostgreSQL.

## 2. Pytania badawcze i metoda

1. Czy statystyki właściwie traktują brak oceny przed aktywnością, wiele kategorii, pomiary skrajne i powtarzające się nazwy?
2. Czy komunikaty i uzasadnienia są zgodne z wartościami i liczebnościami grup, także przy samym progu?
3. Które parametry zmieniają kwalifikację, liczbę i rodzaj prezentowanych obserwacji?

| Zbiór | Historie | Wpisy | Pełne pary | Rola |
|---|---:|---:|---:|---|
| K | 56 | 635 | 270 | Ręcznie określone wyniki końcowe i przypadki graniczne |
| H | 25 | 433 | 101 | Niezmienione historie wcześniejszego eksperymentu |
| G | 302 | 3247 | 2172 | Systematyczne zmiany liczebności, kierunku, różnic i nakładania grup |
| **Razem** | **383** | **4315** | **2543** | **1772 wpisy bez oceny przed** |

Każdy profil otrzymał oddzielnego syntetycznego właściciela. Wykorzystano własne nazwy aktywności, skale całkowite 1–5 i stałą datę 1 stycznia 2026 r. W badaniu głównym oceniano całą historię. Granice przedziałów czasowych, odrębność kont i grupowanie po kluczu katalogowym objęły dodatkowe testy regresji.

Zbiór G zawiera 221 historii o długości od 2 do 14 par, ze wszystkimi możliwymi liczbami zmian o +1 lub −1 i pozostałymi różnicami równymi zero. Wariant samych zer w danej długości występuje raz. Zastosowano różne nazwy aktywności, aby oddzielić wpływ progu od koncentracji wpisów. Kolejne 70 historii porównuje grupy o liczebności 4, 5, 6, 7, 8, 10 lub 12 po każdej stronie. Od zera do czterech ocen po jednej stronie podniesiono z 3 na 4, osobno dla przyjemności i nastroju po. Siedem historii bada wysokie oceny przyjemności, a cztery nakładanie się kategorii. Zbiory celowo powtarzają niektóre konfiguracje. Ich liczebności nie są estymacją rozkładu użytkowników.

### Niezależność kontroli

- Dla każdego profilu usługa `build_statistics` odczytała historię z odizolowanej bazy. Referencję obliczono bez wywoływania funkcji analitycznych aplikacji, z wykorzystaniem ułamków, sum, liczników i uporządkowanych różnic. Oprócz podsumowań sprawdzono 3787 grup aktywności, kategorii, miejsca i towarzystwa na każdym silniku.
- Druga implementacja warunków kwalifikacji osobno wyznaczyła oczekiwane grupy, strony porównań, kierunki i status wstępny. Dla każdej konfiguracji porównano zbiór kandydatów przed selekcją, liczby na kartach, wsparcie i kluczowe fragmenty komunikatów. Nie używano starszego selektora do oceny poprawności.
- Dla 56 przypadków K zapisano jawne oczekiwania co do końcowej listy wyników. Dla pozostałych sprawdzono m.in. zgodność usługi z selektorem, limit, odwróconą kolejność wejścia i powtarzalność. Nie wyznaczano ręcznie idealnego rankingu wszystkich 383 profili.
- Kontrole porównują implementację ze specyfikacją reguł. Nie mierzą trafności klinicznej ani opinii użytkowników. Obie implementacje korzystają z tych samych założeń merytorycznych.

## 3. Reguły obowiązujące w badanej wersji

### Dane i miary

Dane ogranicza identyfikator właściciela. Opcjonalny zakres obejmuje początek i wyklucza koniec [start, end), po przeliczeniu granic na UTC. W API obie granice muszą mieć strefę czasową i spełnić start < end. Pozycje katalogowe grupuje identyfikator, a wpisy własne nazwa po ujednoliceniu białych znaków, wielkości liter przez casefold oraz normalizacji NFC. Wpis wielokategorialny liczy się raz w każdej wybranej kategorii. Sumowanie liczebności kategorii może więc zawyżyć liczbę wpisów.

Dla pary i zmiana wynosi **Δᵢ = poᵢ − przedᵢ** w przedziale od −4 do +4. Dla n pełnych par oblicza się sumę zmian podzieloną przez n. Medianą jest środkowa różnica albo średnia dwóch środkowych wartości dla parzystego n. Liczniki dotyczą Δ > 0, Δ = 0 i Δ < 0. Obie średnie w zestawieniu przed–po używają tych samych par. Bez par średnie zmiany i mediana są niedostępne, a liczniki mają wartość 0. Rozkład i ogólna średnia oceny po oraz przyjemność uwzględniają również wpisy bez pomiaru przed.

Średnie ocen i ogólną średnią Δ API zaokrągla do dwóch miejsc. Średnia Δ wewnątrz grupy pozostaje niezaokrąglona do kwalifikacji. Różnicę poziomów dwóch grup porównuje się na dokładnych ułamkach. Mediana służy do opisu. Nie jest dodatkowym kryterium wyboru.

### Kwalifikacja obserwacji

| Rodzaj | Warunek liczbowy | Warunek różnorodności |
|---|---|---|
| Pełna zmiana | ≥5 pełnych par, co najmniej 70% w jednym kierunku | ≥2 różne aktywności potwierdzają kierunek i próg średniej osobno, bez minimum 5 dla każdej |
| Wstępna zmiana | 2–4 pełne pary i zgodność 100% | Także ≥2 aktywności ze zgodnym kierunkiem |
| Pełna przyjemność lub nastrój po | Obie rozłączne strony mają ≥5 wpisów, różnica średnich ≥0,5 pkt | Po każdej stronie ≥2 aktywności o średniej ściśle wyższej lub niższej od średniej całej przeciwnej strony |
| Wstępna przyjemność | 3–4 wpisy, każda ocena ≥4 | ≥2 różne aktywności |

Dla poprawy dodatkowo wymaga się średniej Δ ≥ +0,5, dla pogorszenia ≤ −0,5, a dla kierunku „bez zmiany” bezwzględnej średniej Δ **ściśle poniżej 0,5**. Dotyczy to również wersji wstępnej. Brak wersji wstępnej dla samego nastroju po. Brak pełnego wzorca nie jest wynikiem testu statystycznej nieistotności.

Wzorce dotyczą kategorii, miejsca lub towarzystwa. Zmiany rozpatruje się w obrębie grupy. Poziomy ocen miejsca i towarzystwa porównuje się parami. Dla kategorii punktem odniesienia są wszystkie wpisy spoza tej kategorii w tym samym okresie. Komunikat pojawia się tylko wtedy, gdy kategoria ma wyższą średnią. Pojedyncza aktywność ma własne statystyki, lecz nie otrzymuje osobnego ogólnego wzorca.

### Wybór do trzech obserwacji

1. Najpierw wybiera się pełne obserwacje. Wsparcie to liczba par albo liczebność mniejszej strony porównania. Priorytet uzyskuje wsparcie ≥10. W każdej kombinacji priorytetu, wymiaru i miary pozostaje w danej rundzie najsilniejszy kandydat. Siłą jest udział kierunku lub różnica średnich. Rozstrzygają dalej większe wsparcie i klucz grupy.
2. Spośród zwycięzców rundy decydują po kolei priorytet, rzadziej reprezentowany wymiar, rzadziej reprezentowana miara, większe wsparcie, kolejność wymiarów (kategoria, miejsce, towarzystwo), miar (zmiana, przyjemność, nastrój po) i klucz. Po wyborze aktualizuje się liczniki i usuwa powtórzenia. Nie porównuje się bezpośrednio wartości procentowych z punktami skali.
3. Podobieństwo Jaccarda to liczba wspólnych wpisów podzielona przez liczebność sumy zbiorów. Dla zmian usuwa się ten sam kierunek przy podobieństwie ≥0,8. Dla tej samej miary średnich usuwa się podobne obie strony albo tę samą stronę w tej samej roli i wymiarze. Dla różnych miar średnich muszą być identyczne zbiory po obu stronach i jednakowe obie prezentowane średnie.
4. Jeżeli pozostało miejsce, można dodać najwyżej jedną obserwację wstępną. Odrzuca się wersję podobną do którejkolwiek strony wybranego pełnego wzorca tej samej miary. Kolejno decydują większe wsparcie, kolejność miar, większa siła, kolejność wymiarów i klucz. Flutter pokazuje do trzech wyników w kolejności z API i oznacza wstępne.

## 4. Wyniki scenariuszy kontrolnych

Poniższa tabela przedstawia wybrane próby. Pełne 56 par oczekiwanie–wynik zawiera [scenarios.csv](validation/scenarios.csv), a dokładne wartości i liczniki [metrics.csv](validation/metrics.csv). Znak zapytania w plikach oznacza wersję wstępną. Z+, Z− i Z= oznaczają kierunki zmiany, P przyjemność, S nastrój po.

| Przypadek | Oczekiwanie niezależne | Wynik uzyskany | Ocena |
|---|---|---|---|
| K01 brak historii | 0 wpisów, brak średniej Δ i komunikatu | 0, brak wartości i komunikatu | PASS |
| K02 tylko ocena po | 6 ocen po aktywności równych 5, zero par, brak zmiany do obliczenia | Średnia po 5, brak par i wzorca | PASS |
| K03 poprawa | 6 razy 2→4, średnia i mediana +2 | 6 popraw, +2 i +2, pełny wzorzec | PASS |
| K04 pogorszenie | 6 razy 4→2, średnia i mediana −2 | 6 pogorszeń, −2 i −2, pełny wzorzec | PASS |
| K05 identyczne oceny | 6 różnic równych zero | 6 bez zmiany, średnia i mediana 0 | PASS |
| K06 przyjemność 5 | Stały nastrój, brak drugiej grupy do porównania | Tylko wzorzec braku zmiany | PASS |
| K07–K11 mała próba | 1 para bez wyniku, 2/2 i 4/4 wstępne, 3/4 odrzucone, 5/5 pełne | Zgodne wszystkie pięć decyzji | PASS |
| K12 wiele kategorii | 12 wpisów, 18 przypisań. Nauka 5 vs reszta 2 | Jedno porównanie 6 vs 6. Relaks obejmuje wszystkie wpisy | PASS |
| K13 i K51 kontekst | Wyższa przyjemność na zewnątrz, wyższy nastrój po w towarzystwie | 5 vs 2 i 4 vs 2. Wynik potwierdzony też przy skrzyżowaniu warunków 2×2 | PASS |
| K14–15 jedna aktywność | 30 powtórzeń lub dwie pisownie nie uzasadniają uogólnienia | Po jednej aktywności, brak obserwacji | PASS |
| K16 brakujące oceny | 4 pełne pary i 12 ocen bez pomiaru przed | 4/4, wersja wstępna. Średnia po 4,5 dla całości oraz 3 dla par | PASS |
| K17 mediana parzysta | Dla −2, 0, 1, 2 średnia +0,25 i mediana +0,5 | 2 poprawy, 1 bez zmiany, 1 pogorszenie, obie miary zgodne | PASS |
| K18–20 udział | 6/10 poniżej, 7/10 na progu, 7/11 poniżej | Tylko 7/10 zakwalifikowane | PASS |
| K21–25 średnia Δ | ±0,5 dopuszcza kierunek, +0,4 wyklucza poprawę. Przy 80% zer dopuszczalne +0,4 i niedopuszczalne +0,5 | Wszystkie granice zgodne | PASS |
| K26–30 i K49 różnica poziomów | Granica włącznie od 0,5 i po 5 wpisów. 50/101 poniżej progu | Odrzucono m.in. 0,49505 mimo prezentacyjnego 0,50 | PASS |
| K31–33 i K54 przyjemność | 3 oceny 4 wystarczają wstępnie. Dwie, jedna poniżej 4 lub 5 bez grupy odniesienia nie wystarczają | Tylko K31 z obserwacją wstępną | PASS |
| K34 i K45 wsparcie | Same różne nazwy bez zgodności dwóch aktywności nie wystarczą | Brak obu obserwacji | PASS |
| K36 sama ocena po | Brak par pozwala porównać poziomy 4 vs 2 | Komunikat o wyższym poziomie po, brak wniosku o poprawie | PASS |
| K39–40 nakładanie | Przy 8/10 jeden komunikat, przy 7/10 dwa | 1 i 2 | PASS |
| K41–44 selekcja | Najwyżej jedna wstępna, trzy łącznie, preferencja ≥10 par | Kolejność i limity zgodne | PASS |
| K52 sprzeczne sygnały | 7 popraw o 1 i 3 pogorszenia o 4 dają średnią −0,5 | Brak obserwacji poprawy mimo 70% popraw i mediany +1 | PASS |
| K53 przyjemność i stały nastrój | 12 zer, różnica przyjemności 3 pkt, dwie odrębne grupy wsparcia zmiany | Dwa komunikaty o braku zmiany i jeden o przyjemności, bez sugestii poprawy | PASS |

**Korekta oczekiwania K53.** W pierwszym rozszerzonym przebiegu zgodnych było 55/56 przypadków. Pierwotne oczekiwanie pomijało trzeci kafelek. Zbiór 6 pomiarów wewnątrz pomieszczeń zawiera się w 12 pomiarach ruchu, więc Jaccard wynosi 6/12 = 0,5. Pozostaje miejsce po wzorcu zmiany dla ruchu i porównaniu przyjemności. W remisie klucz indoor wyprzedza outdoor. Zmieniono wyłącznie oczekiwanie eksperymentu. To korekta po obejrzeniu wyniku, więc K53 nie jest niezależnym testem potwierdzającym w sensie uprzedniej rejestracji badania.

### Uzasadnienia dla użytkownika

W K03 tytuł „Po aktywnościach ruchowych często czujesz się lepiej niż wcześniej” ma podstawę w 6 z 6 par, średniej +2 i dwóch wspierających aktywnościach. W K16 uzasadnienie mówi o 4 z 4 pełnych pomiarów mimo 16 wpisów. K12 pokazuje liczebności obu rozłącznych stron. K36 opisuje tylko poziom po. Testy Fluttera sprawdzają m.in. liczebności, kolejność, szczegóły, oznaczenie małej próby oraz zmianę okresu. Nie wykonywano odrębnej oceny zrozumiałości tekstu przez użytkowników.

W K53 dwie poprawne obserwacje częściowo się powtarzają. Dodatkowo tytuł „Wyżej oceniasz…” warto interpretować wraz z punktem odniesienia i liczbami w szczegółach. Są to ograniczenia prezentacji. Pełne odpowiedzi zapisano w [messages.json](validation/messages.json).

## 5. Analiza wrażliwości

Każdy z 383 profili oceniono w 16 konfiguracjach, zmieniając jeden parametr naraz. To **6128 przebiegów na silnik**, nie 6128 niezależnych osób. Warianty stosowano w pamięci procesu testowego do aktualnych funkcji budowania i wyboru kandydatów. Nie modyfikowano plików produkcyjnych. Zmiana progu liczebności przesuwa też górną granicę obserwacji wstępnej. Zmiana progu Δ wpływa na wszystkie trzy kierunki. Priorytet 10 pozostaje stały w próbach zmieniających minimum n.

Kandydat to obserwacja spełniająca warunki przed selekcją. Wynik to jeden prezentowany komunikat. Kolumny Z, P i S obejmują odpowiednio pełne zmiany, przyjemność i samopoczucie po. W oznacza wszystkie wstępne. „Inne” liczy historie, w których zmienił się typ, status, wymiar, klucz grupy porównania lub kolejność względem ustawień bieżących.

| Wariant | Historie z wynikiem | Kandydaci | Wyniki | Z | P | S | W | Inne |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Bieżące | 187 | 535 | 201 | 150 | 19 | 12 | 20 | 0 |
| Liczebność 4 | 197 | 553 | 211 | 160 | 23 | 15 | 13 | 18 |
| Liczebność 6 | 179 | 523 | 191 | 142 | 13 | 9 | 27 | 17 |
| Liczebność 8 | 163 | 486 | 171 | 114 | 5 | 4 | 48 | 57 |
| Różnica średnich 0,30 | 203 | 551 | 217 | 150 | 28 | 19 | 20 | 16 |
| Różnica średnich 0,75 | 174 | 522 | 188 | 150 | 11 | 7 | 20 | 13 |
| Kierunek 60% | 229 | 661 | 243 | 192 | 19 | 12 | 20 | 42 |
| Kierunek 80% | 148 | 418 | 162 | 111 | 19 | 12 | 20 | 39 |
| Próg Δ 0,25 | 175 | 499 | 189 | 138 | 19 | 12 | 20 | 14 |
| Próg Δ 0,75 | 177 | 505 | 191 | 140 | 19 | 12 | 20 | 12 |
| Wsparcie 1 aktywności | 208 | 586 | 222 | 159 | 30 | 11 | 22 | 22 |
| Wsparcie 3 aktywności | 136 | 408 | 136 | 130 | 0 | 0 | 6 | 51 |
| Jaccard 0,70 | 187 | 535 | 199 | 148 | 19 | 12 | 20 | 2 |
| Jaccard 0,90 | 187 | 535 | 203 | 152 | 19 | 12 | 20 | 2 |
| Priorytet od 8 | 187 | 535 | 201 | 150 | 19 | 12 | 20 | 1 |
| Priorytet od 12 | 187 | 535 | 201 | 150 | 19 | 12 | 20 | 1 |

Pełny rozkład kierunków i wyniki dla zbiorów K, H i G oddzielnie zawiera [sensitivity.csv](validation/sensitivity.csv). Wiersze KHG dotyczą całości. Plik [runs.csv](validation/runs.csv) podaje wynik każdego przebiegu.

### Interpretacja

- Przy progach produkcyjnych 196 historii nie dało wyniku, 176 dało jeden, 8 dało dwa, a 3 dały trzy. Spośród 201 komunikatów 181 było pełnych i 20 wstępnych. Pełne zmiany obejmowały 49 popraw, 37 pogorszeń i 64 przypadki przeważającego braku zmiany.
- Udział kierunku miał duży wpływ na liczbę komunikatów. Obniżenie z 70% do 60% dodało 42 wyniki, a podniesienie do 80% odjęło 39. Profile siatki celowo koncentrują się na tej granicy. Nie dowodzi to wyższości dowolnego z tych progów.
- Próg 5 par dopuszcza dopiero 4 zgodne przypadki na 5. Przy 10 parach wystarczy 7. Pojedynczy kolejny wpis bez poprawy obniża 7/10 do 7/11 i może usunąć komunikat. W K31 i K33 wstępna przyjemność znika przy pięciu wysokich ocenach bez drugiej grupy do porównania. Więcej danych nie gwarantuje większej liczby obserwacji.
- Przy n=8 z 201 wyników pozostaje 171, a liczba wstępnych rośnie z 20 do 48. Zmienia się 57 list. Samo liczenie wyników ukrywa zmianę ich statusu.
- Próba zmniejszenia wymaganego wsparcia do jednej aktywności zwiększyła liczbę komunikatów do 222. Po podniesieniu minimum do trzech aktywności wspierających pozostało 136. Większość porównań zbudowano z dwóch nazw, co tłumaczy zanik pełnych porównań średnich w tym wariancie.
- Niższy próg bezwzględnej zmiany ułatwia kwalifikację poprawy lub pogorszenia, ale zaostrza regułę braku zmian. Przy 0,25 liczba pełnych wyników „bez zmiany” spadła z 64 do 51. Łączna liczba wyników spadła mimo łagodniejszego kryterium poprawy.
- Zmiana progu Jaccarda zmieniła wyłącznie selekcję. Liczba kandydatów pozostała równa 535. Zmiana granicy priorytetu zmieniała kolejność w jednym profilu bez zmiany liczby komunikatów.

### Powrót do 25 dawnych historii

Starszy skrypt w wariancie odniesienia wypisuje 61 kandydatów, 18 komunikatów starego wyboru i 21 wariantu porównawczego. W tym samym wierszu pokazuje 15 historii z wynikiem. Nie są to wyniki aktualnego API. Na **tych samych danych H** bieżący algorytm przyjął 3 kandydatury i pokazał wszystkie trzy w jednej historii H022. Przy zmianie wyłącznie wymogu wsparcia z 2 do 1 aktywności pokazał 19 komunikatów w 17 historiach. Dawne profile często powtarzają jedną nazwę, co dobrze bada koncentrację, ale słabo pokrywa bieżące porównania. Inne różnice wersji obejmują zakres wymiarów, dopełnienia kategorii i reguły selekcji. Porównanie historyczne nie izoluje ich pojedynczych efektów.

## 6. Wnioski i ograniczenia

**Rekomenduję pozostawienie bieżących progów.** Badanie potwierdza ich realizację i opisuje konsekwencje zmiany. Brakuje niezależnej oceny użyteczności, która pozwoliłaby wskazać najlepsze progi. Więcej kafelków nie stanowi samo w sobie poprawy jakości.

Porównanie średnich poziomów, częstość kierunku zmian i przyjemność odpowiadają na różne pytania. K13 celowo łączy miejsce z towarzystwem. K51 rozdziela je w czterech równolicznych kombinacjach. Obie próby dają oczekiwane opisy, lecz algorytm w żadnym przypadku nie koryguje współwystępujących czynników. Nie można z nich wywnioskować, że sama lokalizacja lub towarzystwo wywołały zmianę nastroju.

Samooceny 1–5 mają charakter porządkowy. Średnie przybliżają je przy założeniu równych odstępów. Obserwacje tego samego użytkownika mogą być zależne, pomiary przed mogą być pomijane selektywnie, a wybór aktywności może zależeć od nastroju wyjściowego. Wynik może też odzwierciedlać porę dnia, dobór grup lub dominację częstej czynności. Metoda nie estymuje efektu przyczynowego, istotności statystycznej ani odsetka fałszywych odkryć przy wielu porównaniach. Brak komunikatu oznacza niespełnienie warunków lub niewybranie kandydata. Nie jest dowodem braku zależności.

**Proponowane sformułowanie do pracy.** „W skonstruowanych historiach syntetycznych stwierdzono zgodność obliczeń z niezależnym rachunkiem referencyjnym. Dla 56 scenariuszy kontrolnych potwierdzono typ, grupę i kolejność prezentowanych obserwacji po korekcie jednego oczekiwania testowego. Analiza wrażliwości wykazała, że liczba komunikatów zależy m.in. od wymaganego udziału zgodnych zmian i różnorodności aktywności. Uzyskane wyniki dotyczą poprawności reguł analizy opisowej i nie stanowią dowodu skuteczności aktywności w poprawianiu samopoczucia.”

## 7. Powtórzenie eksperymentu

Środowisko testowe obejmowało Python 3.13.13, SQLAlchemy 2.0.51, Pydantic 2.14.3 oraz PostgreSQL 16.14. Skrypt tworzy tabele modeli przez SQLAlchemy w pamięci lub w nowym kontenerze. Nie korzysta z lokalnego połączenia aplikacji, nie wykonuje migracji i nie testuje mechanizmu migracji. Pełna usługa `build_statistics` jest wywoływana dla konfiguracji podstawowej. Pozostałe warianty dotyczą wyłącznie kwalifikowania i wyboru. Raport nie wymaga uruchomienia serwera API.

Uruchom w katalogu backendu z przygotowanym środowiskiem .venv i skryptem [validate_statistics.py](experiments/validate_statistics.py). Polecenia korzystają z nowego katalogu wyników. Druga próba wymaga uruchomionego lokalnego Dockera i obrazu postgres:16 już dostępnego na komputerze.

```bash
work=$(mktemp -d)
.venv/bin/python -B docs/experiments/validate_statistics.py "$work/sqlite"
PYTHONHASHSEED=123 .venv/bin/python -B docs/experiments/validate_statistics.py --postgres "$work/pg"
diff -qr "$work/sqlite" "$work/pg"
diff -qr docs/validation "$work/sqlite"
```

Oczekiwano 383 historii, 4315 wpisów, 3787 grup, 6128 przebiegów i 56/56 zgodnych scenariuszy. Obie komendy diff powinny zakończyć się kodem 0 bez tekstu. W pliku [inputs.csv](validation/inputs.csv) jest jeden wiersz na wpis. Puste historie K01 i H001 występują tylko w wykazach profili. Kolumny ref_ w metrics.csv zawierają wartości odniesienia, w tym dokładne ułamki. Oryginalny skrypt [pattern_sensitivity.py](experiments/pattern_sensitivity.py) pozostaje źródłem danych H i historycznym punktem porównania.

Testy uzupełniające uruchomione na kopiach repozytoriów bez lokalnego pliku .env, odpowiednio w katalogach backendu i Fluttera z przygotowanymi zależnościami.

```bash
DATABASE_URL=sqlite+pysqlite:///:memory: .venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_activity_patterns.py tests/test_analytics.py -k 'not test_demo_import'
flutter --no-version-check test test/statistics_screen_test.dart --no-pub -r expanded
```

Zaliczono 53 testy backendu i 8 testów widżetów Fluttera. Wyłączono jeden test importera danych demonstracyjnych. Wystąpiło jedno ostrzeżenie o przyszłej zgodności Starlette TestClient i httpx. Nie wliczano testów regresji do 56 scenariuszy. Nie wykonywano walidacji rekomendacji.

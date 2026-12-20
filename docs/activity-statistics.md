# Analiza danych i wykrywanie wzorców w Activity App

## Zakres zadania 7

Moduł wykonuje analizę opisową historii jednego użytkownika i automatycznie
wskazuje wzorce spełniające jawne reguły. PostgreSQL dostarcza historię konta,
FastAPI oblicza statystyki i dobiera obserwacje, a Flutter wyświetla wyniki.
Analiza korzysta z istniejących danych, bez zmian schematu.

## Dane i okres

`GET /statistics` wymaga ważnej sesji i uwzględnia wyłącznie wpisy jej
właściciela. Wykorzystuje nazwę, datę, identyfikator pozycji katalogowej,
kategorie, miejsce, towarzystwo, ocenę przyjemności oraz samooceny
samopoczucia. Przyjemność i samopoczucie po są obowiązkowe w dzienniku i
mają skalę 1–5. Samopoczucie przed jest opcjonalne. Tagi, emocje i notatki
nie uczestniczą w tych obliczeniach.

Cała historia nie wymaga parametrów. Opcjonalne parametry `start` i `end`
muszą wystąpić razem, zawierać strefę czasową i spełniać `start < end`.
Zakres obejmuje początek i wyklucza koniec. Flutter wyznacza granice dla
7 i 30 dni kalendarzowych w strefie urządzenia, wliczając bieżący dzień.
Granice są porównywane w UTC. Dni zmiany czasu mogą mieć 23 lub 25 godzin.
Jedno pobranie rekordów wystarcza do obliczenia podsumowań i wzorców. Po
dodaniu, edycji lub usunięciu wpisu następne żądanie przelicza wyniki.

## Grupowanie

- Wpisy katalogowe są grupowane według `catalogActivityId`. Zachowują
  wspólną grupę przy różnych nazwach historycznych i po wycofaniu pozycji
  z katalogu. Dwie pozycje o tej samej nazwie pozostają osobne. Gdy grupy
  mają zbieżne nazwy, etykieta pozycji katalogowej zawiera jej ID.
- Dla wpisów własnych klucz obejmuje nazwę po złożeniu białych znaków do
  pojedynczych spacji, Unicode case folding i normalizacji NFC. Przykładowo
  „ Żółty  spacer ” i „ŻÓŁTY spacer” trafiają razem, a „Spacer po parku”
  pozostaje osobną nazwą. Dla każdej grupy etykietę dostarcza najnowszy
  wpis z danego okresu, z rozstrzyganiem remisu po ID.
- Kategorie grupuje się po identyfikatorach słownika. Każdy wpis trafia raz
  do każdej wybranej kategorii, dlatego sumy kategorii mogą przekraczać
  ogólną liczbę wpisów. Miejsce i towarzystwo to oddzielne wymiary. Grupa
  wariantów katalogowych pozostaje odrębnym pojęciem i nie jest agregowana.

## Miary i brakujące dane

| Miara | Obliczenie |
|---|---|
| Liczebność grupy | Liczba wpisów spełniających warunek grupowania i okresu. |
| Średnia przyjemność i średnie samopoczucie po | Suma odpowiednich ocen podzielona przez liczbę wpisów w grupie. Brak oceny przed nie wpływa na udział wpisu w tych średnich. |
| Porównanie przed–po | Średnia ocen przed i średnia ocen po obliczone na identycznym zbiorze wpisów z kompletną parą. Mianownikiem obu miar jest liczba par. |
| Zmiana | Dla każdej pełnej pary Δ = po − przed, w przedziale od −4 do +4. Średnia zmiana to suma Δ podzielona przez liczbę par. Mediana to środkowa różnica albo średnia dwóch środkowych różnic. |
| Kierunki zmiany | Zliczenie Δ > 0, Δ = 0 i Δ < 0. Udział kierunku to 100 × liczba wystąpień / liczba par. |
| Rozkład ocen po | Liczba wpisów z każdym zaobserwowanym poziomem `moodAfter`. API zwraca też liczby różnych aktywności i kategorii. |

Bez pełnych par średnie i mediana zmian są niedostępne, a częstość
poprawy nie jest wyznaczana. Zera w polach liczników oznaczają liczbę
zdarzeń. Brak pomiaru przed nie jest zdarzeniem „bez zmiany”. W widoku
aktywności i okoliczności średnia „po” ze wszystkich wpisów jest
wyraźnie oddzielona od zestawienia pełnych par. Flutter pokazuje
mianownik częstości i oznacza adekwatną liczebność 1–4 jako „Mała próba”.
Oznaczenie nie zmienia kolejności rankingu i nie ukrywa wyników.

Średnie ocen API zaokrągla do dwóch miejsc. Średnią zmiany dla grupy kod
zachowuje przed zaokrągleniem prezentacyjnym, a zgodność z `0,5` przy
porównywaniu średnich ocen rozstrzyga na dokładnych ułamkach. Liczniki
i mianowniki są liczbami całkowitymi.

## Ogólne wzorce

Sekcja **„Co mówią Twoje aktywności?”** szuka prawidłowości w kategoriach,
miejscu i towarzystwie. Nie tworzy kafelków dla pojedynczej aktywności.
Rankingi, obliczenia oraz szczegóły pojedynczych aktywności korzystają
z dotychczasowych grup.

| Miara | Warunek liczbowy | Znaczenie |
|---|---|---|
| Przyjemność | Co najmniej 5 zapisów po każdej stronie i różnica średnich `rating` co najmniej 0,5 pkt. | Wyższa ocena przyjemności w jednej grupie. Reguła nie używa ocen samopoczucia. |
| Samopoczucie po | Co najmniej 5 zapisów po każdej stronie i różnica średnich `moodAfter` co najmniej 0,5 pkt. | Wyższy poziom samopoczucia po. Ocena przed nie jest potrzebna. |
| Zmiana samopoczucia | Co najmniej 5 pełnych par w grupie i co najmniej 70% par w jednym kierunku. Średnia Δ musi wynosić ≥+0,5 dla poprawy, ≤−0,5 dla pogorszenia, a jej wartość bezwzględna musi być <0,5 dla braku zmiany. | Powtarzający się kierunek porównań przed–po **w obrębie grupy**. Nie porównujemy odsetka poprawy między grupami. |

Samopoczucie po nadal jest obowiązkowym polem dziennika. Analiza
przyjemności korzysta tylko z oceny przyjemności. Analiza zmiany używa
tych samych obliczeń par co szczegółowe statystyki. Pomija zapisy bez
oceny przed. Mediana pozostaje w statystykach grup i aktywności. Znak
mediany wynika z dominacji jednego kierunku przy progu 70%.

Średnie dla porównań są sprawdzane przed zaokrągleniem. Progi 5,
0,5 i 70% pozostają heurystykami i nie określają istotności statystycznej.

### Warunek różnorodności

Każdy wpis otrzymuje klucz istniejącego grupowania aktywności. Dla
pozycji katalogowych jest to identyfikator pozycji, a dla własnych
znormalizowana nazwa. Zmiana etykiety pozycji katalogowej lub zapis tej
samej własnej nazwy inną pisownią nie zwiększa różnorodności.

- **Porównanie średnich.** W każdej grupie liczymy średnią oddzielnie
  dla każdej aktywności. Wyższą stronę muszą wspierać co najmniej dwie
  aktywności ze średnią wyższą od zbiorczej średniej strony niższej.
  Po stronie niższej co najmniej dwie aktywności muszą mieć średnią
  niższą od zbiorczej średniej strony wyższej. Równość nie dostarcza
  wsparcia. Dzięki temu skrajne oceny jednej wielokrotnie rejestrowanej
  czynności nie wystarczą nawet wtedy, gdy w danej grupie występują
  też inne nazwy.
- **Zmiana.** Co najmniej dwie odrębne aktywności muszą mieć kompletne
  pary wspierające dominujący kierunek. Dla każdej z nich sprawdzamy
  ten sam udział kierunku i warunek średniej co dla całej grupy, bez
  wymagania pięciu par od każdej aktywności. Minimum pięciu dotyczy
  całej grupy. Szczegóły podają liczbę wspierających i wszystkich
  różnych aktywności z pełnymi pomiarami.
- **Kategorie.** Każdą kategorię w analizie średnich porównujemy z
  rozłączną grupą „Pozostałe wpisy” tego samego konta i okresu. Kafelek
  wymaga wyższej średniej po stronie konkretnej kategorii. Jeden wpis
  może pojawić się w kilku osobnych porównaniach różnych kategorii,
  ale w pojedynczym porównaniu należy do dokładnie jednej strony.
  W analizie zmiany samopoczucia każda kategoria ma osobną pulę par.

Warunek różnorodności chroni przed nadmiarem powtórzeń jednej aktywności.
Nie wyrównuje liczebności aktywności i nie przekształca średnich grupowych
w średnie ważone jednakowo według aktywności. Pojedynczy zapis może
wspierać kierunek dla jednej aktywności. Cały wniosek nadal musi spełniać
progi liczebności i zgodności grupy.

### Obserwacje wstępne i wybór

Możliwa jest najwyżej jedna dodatkowa obserwacja wstępna, jeśli po
wyborze właściwych wzorców pozostało miejsce. Jest to nadal wniosek
o kategorii, miejscu lub towarzystwie.

- Dla przyjemności grupa ma 3–4 wpisy z oceną co najmniej 4/5 w każdym
  zapisie i obejmuje co najmniej dwie aktywności.
- Dla zmiany grupa ma 2–4 pełne pary z co najmniej dwóch aktywności,
  wszystkie pary wskazują ten sam kierunek, a średnia spełnia warunek
  tego kierunku. Wpisy bez oceny przed nie są wliczane do tych limitów.

Właściwe wzorce mają pierwszeństwo. W obrębie grupy kandydatów nadal
liczy się siła wyniku i wsparcie. Co najmniej 10 wpisów po słabszej
stronie porównania lub 10 par ma pierwszeństwo w selekcji. Potem
priorytet mają wymiary i miary reprezentowane rzadziej oraz większa
liczebność. Remisy rozstrzygamy deterministycznie.

Porównania grup o podobieństwie zbiorów Jaccarda co najmniej 0,8 po obu
stronach nie tworzą osobnych kafelków dla tej samej miary. W tym samym
wymiarze pomijamy również powtórzenia tej samej strony w tej samej roli.
Zmiany o tym samym kierunku i podobnych zbiorach pełnych par pojawiają
się raz. Różne miary mogą mieć inne wyniki dla tej samej grupy, dlatego
tytuł i opis odróżniają ocenę przyjemności, ocenę po i zmianę przed–po.
Wstępny kafelek nie powtarza podobnego zbioru danych właściwego wzorca
dla tej samej miary.

„Dlaczego tak sądzimy?” pokazuje wartości, liczebności i różnorodność
aktywności. Można przejść do statystyk danej kategorii, miejsca lub
towarzystwa. Na ekranie głównym są najwyżej trzy kafelki bez liczb.
Przy braku podstaw aplikacja zachęca do zapisania różnych aktywności.

### Słownik komunikatów

Backend dobiera zwrot do zapisanego kodu grupy. Flutter pokazuje tytuł
z API i oznacza obserwacje wstępne.

| Kod grupy | Zwrot po „oceniasz” lub „lubisz” | Zwrot po „po” |
|---|---|---|
| `physical_activity` | aktywność fizyczną | aktywnościach ruchowych |
| `relaxation` | chwile relaksu | chwilach relaksu |
| `creativity` | twórcze zajęcia | twórczych zajęciach |
| `socializing` | spotkania z innymi | spotkaniach z innymi |
| `learning` | uczenie się | zajęciach związanych z nauką |
| `other` | aktywności oznaczone jako „Inne” | aktywnościach oznaczonych jako „Inne” |
| `indoor` | zajęcia w pomieszczeniach | zajęciach w pomieszczeniach |
| `outdoor` | zajęcia na świeżym powietrzu | zajęciach na świeżym powietrzu |
| `mixed` | zajęcia łączące wnętrza i plener | zajęciach łączących wnętrza i plener |
| `alone` | zajęcia w pojedynkę | zajęciach w pojedynkę |
| `withOthers` | wspólne zajęcia | wspólnych zajęciach |

Nieznany kod korzysta z neutralnego zwrotu „aktywności oznaczone jako «nazwa grupy»”
lub „aktywnościach oznaczonych jako «nazwa grupy»”.

| Miara | Właściwy wzorzec | Obserwacja wstępna |
|---|---|---|
| Przyjemność | Wyżej oceniasz {oceniane} | Na razie wygląda na to, że lubisz {oceniane} |
| Samopoczucie po | Samopoczucie po {grupie} oceniasz wyżej niż {porównanie} | — |
| Zmiana przed–po, poprawa | Po {grupie} często czujesz się lepiej niż wcześniej | Pierwsze pomiary sugerują, że po {grupie} czujesz się lepiej niż wcześniej |
| Zmiana przed–po, bez zmiany | Po {grupie} Twoje samopoczucie zwykle się nie zmienia | Pierwsze pomiary sugerują, że po {grupie} Twoje samopoczucie się nie zmienia |
| Zmiana przed–po, pogorszenie | Po {grupie} często czujesz się gorzej niż wcześniej | Pierwsze pomiary sugerują, że po {grupie} czujesz się gorzej niż wcześniej |

Dla kategorii punktem odniesienia są „pozostałe wpisy”. Dla miejsca
i towarzystwa komunikat nazywa faktycznie porównaną grupę. Różnica średnich
ocen samopoczucia po nie określa bezwzględnego poziomu samopoczucia.
Określenia „lepiej”, „gorzej” i „nie zmienia się” dotyczą kompletnych par
pomiarów przed–po. Tytuły opisują zapisy użytkownika.

## Próby syntetyczne

Dotychczasowe eksperymenty dotyczące progów i wyboru zachowano w
[raporcie wcześniejszych eksperymentów](activity-patterns-experiments.md).
Tutaj porównano trzy warianty minimalnej liczby **aktywności zgodnych z
kierunkiem** przy tych samych progach wpisów i efektu.

| Dane testowe | Minimum 1 | Minimum 2 | Minimum 3 |
|---|---|---|---|
| Jeden rower w dwóch miejscach, po 5 wpisów i średnie 5/5 oraz 3/5 | Wniosek o miejscu | Brak | Brak |
| Dwie zgodne aktywności na stronę, po 5 wpisów i średnie 5/5 oraz 3/5 | Wniosek o miejscu | Wniosek o miejscu | Brak |
| Na zewnątrz cztery piątki dla roweru i jedna jedynka dla biegu, wewnątrz 3/5 dla dwóch aktywności | Wniosek o miejscu | Brak | Brak |

Minimum 2 chroni przed uogólnieniem jednej aktywności i umożliwia
pokazanie spójnych wyników małego, urozmaiconego dziennika. Są to
celowo dobrane próby heurystyki, bez estymacji istotności.

### Ręczny przegląd tekstów na danych syntetycznych

- „Wyżej oceniasz zajęcia na świeżym powietrzu”. Za komunikatem
  stoją grupy 5/5 i 3/5 po pięć wpisów, z dwiema zgodnymi aktywnościami
  po każdej stronie. „Wyżej” odnosi się do faktycznego porównania.
- „Po chwilach relaksu często czujesz się lepiej niż wcześniej”.
  Zmiana wystąpiła w 5 z 5 pełnych par z jogi i spaceru. Zapisy
  czytania bez oceny przed nie zwiększają mianownika.
- „Samopoczucie po wspólnych zajęciach oceniasz wyżej niż po zajęciach w pojedynkę”. Dane zawierają
  wyłącznie oceny po, 5/5 i 3/5 po pięć wpisów. Tytuł opisuje poziom
  samopoczucia po, bez sugerowania poprawy.
- „Na razie wygląda na to, że lubisz chwile relaksu”. Średnia
  4,67/5 pochodzi z trzech ocen dwóch aktywności i jest oznaczona jako
  wstępna. Opis nie sugeruje porównania z inną kategorią.

Testy sprawdzają również granice czasu, izolację kont, dodawanie,
edycję i usuwanie wpisów, korzystanie z identyfikatorów katalogu,
pokrywanie się kategorii, brak par i deduplikację. Testy Fluttera
weryfikują nawigację do statystyk grup, zawijanie tytułu oraz zgodność
danych w szczegółach.

Końcowy przebieg zaliczył 207 testów FastAPI i 44 testy Fluttera. Test
rewizji katalogu pominięto, ponieważ standardowy zestaw backendu działał
na SQLite w pamięci. Dotychczasową weryfikację PostgreSQL opisano we
wcześniejszych pracach. Tę wersję interfejsu zweryfikowano automatycznie.
Ręczny test na fizycznym iPhonie pozostaje do wykonania.

## Ograniczenia

Wyniki opisują indywidualną historię samoocen. Wpisy mogą być rejestrowane
wybiórczo, a braki oceny przed mogą zależeć od samopoczucia. Różnorodność
nie usuwa wpływu częstotliwości rejestrowania ani różnic w składzie grup.
Porównania nie kontrolują pory dnia, nastroju początkowego ani innych
czynników. Rozłączne grupy mogą zawierać wiele pomiarów jednej osoby.
Obserwowane zależności nie wyjaśniają przyczyny.

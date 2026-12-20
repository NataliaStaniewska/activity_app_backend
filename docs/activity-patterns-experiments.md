# Weryfikacja reguł wykrywania wzorców

## Zakres i odtworzenie

Eksperyment wykonano na **25 deterministycznych historiach syntetycznych**.
Profile dobrano celowo, aby uwzględnić wartości graniczne, brak par,
nierówne grupy, współwystępujące kategorie oraz powtarzające się podziały.
To próba zachowania reguł, a nie próba estymacji ich trafności w populacji
ani analiza istotności statystycznej.

Z katalogu głównego backendu uruchom:

```bash
.venv/bin/python -B docs/experiments/pattern_sensitivity.py
```

Pierwotną wersję eksperymentu porównano z ówczesną funkcją produkcyjną.
Przy parametrach domyślnych uzyskano identyczne opisy i kolejność dla
wszystkich 25 historii. Po wdrożeniu nowego selektora skrypt zachowuje
historyczną wersję reguł jako punkt odniesienia. Zmienia jeden parametr
naraz, porównuje strategie na tych samych rekordach w pamięci i nie
otwiera połączenia z bazą. [Skrypt i dane](experiments/pattern_sensitivity.py)

## Parametry obecne i proponowane

| Reguła | Obecnie | Rozważane warianty i konsekwencje | Propozycja |
|---|---|---|---|
| Liczebność | ≥5 wpisów w **każdej** grupie porównania średnich lub ≥5 pełnych par dla zmiany | 4 dopuszcza np. 4 vs 15. 6 usuwa także wszystkie obserwacje oparte na pięciu zgodnych parach. 8 odrzuca dodatkowo profil 6 vs 12. | Zachować 5. W selekcji preferować kandydatów od 10 obserwacji po słabszej stronie lub od 10 par. |
| Różnica średnich `rating` i `moodAfter` | ≥0,5 pkt, porównanie na dokładnych ułamkach przed zaokrągleniem | 0,3 wykrywa również różnicę 0,4. 0,75 odrzuca wyniki 0,5 i 0,6. | 0,5 pkt. Wartość graniczna wchodzi do kandydatów. |
| Udział kierunku zmiany | ≥70% pełnych par, w tym brak zmiany jako odrębny kierunek | 60% dopuszcza 3/5. 80% odrzuca 7/10, choć nadal dopuszcza 4/5. Przy małym mianowniku próg działa skokowo. | 70%, z jawnym licznikiem i mianownikiem. |
| Średnia różnica przed–po | Dla poprawy ≥+0,5, dla pogorszenia ≤−0,5. Dla braku zmiany bezwzględna średnia <0,5. | Zmiana progu na 0,25 ułatwia wnioski o poprawie i pogorszeniu, ale utrudnia wniosek o braku zmiany. Przy 0,75 kierunek wymaga większej zmiany średniej, a przeważający brak zmian może tolerować większe odchylenie średniej. | Zachować ±0,5 i ścisłe `abs(średnia) < 0,5` dla braku zmiany. Pierwsze kryterium zabezpiecza przed sprzecznością między częstością i średnią, drugie przed ignorowaniem dużych zmian w pozostałych parach. |
| Mediana różnic | Dodatnia dla poprawy, ujemna dla pogorszenia, 0 dla braku zmiany. | Po usunięciu warunku wyniki są identyczne. Przy udziale kierunku >50% większość różnic ma ten sam znak lub jest zerowa. Przy parzystej próbie oba środkowe elementy leżą po tej samej stronie zera albo są zerami. | Zachować medianę w statystykach i tekście, uprościć kwalifikację przez usunięcie redundantnego warunku przy progu 70%. |
| Wspólne wpisy | Porównanie średnich wymaga zerowego przecięcia grup. | Dla kategorii porównywać kategorię z dopełnieniem w tym samym okresie. Surowe statystyki nadal obejmują członkostwo wielokrotne. | Kategoria kontra „pozostałe wpisy”, z tym samym progiem liczebności i różnicy. |
| Limity i remisy | FastAPI po jednej obserwacji na miarę, Flutter dodatkowo ogranicza do 3. Różnice średnich sortowane po efekcie, słabszej liczebności i sumie liczebności. Kierunek po udziale i liczbie par. Remis zależy od kolejności wymiarów i kluczy. Identyczny opis „po” może ustąpić opisowi przyjemności. | Selekcja do 5 na podstawie wszystkich kandydatów. Priorytet próby od 10, następnie różnorodność i usuwanie strukturalnych powtórzeń. | Jeden limit po stronie API, stałe rozstrzyganie remisów, bez wymogu pokrycia trzech typów. |

Przyrost liczebności zwiększa podstawę opisu, lecz nie gwarantuje
niezależności wpisów ani reprezentatywności. Proponowane wartości są
heurystykami zorientowanymi na czytelność i użyteczność.

## Wyniki wrażliwości

Jednostka zliczania to kandydat w danej historii. Dla średnich jest to para
grup i miara, a dla zmian jest to dominujący kierunek dla grupy aktywności
albo jedna próba oceny tej grupy, jeśli brak wystarczających par.
Kolumny odrzuceń oznaczają **pierwszą przyczynę** według kolejności kontroli
w eksperymencie. Kandydat może nie spełniać kilku warunków naraz. Profile
bez dwóch grup mogą nie dostarczyć żadnej pary do sprawdzenia. W wierszach
zmieniających minimum n priorytet silniej opartego wyniku pozostaje równy
2 × n, czyli 10 w konfiguracji docelowej.

| Wariant | Kwalifikuje się | Za małe n | Różnica średnich | Wspólne wpisy | Udział kierunku | Średnia zmiana | Mediana | Pokazane obecnie | Pokazane nową selekcją | Historie z wynikiem / 25 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 / 0,5 / 70% / 0,5 / mediana | 61 | 24 | 19 | 4 | 1 | 2 | 0 | 18 | 21 | 15 |
| n = 4 | 63 | 21 | 20 | 4 | 1 | 2 | 0 | 20 | 23 | 17 |
| n = 6 | 52 | 43 | 10 | 4 | 0 | 2 | 0 | 14 | 16 | 11 |
| n = 8 | 51 | 45 | 9 | 4 | 0 | 2 | 0 | 13 | 15 | 10 |
| Różnica 0,3 | 62 | 24 | 18 | 4 | 1 | 2 | 0 | 19 | 22 | 16 |
| Różnica 0,75 | 57 | 24 | 23 | 4 | 1 | 2 | 0 | 16 | 19 | 13 |
| Kierunek 60% | 62 | 24 | 19 | 4 | 0 | 2 | 0 | 19 | 22 | 16 |
| Kierunek 80% | 59 | 24 | 19 | 4 | 5 | 0 | 0 | 16 | 19 | 13 |
| Próg średniej zmiany 0,25 | 62 | 24 | 19 | 4 | 1 | 1 | 0 | 19 | 22 | 16 |
| Próg średniej zmiany 0,75 | 59 | 24 | 19 | 4 | 1 | 4 | 0 | 16 | 19 | 13 |
| Bez warunku mediany | 61 | 24 | 19 | 4 | 1 | 2 | 0 | 18 | 21 | 15 |

### Pojedynczy dodatkowy wpis

| Profil i zmiana | Zachowanie progów 5 / 0,5 / 70% / 0,5 |
|---|---|
| 4 ocen vs 15; kolejna wysoka ocena w mniejszej grupie | Pojawia się obserwacja po przekroczeniu progu 5. |
| 5 ocen vs 25; kolejna taka sama ocena w mniejszej grupie | Obserwacja pozostaje, rośnie liczebność słabszej strony z 5 do 6. |
| Różnica 0,5 przy 10 vs 10; do wyższej grupy dodano ocenę 4 | Różnica spada z 0,5 do 5/11 ≈ 0,455. Wniosek znika. |
| 4 poprawy na 5 par; dodano brak zmiany | 4/6 ≈ 66,7%. Wniosek znika. |
| 7 popraw na 10 albo 9 popraw na 10; dodano brak zmiany | 7/11 ≈ 63,6% nie przechodzi, 9/11 ≈ 81,8% przechodzi. |
| Średnia zmiany +0,5 przy 10 parach i 7 poprawach; dodano brak zmiany | Średnia spada poniżej +0,5 i częstość poniżej 70%. |
| 7 popraw o +1 i 3 pogorszenia o −4 | Mimo 70% popraw średnia wynosi −0,5. Reguła nie formułuje wniosku o powtarzającej się poprawie. |

Dodatkowo do każdej niepustej historii dopisano osobno kopię pierwszego
lub ostatniego zdarzenia. W 48 próbach obecna metoda zmieniła zestaw
identyfikatorów wniosków w 7 przypadkach, pierwszy wniosek w 7, a przejście
między pustym i niepustym wynikiem w 7. Sama nowa selekcja na tym samym
zbiorze kandydatów miała wyniki **7 / 7 / 7**. Pełny wariant z dopełnieniami
kategorii miał **8 / 7 / 7**. Zmiany samych wartości i mianowników nie są
liczone jako zmiany identyfikatora. Wynik pokazuje, że propozycja poprawia
dobór i zakres obserwacji, a ograniczona stabilność przy progach pozostaje.

### Ryzyko mylącej interpretacji

- W profilu z nierówną próbą 5 vs 25 większa grupa nie kompensuje słabszej
  strony. Obecny wybór kwantyfikuje efekt przed uwzględnieniem liczebności.
- W profilu składu miejsca średnia przyjemność wyniosła **4,0 na zewnątrz
  i 2,0 wewnątrz**, po 24 wpisy. W ramach jazdy na rowerze ocena była wszędzie
  5, a w ramach czytania wszędzie 1. Różnicę zbiorczą wyjaśnia proporcja
  rodzajów aktywności. Nowy selektor może pokazać tę obserwację, dlatego
  komunikat powinien nazywać to różnicą w zarejestrowanych grupach i podawać
  kontekst. Podobny problem może występować między kategoriami i towarzystwem.
- Użytkownik rozpoczynający aktywność z nastrojem 5 nie może uzyskać
  dodatniej różnicy na tej skali. Braki pomiarów, rejestrowanie tylko części
  zdarzeń i powtarzające się pomiary tej samej osoby dodatkowo ograniczają
  wnioskowanie. Ranking nie estymuje wpływu aktywności.
- Gdy żaden kandydat nie przechodzi reguł, komunikat powinien mówić o
  niewystarczających podstawach do **wskazania wzorca**, bez sugerowania
  braku zależności w rzeczywistości.

## Selekcja maksymalnie pięciu obserwacji

1. **Enumeracja.** Zachować wszystkich kwalifikujących się kandydatów, z
   identyfikatorami wpisów w obu grupach, kierunkiem porównania, miarą,
   wymiarem, dokładnymi wartościami i liczebnością każdej strony.
2. **Priorytet podstawy wyniku.** Kandydat trafia do przedziału 5–9 albo
   ≥10 według liczebności słabszej strony lub liczby par. Pierwszeństwo
   ma przedział ≥10. Przy braku takich wyników można pokazać wyniki 5–9.
3. **Prosta selekcja iteracyjna.** W każdym koszyku „przedział, wymiar,
   miara” znaleźć najsilniejszego kandydata według różnicy średnich albo
   udziału kierunku. W remisie decydują liczebność i stabilny klucz.
   Spośród zwycięzców wybrać kandydata z najwyższego przedziału,
   preferując potem rzadziej reprezentowany wymiar, rzadziej
   reprezentowaną miarę i większą liczebność. Końcowy remis rozstrzyga
   kolejność wymiarów „aktywność, kategoria, miejsce, towarzystwo”,
   następnie miar „zmiana, przyjemność, samopoczucie po” i klucz.
   Gdy pozostają tylko wyniki jednej miary, nadal można je wybrać.
4. **Usuwanie powtórzeń według danych.** Dla tej samej miary i wymiaru
   odrzucić porównanie ponownie eksponujące tę samą dokładną stronę w tej
   samej roli. Pomiędzy wymiarami lub w ich obrębie odrzucić zbliżony
   podział tej samej miary, jeśli podobieństwo Jaccarda **każdej** strony
   wynosi co najmniej 0,8. Dla różnych miar pomijanie dotyczy wyłącznie
   identycznego zorientowanego podziału i identycznych wartości po
   zaokrągleniu do dwóch miejsc. Przeciwnych kierunków nie utożsamiać.
   Jaccard to liczba wspólnych ID podzielona przez liczbę ID w sumie zbiorów.
   Próg 0,8 jest wstępną regułą ograniczania powtórzeń. Nie jest progiem
   wiarygodności i nie obniża liczebności surowych statystyk.
5. **Limit.** Powtarzać wybór do pięciu wyników albo do wyczerpania puli.
   Możliwy jest wynik pusty. Nie dodawać kandydata tylko po to, aby
   zapełnić limit.

| Historia | Obecny wybór | Prototyp selekcji przy tych samych progach i grupach |
|---|---|---|
| Mała skrajna kontra większa | A vs B: różnica 4, minimum 5 wpisów. | Najpierw C vs D: różnica 1 i po 20 wpisów. A vs B pozostaje drugą, odrębną obserwacją. Pozostałe krzyżowe powtórzenia odrzucono. |
| Wielowymiarowa | 3 obserwacje, wszystkie na poziomie aktywności. | 5 obserwacji z czterech wymiarów, w tym zmiana po tańcu i różnice ocen dla miejsca i towarzystwa. |
| Ten sam podział, różne etykiety | 2 obserwacje. Podział aktywności i kategorii ma te same wpisy i wartości, ale inny opis. | 1 obserwacja. Deduplikacja wykrywa powtórzenie mimo różnych nazw grup i miar. |
| Łącznie | 18 wyświetlonych z 61 kwalifikujących się. | 21 wyświetlonych z tej samej puli 61. Po zastąpieniu porównań kategorii dopełnieniami pula wynosi 62, a liczba wyświetlonych 23 z 16 historii. |

## Kategorie i grupy współdzielące wpisy

Obecny serwis usuwa powtórzone aliasy kategorii w obrębie wpisu i dodaje
go raz do każdej kanonicznej kategorii. Dlatego kategorie się pokrywają,
a ich liczebności nie są składnikami sumującymi się do całości.
Jeśli dwa zbiory mają choć jeden wspólny identyfikator, porównanie jest
odrzucane. Aktywności katalogowe i własne mają rozłączne klucze
(`catalog:<id>`, `custom:<nazwa>`). W obrębie wymiaru aktywności, miejsca
lub towarzystwa każdy wpis trafia do jednej grupy. Między wymiarami ten sam
wpis uczestniczy w kilku niezależnie liczonych przekrojach, więc np. jedna
grupa katalogowa może pokrywać się z grupą miejsca. Obecna deduplikacja
tekstu może tego nie wykryć.

**Propozycja dla kategorii.** Porównać w tym samym okresie wpisy (A)
należące do wybranej kategorii oraz (U \setminus A), gdzie (U) to
wszystkie wpisy danego konta w okresie. Wejście ma być deduplikowane po ID.
Wpis wielokategorialny może trafić do „należy” w kilku *osobnych*
porównaniach, ale raz i wyłącznie po jednej stronie każdego porównania.
Dopełnienie oznacza grupę złożoną z pozostałych wpisów, a nie inną konkretną
kategorię. Rozłączność zbiorów ID nie dowodzi niezależności obserwacji
powtarzanych przez tę samą osobę.

W syntetycznej historii „Nauka” i „Relaks” mają po 12 wpisów, w tym 6
wspólnych. Obecny kod nie tworzy porównania między nimi. „Nauka” kontra
„pozostałe wpisy” daje średnie **4,5/5 (12)** i **1,0/5 (6)**. „Relaks”
kontra jego dopełnienie daje odpowiednio **2,5/5 (12)** i **5,0/5 (6)**.
Porównanie po zamianie grup może częściowo powtarzać informację z innego
przekroju. Nadal potrzebna jest deduplikacja wyników.

Zachować **osobne opisy kategorii** niezależnie od kwalifikacji do
automatycznego porównania. Kiedy obie grupy się pokrywają i użytkownik chce
znać ich średnie, pokazać statystyki każdej oraz informację, że wpis może
należeć do obu. Porównanie „wyłącznie A” z „wyłącznie B” jest możliwe
metodologicznie jako inna analiza, ale usuwa wspólne wpisy i zmienia
pytanie. Nie jest potrzebne do wdrożenia podstawowego. Nie porównywać
bezpośrednio całych grup należących do różnych wymiarów. Grupy wariantów
katalogu pozostałyby osobnym poziomem analizy, gdyby dodano je później.

## Przykładowe komunikaty

- **Przyjemność i kategoria.** „W zapisach z kategorią Nauka średnia ocena
  przyjemności wyniosła 4,5/5 (12 wpisów), a w pozostałych zapisach 1,0/5
  (6 wpisów). Różnica wyniosła 3,5 pkt.”
- **Samopoczucie po.** „Dla zapisów z towarzystwem średnie samopoczucie po
  aktywności wyniosło 4,4/5 (12 wpisów), a dla zapisów w pojedynkę 3,7/5
  (10 wpisów). To porównanie ocen po aktywności.”
- **Zmiana.** „Po biegu odnotowano poprawę w 9 z 10 pełnych pomiarów.
  Średnia zmiana wyniosła +0,9 pkt, a mediana +1 pkt.”
- **Podstawa przy małym n.** „Różnica w zarejestrowanych ocenach wyniosła
  1,2 pkt. Mniejsza grupa obejmuje 5 wpisów.”
- **Brak wzorca.** „W zapisach z tego okresu nie ma jeszcze wystarczających
  podstaw do wskazania wyraźnego wzorca. Statystyki wpisów są dostępne
  poniżej.”

## Plan zmian i testów

**FastAPI**

1. Rozdzielić budowanie kandydatów od wyboru. Używać kanonicznych kluczy
   grup i zbiorów ID z istniejącego pojedynczego odczytu statystyk.
2. Dla kategorii zbudować dopełnienie w obrębie konta i okresu,
   zachowując istniejące statystyki wielokrotnego członkostwa. Obliczać
   średnie z dokładnością potrzebną do testu progu, a zaokrąglać dopiero
   wartości prezentowane.
3. Wprowadzić jawne stałe dla progu wsparcia 10, podobieństwa 0,8 i
   limitu 5. Trzymać typ miary, liczebności, klucze grup i liczby w
   strukturze kandydata. Odpowiedź może zachować obecny opis i
   `activityKey` oraz dodać metadane do linkowania i sprawdzania
   spójności. ID pojedynczych wpisów służą wyłącznie do selekcji w serwisie.

**Flutter**

1. Wyświetlić maksymalnie pięć obserwacji w kolejności z API i zachować
   dotychczasowe rankingi. Podawać podstawę wyniku w tekście, a dla
   porównań kategorii wyjaśnić znaczenie „pozostałych wpisów”.
2. Zachować odnośnik do szczegółów aktywności. Przy porównaniu grup
   używać klucza wymiaru, jeśli ekran ma odpowiadające mu statystyki.
   Pokazać pusty stan po zmianie okresu, gdy wybrany okres nie ma wniosków.

**Testy do dodania**

- Wartości tuż poniżej, dokładnie na i tuż powyżej granic 5, 0,5, 70%
  oraz ±0,5, także dla wartości dających identyczny tekst po zaokrągleniu.
- Brak par, brak historii, niereprezentatywny mały podzbiór, grupy 5 vs
  25 oraz próby małe kontra większe w jednej historii.
- Większość spełniająca 70%, ale średnia w przeciwnym kierunku. Osobno
  dowód regresyjny zgodności mediany z kierunkiem dla parzystych i
  nieparzystych prób.
- Wiele kwalifikujących się kandydatów tej samej miary, limit pięciu,
  brak obowiązkowego pokrycia miar, deterministyczne remisy, wartości
  tuż po obu stronach granicy Jaccarda oraz różne kierunki w tych
  samych grupach.
- Powtórzone aliasy kategorii, częściowe i pełne pokrycie grup,
  kategoria obejmująca całą historię oraz brak przecieku dopełnienia
  między kontami i okresami. Zweryfikować rozłączność i to, że sumy
  liczebności obu stron dają liczbę wpisów w okresie.
- Różne pozycje katalogowe o tej samej nazwie, historia tej samej
  pozycji pod różnymi nazwami, pozycje wycofane i własna nazwa
  odpowiadająca etykiecie katalogowej.
- Flutter z 0, 1 i 5 obserwacjami, porównanie treści z liczebnościami
  API, przełączenie okresu, otwarcie szczegółów i poprawne ostrzeżenia
  po zmianie lub usunięciu wpisu.

## Ocena zadania 7

Obecny kod już oblicza statystyki opisowe i automatycznie wykrywa
powtarzające się obserwacje. Propozycja rozszerza ich pokrycie i poprawia
wyjaśnialność wyboru, przede wszystkim gdy kilka wymiarów powiela to samo
zjawisko, grupy kategorii się pokrywają, albo skrajny wynik pochodzi z
niewielkiej próby. To **dopracowanie zadania 7**, bez zmiany rodzaju
wnioskowania. W pracy należy opisać celowe profile syntetyczne,
ograniczenia i konkretne sprawdzone scenariusze. Ocena użyteczności na
rzeczywistych sesjach wymaga osobnego badania.

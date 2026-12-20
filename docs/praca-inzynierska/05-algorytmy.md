# 5. Algorytmy analizy danych i personalizacji

[Funkcjonalności](04-funkcjonalnosci.md) · [Testy i wyniki](06-testy-i-wyniki.md)

Moduł analityczny opisuje wpisy z wybranego okresu, natomiast rekomendacje korzystają z całej niearchiwalnej historii właściciela. Wykryta obserwacja nie jest warunkiem wygenerowania propozycji. Oba mechanizmy samodzielnie wykorzystują dane źródłowe.

## 5.1. Zmiana samopoczucia

[Usługa statystyk](../../app/services/analytics.py) pobiera wpisy właściciela z przedziału **[start, end)** po konwersji do UTC albo z całej historii. Aktywności katalogowe grupuje po ID katalogowym. Dla aktywności własnej normalizuje odstępy, stosuje casefold i NFC. Wpis może zasilać kilka kategorii, lecz każdą tylko raz. Suma liczebności kategorii nie musi być równa liczbie wpisów.

Niech P oznacza zbiór wpisów z oboma pomiarami, a n jego liczebność. Dla wpisu i wartości przed i po oznaczono odpowiednio przez bᵢ i aᵢ. [Moduł miar](../../app/services/activity_metrics.py) wyznacza

**Δᵢ = aᵢ − bᵢ**, gdzie **−4 ≤ Δᵢ ≤ 4**, oraz dla n > 0 **średnią Δ = (Σᵢ∈P Δᵢ) / n**.

Liczby popraw, braku zmiany i pogorszeń to liczebności podzbiorów o Δ odpowiednio dodatniej, zerowej i ujemnej. Ich suma wynosi n. Mediana to środkowa uporządkowana różnica albo średnia dwóch środkowych. Porównanie poziomów przed i po w grupie wykorzystuje te same pary. Dla n = 0 miary zmian są niedostępne, a trzy liczniki mają wartość zero. Poziom samopoczucia po i przyjemność można opisać także dla wpisów niepełnych.

Przykładowo różnice −2, 0, 1 i 2 dają średnią 0,25 i medianę 0,5. Dodatkowy wpis bez oceny przed nie zmieni tych wartości. Odpowiedź ogólna zaokrągla średnią zmian do dwóch miejsc. Przy badaniu progu wewnątrz grupy używa się średniej niezaokrąglonej. Mediana jest miarą opisową.

## 5.2. Kwalifikacja obserwacji

![Przebieg analizy grup i selekcji obserwacji](diagramy/05-wzorce.svg)

**Rysunek 5.** Generowanie i selekcja obserwacji. [Mermaid](diagramy/05-wzorce.mmd) · [Implementacja](../../app/services/activity_patterns.py).

Kandydat opisuje kategorię, rodzaj miejsca lub towarzystwa. Statystyki pojedynczej aktywności są dostępne oddzielnie. Wymóg wsparcia przez różne aktywności ogranicza uogólnianie wyniku jednego wielokrotnie powtarzanego zajęcia.

| Rodzaj | Liczebność i siła | Dodatkowe warunki |
|---|---|---|
| Pełna zmiana | ≥5 par, ≥70% zgodnych co do kierunku | Próg średniej oraz ≥2 aktywności, z których każda samodzielnie spełnia warunki kierunku i średniej bez minimum 5 par. |
| Wstępna zmiana | 2–4 pary, 100% zgodności | Te same warunki średniej i różnorodności. |
| Pełne porównanie poziomów przyjemności lub nastroju po | ≥5 wpisów po każdej stronie, różnica średnich ≥0,5 pkt | Rozłączne zbiory wpisów. Po każdej stronie co najmniej dwie aktywności ze średnią odpowiednio ściśle wyższą lub niższą od średniej całej strony przeciwnej. |
| Wstępna wysoka przyjemność | 3–4 wpisy, wszystkie oceny ≥4 | ≥2 różne aktywności. Nie ma odpowiednika dla samego nastroju po. |

Poprawa wymaga średniej Δ ≥ 0,5, pogorszenie średniej Δ ≤ −0,5, a brak zmiany wartości bezwzględnej średniej **poniżej** 0,5. Przy pięciu parach próg 70% wymaga co najmniej czterech zgodnych wyników. Dla poziomów ocen miejsca i towarzystwo porównuje się parami. Kategorię porównuje się z pozostałymi wpisami spoza kategorii i raportuje tylko przewagę kategorii. Różnice średnich poziomów porównuje się na ułamkach dokładnych.

## 5.3. Wybór do trzech obserwacji

1. Dla pełnych kandydatów wsparciem jest liczba par albo liczebność mniejszej strony porównania. Wsparcie ≥10 daje priorytet. W rundzie dla każdej kombinacji priorytetu, wymiaru i miary pozostaje najsilniejszy kandydat. Siłą jest udział kierunku lub różnica średnich. Remisy rozstrzygają większe wsparcie i klucz.
2. Spośród zwycięzców wybierany jest kandydat uprzywilejowany, następnie preferowane są rzadziej reprezentowany wymiar, rzadziej reprezentowana miara i większe wsparcie. Dalsza kolejność to kategoria, miejsce, towarzystwo oraz zmiana, przyjemność, nastrój po, a następnie klucz.
3. Po wyborze usuwa się powtórzenia. Podobieństwo zbiorów ID określa **J(A,B) = |A ∩ B| / |A ∪ B|**. Przy tym samym kierunku zmian wystarcza J ≥ 0,8. Dla tej samej miary poziomu wystarcza takie podobieństwo obu odpowiadających stron lub identyczność jednej strony w tej samej roli i wymiarze. Dla różnych miar poziomu muszą być identyczne obie strony i obie wyświetlane średnie.
4. Po wyczerpaniu pełnych kandydatów można uzupełnić wolne miejsce najwyżej jedną obserwacją wstępną. Odrzuca się grupę podobną do którejkolwiek strony pełnej obserwacji tej samej miary. Rozstrzygają kolejno wsparcie, kolejność miar, siła, kolejność wymiarów i klucz.

Progi są regułami opisowymi. Ich przekroczenie nie jest testem istotności statystycznej. [Walidacja statystyk](../walidacja-statystyk.md) zawiera przypadki graniczne i analizę wrażliwości.

## 5.4. Reprezentacja aktywności i profil użytkownika

Współrzędną jest para rodzaju cechy i jej kodu. [Konfiguracja](../../app/core/catalog_recommendation_config.py) przypisuje blokom kategorii i tagów wagi po 2, a miejscu i towarzystwu po 0,5. Jeśli w bloku o wadze w występuje k różnych wartości, każda obecna wartość ma współrzędną **√(w/k)**. Pozostałe są zerowe. Niepusty blok ma więc kwadrat normy równy w niezależnie od liczby wybranych wartości.

Kandydat katalogowy zawiera cechy i tagi katalogowe. Wektor historycznego wpisu xᵢ wykorzystuje kategorie i kontekst zdarzenia oraz zbiór tagów wpisu i powiązanej pozycji. Tekst notatek nie jest analizowany. Q oznacza tak samo zakodowane wybory quizu, H wszystkie aktywne wpisy właściciela, P podzbiór pełnych par w H, a rᵢ przyjemność w skali 1–5.

**u = Q + (1/|H|) Σᵢ∈H xᵢ · (rᵢ − 3)/2 + (0,5/|P|) Σᵢ∈P xᵢ · Δᵢ/4**

Składnik o pustym zbiorze próbek jest wektorem zerowym. Wagi kanałów to 1, 1 i 0,5. Ocena 3 daje zerowy wkład do licznika, lecz pozostaje w mianowniku. Brak pomiaru przed wyklucza próbkę tylko ze średniej zmian. Kanały mogą się wzmacniać lub znosić. Nie stosuje się zaniku znaczenia starszych wpisów. Zbiór wykonanych ID, znanych grup i tagów powiązanych z dodatnim doświadczeniem służy dalszemu wyborowi i uzasadnieniom.

## 5.5. Podobieństwo, MMR i rotacja

![Przebieg tworzenia serii](diagramy/06-rekomendacje.svg)

**Rysunek 6.** Generowanie oraz ponowienie serii. [Mermaid](diagramy/06-rekomendacje.mmd) · [Usługa rankingu](../../app/services/catalog_recommendations.py) · [Obsługa żądań](../../app/api/routes/recommendations.py).

Dla kandydata x dopasowanie wynosi **s(x) = (u · x) / (‖u‖₂ ‖x‖₂)**. Przy zerowej normie funkcja zwraca 0. Wynik ogranicza się do [−1, 1]. Cosinus reaguje na kierunek wektora. Dodatnie przeskalowanie pojedynczego sygnału nie zmienia jego kierunku.

**Dobór puli.** Po wykluczeniu nieaktywnych i zapisanych ID endpoint stosuje próg s ≥ 0,4 · max s. Dla niezerowego profilu wymaga również s > 0. Przy zerowym profilu przyjmuje wyniki zerowe. Najpierw rozpatruje niewidziane, następnie widziane. W każdej z tych części preferuje niewykonane przed wykonanymi. Endpoint przekazuje mapę historii także przy pierwszym żądaniu. Bezpośrednie wywołanie funkcji z recent_ranks=None uruchamia inny wariant kwalifikacji.

**Różnicowanie.** Dla już wybranych S redundancja d(x,S) jest największym podobieństwem cosinusowym do elementu S, a dla pustego S wynosi 0. Wspólna niepusta grupa katalogowa podnosi podobieństwo pary do co najmniej 0,75. Od drugiego wyboru preferowani są kandydaci o s ≥ 40% początkowego maksimum bieżącej puli oraz d ≤ 0,75. Jeśli brak takich kandydatów, najpierw ustępuje limit redundancji, potem lokalny próg jakości. Globalny próg pozostaje.

Dla dodatniej puli algorytm preferuje pokrycie kolejnych kategorii, a potem tagów. Liczą się dodatnie cechy o wartości **większej** niż 10% maksimum w swoim bloku. Dla niepokrytej kategorii pierwszeństwo może uzyskać pozycja z największą liczbą tagów wspólnych z pozytywnie ocenionymi wpisami lub wpisami z poprawą.

**Wybór zachłanny.** Wśród dopuszczonych kandydatów wybierane jest maksimum zmodyfikowanego kryterium maksymalnej istotności krańcowej (MMR, Maximal Marginal Relevance).

**MMR(x,S) = 0,6 · s(x) − 0,4 · d(x,S) − p(x)**

Dla niewidzianej pozycji p = 0. Dla widzianej p = 0,25/j, gdzie j oznacza numer najnowszej serii zawierającej pozycję, licząc od 1 dla ostatniej serii. Przy remisie wyniku rozstrzyga wyższe dopasowanie, następnie kod rosnąco. Wynik i s porównywane są po zaokrągleniu do 12 miejsc. Po wyborze aktualizuje się pokrycie i powtarza procedurę do trzech pozycji lub wyczerpania puli.

**Stan serii.** Serwer blokuje konto i uwzględnia do 49 wcześniejszych serii młodszych niż 7 dni. Po nowym zapisie pozostaje najwyżej 50. Ponowienie zachowanego klucza zwraca wynik po odjęciu nieaktywnych i zapisanych pozycji bez uzupełniania. Siedem dni ogranicza okno odczytu. Usunięcie starych rekordów zachodzi przy nowej generacji. Uzasadnienie wskazuje dodatnią cechę i jej źródło albo brak wyraźnych preferencji. Nie wyjaśnia wszystkich składników wyniku.

Wagi i progi są heurystyczne. Przy wyłącznie niedodatnim niezerowym profilu i nieujemnych cechach katalogu nie istnieje dodatni cosinus. Wynik może więc być pusty. Rotacja nie gwarantuje trwałej unikalności. [Badanie wariantów](../walidacja-rekomendacji.md) rozdziela wpływ MMR, pozostałych reguł i rotacji.

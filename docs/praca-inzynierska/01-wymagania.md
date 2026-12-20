# 1. Cel i wymagania systemu Activity App

> Rozdział dokumentuje wersję z etapu 6. Zmiany dotyczące usuwania konta, kontaktu, zgód i schematu 20261220_16 opisano w [rozdziale 7](07-prywatnosc-i-cykl-zycia-konta.md).

**Podstawa opracowania.** W dostępnych materiałach projektu nie odnaleziono oryginalnego dokumentu APD. Cel przyjęto z opisu przekazanego przez autorkę, a wymagania i przypadki użycia odtworzono z kodu, kontraktów API i protokołów badań. Identyfikatory w tym rozdziale służą do powiązania wymagań z wynikami. Nie są numerami z APD ani cytatami z niego.

Dokumentacja opisuje kod aplikacji Flutter `cec71e3` i backendu `7d0e922`, schemat `20261209_15` oraz materiały zebrane do etapu 5. Przy rozpoczęciu dokumentowania lokalne repozytoria miały odpowiednio rewizje `f7d3294` i `4776668`. Różnice względem badanych wersji dotyczą testów i dokumentacji.

**Układ opracowania** · [Architektura](02-architektura.md) · [Model danych](03-model-danych.md) · [Funkcjonalności](04-funkcjonalnosci.md) · [Algorytmy](05-algorytmy.md) · [Testy i wyniki](06-testy-i-wyniki.md)

## 1.1. Cel i odbiorcy

Celem aplikacji jest umożliwienie użytkownikowi zapisywania codziennych aktywności, porównywania własnego samopoczucia przed ich wykonaniem i po nim oraz otrzymywania propozycji kolejnych zajęć. System łączy deklaracje zainteresowań z wcześniejszymi ocenami. Analiza pomaga użytkownikowi rozpoznać, z jakimi zajęciami współwystępowała poprawa samopoczucia. Rekomendacje ułatwiają wybór następnego zajęcia.

Grupę docelową wywnioskowano z funkcji. Są to osoby korzystające ze smartfona, zainteresowane samoobserwacją i planowaniem czasu wolnego. Użytkownik sam opisuje zdarzenia i decyduje, czy skorzystać z propozycji. Brak danych uzasadniających zawężenie grupy do określonego wieku lub populacji klinicznej. Nie badano reprezentatywności tej grupy.

## 1.2. Wymagania funkcjonalne i kryteria sprawdzenia

| ID | Zachowanie systemu | Obserwowalne kryterium | Dowód w rozdziale 6 |
|---|---|---|---|
| F1 | Rejestracja e-mail, potwierdzenie, logowanie i zarządzanie sesją | Po potwierdzeniu urządzenie uzyskuje sesję. Po jej odwołaniu stary token przestaje dawać dostęp. | Etapy 2 i 5 |
| F2 | Alternatywne logowanie Google i odzyskiwanie dostępu do konta z hasłem | Zweryfikowana tożsamość jest powiązana z właściwym kontem. Reset unieważnia sesje. | Etap 5, Google z atrapami |
| F3 | Zapis, pominięcie i zmiana preferencji | Po ponownym zalogowaniu odtwarzane są wybrane cechy lub stan ukończenia quizu. | Etapy 2, 4 i 5 |
| F4 | Wyszukiwanie aktywnych pozycji katalogu oraz wpis własny | Użytkownik znajduje nazwę, może też zarejestrować aktywność bez ID katalogowego. | Etapy 2 i 3 |
| F5 | Zapis przebiegu aktywności i ocen | Serwer przechowuje kontekst i oceny w zakresie 1–5. Brak pomiaru przed jest dozwolony. | Etapy 2 i 3 |
| F6 | Przeglądanie, poprawianie i usuwanie wpisów | Edycja zmienia wskazany rekord. Po usunięciu pozostałe wpisy są zachowane. | Etapy 2 i 5 |
| F7 | Zestawienia okresowe i obserwacje dotyczące samopoczucia | Zmianę oblicza się wyłącznie dla par. Użytkownik otrzymuje najwyżej trzy uzasadnione obserwacje. | Etapy 2 i 3 |
| F8 | Personalizacja, różnicowanie i rotacja propozycji | Zmiana sygnałów może zmienić ranking. Powtórzenie zachowanego klucza nie tworzy drugiej serii. | Etapy 2 i 4 |
| F9 | Zapisywanie pomysłów ręcznie lub z rekomendacji | Pozycja z zapisanym ID katalogowym nie wraca w nowej serii. Usunięcie pomysłu nie usuwa wpisów dziennika. | Etapy 2, 4 i 5 |

## 1.3. Wymagania niefunkcjonalne

| Właściwość | Realizacja i sposób oceny | Granica potwierdzenia |
|---|---|---|
| Poufność i separacja | Właściciel z sesji, testy dwóch kont, chroniony magazyn klienta, ograniczenia transportu | Nie potwierdzono konfiguracji publicznej infrastruktury. |
| Integralność | Walidacja Pydantic, ograniczenia relacyjne, transakcje, unikalność pomysłów na koncie | Nie każda reguła formularza jest ograniczeniem SQL. |
| Odporność na ponowienie | Zachowanie identyfikatora żądania generacji i kontrolowane ponowienie odświeżenia sesji | Nie gwarantuje jednokrotnego wykonania dowolnego POST. |
| Interpretowalność | Liczebności i uzasadnienia wzorców, wskazanie cechy rekomendacji | Opis dotyczy zależności obserwacyjnych. |
| Odtwarzalność | Migracje, wersjonowane dane katalogu, scenariusze syntetyczne, porównanie dwóch silników | Czas wykonania zależy od środowiska. Brak udokumentowanego wymogu SLA. |
| Prywatność | Ograniczony zestaw danych konta, opcjonalne teksty i pomiar przed, analiza ryzyka | Warunki dla rzeczywistych danych omówiono w [analizie prawnej](../analiza-prawna-ochrona-danych.md). |

## 1.4. Przypadki użycia

Głównym aktorem jest użytkownik. Przed zalogowaniem korzysta z mechanizmu potwierdzania adresu lub zewnętrznego dostawcy tożsamości. Pozostałe przypadki wymagają aktywnej sesji.

| Przypadek | Warunek i przebieg podstawowy | Rezultat lub wariant alternatywny |
|---|---|---|
| PU1 · pierwsze uruchomienie (F1–F3) | Użytkownik podaje dane, potwierdza adres, następnie zaznacza zainteresowania. | Aplikacja otwiera część główną. Użytkownik może pominąć quiz. Wygasła próba nie daje dostępu. |
| PU2 · zapis zdarzenia (F4–F5) | Użytkownik wybiera pozycję lub wpisuje nazwę, uzupełnia kontekst i oceny, zatwierdza. | W historii pojawia się wpis. Niepoprawny formularz wymaga korekty. |
| PU3 · korekta historii (F6) | Użytkownik wyszukuje własny wpis, zmienia ocenę lub potwierdza usunięcie. | Kolejne pobranie danych uwzględnia zmianę. Cudzy identyfikator nie daje dostępu. |
| PU4 · samoobserwacja (F7) | Użytkownik wybiera okres, przegląda grupy i rozwija uzasadnienie. | Widzi miary i dostępne obserwacje. Przy małej próbie możliwy jest wynik wstępny lub brak wzorca. |
| PU5 · wybór pomysłu (F8–F9) | Użytkownik generuje serię, zapisuje propozycję i prosi o kolejną. | Zapis pozostaje na liście, kolejne wyniki go pomijają. Pula może być pusta. |
| PU6 · powrót do aplikacji (F1, F6, F9) | Po wylogowaniu użytkownik ponownie uwierzytelnia się na tym samym koncie. | Historia i lista pozostają na serwerze. Inne konto ma własne dane. |

## 1.5. Założenia i ograniczenia

Dane są deklaratywne. Ocena przyjemności i zmiana nastroju mają odmienne znaczenie. Wpisy bez pomiaru przed dostarczają informacji o poziomie po aktywności, ale nie pozwalają wyznaczyć zmiany. Działanie funkcji serwerowych wymaga łączności z API. Nie wykazano synchronizacji w czasie rzeczywistym, działania całego systemu offline ani skuteczności terapeutycznej.

W badanej wersji nie udostępniono logowania Apple, panelu administracyjnego ani kompletnego usuwania konta. Nie przypisuje się tym funkcjom statusu obowiązkowego na podstawie samego istnienia elementów interfejsu lub tabel pomocniczych.

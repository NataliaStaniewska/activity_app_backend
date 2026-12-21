# 4. Przebieg funkcji aplikacji

> Rozdział dokumentuje wersję z etapu 6. Zmiany dotyczące usuwania konta, kontaktu, zgód i schematu 20261220_16 opisano w [rozdziale 7](07-prywatnosc-i-cykl-zycia-konta.md).

[Wymagania](01-wymagania.md) · [Model danych](03-model-danych.md) · [Algorytmy](05-algorytmy.md)

## 4.1. Rejestracja i dostęp do konta

![Rejestracja i logowanie hasłem](diagramy/03-rejestracja-logowanie.svg)

**Rysunek 3.** Dwie drogi uzyskania sesji aplikacji przy użyciu adresu e-mail i hasła. Na rysunku pokazano pojedynczą iterację oczekiwania. [Mermaid](diagramy/03-rejestracja-logowanie.mmd).

Przy rejestracji klient wysyła adres i hasło o długości 15–128 znaków (w wersji z etapu 6 było to 12–128). Zasady dotyczą też resetu i zmiany hasła. [Uzasadnienie i wyniki testów](poprawki-interfejsu.md). POST `/auth/register` zwraca 202 oraz dane próby. Sama odpowiedź nie potwierdza utworzenia konta. Dla dopuszczonej próby serwer tworzy rekord oczekujący, oblicza skrót hasła i zleca wysyłkę linku. Próba trwa do 24 godzin, a link 30 minut. Otwarcie strony przez GET nie potwierdza adresu. Właściwe potwierdzenie wymaga POST.

Aplikacja odpytuje POST `/auth/registration/session` z identyfikatorem i sekretem urządzenia. Dla oczekującej próby otrzymuje 202, po skutecznym potwierdzeniu i sprawdzeniu dowodu 200 z sesją. Dla próby wygasłej lub już odebranej może otrzymać 410. Dostępne jest ponowienie wysyłki. [Realizacja rejestracji](../../app/api/routes/account_email.py).

Istniejące konto z hasłem korzysta z POST `/auth/login`. Klient może odtworzyć sesję przez GET `/auth/me` oraz odnowić ją przez POST `/auth/refresh`. POST `/auth/logout` odwołuje bieżącą sesję, a POST `/auth/logout-all` wszystkie sesje. API obsługuje także reset i zmianę hasła oraz żądanie zmiany e-maila. Odwołanie sesji zachowuje dziennik.

Logowanie Google rozpoczyna POST `/auth/google/start`. Po autoryzacji w przeglądarce adres zwrotny `/auth/google/callback` obsługuje odpowiedź dostawcy. POST `/auth/google/finish` kończy wymianę po sprawdzeniu dowodu. Serwer szuka tożsamości według dostawcy, wystawcy i podmiotu. Zgodność e-maila z istniejącym kontem nie powoduje automatycznego połączenia. [Osobna ścieżka powiązania](../../app/api/routes/google_auth.py) wymaga potwierdzenia tożsamości.

## 4.2. Quiz i katalog

[Quiz](../../app/api/routes/interests.py) odczytuje i zastępuje preferencje przez GET i PUT `/users/me/interest-preferences`. Zestaw cech obejmuje dziesięć możliwych tagów zainteresowań oraz opcje ruchu, miejsca i towarzystwa. Backend sprawdza dopuszczalność wartości, unikalność par rodzaju i wartości oraz obecność tagów w bazie. Zapis zastępuje preferencje w zakresie obsługiwanym przez quiz. Przesłanie `features: null` oznacza pominięcie i ustawia stan ukończenia bez usuwania wyborów. Pusta lista oznacza zastąpienie wyborów pustym zbiorem.

GET `/catalog/activities` udostępnia zalogowanemu użytkownikowi aktywne pozycje. Parametr q wyszukuje fragment nazwy z pominięciem wielkości liter i znaków diakrytycznych, z dodatkowym przekształceniem ł na l. Opcjonalny parametr category ogranicza wynik do kategorii. Nierozpoznana kategoria daje 422. [Router katalogu](../../app/api/routes/catalog.py) zwraca m.in. nazwę, opis, kategorie, tagi i kontekst. Katalog jest źródłem propozycji, a wykonanie aktywności wymaga zapisania zdarzenia.

## 4.3. Dodanie aktywności i samopoczucia

![Zapis aktywności i walidacja](diagramy/04-dodawanie-aktywnosci.svg)

**Rysunek 4.** Dwie ścieżki wprowadzania danych i wspólna operacja zapisu. [Mermaid](diagramy/04-dodawanie-aktywnosci.mmd).

| Dane formularza | Reguła wejściowa API |
|---|---|
| Nazwa i czas | Nazwa 1–100 znaków, niepusta po usunięciu skrajnych odstępów. Data ze strefą czasową, nie w przyszłości, normalizowana do UTC. |
| Klasyfikacja | Co najmniej jedna kategoria i emocja. Wartości słownikowe po normalizacji nie mogą się powtarzać. ID katalogowe i tagi są opcjonalne. |
| Kontekst | Miejsce indoor, outdoor lub mixed. Towarzystwo alone lub withOthers. |
| Oceny | Przyjemność i samopoczucie po są obowiązkowe, samopoczucie przed jest opcjonalne. Każda ocena ma zakres 1–5. |
| Tekst | Pola likes i dislikes do 200 znaków każde, notes do 300 znaków. |

Po sprawdzeniu [schematu](../../app/schemas/activity.py) serwer kontroluje wskazane tagi i aktywność ewentualnej pozycji katalogowej. POST `/activities` zapisuje wpis wraz z właścicielem. Sukces daje 201 i obiekt wpisu. W przepływie zweryfikowanym na iOS aplikacja przechodzi następnie do historii.

## 4.4. Historia

GET `/activities` zwraca wpisy konta od najnowszego, a przy tej samej dacie najpierw rekord z większym ID. Flutter wyszukuje lokalnie po nazwie i etykietach kategorii. Filtry poprawy, pogorszenia i braku zmiany wymagają pełnej pary pomiarów. Brak wartości przed nie oznacza zerowej zmiany.

[Operacje na wpisie](../../app/api/routes/activities.py) wykorzystują GET, PUT i DELETE pod `/activities/{activity_id}`. PUT wymaga pól obowiązkowych schematu utworzenia, a pominięte pola opcjonalne nie są automatycznie nadpisywane. Przekazanie listy tagów zastępuje aktualne powiązania. Usunięcie własnego wpisu zwraca 204. Aktualizacja lokalnej listy po operacji nie pobiera automatycznie zmian wprowadzonych równolegle z innego urządzenia.

## 4.5. Statystyki i obserwacje

Ekran umożliwia wybór całej historii, ostatnich 7 lub 30 dni kalendarzowych z dniem bieżącym. Flutter wyznacza granice od lokalnej północy do początku jutra. GET `/statistics` przyjmuje obie granice start i end lub żadną. Nieprawidłowy przedział daje 422. Użytkownik może porównać aktywności, kategorie, miejsca i towarzystwo. Szczegóły grupy zawierają m.in. liczebności, poziom ocen i medianę zmian.

Serwer zwraca także listę wzorców z opisem, uzasadnieniem i oznaczeniem wstępności. Pusta lista nie wyklucza dostępności statystyk opisowych. [Schemat odpowiedzi](../../app/schemas/analytics.py) rozróżnia liczebność wszystkich wpisów i liczbę pełnych pomiarów.

## 4.6. Rekomendacje i lista „Na później”

POST `/recommendations/generate` zwraca od zera do trzech propozycji z identyfikatorem katalogowym, nazwą, kategorią i powodem wyboru. Nagłówek Idempotency-Key rozróżnia ponowienie od nowego żądania. Informacja reusedPrevious dotyczy obecności wcześniej pokazanej pozycji. Nie jest potwierdzeniem ponowienia HTTP. Przy braku dodatniego dopasowania dla niezerowego profilu ekran może poinformować o braku rekomendacji.

GET i POST `/saved-activities` obsługują listę oraz zapis. [Router pomysłów](../../app/api/routes/saved_activities.py) rozpoznaje powtórzenie osobno dla każdego konta po ID katalogowym albo po znormalizowanej nazwie ręcznej (NFC i casefold). Nowa pozycja daje 201, istniejąca 200. Przy ID serwer pobiera nazwę z aktywnego katalogu. Zapis ręczny bez ID nie wyklucza automatycznie tak samo nazwanej propozycji katalogowej. DELETE `/saved-activities/{idea_id}` usuwa wyłącznie powiązany pomysł.

## 4.7. Granice interfejsu

W ustawieniach pozycja usunięcia konta jest nieaktywna. Polityka prywatności i regulamin mają widoki zastępcze, a przycisk wysłania formularza kontaktowego jest wyłączony. Nie zaliczono tych operacji do ukończonych przypadków użycia.

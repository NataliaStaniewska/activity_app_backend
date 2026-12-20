# 3. Model danych

> Rozdział dokumentuje wersję z etapu 6. Zmiany dotyczące usuwania konta, kontaktu, zgód i schematu 20261220_16 opisano w [rozdziale 7](07-prywatnosc-i-cykl-zycia-konta.md).

[Architektura](02-architektura.md) · [ERD w Mermaid](diagramy/02-erd.mmd) · [Pełny rozmiar SVG](diagramy/02-erd.svg)

![Diagram kluczy i relacji aplikacji](diagramy/02-erd.svg)

**Rysunek 2.** Model kluczy wygenerowany z metadanych SQLAlchemy dla PostgreSQL. Diagram pokazuje 22 tabele aplikacyjne i 26 ograniczeń kluczy obcych. Pominięto kolumny nieuczestniczące w PK ani FK oraz techniczną tabelę wersji Alembic. Dla czytelności wydruku zaleca się umieszczenie pełnego SVG w załączniku.

## 3.1. Zakres i notacja

Podstawę stanowią [modele ORM](../../app/models/) i [łańcuch migracji](../../alembic/versions/). Rewizję schematu odniesiono do wyniku etapu 1. W etapie dokumentowania nie odczytywano działającej bazy. Ewentualnych ręcznych zmian w konkretnej instalacji nie da się wykryć na podstawie samych definicji.

PK oznacza klucz główny, FK klucz obcy, a NULL przy polu klucza dopuszcza brak wartości. Linia ciągła oznacza identyfikację rekordu podrzędnego przez klucz rodzica, przerywana oznacza relację nieidentyfikującą. Kółko oznacza dolną granicę zero, kreska jeden, rozgałęzienie wiele. Podpisy krawędzi podają kolumny podrzędne. W tabelach poniżej nawiasy grupują klucz złożony, znak ? oznacza opcjonalność. Jeśli nie zaznaczono inaczej, celem FK jest kolumna id.

## 3.2. Konta, tożsamości i sesje

| Tabela | PK | FK i znaczenie |
|---|---|---|
| users | id (UUID) | Unikalny e-mail, czas utworzenia i weryfikacji, stan active lub disabled, flaga wprowadzenia do quizu. |
| password_credentials | user_id | user_id → users. Konto ma zero lub jeden rekord skrótu hasła i datę aktualizacji. |
| external_identities | id | user_id → users. Unikalne kombinacje (provider, issuer, subject) oraz (user_id, provider). |
| pending_registrations | id | verified_user_id? → users. E-mail, skrót hasła, stan, ważność, dowód urządzenia i czas odebrania sesji. |
| account_challenges | id | user_id? → users, registration_id? → pending_registrations. Dodatkowo dwa złożone FK opisane poniżej. Cel, skróty dowodów, stan użycia i termin. |
| auth_sessions | token_digest | user_id → users. Wcześniejszy model sesji z terminem ważności. |
| device_sessions | id | user_id → users. Sesja urządzenia z datami utworzenia, odświeżenia i odwołania. |
| access_tokens | token_digest | session_id → device_sessions. Termin ważności dostępu. |
| refresh_tokens | token_digest | session_id → device_sessions. Numer generacji, następca i stan odzyskiwania odpowiedzi. Samoodwołanie opisano poniżej. |
| apple_revocation_jobs | id | Bez FK. Pomocnicza struktura kolejki odwołań. Jej obecność nie oznacza dostępnego logowania Apple. |

W account_challenges para (session_id, user_id) wskazuje na device_sessions(id, user_id), a (legacy_session_digest, user_id) na auth_sessions(token_digest, user_id). Złożone odniesienia wiążą wskazaną sesję z kontem. Ich zastosowanie zależy od celu wyzwania.

W refresh_tokens para (session_id, successor_generation) wskazuje na unikalną parę (session_id, generation) tej samej tabeli. Numer następcy, jeśli występuje, musi być większy o jeden i dotyczyć zużytego tokenu. Częściowy indeks unikalny na session_id dla used_at IS NULL dopuszcza najwyżej jeden niewykorzystany token na sesję. [Definicje ograniczeń](../../app/models/account_auth.py).

## 3.3. Katalog i preferencje

| Tabela | PK | FK i znaczenie |
|---|---|---|
| catalog_activity_groups | id | Słownik rodzin podobnych aktywności, kod i nazwa. |
| catalog_activities | id | group_id? → catalog_activity_groups. Kod, nazwa, opcjonalny opis i czas, flaga aktywności. |
| catalog_activity_features | (catalog_activity_id, kind, value) | catalog_activity_id → catalog_activities. Kategoria, miejsce lub towarzystwo. |
| tags | id | Słownik kodów i etykiet. |
| catalog_activity_tags | (catalog_activity_id, tag_id) | catalog_activity_id → catalog_activities, tag_id → tags. Relacja wiele do wielu. |
| user_tag_preferences | (user_id, tag_id) | user_id → users, tag_id → tags. Wybrane tagi użytkownika. |
| user_feature_preferences | (user_id, kind, value) | user_id → users. Zapis pozostałych cech użytkownika. |

Kategoria nie jest samodzielną tabelą. W katalogu jest wartością cechy, a w dzienniku elementem listy JSON. Dozwolone identyfikatory i aliasy określa [słownik aplikacji](../../app/activity_vocabulary.py). Tagi są niezależnymi encjami. Grupa katalogowa służy do rozpoznawania wariantów pokrewnych zajęć i nie zastępuje kategorii.

## 3.4. Dziennik, lista i serie

| Tabela | PK | FK i znaczenie |
|---|---|---|
| activities | id | user_id? → users, catalog_activity_id? → catalog_activities. Zdarzenie opisane nazwą, czasem, kategoriami, miejscem, towarzystwem, ocenami, emocjami i opcjonalnym tekstem. |
| activity_tags | (activity_id, tag_id) | activity_id → activities, tag_id → tags. Tagi przypisane bezpośrednio do zdarzenia. |
| saved_activities | id | user_id → users, catalog_activity_id? → catalog_activities. Nazwa, kategoria, flaga źródła i klucz ręcznego zapisu. |
| recommendation_batches | (user_id, request_id) | user_id → users. Czas, odpowiedź JSON i flaga wykorzystania znanej pozycji. |
| demo_import_runs | import_key | Bez FK. Znacznik wykonanego importu demonstracyjnego i czas. |

[Ostatnia migracja](../../alembic/versions/20261209_15_recommendation_batches.py) prowadzi od `20261209_14` do `20261209_15`. Tworzy recommendation_batches z dwoma UUID w PK, znacznikiem created_at ze strefą czasową, recommendations typu JSON i reused_previous typu boolean. Wszystkie pola są wymagane. Indeks ix_recommendation_batches_user_created obejmuje (user_id, created_at). Pozwala szukać ostatnich serii właściciela. Ten sam request_id wolno użyć na dwóch kontach. ID katalogowe wewnątrz JSON nie jest kluczem obcym. Przy ponowieniu API sprawdza aktualny katalog i listę zapisów. Migracja odwrotna usuwa tabelę wraz z historią.

## 3.5. Integralność i separacja

1. [Ograniczenie własności](../../alembic/versions/20261121_05_isolate_activities.py) dopuszcza aktywny wpis z właścicielem albo archiwalny bez właściciela. Opcjonalność FK w ERD wynika z obsługi archiwum. Zwykły zapis przez API zawsze otrzymuje ID z sesji.
2. Pobranie, zmiana i usuwanie wpisu wymagają zgodności ID obiektu i właściciela. Dla nieistniejącego lub cudzego wpisu API zwraca 404. Preferencje, statystyki, serie i pomysły także korzystają z tożsamości sesji. Mechanizm działa w warstwie aplikacji. Sam FK nie autoryzuje odczytu.
3. [Model wpisu](../../app/models/activity.py) wymusza zakres 1–5 dla przyjemności i nastroju po oraz dla dostępnego nastroju przed. Walidacja nazw, znaczników czasu i list zależy także od API. Powiązanie wpisu z katalogiem może zniknąć bez usunięcia nazwy historycznej.
4. W większości powiązań usunięcie rodzica powoduje usunięcie rekordów zależnych dzięki ON DELETE CASCADE. SET NULL dotyczy grupy pozycji katalogowej, odniesienia do katalogu we wpisie i zapisanym pomyśle oraz verified_user_id w rejestracji. FK activities.user_id i samoodwołanie refresh_tokens nie deklarują kaskady. Samo usunięcie users może zostać zablokowane przez dziennik. Szczegóły opisano w [analizie retencji](../analiza-prawna-ochrona-danych.md).

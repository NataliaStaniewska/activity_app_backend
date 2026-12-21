# Obrona · uruchomienie demonstracji na iOS

Wersja demonstracyjna działa w trybie debug na Macu. Korzysta wyłącznie z syntetycznego konta, jednorazowego serwera FastAPI, osobnego Mailpita i bazy PostgreSQL w pamięci. **Nie uruchamiaj do prezentacji głównego Compose ani serwera z lokalnym .env.** Nie używaj prawdziwych danych ani Google. Nie pokazuj terminala z hasłem, skrzynki ani logów podczas udostępniania ekranu.

## Przygotowanie

Wymagane są sąsiadujące repozytoria activity_app_backend i activity_app, środowisko .venv z requirements.txt, działający Docker Desktop z lokalnymi obrazami postgres:16 i axllent/mailpit:latest, Flutter z zależnościami w pamięci podręcznej, Xcode oraz symulator iPhone 17 Pro z iOS 26.2. Sprawdź dostępność środowiska przed obroną, zapewnij zasilanie i nie usypiaj Maca. Na czas prezentacji udostępniaj tylko okno symulatora.

Z katalogu activity_app_backend sprawdź wersje i wykonaj próbę przygotowania danych.

```bash
git log -1 --oneline
git -C ../activity_app log -1 --oneline
bash docs/praca-inzynierska/demo-ios.sh --check
```

[Skrypt](demo-ios.sh) pobiera wyłącznie ostatnie lokalne commity. Tworzy prywatny katalog roboczy, losuje poświadczenia, używa dynamicznych portów 127.0.0.1, sprawdza adres PostgreSQL, wykonuje migracje na nowej bazie activity_defense i importuje katalog. Następnie tworzy konto przez API, potwierdza je przez lokalną pocztę i zapisuje sześć aktywności. Sukces próby wymaga 168 aktywności katalogowych, sześciu wpisów, średniej zmiany +2, uzasadnienia 6/6 i dostępności zależności Fluttera. Próba kończy pracę usług przed otwarciem symulatora.

## Prezentacja

```bash
bash docs/praca-inzynierska/demo-ios.sh
```

To nowe uruchomienie z nowym hasłem. Zaczekaj na kompilację i ekran powitalny. Użyj danych jednorazowych wydrukowanych przez skrypt. W sprawdzanym Xcode 27.1 skrypt otwiera okno urządzenia w DeviceHub dopiero po uruchomieniu symulatora. Jeśli okno jest zasłonięte, wybierz uruchomione urządzenie Activity Obrona w DeviceHub. Przy braku urządzenia sprawdź dostępność wskazanego modelu i runtime w Xcode. Wariant dla starszego Simulator.app pozostaje nieprzetestowany. Zobacz [narzędzia Apple](https://developer.apple.com/documentation/xcode/interacting-with-devices-using-the-command-line) oraz [opis kolejności otwarcia DeviceHub](https://github.com/react-native-community/cli/issues/2866). Nie zastępuj adresu API serwerem głównym. Przy błędzie zależności przygotuj cache Fluttera przed pokazem.

| Czas | Działanie | Co wykazać |
|---|---|---|
| 0–1 min | Otwórz informację o prywatności, wróć i zaloguj się na konto demonstracyjne. | Jeden dokument dostępny przed przekazaniem danych. Zaznacz, że to projekt do testów. |
| 1–2 min | W quizie zaznacz Przyroda, Sport i ruch, Na świeżym powietrzu oraz Samodzielnie. W razie pominięcia otwórz Moje zainteresowania w ustawieniach. | Deklaracje stanowią jeden z sygnałów personalizacji. |
| 2–3 min | Dodaj „Spacer parkowymi alejkami” z katalogu, na zewnątrz, samodzielnie, nastrój 2 → 4, przyjemność 5, emocja Radość. W historii zmień wynik na 5, potem usuń tylko dodany spacer. | Zapis, edycja i usunięcie konkretnego wpisu. Sześć przygotowanych pomiarów pozostaje. |
| 3–4 min | Otwórz Statystyki i „Dlaczego tak sądzimy?”. | Dwa rodzaje aktywności, sześć pomiarów 2 → 4, średnia i mediana zmiany +2. Zależność opisowa bez wniosku przyczynowego. |
| 4–5 min | W „Dla Ciebie” wygeneruj dwie serie, zapisz propozycję, wygeneruj następną i sprawdź „Lista”. | Profil, zróżnicowanie i wykluczenie zapisanego pomysłu. Nie zakładaj stałej kolejności nazw. |
| 5–6 min | Wyloguj się i zaloguj ponownie. Pokaż zachowane wpisy i listę. Opcjonalnie na końcu usuń konto z potwierdzeniem hasła. | Trwałość danych w trakcie działania środowiska i zakończenie sesji po usunięciu. |

Jeżeli chcesz pokazać samą rejestrację, utwórz osobne konto z adresem w domenie example.com. Otwórz wypisany lokalny adres Mailpita, skorzystaj z linku i potwierdź adres. Konto będzie puste. Do pokazu analizy wróć do konta demonstracyjnego.

## Zakończenie

Naciśnij q w terminalu Fluttera. Skrypt zatrzyma własny serwer, wyłączy utworzony symulator i zatrzyma dwa jednorazowe kontenery. Dane bazy znikną razem z pamięcią kontenera. Powtórzenie polecenia przygotuje nową sesję. Prywatne katalogi /private/tmp/activity-defense.* i wyłączone urządzenia w Xcode mogą pozostać. Po wymuszonym przerwaniu sprawdź usługi i identyfikatory przed ręcznym zatrzymaniem wyłącznie własnych procesów. Nie używaj zbiorczego czyszczenia Dockera.

# Logowanie Google w Activity App

Aplikacja otwiera autoryzację Google w systemowej sesji przeglądarkowej.
FastAPI implementuje przepływ Google OAuth Authorization Code z OIDC
i PKCE S256. Google wraca na zarejestrowany adres HTTPS backendu.
Backend przekazuje aplikacji drugi, jednorazowy dowód przez schemat
`com.natalia.myactivityapp2026.oauth://google`. Do wymiany kodu potrzebne
są zarówno ten dowód, jak i sekret wydany Flutterowi na początku próby.
Przekazanie komuś samego linku do Google lub przechwycenie adresu powrotu
aplikacji nie wystarcza do otrzymania sesji Activity App.

Backend weryfikuje podpis ID tokenu na podstawie kluczy Google oraz
wystawcę, odbiorcę, termin ważności i nonce. Konto rozpoznaje po
`provider`, `issuer` i `sub`. Zapamiętuje własne sesje i powiązanie
tożsamości. Kod Google jest zaszyfrowany na czas próby i usuwany po jej
zużyciu. Access tokeny i refresh tokeny Google nie są zapisywane.
Google otrzymuje żądanie zakresów `openid email`, bez danych z dziennika.

Przy pierwszym logowaniu wolny, zweryfikowany adres Gmail lub Workspace
pozwala automatycznie utworzyć konto. Adres zajęty lub adres spoza tych
domen wymaga zalogowania się do istniejącego konta Activity App albo
rejestracji e-mailem, a następnie użycia opcji **Podłącz Google**.
Podłączenie wymaga aktualnego hasła Activity App i aktywnej sesji
urządzenia. Nie zmienia adresu kontaktowego konta.

## Google Cloud Console

1. Utwórz projekt w Google Cloud Console albo wybierz osobny projekt do
   testów Activity App. Otwórz **Google Auth Platform**.
2. W **Branding** podaj nazwę aplikacji, e-mail wsparcia i dane kontaktowe.
   Dodaj kontrolowaną domenę, jeżeli konsola tego wymaga dla konfiguracji.
3. W **Audience** wybierz **External** dla testów z prywatnymi kontami
   Google. Pozostaw aplikację w trybie **Testing** i dodaj używane konta
   w **Test users**, jeśli ta sekcja jest dostępna dla konfiguracji.
4. W **Data Access** ogranicz zakresy do `openid` i dostępu do adresu
   e-mail (`userinfo.email` w konsoli).
5. W **Clients** utwórz jeden identyfikator OAuth typu **Web application**.
   W **Authorized redirect URIs** wpisz dokładny adres HTTPS backendu
   z końcówką `/auth/google/callback`. Zachowaj zgodność domeny, portu
   i ścieżki. Ten przepływ nie wymaga JavaScript origins.

Zarejestrowany adres zwrotny ma nazwę hosta zgodną z regułami Google
i musi być dostępny z przeglądarki telefonu z zaufanym certyfikatem.
Prywatny adres IP obecnego lokalnego proxy nie jest poprawnym adresem
zwrotnym Google. Można skierować kontrolowaną domenę HTTPS do tej samej
izolowanej instancji FastAPI i udostępnić pod tą domeną wyłącznie ścieżkę
callbacku. Pozostałe żądania aplikacji mogą nadal korzystać z lokalnego
proxy. Nie zapisuj parametrów zapytania callbacku w logach proxy i
serwera. Zawierają krótkotrwałe poświadczenia.

[Konfiguracja ekranu zgody](https://developers.google.com/workspace/guides/configure-oauth-consent) ·
[OAuth dla aplikacji serwerowych i reguły adresu zwrotnego](https://developers.google.com/identity/protocols/oauth2/web-server)

## Dane do uzupełnienia

| Zmienna FastAPI | Wartość |
|---|---|
| `GOOGLE_OAUTH_CLIENT_ID` | Jawny identyfikator klienta Web z konsoli. |
| `GOOGLE_OAUTH_REDIRECT_URI` | Jawny, dokładny adres HTTPS dodany do klienta Web. |
| `GOOGLE_OAUTH_CLIENT_SECRET` | Sekret klienta Web. Ustaw wyłącznie w środowisku backendu lub magazynie sekretów. |
| `AUTH_RECOVERY_KEY_FILE` lub `AUTH_RECOVERY_KEY` | Istniejący klucz Fernet sesji Activity App używany do zaszyfrowania kodu do czasu powrotu aplikacji. Zachowaj ten sam klucz po restarcie i poza repozytorium. |

Jeżeli konfiguracja Google jest pusta, operacja startu zwróci `503`.
Nie umieszczaj sekretu ani klucza Fernet w `--dart-define`, plikach
platformowych Fluttera ani w Git. Do uruchomienia lokalnego wystarczą
zmienne procesu lub ignorowany plik `.env`. Na izolowanej bazie ustaw
`DATABASE_URL`, wykonaj `python -m alembic upgrade head` do
`20261209_14` i uruchom ponownie FastAPI. W testowym układzie z proxy:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

## iOS i Android

- **iOS** używa Bundle ID `com.natalia.myactivityapp2026`. Pakiet
  `flutter_web_auth_2` używa systemowej sesji uwierzytelniania.
- **Android** używa application ID `com.example.activity_app`.
  Manifest rejestruje aktywność odbierającą schemat powrotu Activity App.
  Pakiet otwiera logowanie w systemowej przeglądarce.
- W tym przepływie obie platformy korzystają z jednego klienta Google
  typu Web. Nie trzeba tworzyć klientów OAuth typu iOS lub Android,
  dodawać odwróconego Google Client ID ani odcisku SHA-1.

[Obsługa systemowej przeglądarki w Flutterze](https://pub.dev/packages/flutter_web_auth_2)

## Test na fizycznym iPhonie

1. Skonfiguruj domenę HTTPS callbacku i wartości serwera z tabeli.
   Upewnij się, że callback trafia do dokładnie tej samej instancji
   i bazy testowej, z której korzystają żądania aplikacji.
2. W katalogu Fluttera wykonaj `flutter pub get`, sprawdź identyfikator
   urządzenia przez `flutter devices` i zbuduj aplikację ponownie.
   Flutter otrzymuje adres API, np. dotychczasowe lokalne proxy
   `https://192.168.100.71:8443`, o ile nadal odpowiada z zaufanym
   certyfikatem. Adres API nie musi być adresem callbacku Google.
3. Na ekranie logowania wybierz **Kontynuuj z Google**. Dokończ zgodę
   w oknie systemowym. Nowe konto powinno otworzyć quiz, a ponowne
   logowanie tym samym kontem zachować właściciela historii.
4. Sprawdź konflikt na koncie zarejestrowanym wcześniej przez e-mail.
   Następnie zaloguj się hasłem, otwórz zarządzanie kontem i wybierz
   **Podłącz Google**. Po ponownym potwierdzeniu hasła i zgodzie
   Google wyloguj się i sprawdź logowanie podłączoną metodą.
5. Sprawdź anulowanie okna. Próba logowania trwa maksymalnie pięć minut.
   Po zamknięciu aplikacji w trakcie autoryzacji rozpocznij nową próbę.

Testy automatyczne używają lokalnych kluczy RSA i atrap transportu
dostawcy. Nie wymagają projektu OAuth ani rzeczywistego konta Google.

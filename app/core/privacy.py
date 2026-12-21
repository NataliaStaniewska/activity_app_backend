"""Validated, immutable startup configuration and public document templates."""
from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy.engine import make_url


DEMO_DATABASES = {"activity_defense", "stage2_e2e", "synthetic"}


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1, frozen=True)

    approved: Literal[True]
    version: str = Field(max_length=46, pattern=r"^[a-zA-Z0-9._-]+$")
    published: date = Field(strict=True)

    @field_validator("approved", mode="before")
    @classmethod
    def explicit_approval(cls, v):
        if v is not True:
            raise ValueError("Approval required")
        return v

    @field_validator("version")
    @classmethod
    def release_version(cls, v):
        if re.match(r"^(projekt|draft|placeholder)(?:[-._]|$)", v, re.I):
            raise ValueError("Draft version")
        return v

    @field_validator("published", mode="before")
    @classmethod
    def iso_date(cls, v):
        if not isinstance(v, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
            raise ValueError("Expected YYYY-MM-DD")
        return date.fromisoformat(v)

    @field_validator("published")
    @classmethod
    def effective_date(cls, v):
        if v > date.today():
            raise ValueError("Document not effective yet")
        return v

    @field_validator("*", mode="before")
    @classmethod
    def reject_drafts(cls, v):
        if isinstance(v, str):
            text = v.strip().casefold()
            if (not text or not any(c.isalnum() for c in text)
                    or text in {"przykład", "przykładowy", "uzupełnij", "do ustalenia",
                                "test", "brak", "n/a", "x", "xxx", "tbd", "projekt", "draft",
                                "null", "none", "sample", "example", "do wpisania"}
                    or re.search(r"\[|\]|[{}<>]|do uzupełnienia|do zatwierdzenia|placeholder|\btodo\b|lorem ipsum", text)):
                raise ValueError("Unfinished document")
        return v


class Terms(Document):
    provider: str
    address: str
    eligibility: str
    requirements: str
    contract: str
    fees: str
    termination: str
    complaints: str
    changes: str


class Policy(Document):
    controller: str
    controller_address: str
    contact: EmailStr
    dpo: str
    account_basis: str
    security_basis: str
    correspondence_basis: str
    recipients: str
    transfers: str
    retention: str
    consent_evidence: str
    withdrawal: Literal["erase"]
    health_basis: Literal["explicit_consent"]
    terms: Terms

    @field_validator("contact")
    @classmethod
    def usable_contact(cls, v):
        domain = v.rsplit("@", 1)[1].lower()
        if (any(c in v for c in "?#&,;") or
                any(domain == d or domain.endswith("." + d)
                    for d in ("example.com", "example.net", "example.org", "example"))):
            raise ValueError("A service mailbox is required")
        return v


def _version(label, content):
    data = json.dumps(content, ensure_ascii=False, sort_keys=True).encode()
    return label + "-" + sha256(data).hexdigest()[:16]


@lru_cache(maxsize=1)
def policy() -> Policy | None:
    env = os.getenv("APP_ENV")
    mode = os.getenv("PRIVACY_MODE")
    path = os.getenv("PRIVACY_CONFIG")
    if (env, mode) == ("demo", "synthetic") and path is None:
        db = make_url(os.environ["DATABASE_URL"])
        if (db.get_backend_name() == "sqlite" and db.database == ":memory:") or (
            db.get_backend_name() == "postgresql" and db.host == "127.0.0.1"
            and not db.query and db.database in DEMO_DATABASES
        ):
            return None
        raise RuntimeError("Demo requires an isolated local demo database")
    if (env, mode) != ("user", "approved") or not path:
        raise RuntimeError("Invalid privacy deployment mode")
    try:
        p = Policy.model_validate_json(Path(path).read_bytes())
    except (OSError, ValueError):
        raise RuntimeError("Incomplete approved privacy configuration") from None
    db = make_url(os.environ["DATABASE_URL"])
    if (db.get_backend_name() != "postgresql" or not db.database
            or db.database in DEMO_DATABASES or "dbname" in db.query):
        raise RuntimeError("User deployment requires a separate PostgreSQL database")
    content = notice(p)
    terms = content.pop("terms")
    return p.model_copy(update={
        "version": _version(p.version, content),
        "terms": p.terms.model_copy(update={"version": _version(p.terms.version, terms)}),
    })


def terms_document(p: Policy | None):
    t = p.terms if p else None

    def value(key):
        return getattr(t, key) if t else f"[terms.{key} — do uzupełnienia i zatwierdzenia]"

    contact = str(p.contact) if p else "[contact — adres usługodawcy i administratora]"
    return {
        "approved": t is not None,
        "version": t.version if t else "projekt-1",
        "published": str(t.published) if t else "2026-12-21",
        "sections": {
            "Usługodawca": f"{value('provider')}. Adres — {value('address')}. Kontakt — {contact}.",
            "Zakres usługi": "Activity App umożliwia prowadzenie dziennika aktywności i samopoczucia, "
                "przeglądanie historii, statystyk i obserwacji, wybór zainteresowań, przeglądanie "
                "katalogu, otrzymywanie propozycji i zapisywanie pomysłów. Sugestie nie są poradą "
                "medyczną. Decyzję o aktywności podejmujesz samodzielnie.",
            "Warunki korzystania": f"Dla kogo — {value('eligibility')}. Potrzebujesz urządzenia "
                "z aplikacją, połączenia z internetem i dostępu do poczty. "
                f"Wymagania urządzenia i oprogramowania — {value('requirements')}.",
            "Konto i umowa": "Załóż konto przez e-mail i potwierdź adres albo skorzystaj z Google, "
                "jeśli ta metoda jest dostępna. Przed rejestracją możesz bezpłatnie skopiować "
                "regulamin i zapisać go we własnym pliku. "
                f"Zawarcie i czas trwania umowy — {value('contract')}. Opłaty — {value('fees')}.",
            "Zgody i dostęp": "W wersji użytkowej dziennik i statystyki wymagają odrębnej zgody. "
                "Propozycje wymagają też zgody na personalizację. Skutki odmowy i wycofania "
                "opisuje informacja o prywatności. Odczyt regulaminu nie rejestruje zgody.",
            "Bezpieczne korzystanie": "Nie dostarczaj treści bezprawnych, nie naruszaj praw innych "
                "osób ani nie zakłócaj usługi. Nie udostępniaj danych logowania. Uważaj na fałszywe "
                "linki i dostęp osób trzecich do telefonu. Aplikacja przechowuje na urządzeniu "
                "dane sesji, aby utrzymać logowanie. Przy podejrzeniu przejęcia konta wyloguj "
                "wszystkie urządzenia i skontaktuj się z usługodawcą.",
            "Zakończenie korzystania": "Wylogowanie nie kasuje konta. W ustawieniach możesz trwale "
                "usunąć konto po potwierdzeniu tożsamości. Utracisz dostęp do wpisów i pomysłów. "
                f"Warunki rozwiązania umowy przez obie strony — {value('termination')}.",
            "Reklamacje": f"Napisz na {contact}. Opisz problem i podaj sposób odpowiedzi. "
                "Nie przesyłaj hasła, tokenów ani prywatnych wpisów. "
                f"Tryb, termin i sposób odpowiedzi — {value('complaints')}.",
            "Zmiany regulaminu": value("changes"),
        },
    }


PURPOSES = {
    "journal": "Wyrażam wyraźną zgodę na przetwarzanie danych mogących ujawniać moje zdrowie "
               "w celu prowadzenia dziennika i obliczania statystyk oraz wzorców samopoczucia.",
    "recommendations": "Wyrażam wyraźną zgodę na wykorzystanie mojej historii i zmian "
                       "samopoczucia mogących ujawniać zdrowie do personalizowania propozycji.",
}


def notice(p: Policy | None):
    def value(key):
        return str(getattr(p, key)) if p else f"[{key} — do uzupełnienia i zatwierdzenia]"

    return {
        "approved": p is not None,
        "version": p.version if p else "projekt-2",
        "published": str(p.published) if p else "2026-12-21",
        "terms": terms_document(p),
        "contact": str(p.contact) if p else os.getenv("SUPPORT_EMAIL", "").strip(),
        "purposes": PURPOSES if p else {},
        "sections": {
            "Kto odpowiada za dane": f"Administrator — {value('controller')}. Adres — {value('controller_address')}. Kontakt — {value('contact')}. "
                                    f"Inspektor ochrony danych — {value('dpo')}.",
            "Konto i bezpieczeństwo": "Do utworzenia konta potrzebny jest e-mail i hasło albo "
                "tożsamość Google. Bez nich nie uruchomisz konta. Z Google otrzymujemy dane tożsamości "
                "i adres e-mail. Przechowujemy identyfikatory, stan konta, skrót hasła przy rejestracji "
                "hasłem i dane sesji. Obsługa konta, quizu i zapisanych pomysłów — "
                f"{value('account_basis')}. Ochrona dostępu, w tym ograniczanie prób na podstawie "
                f"adresu IP — {value('security_basis')}.",
            "Kontakt i wnioski": "Przetwarzamy adres i treść wiadomości, aby odpowiedzieć na "
                "pytania, reklamacje i wnioski dotyczące praw. Bez danych kontaktowych nie możemy "
                f"odpowiedzieć. Podstawy — {value('correspondence_basis')}.",
            "Dziennik": "Przy wpisie podajesz nazwę, datę, kategorie, miejsce, towarzystwo, emocje, "
                "przyjemność i nastrój po aktywności. Bez nich nie zapiszesz wpisu. Pomiar przed, "
                "tagi i notatki są opcjonalne. Unikaj danych innych osób. Porównujemy pomiary "
                "przed i po oraz średnie grup, aby pokazać powtarzalne obserwacje.",
            "Personalizacja": "Quiz można pominąć. Przy generowaniu propozycji automatycznie oceniamy "
                "preferencje z quizu, ocen i zmian nastroju. Porównujemy podobieństwo cech i różnicujemy "
                "wyniki z uwzględnieniem wcześniejszych serii i zapisów. Tekstu notatek nie używamy "
                "do rankingu. Samodzielnie wybierasz aktywności. Sugestie nie są diagnozą "
                "i nie wywołują skutków prawnych. Dopasowanie kolejnych zestawów może się zmieniać.",
            "Twoja decyzja": ("Wariant zatwierdzony" if p else "Proponowany wariant, zgody nieaktywne") +
                " — dla dziennika ze statystykami i osobno dla rekomendacji przewidziano art. 6 ust. 1 "
                "lit. a oraz art. 9 ust. 2 lit. a RODO w zakresie danych o zdrowiu. Bez pierwszej zgody "
                "nie skorzystasz z dziennika, statystyk ani rekomendacji. Bez drugiej nadal możesz "
                "prowadzić dziennik. Odmowa nie wyłącza konta, quizu ani listy pomysłów. "
                "W ustawieniach możesz wycofać zgodę bez wpływu na zgodność wcześniejszego przetwarzania. "
                "Wycofanie pierwszej usuwa wpisy i serie oraz wyłącza obie zgody. Wycofanie drugiej "
                "usuwa serie. Pomysły zapisane oddzielnie pozostają. Zgody nie obejmują marketingu, "
                "odrębnych badań ani udostępniania danych innym podmiotom do ich własnych celów.",
            "Kto może otrzymać dane": "Zależnie od konfiguracji pocztę konta obsługuje lokalny Mailpit "
                "lub Resend (adres i wiadomość z linkiem). Przy wyborze Google dostawca obsługuje "
                "logowanie. Nie wysyłamy im treści dziennika w tych procesach. "
                f"Odbiorcy — {value('recipients')}. Transfery poza EOG i dostęp do informacji "
                f"o zabezpieczeniach — {value('transfers')}.",
            "Przechowywanie": "W ustawieniach możesz trwale usunąć konto wraz z wpisami, "
                "preferencjami, pomysłami, seriami i sesjami z bazy aplikacji. Nie usuwa to konta Google. "
                f"Okresy lub kryteria, w tym dla kopii i poczty — {value('retention')}. "
                f"Podstawa i retencja dowodów decyzji — {value('consent_evidence')}.",
            "Jak skorzystać z praw": "Napisz na adres kontaktowy w sprawie dostępu i kopii, "
                "sprostowania, usunięcia, ograniczenia, przeniesienia lub sprzeciwu, gdy mają zastosowanie. "
                "Nie przesyłaj hasła ani notatek. Odpowiadamy zasadniczo w ciągu miesiąca. "
                "Możesz złożyć skargę do Prezesa Urzędu Ochrony Danych Osobowych (uodo.gov.pl). "
                "Otwarcie tej informacji nie stanowi zgody. Możesz wycofać zgodę w dowolnej chwili. "
                "Jeżeli podstawą jest uzasadniony interes, możesz wnieść sprzeciw ze względu na "
                "swoją szczególną sytuację.",
        },
    }

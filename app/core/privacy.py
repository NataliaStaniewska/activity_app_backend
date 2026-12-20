"""One public notice. Only a complete, explicitly approved policy enables consent."""
from datetime import date
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)

    approved: Literal[True]
    version: str = Field(max_length=64)
    published: date
    controller: str
    contact: EmailStr
    dpo: str
    account_basis: str
    security_basis: str
    recipients: str
    transfers: str
    retention: str
    consent_evidence: str
    withdrawal: Literal["erase"]
    health_basis: Literal["explicit_consent"]


def policy() -> Policy | None:
    mode = os.getenv("PRIVACY_MODE", "synthetic")
    path = os.getenv("PRIVACY_CONFIG")
    if mode == "synthetic" and not path:
        return None
    if mode != "approved" or not path:
        raise RuntimeError("Invalid privacy deployment mode")
    try:
        return Policy.model_validate_json(Path(path).read_bytes())
    except (OSError, ValueError):
        raise RuntimeError("Incomplete approved privacy configuration") from None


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
        "version": p.version if p else "projekt-1",
        "published": str(p.published) if p else "2026-12-20",
        "contact": str(p.contact) if p else os.getenv("SUPPORT_EMAIL", "").strip(),
        "purposes": PURPOSES if p else {},
        "sections": {
            "Kto odpowiada za dane": f"Administrator — {value('controller')}. Kontakt — {value('contact')}. "
                                    f"Inspektor ochrony danych — {value('dpo')}.",
            "Konto i bezpieczeństwo": "Do utworzenia konta potrzebny jest e-mail i hasło albo "
                "tożsamość Google. Bez nich nie uruchomisz konta. Z Google otrzymujemy dane tożsamości "
                "i adres e-mail. Przechowujemy identyfikatory, stan konta, skrót hasła przy rejestracji "
                "hasłem i dane sesji. Obsługa konta, quizu i zapisanych pomysłów — "
                f"{value('account_basis')}. Ochrona dostępu, w tym ograniczanie prób na podstawie "
                f"adresu IP — {value('security_basis')}.",
            "Dziennik": "Przy wpisie podajesz nazwę, datę, kategorie, miejsce, towarzystwo, emocje, "
                "przyjemność i nastrój po aktywności. Bez nich nie zapiszesz wpisu. Pomiar przed, "
                "tagi i notatki są opcjonalne. Unikaj danych innych osób. Porównujemy pomiary "
                "przed i po oraz średnie grup, aby pokazać powtarzalne obserwacje.",
            "Personalizacja": "Quiz można pominąć. Przy generowaniu propozycji automatycznie oceniamy "
                "preferencje z quizu, ocen i zmian nastroju. Porównujemy podobieństwo cech i różnicujemy "
                "wyniki z uwzględnieniem wcześniejszych serii i zapisów. Tekstu notatek nie używamy "
                "do rankingu. Samodzielnie wybierasz aktywności. Sugestie nie są diagnozą "
                "i nie wywołują skutków prawnych.",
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
                "Otwarcie tej informacji nie stanowi zgody.",
        },
    }

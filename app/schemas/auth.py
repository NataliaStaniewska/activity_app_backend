from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class LoginCredentials(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


MIN_NEW_PASSWORD = 15


def predictable_password(value: str, email: str) -> bool:
    # Compare complete values only. Keep the original value untouched for hashing.
    candidate = value.casefold()
    if not candidate:
        return False
    if candidate in {
        email.casefold(), email.partition("@")[0].casefold(),
        "password1234567", "password12345678", "password123456789",
        "qwertyuiopasdfghjkl", "qwertyuiopasdfghjklzxcvbnm",
        "abcdefghijklmnopqrstuvwxyz", "iloveyouiloveyou",
        "activityapp1234", "activityapp12345", "activityapp2026",
        "activity app 2026", "activityapp2026!", "tojestmojehasło",
    }:
        return True
    length = len(candidate)
    return any(
        candidate == (unit * (length // len(unit) + 1))[:length]
        for unit in (candidate[:1], "1234567890", "0123456789", "0987654321",
                     "123", "1234", "12345", "123456", "123456789", "password", "qwerty")
    )


class RegistrationCredentials(LoginCredentials):
    password: SecretStr = Field(min_length=MIN_NEW_PASSWORD, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    created_at: datetime
    status: str
    interests_onboarding_completed: bool = Field(serialization_alias="interestsOnboardingCompleted")

    @field_validator("created_at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class SessionRead(BaseModel):
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    token_type: str = "bearer"
    user: UserRead


class RefreshCredentials(BaseModel):
    refresh_token: SecretStr = Field(min_length=43, max_length=43)
    attempt_id: SecretStr = Field(min_length=43, max_length=43)

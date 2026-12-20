from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class LoginCredentials(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class RegistrationCredentials(LoginCredentials):
    password: SecretStr = Field(min_length=12, max_length=128)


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

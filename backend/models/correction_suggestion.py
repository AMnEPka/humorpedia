"""Models for public correction suggestions and editorial review."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, EmailStr, Field, StrictBool, field_validator


CONSENT_VERSION = "2026-11-17-local"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CorrectionSuggestionStatus(str, Enum):
    NEW = "new"
    IN_REVIEW = "in_review"
    FIXED = "fixed"
    REJECTED = "rejected"


OPEN_SUGGESTION_STATUSES = [CorrectionSuggestionStatus.NEW.value, CorrectionSuggestionStatus.IN_REVIEW.value]
CLOSED_SUGGESTION_STATUSES = [CorrectionSuggestionStatus.FIXED.value, CorrectionSuggestionStatus.REJECTED.value]


class CorrectionSuggestionCreate(BaseModel):
    page_title: str = Field(min_length=1, max_length=300)
    page_path: str = Field(min_length=1, max_length=500)
    section: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=3, max_length=5000)
    source: Optional[str] = Field(default=None, max_length=1000)
    email: Optional[EmailStr] = None
    sender_name: Optional[str] = Field(default=None, max_length=120)
    website: str = Field(default="", max_length=200)  # honeypot
    consent_accepted: StrictBool
    consent_version: str = Field(max_length=64)

    @field_validator("consent_accepted")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Необходимо согласие на обработку персональных данных")
        return value

    @field_validator("consent_version")
    @classmethod
    def validate_consent_version(cls, value: str) -> str:
        if value != CONSENT_VERSION:
            raise ValueError("Текст согласия обновился")
        return value

    @field_validator("page_title", "section", "message", "source", "sender_name", "website", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("page_path")
    @classmethod
    def validate_page_path(cls, value: str) -> str:
        value = value.strip()
        parsed = urlsplit(value)
        # Browsers treat a backslash in a URL path as a slash.
        if (
            not value.startswith("/") or value.startswith("//")
            or parsed.scheme or parsed.netloc or "\\" in parsed.path
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise ValueError("Укажите путь страницы Humorpedia")
        return value


class CorrectionSuggestionReview(BaseModel):
    status: CorrectionSuggestionStatus
    admin_comment: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("admin_comment", mode="before")
    @classmethod
    def strip_comment(cls, value):
        return value.strip() if isinstance(value, str) else value


def build_suggestion(data: CorrectionSuggestionCreate) -> dict:
    created_at = now_iso()
    document = {
        "_id": str(uuid4()),
        "page_title": data.page_title,
        "page_path": data.page_path,
        "section": data.section,
        "message": data.message,
        "source": data.source or None,
        "email": str(data.email) if data.email else None,
        "status": CorrectionSuggestionStatus.NEW.value,
        "admin_comment": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "consent_version": data.consent_version,
        "consent_accepted_at": created_at,
        "created_at": created_at,
        "updated_at": created_at,
    }
    if data.sender_name:
        document["sender_name"] = data.sender_name
    return document

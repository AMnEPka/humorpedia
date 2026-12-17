"""Структурированная ссылка на источник новости."""
from urllib.parse import urlsplit
import re
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator

_HTTP_URL = TypeAdapter(HttpUrl)


class NewsSource(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def absolute_http_url(cls, value):
        if not re.match(r"^https?://[^/?#\\]", value, re.I) or "\\" in value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Укажите абсолютную HTTP(S)-ссылку без пробелов")
        parsed = _HTTP_URL.validate_python(value)
        parts = urlsplit(value)
        if parts.username is not None or parts.password is not None:
            raise ValueError("Ссылка на источник не должна содержать имя пользователя или пароль")
        return value

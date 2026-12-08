"""Reviewed episode question archives. Public visitors do not need accounts."""
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ArchiveKey = Literal['gromkiy-vopros', 'kontakty']
ARCHIVE_OWNERS = {'gromkiy-vopros': '-203677279', 'kontakty': '-213802301'}
ARCHIVE_TITLES = {'gromkiy-vopros': 'Громкий вопрос', 'kontakty': 'Контакты'}
ShortText = Annotated[str, Field(max_length=1000)]


def safe_link(value):
    if value is None or value == '':
        return None
    value = value.strip()
    if any(ord(ch) < 32 for ch in value) or '\\' in value:
        raise ValueError('Некорректная ссылка')
    parts = urlsplit(value)
    if value.startswith('/') and not value.startswith('//') and not parts.netloc:
        return value
    if parts.scheme == 'https' and parts.hostname and not parts.username and not parts.password:
        return value
    raise ValueError('Нужна внутренняя или HTTPS-ссылка')


class ArchiveModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class QuestionReconstruction(ArchiveModel):
    text: str = Field(min_length=1, max_length=5000)
    reason: str = Field(min_length=1, max_length=5000)


class EpisodeQuestion(ArchiveModel):
    id: str = Field(default='', max_length=120)
    round: Literal['main', 'extra'] = 'main'
    order: int = Field(default=0, ge=0, le=1000)
    text: str | None = Field(default=None, min_length=1, max_length=5000)
    reconstruction: QuestionReconstruction | None = None
    answer: str | None = Field(default=None, max_length=5000)
    start_seconds: float | None = Field(default=None, ge=0, le=86400)
    end_seconds: float | None = Field(default=None, ge=0, le=86400)
    evidence: str | None = Field(default=None, max_length=5000)

    @field_validator('answer')
    @classmethod
    def empty_answer(cls, value):
        return value or None

    @model_validator(mode='after')
    def ordered_timestamps(self):
        if not self.text and not self.reconstruction:
            raise ValueError('Нужна исходная формулировка или отдельно отмеченная реконструкция')
        if self.end_seconds is not None and (self.start_seconds is None or self.end_seconds < self.start_seconds):
            raise ValueError('Конец фрагмента должен следовать за началом')
        return self


class EpisodeFields(ArchiveModel):
    episode_number: int | None = Field(default=None, ge=1, le=100000)
    guest: str = Field(default='', max_length=500)
    guest_url: str | None = Field(default=None, max_length=2000)
    questions: list[EpisodeQuestion] = Field(min_length=1, max_length=60)

    @field_validator('guest_url')
    @classmethod
    def valid_guest_link(cls, value):
        return safe_link(value)

    @model_validator(mode='after')
    def question_identities(self):
        seen = set()
        for index, question in enumerate(self.questions):
            question.id = question.id or f'q{index + 1}'
            if question.id in seen:
                raise ValueError('Повтор идентификатора вопроса')
            seen.add(question.id)
            if not question.evidence or question.start_seconds is None or question.end_seconds is None:
                raise ValueError('Для вопроса нужны свидетельство из видео и начало/конец фрагмента')
        return self


class EpisodeInput(EpisodeFields):
    source_url: str = Field(max_length=2000)
    source_video_id: str = Field(pattern=r'^-\d{1,15}_\d{1,15}$')
    air_date: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    warnings: list[ShortText] = Field(default_factory=list, max_length=100)
    source_transcript_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


class EpisodeBatch(ArchiveModel):
    archive_key: ArchiveKey
    episodes: list[EpisodeInput] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def bind_sources(self):
        seen = set()
        for episode in self.episodes:
            if self.archive_key == 'kontakty' and any(q.reconstruction for q in episode.questions):
                raise ValueError('Реконструкции поддерживаются только для «Громкого вопроса»')
            parts = urlsplit(episode.source_url)
            expected = ARCHIVE_OWNERS[self.archive_key] + '_'
            if (parts.scheme != 'https' or parts.hostname not in ('vkvideo.ru', 'www.vkvideo.ru', 'vk.com', 'www.vk.com')
                    or parts.username or parts.password or parts.port not in (None, 443)
                    or not episode.source_video_id.startswith(expected)
                    or not re.fullmatch(r'/video/?' + re.escape(episode.source_video_id), parts.path)):
                raise ValueError('Видео не соответствует официальному источнику выбранного шоу')
            if episode.source_video_id in seen:
                raise ValueError('Выпуск повторён внутри одного импорта')
            seen.add(episode.source_video_id)
            episode.source_url = 'https://vkvideo.ru/video' + episode.source_video_id
        return self


class EpisodeEdit(EpisodeFields):
    revision: int = Field(ge=1)


class PublishEpisode(ArchiveModel):
    revision: int = Field(ge=1)

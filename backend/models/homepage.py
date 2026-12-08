from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


EntryId = Annotated[str, Field(min_length=1, max_length=150)]
Label = Annotated[str, Field(min_length=1, max_length=90)]
CardKind = Literal["team", "person", "show", "poll", "quiz"]


class HomeLink(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    label: Label
    path: Annotated[str, Field(min_length=1, max_length=300)]

    @field_validator("path")
    @classmethod
    def site_path(cls, value):
        decoded = unquote(value)
        if not decoded.startswith("/") or decoded.startswith("//") or "\\" in decoded or any(ord(char) < 32 for char in decoded):
            raise ValueError("Укажите внутренний адрес сайта")
        path = urlsplit(decoded).path
        if path.split("/")[1:2] in [["api"], ["admin"], ["preview"]] or ".." in path.split("/"):
            raise ValueError("Укажите публичный адрес сайта")
        return value


class HomeFeed(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: Label
    more_label: Label
    enabled: bool = True
    mode: Literal["auto", "manual"] = "auto"
    ids: list[EntryId] = Field(default_factory=list, max_length=12)

    @field_validator("ids")
    @classmethod
    def unique_ids(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("Материалы не должны повторяться")
        return values


class HomeCard(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    kind: CardKind
    label: Label | None = None
    enabled: bool = True
    mode: Literal["auto", "manual"] = "auto"
    selected_id: EntryId | None = None


class HomepageSettings(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: Label = "Энциклопедия юмора"
    links: list[HomeLink] = Field(default_factory=lambda: [
        HomeLink(label="Люди", path="/people"), HomeLink(label="Команды", path="/teams"),
        HomeLink(label="Шоу", path="/shows"), HomeLink(label="КВН", path="/kvn"),
    ], max_length=12)
    news: HomeFeed = Field(default_factory=lambda: HomeFeed(title="Новости", more_label="Все новости"))
    articles: HomeFeed = Field(default_factory=lambda: HomeFeed(title="Статьи", more_label="Все статьи"))
    random_title: Label = "Наугад"
    random_enabled: bool = True
    cards: list[HomeCard] = Field(default_factory=lambda: [
        HomeCard(kind="team"), HomeCard(kind="person"), HomeCard(kind="show"),
        HomeCard(kind="poll"), HomeCard(kind="quiz"),
    ], max_length=5)

    @model_validator(mode="after")
    def layout_limits(self):
        if len(self.articles.ids) > 4:
            raise ValueError("На главной можно выбрать до четырёх статей")
        if len({card.kind for card in self.cards}) != len(self.cards):
            raise ValueError("Каждый тип карточки можно добавить один раз")
        return self

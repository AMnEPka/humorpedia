"""Content models for all page types"""
from pydantic import BaseModel, Field, model_serializer, field_validator
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from urllib.parse import urlsplit
from .base import BaseContent, ContentType, TeamType, MediaFile, SocialLinks, SEOData, ContentStatus, generate_uuid, utc_now
from .modules import PageModule
from .news_source import NewsSource


# === PERSON ===

class PersonBio(BaseModel):
    """Biographical data for a person"""
    birth_date: Optional[str] = None
    death_date: Optional[str] = None
    birth_place: Optional[str] = None
    current_city: Optional[str] = None
    occupation: List[str] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)


class Person(BaseContent):
    """Person/personality page"""
    content_type: ContentType = ContentType.PERSON
    
    # Basic info
    full_name: str
    aliases: List[str] = Field(default_factory=list)  # Редакционные варианты имени и псевдонимы для поиска
    foreign_agent: bool = False
    photo: Optional[MediaFile] = None
    additional_photos: List[MediaFile] = Field(default_factory=list, max_length=2)
    bio: PersonBio = Field(default_factory=PersonBio)
    social_links: SocialLinks = Field(default_factory=SocialLinks)
    facts: Dict[str, str] = Field(default_factory=dict)  # Facts for facts_table module
    facts_order: List[str] = Field(default_factory=list)  # Stable order of facts keys
    
    # Primary tag - основной тег человека, используется при добавлении в сезоны
    primary_tag: Optional[str] = None
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    team_ids: List[str] = Field(default_factory=list)  # Teams this person belongs to
    show_ids: List[str] = Field(default_factory=list)  # Shows participated in
    article_ids: List[str] = Field(default_factory=list)  # Related articles


class PersonCreate(BaseModel):
    """Create person request"""
    title: str
    slug: str
    full_name: str
    aliases: List[str] = Field(default_factory=list)
    foreign_agent: bool = False
    photo: Optional[MediaFile] = None
    additional_photos: List[MediaFile] = Field(default_factory=list, max_length=2)
    bio: Optional[PersonBio] = None
    social_links: Optional[SocialLinks] = None
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    primary_tag: Optional[str] = None
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT


class PersonUpdate(BaseModel):
    """Update person request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    full_name: Optional[str] = None
    aliases: Optional[List[str]] = None
    foreign_agent: Optional[bool] = None
    photo: Optional[MediaFile] = None
    additional_photos: Optional[List[MediaFile]] = Field(default=None, max_length=2)
    bio: Optional[PersonBio] = None
    social_links: Optional[SocialLinks] = None
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    primary_tag: Optional[str] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    team_ids: Optional[List[str]] = None
    show_ids: Optional[List[str]] = None


# === TEAM ===

class Team(BaseContent):
    """Команда: КВН (адрес /kvn/teams/{slug}) или команда шоу (адрес /shows/{full_path}, см. services/show_teams.py)"""
    content_type: ContentType = ContentType.TEAM

    # «kvn» или slug корневого шоу — для фильтров; у команды шоу вычисляется по show_id
    team_type: str = TeamType.KVN.value
    # Команда шоу: _id шоу и адрес «{путь шоу}/teams/{slug}»; у команд КВН — пусто
    show_id: Optional[str] = None
    full_path: Optional[str] = None
    
    # Basic info
    name: str
    logo: Optional[MediaFile] = None
    additional_photos: List[MediaFile] = Field(default_factory=list, max_length=2)
    facts: Dict[str, str] = Field(default_factory=dict)  # Flexible key-value pairs for team info
    facts_order: List[str] = Field(default_factory=list)  # Stable order of facts keys
    social_links: SocialLinks = Field(default_factory=SocialLinks)
    
    # Primary tag - основной тег команды, используется при добавлении в сезоны
    primary_tag: Optional[str] = None
    
    # Aliases for team name matching (e.g., "Пермский край" -> "Сборная Пермского края")
    aliases: List[str] = Field(default_factory=list)
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    member_ids: List[str] = Field(default_factory=list)  # Team members (persons)
    show_ids: List[str] = Field(default_factory=list)  # Related shows
    article_ids: List[str] = Field(default_factory=list)  # Related articles
    related_team_ids: List[str] = Field(default_factory=list)  # та же команда в других шоу (КВН ↔ шоу), связь двусторонняя


class TeamCreate(BaseModel):
    """Create team request"""
    title: str
    slug: str
    name: str
    team_type: str = TeamType.KVN.value
    show_id: Optional[str] = None  # команда шоу; пусто — команда КВН
    related_team_ids: List[str] = Field(default_factory=list)  # та же команда в других шоу (связь двусторонняя)
    logo: Optional[MediaFile] = None
    additional_photos: List[MediaFile] = Field(default_factory=list, max_length=2)
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    primary_tag: Optional[str] = None
    aliases: List[str] = Field(default_factory=list)
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT
    old_urls: Optional[List[str]] = None


class TeamUpdate(BaseModel):
    """Update team request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    name: Optional[str] = None
    team_type: Optional[str] = None
    show_id: Optional[str] = None  # "" — сделать командой КВН
    related_team_ids: Optional[List[str]] = None  # та же команда в других шоу (связь двусторонняя)
    logo: Optional[MediaFile] = None
    additional_photos: Optional[List[MediaFile]] = Field(default=None, max_length=2)
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    primary_tag: Optional[str] = None
    aliases: Optional[List[str]] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    member_ids: Optional[List[str]] = None
    show_ids: Optional[List[str]] = None
    old_urls: Optional[List[str]] = None


# === SHOW ===

class Show(BaseContent):
    """Страница шоу/проекта. Может быть дочерней (сезон, подпроект): адрес — /shows/{full_path}."""
    content_type: ContentType = ContentType.SHOW

    # Basic info
    name: str
    aliases: List[str] = Field(default_factory=list)  # Редакционные варианты названия для поиска
    poster: Optional[MediaFile] = None
    facts: Dict[str, str] = Field(default_factory=dict)  # «Статус шоу», «Дата премьеры», … (таблица фактов)
    facts_order: List[str] = Field(default_factory=list)
    social_links: SocialLinks = Field(default_factory=SocialLinks)
    description: Optional[str] = None  # HTML

    # Иерархия: parent_id = _id родителя; full_path = путь родителя + "/" + slug (уникален); order — порядок среди соседей
    parent_id: Optional[str] = None
    full_path: Optional[str] = None
    level: int = 0
    order: int = 0
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    participant_ids: List[str] = Field(default_factory=list)  # Participants (persons)
    team_ids: List[str] = Field(default_factory=list)  # Teams in this show
    article_ids: List[str] = Field(default_factory=list)
    related_show_ids: List[str] = Field(default_factory=list)
    related_person_ids: List[str] = Field(default_factory=list)  # Related people


class ShowCreate(BaseModel):
    """Create show request"""
    title: str
    slug: str
    name: str
    aliases: List[str] = Field(default_factory=list)
    poster: Optional[MediaFile] = None
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None  # родитель (сезон, подпроект)
    order: Optional[int] = None
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT
    related_person_ids: Optional[List[str]] = None


class ShowUpdate(BaseModel):
    """Update show request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    name: Optional[str] = None
    aliases: Optional[List[str]] = None
    poster: Optional[MediaFile] = None
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None  # "" — сделать шоу корневым
    order: Optional[int] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    participant_ids: Optional[List[str]] = None
    team_ids: Optional[List[str]] = None
    related_person_ids: Optional[List[str]] = None


# === ARTICLE ===

class ArticleAuthorLink(BaseModel):
    author_url: Optional[str] = Field(default=None, max_length=400)

    @field_validator("author_url")
    @classmethod
    def validate_author_url(cls, value):
        if not value or not value.strip():
            return None
        value = value.strip()
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or "\\" in value or any(ord(char) < 32 for char in value):
            raise ValueError("Укажите HTTPS-ссылку на страницу автора")
        return value


class Article(BaseContent, ArticleAuthorLink):
    """Article page"""
    content_type: ContentType = ContentType.ARTICLE
    
    # Basic info
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    author_id: Optional[str] = None
    author_name: Optional[str] = None
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    related_person_ids: List[str] = Field(default_factory=list)
    related_team_ids: List[str] = Field(default_factory=list)
    related_article_ids: List[str] = Field(default_factory=list)


class ArticleCreate(ArticleAuthorLink):
    """Create article request"""
    title: str
    slug: str
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    author_id: Optional[str] = None
    author_name: Optional[str] = None
    featured: bool = False
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT
    related_person_ids: Optional[List[str]] = None
    related_team_ids: Optional[List[str]] = None
    related_article_ids: Optional[List[str]] = None


class ArticleUpdate(ArticleAuthorLink):
    """Update article request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    author_id: Optional[str] = None
    author_name: Optional[str] = None
    featured: Optional[bool] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    related_person_ids: Optional[List[str]] = None
    related_team_ids: Optional[List[str]] = None
    related_article_ids: Optional[List[str]] = None


# === NEWS ===

class News(BaseContent):
    """News page"""
    content_type: ContentType = ContentType.NEWS
    
    # Basic info
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    content: Optional[str] = None  # HTML content
    sources: List[NewsSource] = Field(default_factory=list)
    important: bool = False  # Highlight as important
    
    # Content modules
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    related_person_ids: List[str] = Field(default_factory=list)
    related_team_ids: List[str] = Field(default_factory=list)
    related_show_ids: List[str] = Field(default_factory=list)
    related_article_ids: List[str] = Field(default_factory=list)


class NewsCreate(BaseModel):
    """Create news request"""
    title: str
    slug: str
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    content: Optional[str] = None
    sources: List[NewsSource] = Field(default_factory=list)
    important: bool = False
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT
    related_person_ids: Optional[List[str]] = None
    related_team_ids: Optional[List[str]] = None
    related_show_ids: Optional[List[str]] = None
    related_article_ids: Optional[List[str]] = None


class NewsUpdate(BaseModel):
    """Update news request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    excerpt: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    content: Optional[str] = None
    sources: Optional[List[NewsSource]] = None
    important: Optional[bool] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    related_person_ids: Optional[List[str]] = None
    related_team_ids: Optional[List[str]] = None
    related_show_ids: Optional[List[str]] = None
    related_article_ids: Optional[List[str]] = None


# === QUIZ ===

class Quiz(BaseContent):
    """Quiz page"""
    content_type: ContentType = ContentType.QUIZ
    
    # Basic info
    description: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    
    # Modular content (quiz_questions and quiz_results modules)
    modules: List[PageModule] = Field(default_factory=list)
    
    # Statistics
    questions_count: int = 0
    attempts_count: int = 0
    avg_score: Optional[float] = None
    completion_rate: Optional[float] = None


class QuizCreate(BaseModel):
    """Create quiz request"""
    title: str
    slug: str
    description: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    modules: List[PageModule] = Field(default_factory=list)
    questions_count: int = 0
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT


class QuizUpdate(BaseModel):
    """Update quiz request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    modules: Optional[List[PageModule]] = None
    questions_count: Optional[int] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None


# === WIKI ===

class Wiki(BaseContent):
    """Wiki page (general encyclopedia entry)"""
    content_type: ContentType = ContentType.WIKI
    
    # Content
    content: Optional[str] = None  # HTML content
    cover_image: Optional[MediaFile] = None
    
    # For wiki_header type
    has_header: bool = False
    header_image: Optional[MediaFile] = None
    header_facts: List[Dict[str, str]] = Field(default_factory=list)
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    related_ids: List[str] = Field(default_factory=list)


class WikiCreate(BaseModel):
    """Create wiki request"""
    title: str
    slug: str
    content: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    has_header: bool = False
    header_image: Optional[MediaFile] = None
    header_facts: List[Dict[str, str]] = Field(default_factory=list)
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT


class WikiUpdate(BaseModel):
    """Update wiki request"""
    title: Optional[str] = None
    slug: Optional[str] = None
    content: Optional[str] = None
    cover_image: Optional[MediaFile] = None
    has_header: Optional[bool] = None
    header_image: Optional[MediaFile] = None
    header_facts: Optional[List[Dict[str, str]]] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    related_ids: Optional[List[str]] = None


# === KVN ===

class KVN(BaseContent):
    """KVN page - hierarchical structure like Shows"""
    page_format: Optional[Literal["modules"]] = None
    content_type: ContentType = ContentType.KVN
    
    # Basic info
    name: str
    season_data: Dict[str, Any] = Field(default_factory=dict)
    poster: Optional[MediaFile] = None
    description: Optional[str] = None  # HTML
    
    # Hierarchy support (up to 4 levels)
    parent_id: Optional[str] = None  # For child KVN pages
    child_kvn_ids: List[str] = Field(default_factory=list)  # List of child KVN pages
    level: int = 0  # Level in hierarchy (0 = root, 1-4 = nested)
    full_path: Optional[str] = None  # Full path for URL (e.g., "kvn/liga/season-1"), computed automatically
    
    # Facts (key-value pairs)
    facts: Dict[str, str] = Field(default_factory=dict)
    facts_order: List[str] = Field(default_factory=list)  # Stable order of facts keys
    
    # Social links
    social_links: SocialLinks = Field(default_factory=SocialLinks)
    
    # Modular content
    modules: List[PageModule] = Field(default_factory=list)
    
    # Relations
    team_ids: List[str] = Field(default_factory=list)  # Related teams
    person_ids: List[str] = Field(default_factory=list)  # Related people
    article_ids: List[str] = Field(default_factory=list)
    related_kvn_ids: List[str] = Field(default_factory=list)


    @model_serializer(mode="wrap")
    def serialize_page(self, handler):
        doc = handler(self)
        if self.page_format == "modules" and not self.season_data:
            doc.pop("season_data", None)
        return doc


class KVNCreate(BaseModel):
    """Create KVN request"""
    page_format: Optional[Literal["modules"]] = None
    title: str
    slug: str
    name: str
    season_data: Optional[Dict[str, Any]] = None
    poster: Optional[MediaFile] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None  # For child KVN pages
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    modules: List[PageModule] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    seo: Optional[SEOData] = None
    status: ContentStatus = ContentStatus.DRAFT
    team_ids: Optional[List[str]] = None
    person_ids: Optional[List[str]] = None
    old_urls: Optional[List[str]] = None  # Старые URL для редиректов


class KVNUpdate(BaseModel):
    """Update KVN request"""
    page_format: Optional[Literal["modules"]] = None
    title: Optional[str] = None
    slug: Optional[str] = None
    name: Optional[str] = None
    poster: Optional[MediaFile] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None  # For child KVN pages
    facts: Optional[Dict[str, str]] = None
    facts_order: Optional[List[str]] = None
    social_links: Optional[SocialLinks] = None
    modules: Optional[List[PageModule]] = None
    tags: Optional[List[str]] = None
    seo: Optional[SEOData] = None
    status: Optional[ContentStatus] = None
    team_ids: Optional[List[str]] = None
    person_ids: Optional[List[str]] = None
    jury_cards: Optional[Dict[str, Dict[str, Any]]] = None  # { [juryName]: { photo: MediaFile, text: str } }
    season_data: Optional[Dict[str, Any]] = None  # Структурированные данные сезона
    expected_updated_at: Optional[str] = None
    expected_season_updated_at: Optional[str] = None
    related_kvn_ids: Optional[List[str]] = None
    old_urls: Optional[List[str]] = None  # Старые URL для редиректов

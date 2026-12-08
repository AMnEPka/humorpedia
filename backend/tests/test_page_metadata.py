from dataclasses import FrozenInstanceError
import pytest

def build(document=None, kind="people", **overrides):
    from services.page_metadata import build_page_metadata
    options = dict(site_origin="https://humorpedia.ru", indexing_enabled=True,
                   default_image_url="/media/pilot-share.png")
    options.update(overrides)
    return build_page_metadata(kind, document or {"title": "Альфа", "slug": "alpha", "status": "published"}, **options)

def test_title_origin_and_robots_contract():
    meta = build({"title": "Альфа", "slug": "alpha", "status": "published",
                  "seo": {"meta_title": "  Мета  ", "meta_description": 'Текст "Ёж" & <b>факт</b>'}})
    assert meta.title == "Мета | humorpedia.ru"
    assert meta.description == 'Текст "Ёж" & <b>факт</b>'
    assert meta.canonical_url == "https://humorpedia.ru/people/alpha"
    assert (meta.robots, meta.lang, meta.locale, meta.og_type) == ("index,follow", "ru", "ru_RU", "website")
    assert meta.image_url == "https://humorpedia.ru/media/pilot-share.png"
    with pytest.raises(FrozenInstanceError):
        meta.title = "changed"

@pytest.mark.parametrize("status", ["draft", None, "", "published", "archived"])
@pytest.mark.parametrize("enabled", [True, False])
def test_index_requires_explicit_published_and_flag(status, enabled):
    assert build({"title": "А", "slug": "a", "status": status}, indexing_enabled=enabled).robots == (
        "index,follow" if enabled and status == "published" else "noindex,follow")

def test_description_fallback_and_suffix():
    meta = build({"title": "Альфа | humorpedia.ru", "slug": "альфа", "excerpt": "<p>Текст <b>факт</b></p><script>secret</script>"}, kind="articles")
    assert meta.title == "Альфа | humorpedia.ru"
    assert meta.description == "Текст факт"
    assert meta.canonical_url == "https://humorpedia.ru/articles/%D0%B0%D0%BB%D1%8C%D1%84%D0%B0"
    assert meta.og_type == "article"
    assert "Альфа" in build().description

@pytest.mark.parametrize("slug", ["", "../a", "a/b", "//evil", "a?x=1", "a#x", "a\\b", "a\nb"])
def test_invalid_slug_is_rejected(slug):
    with pytest.raises(ValueError):
        build({"title": "А", "slug": slug})

@pytest.mark.parametrize("origin", ["http://humorpedia.ru", "https://evil/a", "https://u:p@humorpedia.ru", "https://humorpedia.ru?x=1", "//humorpedia.ru"])
def test_origin_must_be_a_trusted_https_origin(origin):
    with pytest.raises(ValueError):
        build(site_origin=origin)

@pytest.mark.parametrize("bad", ["https://[", "javascript:alert(1)", "//evil/image.png", "data:image/png;base64,a", "http://127.0.0.1/x", "http://localhost/x", "/../secret", "/x\\y", "https://user:pass@cdn.example/x"])
def test_unsafe_image_uses_safe_fallback(bad):
    assert build({"title": "А", "slug": "a", "seo": {"og_image": bad}}).image_url == "https://humorpedia.ru/media/pilot-share.png"

def test_image_precedence_and_alt():
    meta = build({"title": "А", "slug": "a", "seo": {"og_image": "/seo.png"}, "photo": {"url": "/photo.png"}})
    assert meta.image_url == "https://humorpedia.ru/seo.png"
    assert meta.image_alt == "А"
    assert build({"title": "А", "slug": "a", "photo": "/person.png"}).image_url.endswith("/person.png")
    article = build({"title": "А", "slug": "a", "modules": [{"type": "image", "visible": False, "data": {"url": "/hidden.png"}}, {"type": "image", "data": {"url": "/module.png"}}], "cover_image": {"url": "/cover.png"}}, kind="articles")
    assert article.image_url.endswith("/module.png")
def test_relative_and_invalid_port_images():
    assert build({"title": "А", "slug": "a", "photo": "media/photo.png"}).image_url == "https://humorpedia.ru/media/photo.png"
    assert build({"title": "А", "slug": "a", "photo": "https://cdn.example:bad/x"}).image_url == "https://humorpedia.ru/media/pilot-share.png"


@pytest.mark.parametrize("kind,document,path", [
    ("news", {"slug": "one"}, "/news/one"),
    ("teams", {"slug": "one", "show_id": None}, "/kvn/teams/one"),
    ("teams", {"slug": "one", "show_id": "show", "full_path": "show/teams/one"}, "/shows/show/teams/one"),
    ("shows", {"slug": "season", "full_path": "show/season"}, "/shows/show/season"),
    ("kvn", {"slug": "year", "full_path": "kvn/league/year"}, "/kvn/league/year"),
    ("quizzes", {"slug": "one"}, "/quizzes/one"),
    ("cities", {"slug": "one"}, "/city/one"),
])
def test_public_families_reuse_existing_link_builder_canonical(kind, document, path):
    from services.page_metadata import canonical_document_url
    assert canonical_document_url(kind, document, site_origin="https://humorpedia.ru") == "https://humorpedia.ru" + path


@pytest.mark.parametrize("path", ["../bad", "shows/../bad", "//evil", "bad?raw=1", "bad#hash", "bad\\path"])
def test_hierarchical_canonical_rejects_active_or_traversal_paths(path):
    from services.page_metadata import canonical_document_url
    with pytest.raises(ValueError):
        canonical_document_url("shows", {"slug": "one", "full_path": path}, site_origin="https://humorpedia.ru")


@pytest.mark.parametrize("legacy", [
    "/media/imported/images/pattern-1.jpeg", "/media/imported/images/pattern-2.jpg", "/media/imported/images/pattern-3.PNG",
    "media/imported/images/pattern-4.JPEG", "https://humorpedia.ru/media/imported/images/pattern-1.jpeg",
])
def test_legacy_pattern_image_names_match_frontend_normalization(legacy):
    index = legacy.rsplit("pattern-", 1)[1][0]
    document = {"title":"Page", "slug":"page", "photo":{"url":legacy}}
    assert build(document).image_url == f"https://humorpedia.ru/media/imported/images/pattern/{index}.jpg"


@pytest.mark.parametrize("image", ["/media/imported/images/pattern/1.jpg", "/media/imported/images/pattern-12.jpeg", "/media/imported/images/pattern-1.jpeg?v=1"])
def test_other_pattern_forms_are_not_rewritten(image):
    assert build({"title":"Page", "slug":"page", "photo":image}).image_url == "https://humorpedia.ru" + image

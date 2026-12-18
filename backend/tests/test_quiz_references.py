import asyncio
from copy import deepcopy
import re
from unittest.mock import AsyncMock

from services.quiz_references import REFERENCES, attach_quiz_references


def quiz_with(number, wording):
    return {"slug": "bolshoe-shou", "modules": [
        {"type": "quiz_questions", "data": {"questions": [{"id": number, "question": wording}]}},
    ]}


def test_reference_is_opt_in_and_uses_exact_question(monkeypatch):
    from routes import content_quizzes
    text, href, title = REFERENCES["bolshoe-shou"][1]
    doc = quiz_with(1, text)
    monkeypatch.setattr(content_quizzes, "get_by_id_or_slug", AsyncMock(side_effect=lambda *args, **kwargs: deepcopy(doc)))
    monkeypatch.setattr(content_quizzes.LinkResolver, "resolve_document", AsyncMock())
    assert asyncio.run(content_quizzes.get_quiz("bolshoe-shou")) == doc
    public = asyncio.run(content_quizzes.get_quiz("bolshoe-shou", references=True))
    assert public["modules"][0]["data"]["questions"][0]["reference"] == {"title": title, "href": href}
    for other in [quiz_with(2, text), quiz_with(1, text + " Новый вопрос"), {**doc, "slug": "another"}]:
        before = deepcopy(other)
        attach_quiz_references(other)
        assert other == before


def test_only_internal_materials_and_non_empty_titles():
    for questions in REFERENCES.values():
        for text, href, title in questions.values():
            assert text.strip() and title.strip()
            assert re.fullmatch(r"/(?:shows|kvn|articles|people|news)(?:/[A-Za-z0-9_-]+)+", href)

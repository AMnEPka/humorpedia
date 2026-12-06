"""The correction must replace only the false alias statement and both mirrors."""
import copy
from pathlib import Path

import pytest


OLD = 'Команда «Голливуд» из Воронежа выступала под названием «Сборная ВГАУ». Чтобы избежать путаницы с другой сборной ВГАУ, будем называть её «Голливуд».'


def _module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "fix_first_league_2018_team_note.py"
    assert path.exists(), "A reproducible guarded correction is required"
    from scripts import fix_first_league_2018_team_note
    return fix_first_league_2018_team_note


def _documents():
    return {
        "kvn": {"_id": "66b20854-f7c0-4f0c-966a-a400bb24fd98", "slug": "1l-2018",
                "full_path": "kvn/1l-kvn/1l-2018", "updated_at": "v1",
                "season_data": {"intro_html": "<p>Казань.</p><p>" + OLD + "</p>", "stages": [{"results": [7.7]}]},
                "modules": [{"data": {"content": "<p>Голливуд (Воронеж)</p><p>Сборная ВГАУ</p>"}}]},
        "seasons": {"_id": "aec361ca-4c51-56d2-baca-ec629ec7e039", "slug": "1l-2018",
                    "page_id": "66b20854-f7c0-4f0c-966a-a400bb24fd98", "updated_at": "v1",
                    "intro_html": "<p>Казань.</p><p>" + OLD + "</p>", "stages": [{"results": [7.7]}]},
    }


def test_fix_plan_changes_only_intro_fields_and_is_idempotent():
    script = _module()
    docs = _documents()
    before = copy.deepcopy(docs)
    changes = script.plan_note_fix(docs)
    assert [(row["collection"], row["field"]) for row in changes] == [
        ("seasons", "intro_html"), ("kvn", "season_data.intro_html"),
    ]
    for change in changes:
        assert 'https://kvn.ru/journal/14916' in change["after"]
        assert 'указаны отдельно' in change["after"]
        assert 'выступала под названием' not in change["after"]
        target = docs[change["collection"]]
        parts = change["field"].split(".")
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        target[parts[-1]] = change["after"]
    assert script.plan_note_fix(docs) == []
    assert docs["kvn"]["modules"] == before["kvn"]["modules"]
    assert docs["seasons"]["stages"] == before["seasons"]["stages"]
    assert docs["kvn"]["updated_at"] == "v1"


def test_fix_plan_includes_archived_html_if_same_statement_exists():
    script = _module()
    docs = _documents()
    docs["kvn"]["modules"].append({"data": {"content": "<p>" + OLD + "</p>"}})
    fields = [row["field"] for row in script.plan_note_fix(docs)]
    assert set(fields) == {"intro_html", "modules.1.data.content", "season_data.intro_html"}


def test_fix_refuses_other_season_or_unrecognized_statement():
    script = _module()
    docs = _documents()
    docs["kvn"]["slug"] = "1l-2020"
    with pytest.raises(ValueError, match="1l-2018"):
        script.plan_note_fix(docs)
    docs = _documents()
    docs["seasons"]["intro_html"] = OLD.replace('«Голливуд»', '«<b>Голливуд</b>»')
    with pytest.raises(ValueError, match="неожиданный"):
        script.plan_note_fix(docs)

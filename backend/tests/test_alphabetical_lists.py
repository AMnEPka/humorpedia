import re

import pytest

from services.crud import (
    alphabet_filter_for_initial,
    build_alphabet_availability_pipeline,
    build_alphabetical_pipeline,
    build_query,
)


def test_alphabetical_pipeline_groups_before_pagination():
    pipeline = build_alphabetical_pipeline(
        {"status": "published"}, 24, 24, ["title", "name"]
    )

    assert [next(iter(stage)) for stage in pipeline] == [
        "$match", "$set", "$set", "$sort", "$skip", "$limit", "$project"
    ]
    assert pipeline[3]["$sort"] == {
        "_alphabet_sort_group": 1,
        "_alphabet_sort_value": 1,
        "_id": 1,
    }
    assert pipeline[4] == {"$skip": 24}
    assert pipeline[5] == {"$limit": 24}

    branches = pipeline[2]["$set"]["_alphabet_sort_group"]["$switch"]["branches"]
    assert branches[0]["case"]["$regexMatch"]["regex"] == (
        "^[\u0400-\u052F\u2DE0-\u2DFF\uA640-\uA69F]"
    )
    assert branches[0]["then"] == 0
    assert branches[1]["case"]["$regexMatch"]["regex"] == "^[A-Za-z]"
    assert branches[1]["then"] == 1


def test_alphabetical_pipeline_uses_first_non_empty_display_field():
    pipeline = build_alphabetical_pipeline({}, 0, 10, ["title", "name"])
    sort_value = pipeline[1]["$set"]["_alphabet_sort_value"]["$trim"]["input"]
    serialized = repr(sort_value)

    assert "$title" in serialized
    assert "$name" in serialized
    assert "$cond" in serialized


def test_catalog_shuffle_slot_changes_every_ten_minutes():
    from datetime import datetime, timedelta, timezone
    from services import crud

    boundary = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
    assert crud.CATALOG_SHUFFLE_INTERVAL_SECONDS == 600
    assert crud.catalog_shuffle_slot(boundary - timedelta(microseconds=1)) + 1 == crud.catalog_shuffle_slot(boundary)
    assert crud.catalog_shuffle_slot(boundary) == crud.catalog_shuffle_slot(boundary + timedelta(minutes=9, seconds=59))
    assert crud.catalog_shuffle_slot(boundary) == crud.catalog_shuffle_slot(boundary.astimezone(timezone(timedelta(hours=3))))


def test_popular_sort_shuffles_all_cards_before_pagination():
    pipeline = build_alphabetical_pipeline({}, 24, 24, ["title", "name"], sort="popular", shuffle_slot=10)

    assert [next(iter(stage)) for stage in pipeline] == [
        "$match", "$set", "$set", "$sort", "$skip", "$limit", "$project",
    ]
    assert pipeline[-3] == {"$skip": 24}
    assert pipeline[-2] == {"$limit": 24}
    assert pipeline[-4]["$sort"] == {"_catalog_shuffle_score": 1, "_id": 1}
    assert pipeline == build_alphabetical_pipeline({}, 24, 24, ["title", "name"], sort="popular", shuffle_slot=10)
    assert pipeline[:-3] == build_alphabetical_pipeline({}, 0, 12, ["title", "name"], sort="popular", shuffle_slot=10)[:-3]
    assert pipeline != build_alphabetical_pipeline({}, 24, 24, ["title", "name"], sort="popular", shuffle_slot=11)
    weight = pipeline[1]["$set"]["_catalog_weight"]
    assert weight == {"$add": [1, {"$sqrt": {"$max": [0, {
        "$convert": {"input": "$views", "to": "long", "onError": 0, "onNull": 0},
    }]}}]}
    assert "$toHashedIndexKey" in repr(pipeline)
    assert "_alphabet_sort" not in repr(pipeline)
    assert pipeline[2]["$set"]["_catalog_shuffle_score"] == {
        "$divide": [{"$multiply": [-1, {"$ln": "$_catalog_shuffle_uniform"}]}, "$_catalog_weight"],
    }
    assert pipeline[-1]["$project"] == {
        "_catalog_weight": 0, "_catalog_shuffle_uniform": 0, "_catalog_shuffle_score": 0, "modules": 0,
    }


def test_kvn_popularity_weights_semifinalists_without_fixed_groups_or_views():
    pipeline = build_alphabetical_pipeline(
        {}, 24, 24, ["title", "name"], sort="kvn_popular", popular_team_ids=["finalist", "semifinalist"], shuffle_slot=10,
    )
    assert pipeline[1]["$set"]["_catalog_weight"] == {
        "$cond": [{"$in": ["$_id", ["finalist", "semifinalist"]]}, 16, 1],
    }
    assert pipeline[-4]["$sort"] == {"_catalog_shuffle_score": 1, "_id": 1}
    assert pipeline[-3] == {"$skip": 24}
    assert "$views" not in repr(pipeline)


def test_kvn_popularity_reads_any_major_league_semifinal_or_final(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from services import crud

    cursor = SimpleNamespace(to_list=AsyncMock(return_value=[]))
    teams = SimpleNamespace(count_documents=AsyncMock(return_value=0), aggregate=AsyncMock(return_value=cursor))
    participations = SimpleNamespace(distinct=AsyncMock(return_value=["team-1", None]))
    db = SimpleNamespace(teams=teams, participations=participations)
    monkeypatch.setattr(crud, "get_db", AsyncMock(return_value=db))

    result = asyncio.run(crud.list_alphabetical_content("teams", 0, 24, sort="kvn_popular"))

    participations.distinct.assert_awaited_once_with("team_id", {
        "tournament_slug": "vl-kvn", "season_status": {"$ne": "archived"},
        "$or": [
            {"kind": "game", "stage_code": {"$in": ["1/2", "final"]}},
            {"kind": "season", "best_stage_code": {"$in": ["1/2", "final"]}},
        ],
    })
    pipeline = teams.aggregate.call_args.args[0]
    assert pipeline[1]["$set"]["_catalog_weight"] == {
        "$cond": [{"$in": ["$_id", ["team-1"]]}, 16, 1]
    }
    assert result["items"] == []


def test_alphabetical_pipeline_requires_a_display_field():
    with pytest.raises(ValueError):
        build_alphabetical_pipeline({}, 0, 10, [])


def test_alphabet_availability_pipeline_uses_the_same_display_fields():
    pipeline = build_alphabet_availability_pipeline(
        {"status": "published"}, ["title", "name"]
    )

    assert pipeline[0] == {"$match": {"status": "published"}}
    assert pipeline[-1] == {
        "$group": {"_id": {"$substrCP": ["$_alphabet_sort_value", 0, 1]}}
    }
    serialized = repr(pipeline[1])
    assert "$title" in serialized
    assert "$name" in serialized


@pytest.mark.parametrize("initial, expected", [
    ("а", "А"), ("Ё", "Ё"), ("A", "other"), ("2", "other"),
    ("+", "other"), ("#", "other"), ("", None),
])
def test_alphabet_filter_classifies_initials(initial, expected):
    assert alphabet_filter_for_initial(initial) == expected


def test_query_builder_treats_search_and_letter_as_literal_text():
    query = build_query(search="[", search_fields=["title"], letter=".")

    assert query["$or"][0]["title"]["$regex"] == r"\["
    assert query["title"]["$regex"] == r"^\."


def test_query_builder_treats_e_and_yo_as_equivalent_in_text_search():
    query = build_query(search="звезды", search_fields=["title"])

    assert query["$or"][0]["title"]["$regex"] == "зв[её]зды"


@pytest.mark.parametrize("title", ["Comedy Club", "2x2", "+7", "#Команда"])
def test_query_builder_groups_latin_digits_and_symbols(title):
    query = build_query(letter="other")
    pattern = query["title"]["$regex"]

    assert re.search(pattern, title)


def test_query_builder_excludes_cyrillic_from_other_group():
    query = build_query(letter="other")

    assert not re.search(query["title"]["$regex"], "Команда")

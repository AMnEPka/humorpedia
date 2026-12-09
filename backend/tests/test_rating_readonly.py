"""Anonymous rating reads must not initialize persistent aggregates."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest


class ReadOnlyCollection:
    def __init__(self, document=None, votes=()):
        self.document = deepcopy(document)
        self.votes = list(votes)

    async def find_one(self, query):
        return deepcopy(self.document)

    async def update_one(self, *args, **kwargs):
        raise AssertionError("Rating GET must not write a baseline")

    async def aggregate(self, pipeline):
        async def to_list(limit):
            return [{"sum":sum(self.votes), "count":len(self.votes)}] if self.votes else []
        return SimpleNamespace(to_list=to_list)


@pytest.mark.parametrize(
    "entity_type,collection,expected_imported,expected_baseline",
    [
        ("article", "articles", 8.8, 7.8),
        ("person", "people", 8.0, 7.6),
        ("team", "teams", 7.7, 7.0),
        ("show", "shows", 8.3, 7.3),
    ],
)
@pytest.mark.parametrize("existing", [False, True])
def test_rating_snapshot_is_readonly_and_existing_baseline_stays_authoritative(
    entity_type, collection, expected_imported, expected_baseline, existing,
):
    from services.ratings import get_rating_snapshot
    entity = {"_id":"one", "status":"published", "rating":8.0, "votes_count":3}
    baseline = {"_id":entity_type+":one", "sum":18.0, "count":3} if existing else None
    database = SimpleNamespace(**{collection:ReadOnlyCollection(entity)}, rating_baselines=ReadOnlyCollection(baseline), rating_votes=ReadOnlyCollection(votes=[10]))
    before = deepcopy((getattr(database,collection).document, database.rating_baselines.document, database.rating_votes.document))
    async def check():
        first = await get_rating_snapshot(database, entity_type, "one", "anonymous")
        second = await get_rating_snapshot(database, entity_type, "one", "anonymous")
        assert first == second == {
            "average": expected_baseline if existing else expected_imported,
            "votes_label": "менее 50 голосов",
            "my_score": None,
        }
    asyncio.run(check())
    assert (getattr(database,collection).document, database.rating_baselines.document, database.rating_votes.document) == before

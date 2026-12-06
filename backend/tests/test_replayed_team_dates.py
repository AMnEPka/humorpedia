import pytest

from scripts.restore_replayed_team_dates import date_change


ORIGINAL = {
    "_id": "test-team",
    "slug": "test-team",
    "created_at": "2026-12-02T13:00:00.000000+00:00",
    "published_at": "2026-12-02T13:00:00.002000+00:00",
}


def test_recreated_team_recovers_both_dates_and_repeat_is_empty():
    replay = {"created_at": "2026-12-06T14:00:00.100000+00:00",
              "published_at": "2026-12-06T14:00:00.101000+00:00"}
    change = date_change(replay, ORIGINAL)
    assert change["before"] == replay
    assert change["after"] == {key: ORIGINAL[key] for key in replay}
    assert date_change(change["after"], ORIGINAL) is None


def test_preserves_an_independently_set_publication_date():
    edited = {"created_at": "2026-12-06T14:00:00+00:00", "published_at": "2026-12-07T00:00:00+00:00"}
    with pytest.raises(ValueError, match=ORIGINAL["slug"]):
        date_change(edited, ORIGINAL)

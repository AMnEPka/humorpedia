import copy

import pytest

from scripts.restore_kvn_archived_quotes import champions_modules, team_modules


def test_timelines_follow_each_intro_and_do_not_overwrite_edits_on_retry():
    headings = ["Восьмидесятые", "Девяностые", "Нулевые", "Десятые", "Двадцатые"]
    original = [{"id": str(i), "type": "text_block", "order": i, "data": {"title": title, "content": "Вступление"}}
                for i, title in enumerate(headings, 1)]
    blocks = [{"after_module_id": m["id"], "title": m["data"]["title"], "events": [{"title": "Чемпион"}]} for m in original]
    spec = {"id": "champions", "blocks": blocks}
    saved = copy.deepcopy(original)
    restored = champions_modules(original, spec)
    assert original == saved
    assert [m["type"] for m in restored] == ["text_block", "timeline"] * 5
    assert [m["title"] for m in restored[1::2]] == headings
    assert restored == champions_modules(restored, spec)
    edited = copy.deepcopy(restored)
    edited[1]["data"]["events"][0]["title"] = "Редакторское уточнение"
    with pytest.raises(ValueError):
        champions_modules(edited, spec)


def test_typo_changes_only_the_existing_phrase_once():
    modules = [{"id": "history", "type": "text_block", "data": {"content": "<blockquote>Мы вместе в сами!</blockquote>"}}]
    spec = {"module_id": "history", "before": "вместе в сами", "after": "вместе с вами"}
    fixed = team_modules(modules, spec)
    assert fixed[0]["data"]["content"] == "<blockquote>Мы вместе с вами!</blockquote>"
    assert team_modules(fixed, spec) == fixed
    modules[0]["data"]["content"] *= 2
    with pytest.raises(ValueError):
        team_modules(modules, spec)

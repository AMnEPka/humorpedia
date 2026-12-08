from services.html_projection import project_html, SafeHTML, TABLE_SCROLL_START


def test_video_only_keeps_safe_public_links_and_wide_tables_have_focusable_wrappers():
    result = project_html(
        '<iframe src="https://www.youtube.com/embed/abcdefGhijk" onload="bad()"></iframe>'
        '<iframe src="https://evil.test/embed/abcdefGhijk"></iframe>'
        '<table><tr><td>Score</td></tr></table>'
    )
    assert 'href="https://www.youtube.com/watch?v=abcdefGhijk"' in result
    assert 'role="region" aria-label="Таблица" tabindex="0"><table>' in result
    assert result.endswith("</table></div>")
    assert all(forbidden not in result for forbidden in ("iframe", "onload", "evil.test"))


def test_table_structure_spans_and_inline_links_are_preserved():
    source = '<table><thead><tr><th rowspan="2" colspan="3">A</th></tr></thead><tbody><tr><td><a id="one" href="/kvn/teams/one">One &amp; two</a></td></tr></tbody></table>'
    result = project_html(source)
    assert isinstance(result, SafeHTML)
    assert result == TABLE_SCROLL_START + source + "</div>"


def test_active_tags_attributes_urls_and_editor_markup_do_not_survive():
    result = project_html('<p onclick="bad()">Public<script>SECRET</script><svg><a href="/secret">SECRET SVG</a></svg><a href="javascript:bad()">Label</a><iframe>SECRET iframe</iframe></p>')
    assert result == '<p>Public<a>Label</a></p>'
    assert 'SECRET' not in result and 'onclick' not in result


def test_unbalanced_markup_is_closed_and_escaped_text_is_not_reactivated():
    assert project_html('<p><strong>Text &lt;script&gt;') == '<p><strong>Text &lt;script&gt;</strong></p>'
    assert project_html('<a href="https://user:password@example.com">X</a>') == '<a>X</a>'
    assert project_html('<th rowspan="bad" style="color:red">X</th>') == '<th>X</th>'

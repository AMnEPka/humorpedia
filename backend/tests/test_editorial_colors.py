from services.editorial_colors import clean_editorial_fields, strip_html_colors
from services.modx_content import clean_html


def test_html_colors_only_change_colour_declarations_and_keep_links_and_text():
    original = """<li><a href='/Asia?x=color:red&amp;b=2' style="COLOR:#202122 !important; font-weight:600">Азия MIX</a>
<FONT color=red size=3><strong>КВН</strong></FONT><mark data-color="green" style='background-color:green;color:inherit'>1</mark></li>"""
    result = strip_html_colors(original)
    assert result == original.replace("COLOR:#202122 !important;", "").replace(" color=red", "").replace(";color:inherit", ";")
    assert strip_html_colors(result) == result
    assert clean_html('<span style="color: red">Текст</span>') == "<span>Текст</span>"


def test_css_in_source_preserves_tables_strings_and_graphics():
    source = """<style>.table{background:url('a;color:red');border-color:blue;COLOR: red}.note { color:green!important; padding: 1px}</style>
<div class='text-lg text-red-500 dark:text-[#ffeeaa] text-left rounded'>Hi</div>
<svg><path style='color:blue'/></svg><font color='teal'>end</font>"""
    assert strip_html_colors(source) == source.replace("COLOR: red", "").replace(" color:green!important;", "").replace(
        " text-red-500 dark:text-[#ffeeaa]", "").replace(" color='teal'", "")


def test_unrelated_fields_and_archival_markup_are_preserved():
    source = """<p class="text-left text-sm" data-x='color: red' style='border-color: blue'>Привет &amp; мир</p>"""
    assert strip_html_colors(source) == source
    colored = '<span style="-webkit-text-fill-color: red">X</span>'
    assert clean_editorial_fields({"facts": {"f": colored}, "modules": [{"data": {"rows": [[colored]]}}],
                                  "sources": [colored]}) == {
        "facts": {"f": "<span>X</span>"}, "modules": [{"data": {"rows": [["<span>X</span>"]]}}],
        "sources": [colored],
    }


def test_unquoted_attributes_keep_entity_encoded_whitespace_inside_their_value():
    value = "<p class=text-red-500&#32;text-sm&#32;text-left>X</p>"
    assert strip_html_colors(value) == '<p class="text-sm text-left">X</p>'
    assert strip_html_colors('<i class="text-[red] text-[16px]">X</i>') == '<i class="text-[16px]">X</i>'

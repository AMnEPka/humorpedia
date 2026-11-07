"""MODX TV values must resolve independently of SQL table order. No database."""
import pytest

from services.modx_dump import load_modx_site


RESOURCES = (
    "INSERT INTO `modx_site_content` (`id`,`pagetitle`,`uri`,`content`) VALUES "
    "(1,'First','first.html','first body'),(2,'Second','second.html','second body');\n"
)
DEFINITIONS = "INSERT INTO `modx_site_tmplvars` (`id`,`name`) VALUES (7,'config'),(8,'tags');\n"
VALUES = (
    "INSERT INTO `modx_site_tmplvar_contentvalues` (`id`,`tmplvarid`,`contentid`,`value`) VALUES "
    "(1,7,1,'[{\"MIGX_formname\":\"text\",\"content\":\"body\"}]'),"
    "(2,8,1,'2||1'),(3,999,1,'unknown TV'),(4,7,2,'[]'),(5,7,404,'orphan');\n"
)
TAGS = (
    "INSERT INTO `modx_tagger_tag_resources` (`resource`,`tag`) VALUES (1,1),(1,2);\n"
    "INSERT INTO `modx_tagger_tags` (`id`,`tag`) VALUES (1,'One'),(2,'Two');\n"
)


@pytest.mark.parametrize('parts', [
    (RESOURCES, VALUES, DEFINITIONS),
    (VALUES, DEFINITIONS, RESOURCES),
    (DEFINITIONS, RESOURCES, VALUES),
], ids=['normalized-values-before-definitions', 'values-before-resources', 'definitions-first'])
def test_tv_names_migx_and_tag_order_survive_sql_insert_order(tmp_path, parts):
    dump = tmp_path / 'source.sql'
    dump.write_text(''.join(parts) + TAGS, encoding='utf-8')

    site = load_modx_site(str(dump))

    assert site.migx_sections(1) == [{'MIGX_formname': 'text', 'content': 'body'}]
    assert site.tv(1, '999') == 'unknown TV'
    assert site.tags_of(1) == ['Two', 'One']
    assert site.resource_by_uri('/first')['id'] == 1
    assert 404 not in site.tv_values


def test_late_tv_resolution_keeps_resource_filter_and_heavy_column_policy(tmp_path):
    dump = tmp_path / 'source.sql'
    dump.write_text(VALUES + RESOURCES + DEFINITIONS, encoding='utf-8')

    site = load_modx_site(str(dump), keep_content_for=lambda resource: resource['id'] == 1)

    assert site.migx_sections(1) == [{'MIGX_formname': 'text', 'content': 'body'}]
    assert site.resources[1]['content'] == 'first body'
    assert 'content' not in site.resources[2]
    assert 2 not in site.tv_values

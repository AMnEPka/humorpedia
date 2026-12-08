from services.legacy_special_archives import (
    parse_chunk_calls,
    parse_episode_archive,
    parse_ultimate_collection,
)


def test_parse_chunk_calls_keeps_html_values_and_unquoted_numbers():
    source = (
        'prefix [[$kontakt? &num=93 '
        '&fio=`<a href="people/guest.html" title="A > B">Гость &amp; друг</a>` '
        '&q1=`Кто?`]] suffix [[$plain]] [[!$uncached]]'
    )

    calls = parse_chunk_calls(source)

    assert calls == [
        {
            "name": "kontakt",
            "params": {
                "num": "93",
                "fio": '<a href="people/guest.html" title="A > B">Гость &amp; друг</a>',
                "q1": "Кто?",
            },
            "offset": source.index("[[$kontakt"),
        },
        {"name": "plain", "params": {}, "offset": source.index("[[$plain")},
        {"name": "uncached", "params": {}, "offset": source.index("[[!$uncached")},
    ]


def test_parse_chunk_calls_ignores_modx_looking_text_inside_scripts():
    source = '<script>const example = "[[$kontakt? &num=1]]";</script>[[$actual]]'

    calls = parse_chunk_calls(source)

    assert [call["name"] for call in calls] == ["actual"]


def test_script_span_uses_exact_html_tag_boundary():
    for label in ('</script-template>', '</script:template>'):
        source = ('<script type="text/javascript">const label = "' + label + '"; '
                  'const example = "[[$example]]";</script>[[$actual]]')
        assert [call['name'] for call in parse_chunk_calls(source)] == ['actual']
    source = '<script-template>[[$actual]]</script-template>'
    assert [call['name'] for call in parse_chunk_calls(source)] == ['actual']


def test_script_span_accepts_html_whitespace_slash_and_eof():
    for closing in ('</script>', '</script \t\r\n\f archive>', '</script/>'):
        source = '<script>const example = "[[$example]]";' + closing + '[[$actual]]'
        assert [call['name'] for call in parse_chunk_calls(source)] == ['actual']
    assert parse_chunk_calls('<script>const example = "[[$example]]";') == []


def test_parse_contacts_preserves_duplicate_numbers_and_question_gaps():
    chunks = {
        "kontakty": "[[$kontakt 1-20]][[$kontakt 21-40]]",
        "kontakt 1-20": (
            '[[$kontakt? &num=6 &fio=`<a href="people/anna.html">Анна</a>` '
            '&q1=`Вопрос?` &a1=`Ответ` &q2=`` &a2=`` &q3=`Без ответа`]]'
        ),
        "kontakt 21-40": '[[$kontakt? &num=6 &fio=`Борис` &q1=`Другой?` &a1=`Да`]]',
    }

    episodes = parse_episode_archive(chunks, "kontakty")

    assert len(episodes) == 2
    assert [episode["episode_number"] for episode in episodes] == [6, 6]
    assert [episode["_id"] for episode in episodes] == [
        "legacy:kontakty:kontakt 1-20:0",
        "legacy:kontakty:kontakt 21-40:0",
    ]
    first = episodes[0]
    assert first["guest"] == "Анна"
    assert first["guest_url"] == "people/anna.html"
    assert first["questions"] == [
        {
            "id": "main-1",
            "round": "main",
            "order": 1,
            "text": "Вопрос?",
            "answer": "Ответ",
            "start_seconds": None,
            "end_seconds": None,
        },
        {
            "id": "main-3",
            "round": "main",
            "order": 3,
            "text": "Без ответа",
            "answer": None,
            "start_seconds": None,
            "end_seconds": None,
        },
    ]
    assert first["source_url"] is None and first["origin"] == "legacy"
    assert first["legacy_source"] == {
        "chunk": "kontakt 1-20",
        "call_index": 0,
        "params": {
            "num": "6",
            "fio": '<a href="people/anna.html">Анна</a>',
            "q1": "Вопрос?",
            "a1": "Ответ",
            "q2": "",
            "a2": "",
            "q3": "Без ответа",
        },
    }


def test_parse_gromkiy_vopros_preserves_extra_round_and_missing_answers():
    chunks = {
        "vopros-core": "[[$vopros_1-15]] [[$vopros_16-30]]",
        "vopros_1-15": (
            '[[$vopros? &num=66 &fio=`Гость` &q1=`Основной` &a1=`Ответ` '
            '&q2=`-` &a2=`-` &s1=`Дополнительный`]]'
        ),
        "vopros_16-30": '[[$vopros? &num=66 &fio=`Гость 2` &q1=`Второй`]]',
    }

    episodes = parse_episode_archive(chunks, "gromkiy-vopros")

    assert len(episodes) == 2
    assert [episode["episode_number"] for episode in episodes] == [66, 66]
    assert episodes[0]["questions"] == [
        {
            "id": "main-1",
            "round": "main",
            "order": 1,
            "text": "Основной",
            "answer": "Ответ",
            "start_seconds": None,
            "end_seconds": None,
        },
        {
            "id": "extra-1",
            "round": "extra",
            "order": 1,
            "text": "Дополнительный",
            "answer": None,
            "start_seconds": None,
            "end_seconds": None,
        },
    ]


def test_parse_ultimate_collection_keeps_tab_group_card_order_and_scripts_inert():
    chunks = {
        "ultimate1": (
            "<button onclick=\"openCity(event, 'top')\">Легенды КВН</button>"
            "<button onclick=\"openCity(event, 'vl2023')\">Высшая лига 2023</button>"
            "[[$ultimate_top]][[$ultimate_vl2023]]"
        ),
        "ultimate_top": (
            '[[$ultimate_adder? &image=`images/top/1.jpg` '
            '&link=`https://humorpedia.ru/people/guest.html` &fio=`Гость`]]'
        ),
        "ultimate_vl2023": (
            "<h4 align=\"center\">Команда А</h4>"
            '[[$ultimate_adder? &image=`images/a/1.jpg` &link=`#` &fio=`<b>Имя</b>`]]'
            "<script>const fake = '[[$ultimate_adder? &fio=`Не карточка`]]';</script>"
            "<h4 align=\"center\">Команда Б</h4>"
            '[[$ultimate_adder? &image=`images/b/1.jpg` &link=`team/b.html` &fio=`Борис`]]'
        ),
        "ultimate_adder": '<div>[[+image]][[+link]][[+fio]]</div>',
    }

    collection = parse_ultimate_collection(chunks)

    assert [tab["id"] for tab in collection["tabs"]] == ["top", "vl2023"]
    assert collection["tabs"][0] == {
        "id": "top",
        "title": "Легенды КВН",
        "groups": [
            {
                "title": "Легенды КВН",
                "cards": [
                    {
                        "name": "Гость",
                        "image": "images/top/1.jpg",
                        "url": "https://humorpedia.ru/people/guest.html",
                    }
                ],
            }
        ],
    }
    assert [group["title"] for group in collection["tabs"][1]["groups"]] == [
        "Команда А",
        "Команда Б",
    ]
    assert [card["name"] for group in collection["tabs"][1]["groups"] for card in group["cards"]] == [
        "Имя",
        "Борис",
    ]
    assert collection["tabs"][1]["groups"][0]["cards"][0]["url"] == "#"

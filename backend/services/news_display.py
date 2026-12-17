"""News read model shared by public HTML and the JSON API."""
import re

from services.html_text import plain_text


# Related events are selected explicitly. Dates, tags and team names alone are ambiguous.
OUTCOMES = {
    "sostav-golosyashchego-kivina": (
        "/news/rezultaty-golosyashchego-kivina-2024", "Результаты «Голосящего КиВиНа 2024»"),
    "bilety-na-final-kvn": (
        "/news/yuriken-stali-chempionami-vysshey-ligi-kvn-2024", "Итоги финала Высшей лиги 2024"),
    "data-finala-premer-ligi-kvn": (
        "/kvn/premier-liga/pl-2024", "Итоги финала Премьер-лиги 2024"),
    "skoro-proydet-final-pervoy-ligi": (
        "/news/itogi-finala-pervoy-ligi-2024", "Итоги финала Первой лиги 2024"),
    "segodnya-sostoitsya-final-pervoy-ligi": (
        "/news/itogi-finala-pervoy-ligi-2024", "Итоги финала Первой лиги 2024"),
    "final-mezhdunarodnoy-ligi": (
        "/news/dalnevostochnye-vorota-stali-chempionami-mezhdunarodnoy-ligi", "Итоги финала Международной лиги 2024"),
    "semki-shou-zvezdy-proydut-v-dekabre": (
        "/news/zvezdy-novogodniy-kubok-itogi", "Итоги Новогоднего кубка «Звёзд»"),
    "30-dekabrya-vyydet-novogodniy-vypusk-shou-zvezdy": (
        "/news/zvezdy-novogodniy-kubok-itogi", "Итоги Новогоднего кубка «Звёзд»"),
    "vtoroy-sezon-show-zvezdy": (
        "/news/ivan-abramov-pobeditel-vtorogo-sezona-shou-zvezdy", "Итоги второго сезона «Звёзд»"),
    "sostavy-polufinalov-vysshey-ligi-kvn": (
        "/kvn/vl-kvn/vl-2025", "Результаты полуфиналов Высшей лиги 2025"),
    "efir-vysshey-ligi-kvn": (
        "/news/sbornaya-rudn-i-donetskiy-kryazh-nabrali-odinakovoe-kolichestvo-ballov-v-chetvertfinale", "Итоги заключительного четвертьфинала Высшей лиги 2025"),
    "kvn-1league": (
        "/news/vse-polufinalisty-pervoy-ligi-kvn", "Итоги четвертьфиналов Первой лиги 2025"),
    "final-premier-ligi-kvn-2026": (
        "/kvn/premier-liga/pl-2026", "Протокол финала Премьер-лиги 2026"),
    "final-pervoy-ligi-kvn-2026": (
        "/kvn/1l-kvn/1l-2026", "Протокол финала Первой лиги 2026"),
}


def publication_order():
    # Imported timestamps may be ISO strings, whereas the editor can supply BSON dates.
    return [
        {"$addFields": {"_home_date": {"$convert": {
            "input": "$published_at", "to": "date", "onError": None, "onNull": None,
        }}}},
        {"$sort": {"_home_date": -1, "_id": 1}},
    ]


def _key(html):
    return "".join(plain_text(html).casefold().split())


def repeated_excerpt(doc):
    """Never remove a body paragraph or its links. Ignore withdrawn/collapsed modules."""
    lead = _key(doc.get("excerpt"))
    if not lead:
        return False
    modules = doc.get("modules") or []
    parts = []
    for module in sorted(modules, key=lambda m: m.get("order") or 0):
        data = module.get("data") or {}
        if (module.get("type") in {"text_block", "html"} and module.get("visible") is not False
                and not data.get("collapsed")):
            parts.append(data.get("content") or "")
    if not modules:
        parts.append(doc.get("content") or "")
    body = "\n".join(parts)
    # Imports may abbreviate several consecutive paragraphs in one description.
    prefix = lead.removesuffix("…").removesuffix("...")
    if len(prefix) >= 30 and _key(body).startswith(prefix):
        return True
    return any(lead == _key(p) for p in re.split(r"</?(?:p|div)\b[^>]*>", body, flags=re.I))


def news_display(doc):
    display = {}
    if repeated_excerpt(doc):
        display["hide_duplicate_excerpt"] = True
    outcome = OUTCOMES.get(doc.get("slug"))
    if outcome:
        display["result_link"] = {"href": outcome[0], "title": outcome[1]}
    return display

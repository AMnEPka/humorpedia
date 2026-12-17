"""Pure, guarded corrections for two published news items; performs no I/O.

Approved snapshots: eight-vps.json.gz and eight-local.json.gz (17.12.2026).
Digests are SHA256 of exact UTF-8 string values, without HTML normalization.
Winter Cup dates were approved against the sources provided for this task:
https://t.me/s/punkinside?before=5876
https://premierliga.ru/netcat_files/86/58/reglament_winter_cup_2025.pdf#page=5
"""

from hashlib import sha256

# Fingerprint order: content, excerpt, modules.0.data.content.
_STATES = {'vse-polufinalisty-pervoy-ligi-kvn': {'before': (('981bc95484f39ac48456b12855e023c27e6246d97e6973da942dad0eea1cb439',
                                                   'b1c925f766b2a722cb1cae177242141bdc450dbe8775fafe723e055bcf9a6784',
                                                   '981bc95484f39ac48456b12855e023c27e6246d97e6973da942dad0eea1cb439'),),
                                       'after': (('b65a2646fb4960f50d119df30c6bb1313169d8d237efc9253843227799c1e4f8',
                                                  'b1c925f766b2a722cb1cae177242141bdc450dbe8775fafe723e055bcf9a6784',
                                                  'b65a2646fb4960f50d119df30c6bb1313169d8d237efc9253843227799c1e4f8'),)},
 'anton-shastun-i-drugie-snyalis-v-reklame-zimnego-kubka-rpl': {'before': (('706093a5f7fe67d7a00eb4a15d3dc31af360670f4f1311e8a5e0ae5c80ca94ef',
                                                                            'd66787d5b5937ec36007428cf7d77e994f509b14ff75595073ae6cb46eaa1bd7',
                                                                            '706093a5f7fe67d7a00eb4a15d3dc31af360670f4f1311e8a5e0ae5c80ca94ef'),),
                                                                'after': (('49e868644400abf196474dce15d4cb7e3ba90cd352a4640e81c80a997a4ce3ce',
                                                                           '87e9e08644bcd6a3489c41db52d5695d3a1274004c233693bfccb051cc7c3a42',
                                                                           '49e868644400abf196474dce15d4cb7e3ba90cd352a4640e81c80a997a4ce3ce'),)}}

_REPLACEMENTS = {'vse-polufinalisty-pervoy-ligi-kvn': [('Результаты полуфинальных игр', 'Результаты четвертьфинальных игр')],
 'anton-shastun-i-drugie-snyalis-v-reklame-zimnego-kubka-rpl': [('В феврале пройдёт футбольный турнир от '
                                                                 'Winline.',
                                                                 'В Абу-Даби пройдёт Зимний кубок РПЛ.'),
                                                                ('Турнир пройдёт со 2 по 14 февраля 2024 '
                                                                 'года в городе Абу-Даби.',
                                                                 'Турнир пройдёт с 30 января по 11 февраля '
                                                                 '2025 года.')]}


def news_correction(doc):
    """Return changed dot-path values, or {} for unrelated/already-corrected news.

    A targeted document with edited text, a partial correction, an unexpected
    module layout or a non-published status raises ValueError. The caller owns
    database writes and must compare these original fields atomically on write.
    Missing status is accepted for the supplied published-only projections.
    Publication dates and every unlisted field are left untouched.
    """
    slug = doc.get("slug")
    if slug not in _STATES:
        return {}
    if "status" in doc and doc["status"] != "published":
        raise ValueError(f"{slug}: expected a published news item")
    modules = doc.get("modules")
    if (not isinstance(modules, list) or len(modules) != 1
            or not isinstance(modules[0], dict)
            or modules[0].get("type") != "text_block"
            or modules[0].get("visible") is False
            or modules[0].get("enabled") is False):
        raise ValueError(f"{slug}: unexpected text module layout")
    data = modules[0].get("data")
    if not isinstance(data, dict):
        raise ValueError(f"{slug}: missing text module data")
    values = (doc.get("content"), doc.get("excerpt"), data.get("content"))
    if not all(isinstance(value, str) for value in values):
        raise ValueError(f"{slug}: expected string content and excerpt")
    if values[0] != values[2]:
        raise ValueError(f"{slug}: content and text_block differ")
    fingerprint = tuple(sha256(value.encode("utf-8")).hexdigest() for value in values)
    states = _STATES[slug]
    if fingerprint in states["after"]:
        return {}
    if fingerprint not in states["before"]:
        raise ValueError(f"{slug}: published fields changed since the approved snapshots")
    content, excerpt, _ = values
    for old, new in _REPLACEMENTS[slug]:
        if content.count(old) != 1:
            raise ValueError(f"{slug}: expected one exact content match")
        content = content.replace(old, new, 1)
        if slug == "anton-shastun-i-drugie-snyalis-v-reklame-zimnego-kubka-rpl":
            if excerpt.count(old) != 1:
                raise ValueError(f"{slug}: expected one exact excerpt match")
            excerpt = excerpt.replace(old, new, 1)
    changed = {"content": content, "modules.0.data.content": content}
    if excerpt != values[1]:
        changed["excerpt"] = excerpt
    return changed

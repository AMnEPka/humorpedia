"""Единые подписи обычных этапов КВН без изменения исходных данных."""
import re


_STAGES = {
    "1/8": "1/8 финала", "1/8 финала": "1/8 финала",
    "1/4": "1/4 финала", "1/4 финала": "1/4 финала",
    "четвертьфинал": "1/4 финала", "четвертьфиналы": "1/4 финала", "четвертьфинала": "1/4 финала",
    "1/2": "1/2 финала", "1/2 финала": "1/2 финала",
    "полуфинал": "1/2 финала", "полуфиналы": "1/2 финала", "полуфинала": "1/2 финала",
    "финал": "Финал",
}
_ORDINALS = (
    ("Первый", "Первая"), ("Второй", "Вторая"), ("Третий", "Третья"),
    ("Четвёртый", "Четвёртая"), ("Пятый", "Пятая"), ("Шестой", "Шестая"),
    ("Седьмой", "Седьмая"), ("Восьмой", "Восьмая"), ("Девятый", "Девятая"),
    ("Десятый", "Десятая"),
)
_NUMBERED = {form.lower().replace("ё", "е"): pair for pair in _ORDINALS for form in pair}


def kvn_stage_label(value, *, numbered=False):
    if not isinstance(value, str):
        return value
    name = " ".join(value.lower().replace("ё", "е").split())
    name = re.sub(r"\s*/\s*", "/", name)
    if name in _STAGES:
        return _STAGES[name]
    match = re.fullmatch(r"(\S+)(?: игра)? (.+)", name) if numbered else None
    if match and match[1] in _NUMBERED and match[2] in _STAGES:
        stage = _STAGES[match[2]]
        masculine, feminine = _NUMBERED[match[1]]
        return f"{masculine} финал" if stage == "Финал" else f"{feminine} {stage}"
    return value

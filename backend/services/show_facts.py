"""Display-only additions to show profiles. Never persist inferred or computed fields."""
from datetime import datetime, timedelta, timezone

from services.show_reference import SHOW_REFERENCE


def _updated(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone(timedelta(hours=3))).strftime("%d.%m.%Y")
    except (ValueError, TypeError, OverflowError):
        return ""


def public_show_facts(show):
    facts = dict(show.get("facts") or {})
    labels = {label.strip().casefold() for label, value in facts.items() if str(value or "").strip()}
    path = show.get("full_path") or (show.get("slug") if not show.get("parent_id") else "")
    channel, genre = SHOW_REFERENCE.get((path or "").strip("/"), ("", ""))

    if not labels.intersection({"канал", "телеканал", "канал и платформа", "телеканалы", "каналы"}):
        # Legacy TV records use «Платформа» even for a single television network.
        platform = facts.get("Платформа")
        if isinstance(platform, str) and platform.startswith(("Телеканал ", "СТС, ")):
            label = "Канал и платформа" if "," in platform else "Канал"
            facts = {label if k == "Платформа" else k:
                     v.removeprefix("Телеканал ") if k == "Платформа" else v for k, v in facts.items()}
        elif channel and "платформа" not in labels:
            streaming = channel.startswith(("YouTube", "VK", "RUTUBE", "ТНТ Premier"))
            facts["Платформа" if streaming else "Канал"] = channel
    if genre and not labels.intersection({"жанр", "жанры"}):
        facts["Жанр"] = genre
    if not labels.intersection({"сведения обновлены", "данные актуальны на", "актуально на", "дата актуализации"}):
        if updated := _updated(show.get("updated_at")):
            facts["Сведения обновлены"] = updated
    return facts

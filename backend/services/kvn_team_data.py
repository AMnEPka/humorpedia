"""Shared read-only participant DTO used by KVN API and public HTML."""
import re
from services.content_visibility import visible_query
from services.show_teams import KVN_ONLY


def city_from_facts(facts: dict) -> str:
    """Extract city from team facts, handling various formats"""
    if not isinstance(facts, dict):
        return ""

    # Ищем город по разным вариантам ключей
    city_value = (
        facts.get("Город") or
        facts.get("город") or
        facts.get("Города") or
        facts.get("города") or
        ""
    )

    if not city_value:
        return ""

    # Если это строка, обрабатываем HTML и разделители
    if isinstance(city_value, str):
        # Удаляем HTML-теги (особенно <br>)
        cleaned = re.sub(r'<br\s*/?>', '\n', city_value, flags=re.IGNORECASE)
        cleaned = re.sub(r'<[^>]+>', '', cleaned).strip()

        # Разделяем по новой строке, запятой или слэшу
        cities = [
            c.strip()
            for c in re.split(r'[\n,;/]', cleaned)
            if c.strip()
        ]

        # Возвращаем все города через запятую
        return ', '.join(cities) if cities else ""

    return str(city_value).strip()



async def load_season_team_data(db, season_data: dict, *, editor: bool = False) -> dict:
    team_data = {}
    if season_data:
        team_slugs = set()

        # Собираем slug из winners
        for winner in season_data.get("winners", []):
            if isinstance(winner, str):
                if winner:
                    team_slugs.add(winner)
            elif isinstance(winner, dict):
                slug = winner.get("slug")
                if slug:
                    team_slugs.add(slug)

        # Собираем slug из all_teams
        for team in season_data.get("all_teams", []):
            if isinstance(team, str):
                if team:
                    team_slugs.add(team)
            elif isinstance(team, dict):
                slug = team.get("slug")
                if slug:
                    team_slugs.add(slug)

        # Собираем slug из stages -> games -> teams
        for stage in season_data.get("stages", []):
            for game in stage.get("games", []):
                for team in game.get("teams", []):
                    if isinstance(team, dict):
                        slug = team.get("team_slug")
                        if slug:
                            team_slugs.add(slug)

        # Загружаем данные команд одним запросом
        if team_slugs:
            teams_cursor = db.teams.find(
                visible_query({"slug": {"$in": list(team_slugs)}, **KVN_ONLY}, editor),
                {
                    "slug": 1,
                    "name": 1,
                    "title": 1,
                    "facts": 1,
                    "updated_at": 1
                }
            )
            teams_list = await teams_cursor.to_list(len(team_slugs))

            # Формируем словарь по slug
            for team in teams_list:
                slug = team.get("slug")
                if slug:
                    team_name = team.get("name") or team.get("title") or ""
                    city = city_from_facts(team.get("facts", {}))
                    team_data[slug] = {
                        "name": team_name,
                        "city": city,
                        "updated_at": team.get("updated_at")
                    }

    return team_data

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
PHOTOS_PATH = DATA_DIR / "player_photos.json"
INJURIES_PATH = DATA_DIR / "injuries_cache.json"

BASE_URL = "https://v3.football.api-sports.io"
SEASON = int(os.getenv("API_FOOTBALL_SEASON", "2026"))

LEAGUES = {
    "eng.1": 39,   # Premier League
    "esp.1": 140,  # LaLiga
    "fra.1": 61,   # Ligue 1
    "ger.1": 78,   # Bundesliga
    "ita.1": 135,  # Serie A
    "por.1": 94,   # Liga Portugal
}

TEAM_ALIASES = {
    "espanol": "espanyol",
    "ath-madrid": "atletico-madrid",
    "man-united": "manchester-united",
    "man-city": "manchester-city",
}


def slugify(value: str) -> str:
    norm = unicodedata.normalize("NFKD", value or "")
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    return TEAM_ALIASES.get(cleaned, cleaned)


def api_get(path: str, api_key: str) -> dict:
    req = Request(
        f"{BASE_URL}{path}",
        headers={
            "x-apisports-key": api_key,
            "Accept": "application/json",
        },
    )
    with urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def main() -> None:
    api_key = os.getenv("API_FOOTBALL_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta API_FOOTBALL_KEY en el entorno.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat()

    photos_db = load_json(PHOTOS_PATH, {"updated_at": now_iso, "players": {}})
    injuries_db = load_json(INJURIES_PATH, {"updated_at": now_iso, "leagues": {}})

    for league_slug, league_id in LEAGUES.items():
        injuries_db["leagues"].setdefault(league_slug, {"matches": {}, "teams": {}})

        try:
            inj_payload = api_get(f"/injuries?league={league_id}&season={SEASON}", api_key)
        except Exception as exc:
            print(f"[WARN] {league_slug} ({league_id}) injuries: {exc}")
            continue

        by_team: dict[str, list[dict]] = {}
        for item in inj_payload.get("response", []):
            player = item.get("player") or {}
            team = item.get("team") or {}
            fixture = item.get("fixture") or {}

            p_name = player.get("name") or ""
            p_id = player.get("id")
            t_name = team.get("name") or ""
            if not p_name or not t_name:
                continue

            t_slug = slugify(t_name)
            p_key = f"{league_slug}:{t_slug}:{slugify(p_name)}"

            if p_id:
                photos_db["players"][p_key] = {
                    "photo_url": f"https://media.api-sports.io/football/players/{p_id}.png",
                    "source": "api-football",
                    "player_id": p_id,
                }

            entry = {
                "name": p_name,
                "status": player.get("type") or "Lesionado",
                "reason": player.get("reason") or "",
                "fixture_id": fixture.get("id"),
                "photo_key": p_key,
            }
            by_team.setdefault(t_slug, []).append(entry)

        injuries_db["leagues"][league_slug]["teams"] = by_team

        try:
            pl_payload = api_get(f"/players?league={league_id}&season={SEASON}&page=1", api_key)
            for row in pl_payload.get("response", []):
                player = row.get("player") or {}
                p_name = player.get("name") or ""
                photo = player.get("photo")
                if not p_name or not photo:
                    continue
                for st in row.get("statistics", []):
                    t_name = (st.get("team") or {}).get("name") or ""
                    if not t_name:
                        continue
                    p_key = f"{league_slug}:{slugify(t_name)}:{slugify(p_name)}"
                    photos_db["players"][p_key] = {
                        "photo_url": photo,
                        "source": "api-football-players",
                        "player_id": player.get("id"),
                    }
        except Exception as exc:
            print(f"[WARN] {league_slug} ({league_id}) players p1: {exc}")

    photos_db["updated_at"] = now_iso
    injuries_db["updated_at"] = now_iso

    PHOTOS_PATH.write_text(json.dumps(photos_db, indent=2, ensure_ascii=False), encoding="utf-8")
    INJURIES_PATH.write_text(json.dumps(injuries_db, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Listo: {len(photos_db['players'])} fotos guardadas.")


if __name__ == "__main__":
    main()

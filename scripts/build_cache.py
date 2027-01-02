"""Genera data/player_photos.json y data/injuries_cache.json; falla si algo viene mal."""
import ast
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"
FPL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_PHOTO = "https://resources.premierleague.com/premierleague/photos/players/110x140/p{}.png"
ESPN_LEAGUES = ("esp.1", "fra.1", "ger.1", "ita.1", "por.1")


def app_dicts() -> dict:
    """Lee los alias de app.py sin ejecutarlo."""
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    found = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in ("ESPN_ALIASES", "FPL_TEAMS")
    }
    if len(found) != 2:
        raise RuntimeError("app.py no define ESPN_ALIASES y FPL_TEAMS")
    return found


def pedir(url: str, attempts: int = 3) -> dict:
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            if response.status_code == 429 or response.status_code >= 500:
                raise requests.ConnectionError(f"HTTP {response.status_code}")
            response.raise_for_status()
            body = response.json()
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt == attempts:
                raise RuntimeError(f"{url}: {error} tras {attempts} intentos") from error
            time.sleep(5 * attempt)
            continue
        if not isinstance(body, dict) or not body or body.get("errors"):
            raise RuntimeError(f"{url}: respuesta vacía o con errores: {str(body)[:200]}")
        return body


def premier(aliases: dict) -> tuple:
    body = pedir(FPL)
    clubs = {t["id"]: aliases["FPL_TEAMS"].get(t["name"], t["name"]) for t in body["teams"]}
    players = body["elements"]
    if len(clubs) < 18 or len(players) < 200:
        raise RuntimeError(f"FPL incompleto: {len(clubs)} clubes, {len(players)} jugadores")
    photos, injuries = {}, {}
    labels = {"i": "Lesionado", "d": "Duda", "s": "Suspendido"}
    for p in players:
        team, name = clubs[p["team"]], p["web_name"]
        if p.get("code"):
            photos.setdefault(team, {})[name] = FPL_PHOTO.format(p["code"])
        if p.get("status") in labels:
            injuries.setdefault(team, []).append(
                {"name": name, "status": labels[p["status"]], "detail": p.get("news") or ""}
            )
    return photos, injuries, len(clubs), len(players)


def espn(slug: str, aliases: dict) -> tuple:
    body = pedir(f"{ESPN}/{slug}/teams")
    clubs = [i["team"] for i in body["sports"][0]["leagues"][0]["teams"]]
    if len(clubs) < 16:
        raise RuntimeError(f"solo {len(clubs)} clubes")
    local = {v.casefold(): k for k, v in aliases["ESPN_ALIASES"].items()}
    photos, injuries, total, has_field, seasons = {}, {}, 0, False, set()
    for club in clubs:
        roster = pedir(f"{ESPN}/{slug}/teams/{club['id']}/roster")
        athletes = [
            a for entry in roster.get("athletes", []) for a in entry.get("items", [entry])
        ]
        if not athletes:
            raise RuntimeError(f"plantilla vacía: {club['displayName']}")
        seasons.add((roster.get("season") or {}).get("year"))
        total += len(athletes)
        team_photos, team_injuries = {}, []
        for a in athletes:
            name = a.get("displayName") or a.get("fullName")
            if not name:
                continue
            shot = a.get("headshot")
            url = shot.get("href") if isinstance(shot, dict) else shot
            if url:
                team_photos[name] = url
            has_field = has_field or "injuries" in a
            if a.get("injuries"):
                item = a["injuries"][0]
                team_injuries.append({
                    "name": name, "status": str(item.get("status") or "Baja reportada"),
                    "detail": str(item.get("shortComment") or ""),
                })
        names = {club["displayName"], club.get("shortDisplayName")}
        names.add(local.get(club["displayName"].casefold()))
        for team in filter(None, names):
            if team_photos:
                photos[team] = team_photos
            if team_injuries:
                injuries[team] = team_injuries
    print(f"{slug}: temporada según la fuente {sorted(s for s in seasons if s) or 'no indicada'}")
    if not has_field:
        print(f"AVISO {slug}: la fuente no trae el campo de bajas")
    return photos, injuries, len(clubs), total


def leer(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise RuntimeError(f"{path.name}: se esperaba un objeto JSON; no se sobrescribe")
    return data


def escribir(path: Path, data: dict):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, path)


def main() -> int:
    DATA.mkdir(exist_ok=True)
    aliases = app_dicts()
    photo_path, injury_path = DATA / "player_photos.json", DATA / "injuries_cache.json"
    old = leer(photo_path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    photos, injuries, errors = {}, {}, []
    for slug in ("eng.1", *ESPN_LEAGUES):
        try:
            p, i, clubs, players = premier(aliases) if slug == "eng.1" else espn(slug, aliases)
        except (RuntimeError, requests.RequestException, ValueError, KeyError,
                IndexError, TypeError, AttributeError) as error:
            errors.append(f"{slug}: {type(error).__name__}: {error}")
            continue
        count = sum(len(v) for v in p.values())
        print(f"{slug}: {clubs} clubes, {players} jugadores, {count} entradas de foto, "
              f"{sum(len(v) for v in i.values())} entradas de baja")
        before = (old.get("leagues") or {}).get(slug, {}).get("teams")
        if not count and before:
            errors.append(f"{slug}: 0 fotos y antes había; revisa la fuente")
        elif not count:
            print(f"AVISO {slug}: sin campo headshot en la fuente")
        photos[slug] = {"updated_at": now, "teams": p}
        injuries[slug] = {"updated_at": now, "teams": i}
    if errors:
        print("ERROR: no se escribió nada\n- " + "\n- ".join(errors), file=sys.stderr)
        return 1
    # Se conservan las entradas de fotos añadidas a mano fuera de "leagues"
    escribir(photo_path, {**old, "updated_at": now, "leagues": photos})
    escribir(injury_path, {"updated_at": now, "leagues": injuries})
    print("Caché actualizado")
    return 0


if __name__ == "__main__":
    sys.exit(main())

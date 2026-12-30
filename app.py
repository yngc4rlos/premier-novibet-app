import base64
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st
from scipy.stats import nbinom, poisson

BASE_URL = "https://www.football-data.co.uk"
FPL_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
GITHUB_URL = "https://api.github.com/repos/{repo}/contents/bitacora.csv"
MEXICO_TZ = ZoneInfo("America/Monterrey")
UK_TZ = ZoneInfo("Europe/London")
SCAN_WINDOWS = {
    "Esta semana (Próximos 3 días)": timedelta(days=3),
    "Próximas 24 horas (Hoy / Mañana)": timedelta(hours=24),
    "Todos los disponibles": None,
}
LEAGUE_REF = "Promedio Liga"
N_MATCHES = 8
REF_SHRINK = 5
KELLY_FRACTION = 0.25
GOAL_LINES = [0.5, 1.5, 2.5, 3.5, 4.5, 5.5]
CORNER_LINES = [7.5, 8.5, 9.5, 10.5, 11.5, 12.5]
CARD_LINES = [1.5, 2.5, 3.5, 4.5, 5.5, 6.5]
MIN_PROB, MAX_PROB = 0.05, 0.97
SCAN_LIMIT = 40
SCAN_MAX_PROB = 0.85
PLAYER_MIN_MINUTES = 180
PLAYER_SHRINK = 5
NORMAL = "Normal (0%)"
NO_ATTACK = "Baja ofensiva clave (-12% goles esperados)"
NO_DEFENSE = "Baja defensiva clave (+12% goles concedidos)"
ADJUSTMENTS = [NORMAL, NO_ATTACK, NO_DEFENSE]
RESULTS = ["Pendiente", "Ganada", "Perdida", "Nula", "Eliminar"]
LOG_COLUMNS = [
    "ID", "Fecha", "Local", "Visita", "Árbitro", "Mercado", "Selección",
    "Cuota", "Prob. modelo", "EV", "Stake", "Resultado",
]
NUMERIC_COLUMNS = ["Cuota", "Prob. modelo", "EV", "Stake"]
REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HC", "AC", "HY", "AY", "HR", "AR"]
FIXTURE_COLUMNS = ["Date", "Time", "HomeTeam", "AwayTeam", "Referee"]
FPL_TEAMS = {
    "Man Utd": "Man United",
    "Spurs": "Tottenham",
    "AFC Bournemouth": "Bournemouth",
    "Brighton and Hove Albion": "Brighton",
    "Coventry City": "Coventry",
    "Hull City": "Hull",
    "Ipswich Town": "Ipswich",
    "Leeds United": "Leeds",
    "Manchester City": "Man City",
    "Manchester United": "Man United",
    "Newcastle United": "Newcastle",
    "Nottingham Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
}

st.set_page_config(page_title="Cuota Mínima PL", page_icon="⚽", layout="centered")
st.markdown(
    "<style>.stButton button,.stDownloadButton button{width:100%;min-height:3rem}</style>",
    unsafe_allow_html=True,
)


def season_code(today: date) -> str:
    start = today.year if today.month >= 8 else today.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def fetch_csv(url: str) -> pd.DataFrame:
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    response.raise_for_status()
    return pd.read_csv(
        io.BytesIO(response.content),
        encoding="utf-8-sig",
        encoding_errors="replace",
        on_bad_lines="skip",
    )


@st.cache_data(ttl=43200, show_spinner="Cargando datos...")
def load_data(season: str) -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/mmz4281/{season}/E0.csv")
    df = df.dropna(subset=REQUIRED).copy()
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    df["Cards_H"] = df["HY"] + df["HR"]
    df["Cards_A"] = df["AY"] + df["AR"]
    if "Referee" not in df.columns:
        df["Referee"] = np.nan
    df["Referee"] = df["Referee"].str.strip()
    return df.sort_values("Date")


@st.cache_data(ttl=3600, show_spinner="Cargando calendario...")
def load_fixtures() -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/fixtures.csv")
    df = df[df["Div"] == "E0"].dropna(subset=["Date", "HomeTeam", "AwayTeam"]).copy()
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    return df.reindex(columns=FIXTURE_COLUMNS)


@st.cache_data(ttl=3600, show_spinner="Cargando jugadores...")
def load_fpl():
    response = requests.get(FPL_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    teams = {t["id"]: FPL_TEAMS.get(t["name"], t["name"]) for t in payload["teams"]}
    players = pd.DataFrame(payload["elements"])
    players["team_name"] = players["team"].map(teams)
    for column in (
        "minutes", "starts", "goals_scored", "assists", "expected_goals",
        "expected_assists", "chance_of_playing_next_round",
    ):
        players[column] = pd.to_numeric(players[column], errors="coerce")
    return players[players["element_type"].isin([1, 2, 3, 4])]


def upcoming_fixtures() -> pd.DataFrame:
    try:
        fixtures = load_fixtures()
    except (requests.RequestException, pd.errors.ParserError, KeyError, ValueError):
        return pd.DataFrame(columns=FIXTURE_COLUMNS)
    return fixtures[fixtures["Date"] >= pd.Timestamp(date.today())]


def fixture_row(home: str, away: str):
    fixtures = upcoming_fixtures()
    match = fixtures[(fixtures["HomeTeam"] == home) & (fixtures["AwayTeam"] == away)]
    return None if match.empty else match.iloc[0]


def fixture_kickoff(row):
    try:
        local = datetime.combine(
            row["Date"].date(), datetime.strptime(str(row["Time"]), "%H:%M").time()
        )
    except ValueError:
        return None
    return local.replace(tzinfo=UK_TZ)


def designated_referee(home: str, away: str):
    row = fixture_row(home, away)
    if row is None or pd.isna(row["Referee"]):
        return None
    return str(row["Referee"]).strip() or None


def local_kickoff(kickoff: datetime) -> str:
    return kickoff.astimezone(MEXICO_TZ).strftime("%d/%m %H:%M")


def recent(df: pd.DataFrame, column: str, team: str) -> pd.DataFrame:
    matches = df[df[column] == team].tail(N_MATCHES)
    return matches if not matches.empty else df


def expected(home: pd.DataFrame, away: pd.DataFrame, df: pd.DataFrame, h: str, a: str):
    league_h, league_a = df[h].mean(), df[a].mean()
    lam_h = home[h].mean() * away[h].mean() / max(league_h, 0.01)
    lam_a = away[a].mean() * home[a].mean() / max(league_a, 0.01)
    return max(lam_h, 0.05), max(lam_a, 0.05)


def over_probability(mu: float, line: float, phi: float = 1.0) -> float:
    k = int(np.floor(line))
    if phi > 1.01:
        return float(nbinom.sf(k, mu / (phi - 1), 1 / phi))
    return float(poisson.sf(k, mu))


def score_matrix(lam_h: float, lam_a: float) -> np.ndarray:
    goals = np.arange(11)
    matrix = np.outer(poisson.pmf(goals, lam_h), poisson.pmf(goals, lam_a))
    return matrix / matrix.sum()


def double_chance(lam_h: float, lam_a: float) -> dict:
    matrix = score_matrix(lam_h, lam_a)
    return {
        "1X": float(np.tril(matrix).sum()),
        "X2": float(np.triu(matrix).sum()),
        "12": float(1 - np.trace(matrix)),
    }


def joint_probability(legs: list, lam_h: float, lam_a: float) -> float:
    matrix = score_matrix(lam_h, lam_a)
    i, j = np.indices(matrix.shape)
    mask = np.ones(matrix.shape, dtype=bool)
    independent, used = 1.0, set()
    for market, pick, prob in legs:
        if market == "Goles":
            line = float(pick.split()[-1])
            mask &= (i + j > line) if pick.startswith("Más") else (i + j < line)
        elif market == "Doble Oportunidad":
            mask &= {"1X": i >= j, "X2": j >= i, "12": i != j}[pick]
        elif market == "Ambos Anotan":
            both = (i > 0) & (j > 0)
            mask &= both if pick == "Sí" else ~both
        else:
            if market in used:
                return 0.0
            used.add(market)
            independent *= prob
    return float(matrix[mask].sum()) * independent


def negative_correlation(legs: list, lam_h: float, lam_a: float) -> bool:
    score_legs = [
        leg for leg in legs if leg[0] in ("Goles", "Doble Oportunidad", "Ambos Anotan")
    ]
    separate = np.prod([joint_probability([leg], lam_h, lam_a) for leg in score_legs])
    if len(score_legs) > 1 and joint_probability(score_legs, lam_h, lam_a) < 0.97 * separate:
        return True
    favorite = "1X" if lam_h >= lam_a else "X2"
    backs_favorite = any(m == "Doble Oportunidad" and p == favorite for m, p, _ in legs)
    high_corners = any(
        m == "Córners" and p.startswith("Más") and float(p.split()[-1]) >= 10.5
        for m, p, _ in legs
    )
    return backs_favorite and high_corners


def evaluate(market: str, pick: str, prob: float, odds: float, bankroll: float) -> dict:
    ev = prob * odds - 1
    kelly = ev / (odds - 1) if ev > 0 else 0.0
    return {
        "market": market,
        "pick": pick,
        "prob_model": prob,
        "odds": odds,
        "implied": 1 / odds,
        "edge": prob - 1 / odds,
        "ev": ev,
        "stake": bankroll * kelly * KELLY_FRACTION,
    }


def by_probability(rows: list) -> list:
    return sorted(rows, key=lambda x: x["prob_model"], reverse=True)


def min_odds(prob: float) -> float:
    return max(float(np.ceil(100 / prob - 1e-9)) / 100, 1.01)


def make_pick(match: dict, market: str, pick: str, prob: float, kind: str = "team") -> dict:
    return {
        **match,
        "market": market,
        "pick": pick,
        "prob_model": float(prob),
        "min_odds": min_odds(prob),
        "kind": kind,
        "key": f"{match['home']}_{match['away']}_{market}_{pick}",
    }


def btts_probability(lam_h: float, lam_a: float) -> float:
    return float(score_matrix(lam_h, lam_a)[1:, 1:].sum())


def match_model(
    data: pd.DataFrame,
    home: str,
    away: str,
    referee: str,
    home_adj: str = NORMAL,
    away_adj: str = NORMAL,
) -> dict:
    home_games = recent(data, "HomeTeam", home)
    away_games = recent(data, "AwayTeam", away)
    lam_h, lam_a = expected(home_games, away_games, data, "FTHG", "FTAG")
    lam_h *= (0.88 if home_adj == NO_ATTACK else 1) * (1.12 if away_adj == NO_DEFENSE else 1)
    lam_a *= (0.88 if away_adj == NO_ATTACK else 1) * (1.12 if home_adj == NO_DEFENSE else 1)

    corners = sum(expected(home_games, away_games, data, "HC", "AC"))
    totals = data["HC"] + data["AC"]
    corner_phi = totals.var() / totals.mean() if len(data) > 1 else 1.0

    league_cards = (data["Cards_H"] + data["Cards_A"]).mean()
    ref_games = data[data["Referee"] == referee]
    ref_total = (ref_games["Cards_H"] + ref_games["Cards_A"]).sum()
    ref_average = (ref_total + REF_SHRINK * league_cards) / (len(ref_games) + REF_SHRINK)
    card_base = home_games["Cards_H"].mean() + away_games["Cards_A"].mean()
    cards = max(card_base * ref_average / max(league_cards, 0.01), 0.05)

    return {
        "lam_h": lam_h,
        "lam_a": lam_a,
        "corners": corners,
        "corner_phi": corner_phi,
        "cards": cards,
        "games": (len(home_games), len(away_games)),
    }


def team_picks(match: dict, model: dict) -> list:
    lam_h, lam_a = model["lam_h"], model["lam_a"]
    match = {**match, "lam_h": lam_h, "lam_a": lam_a}
    picks = [
        make_pick(match, "Doble Oportunidad", k, v)
        for k, v in double_chance(lam_h, lam_a).items()
    ]
    both = btts_probability(lam_h, lam_a)
    picks += [
        make_pick(match, "Ambos Anotan", "Sí", both),
        make_pick(match, "Ambos Anotan", "No", 1 - both),
    ]
    for market, mu, lines, phi in (
        ("Goles", lam_h + lam_a, GOAL_LINES, 1.0),
        ("Córners", model["corners"], CORNER_LINES, model["corner_phi"]),
        ("Tarjetas", model["cards"], CARD_LINES, 1.0),
    ):
        for line in lines:
            over = over_probability(mu, line, phi)
            picks += [
                make_pick(match, market, f"Más de {line}", over),
                make_pick(match, market, f"Menos de {line}", 1 - over),
            ]
    return by_probability([p for p in picks if MIN_PROB <= p["prob_model"] <= MAX_PROB])


def team_games(data: pd.DataFrame, team: str) -> int:
    return int(((data["HomeTeam"] == team) | (data["AwayTeam"] == team)).sum())


def player_picks(
    match: dict, players: pd.DataFrame, data: pd.DataFrame, team: str, lam: float
) -> list:
    squad = players[players["team_name"] == team]
    games = max(team_games(data, team), 1)
    xg_match = squad["expected_goals"].sum() / games
    xa_match = squad["expected_assists"].sum() / games
    if xg_match <= 0 or xa_match <= 0:
        return []
    goals = squad["goals_scored"].sum()
    assist_ratio = float(np.clip(squad["assists"].sum() / goals, 0.5, 0.9)) if goals else 0.72

    active = squad[
        squad["status"].isin(["a", "d"])
        & (squad["minutes"] >= PLAYER_MIN_MINUTES)
        & (squad["element_type"] > 1)
        & (squad["chance_of_playing_next_round"].fillna(100) >= 50)
    ]
    picks = []
    for _, player in active.iterrows():
        peers = players[
            (players["element_type"] == player["element_type"]) & (players["minutes"] > 0)
        ]
        starts = player["starts"]
        minutes = player["minutes"] / (starts if starts >= games / 2 else games)
        share_minutes = min(minutes, 90) / 90
        for market, expected_column, real_column, team_rate, team_mu in (
            ("Anota Gol", "expected_goals", "goals_scored", xg_match, lam),
            ("1+ Asistencia", "expected_assists", "assists", xa_match, lam * assist_ratio),
        ):
            def blend(frame):
                return 0.7 * frame[expected_column].sum() + 0.3 * frame[real_column].sum()

            prior = blend(peers) / max(peers["minutes"].sum() / 90, 1)
            produced = 0.7 * player[expected_column] + 0.3 * player[real_column]
            per90 = (produced + PLAYER_SHRINK * prior) / (player["minutes"] / 90 + PLAYER_SHRINK)
            share = min(per90 / team_rate, 0.65)
            prob = 1 - np.exp(-team_mu * share * share_minutes)
            if prob >= MIN_PROB:
                name = f"{player['web_name']} ({team})"
                picks.append(make_pick(match, market, name, prob, kind="player"))
    return picks


def empty_log() -> pd.DataFrame:
    return pd.DataFrame(columns=LOG_COLUMNS)


def parse_log(raw: bytes) -> pd.DataFrame:
    text = raw.decode("utf-8-sig")
    if len(text.strip().splitlines()) < 2:
        return empty_log()
    df = pd.read_csv(io.StringIO(text), dtype={"ID": str})[LOG_COLUMNS].copy()
    for column in LOG_COLUMNS:
        if column in NUMERIC_COLUMNS:
            df[column] = pd.to_numeric(df[column])
        else:
            df[column] = df[column].fillna("").astype(str)
    return df


def combine_logs(base: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    frames = [frame for frame in (base, new) if not frame.empty]
    if not frames:
        return empty_log()
    merged = pd.concat(frames, ignore_index=True)
    return merged.drop_duplicates("ID", keep="last").reset_index(drop=True)


def github_request(method: str, **kwargs) -> requests.Response:
    return requests.request(
        method,
        GITHUB_URL.format(repo=st.secrets["GITHUB_REPO"]),
        headers={
            "Authorization": f"token {st.secrets['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
        },
        timeout=20,
        **kwargs,
    )


def read_bitacora_from_github():
    response = github_request("GET")
    response.raise_for_status()
    payload = response.json()
    if payload.get("encoding") != "base64":
        raise ValueError("Formato no soportado")
    return parse_log(base64.b64decode(payload["content"])), payload["sha"]


def github_error(error: Exception) -> str:
    if isinstance(error, requests.HTTPError):
        return f"GitHub respondió {error.response.status_code}: revisa token, repositorio y archivo."
    if isinstance(error, requests.RequestException):
        return "No hubo conexión con GitHub."
    if isinstance(error, (KeyError, FileNotFoundError)):
        return "Faltan GITHUB_TOKEN, GITHUB_REPO o columnas en bitacora.csv."
    return "bitacora.csv tiene un formato no válido."


def load_bitacora():
    if st.session_state["synced"]:
        return
    try:
        remote, _ = read_bitacora_from_github()
    except (requests.RequestException, KeyError, FileNotFoundError, ValueError) as error:
        st.warning(github_error(error))
        return
    st.session_state["bitacora"] = combine_logs(remote, st.session_state["bitacora"])
    st.session_state["synced"] = True
    st.session_state["log_version"] += 1


def save_bitacora_to_github(df: pd.DataFrame) -> bool:
    removed = st.session_state["removed"]
    try:
        for _ in range(3):
            remote, sha = read_bitacora_from_github()
            merged = combine_logs(remote, df)
            merged = merged[~merged["ID"].isin(removed)].reset_index(drop=True)
            content = merged.to_csv(index=False).encode("utf-8-sig")
            response = github_request(
                "PUT",
                json={
                    "message": "Actualizar bitacora.csv",
                    "content": base64.b64encode(content).decode("ascii"),
                    "sha": sha,
                },
            )
            if response.status_code != 409:
                break
        response.raise_for_status()
    except (requests.RequestException, KeyError, FileNotFoundError, ValueError) as error:
        st.error(f"No se guardó en GitHub. {github_error(error)}")
        st.toast("⚠️ Cambios pendientes de guardar")
        return False
    st.session_state["bitacora"] = merged
    st.session_state["dirty"].clear()
    st.session_state["removed"].clear()
    st.session_state["synced"] = True
    st.session_state["log_version"] += 1
    st.toast("✅ Guardado en GitHub")
    return True


def sync_pending():
    log = st.session_state["bitacora"]
    save_bitacora_to_github(log[log["ID"].isin(st.session_state["dirty"])])


def apply_edits(key: str):
    log = st.session_state["bitacora"]
    for row, changes in st.session_state[key]["edited_rows"].items():
        index = log.index[int(row)]
        st.session_state["dirty"].add(log.at[index, "ID"])
        for column, value in changes.items():
            log.at[index, column] = value
    deleted = set(log.loc[log["Resultado"] == "Eliminar", "ID"])
    st.session_state["removed"] |= deleted
    st.session_state["dirty"] -= deleted
    st.session_state["bitacora"] = log[~log["ID"].isin(deleted)].reset_index(drop=True)
    st.session_state["log_version"] += 1


def merge_log(new: pd.DataFrame):
    st.session_state["bitacora"] = combine_logs(st.session_state["bitacora"], new)
    st.session_state["dirty"] |= set(new["ID"])
    st.session_state["removed"] -= set(new["ID"])
    st.session_state["log_version"] += 1


def register(entry_id: str, home: str, away: str, referee: str, r: dict):
    today = date.today().isoformat()
    row = {
        "ID": f"{today}_{entry_id}",
        "Fecha": today,
        "Local": home,
        "Visita": away,
        "Árbitro": referee,
        "Mercado": r["market"],
        "Selección": r["pick"],
        "Cuota": r["odds"],
        "Prob. modelo": round(r["prob_model"], 4),
        "EV": round(r["ev"], 4),
        "Stake": round(r["stake"], 2),
        "Resultado": "Pendiente",
    }
    merge_log(pd.DataFrame([row]))
    sync_pending()


def import_backup(file):
    try:
        backup = parse_log(file.getvalue())
    except (KeyError, ValueError, pd.errors.ParserError):
        st.error("El archivo no es un respaldo válido de la bitácora.")
        return
    merge_log(backup)


def toggle_pick(pick: dict):
    slip = st.session_state["slip"]
    if slip.pop(pick["key"], None) is None:
        slip[pick["key"]] = pick


def pick_card(pick: dict, prefix: str, threshold: float, show_match: bool = False):
    selected = pick["key"] in st.session_state["slip"]
    high = pick["prob_model"] >= threshold
    light = "✅" if selected else ("🟢" if high else "⚪")
    title = f"{pick['match']} | " if show_match else ""
    st.button(
        f"{light} {title}{pick['market']}: {pick['pick']} — Cuota mín. **@{pick['min_odds']:.2f}** "
        f"· Prob {pick['prob_model']:.1%}",
        key=f"{prefix}_{pick['key']}",
        type="primary" if selected else "secondary",
        use_container_width=True,
        on_click=toggle_pick,
        args=(pick,),
    )


def refresh_slip(picks: list):
    slip = st.session_state["slip"]
    for pick in picks:
        if pick["key"] in slip:
            slip[pick["key"]] = pick


def render_match(data: pd.DataFrame, threshold: float):
    teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    home = st.selectbox("Equipo Local", teams)
    away = st.selectbox("Equipo Visita", [t for t in teams if t != home])
    match_id = f"{home}_{away}"

    home_adj = st.selectbox(f"Bajas: {home}", ADJUSTMENTS, key=f"adj_h_{match_id}")
    away_adj = st.selectbox(f"Bajas: {away}", ADJUSTMENTS, key=f"adj_a_{match_id}")

    designated = designated_referee(home, away)
    referees = set(data["Referee"].dropna())
    if designated:
        referees.add(designated)
    options = [LEAGUE_REF] + sorted(referees)
    referee = st.selectbox(
        "Árbitro",
        options,
        index=options.index(designated) if designated else 0,
        key=f"ref_{match_id}_{designated}",
    )

    row = fixture_row(home, away)
    kickoff = None if row is None else fixture_kickoff(row)
    if kickoff:
        st.caption(f"📅 {local_kickoff(kickoff)} (México)")

    model = match_model(data, home, away, referee, home_adj, away_adj)
    match = {
        "home": home,
        "away": away,
        "match": f"{home} vs {away}",
        "referee": "" if referee == LEAGUE_REF else referee,
        "kickoff": kickoff,
    }
    picks = team_picks(match, model)
    refresh_slip(picks)

    st.subheader("Cuota Mínima Rentable")
    st.caption(
        f"Goles esperados {model['lam_h']:.2f} - {model['lam_a']:.2f}. "
        "Apuesta solo si Novibet paga igual o más."
    )
    markets = list(dict.fromkeys(p["market"] for p in picks))
    chosen = st.multiselect("Filtrar mercados", markets, placeholder="Todos")
    for pick in picks:
        if not chosen or pick["market"] in chosen:
            pick_card(pick, "team", threshold)
    st.caption(
        f"Muestra: {model['games'][0]} partidos (local) y {model['games'][1]} (visita). "
        "Tarjetas = amarillas + rojas; verifica la regla de conteo en Novibet."
    )
    return match, model


def render_players(data: pd.DataFrame, match: dict, model: dict, threshold: float):
    st.subheader(match["match"])
    try:
        players = load_fpl()
        match = {**match, "lam_h": model["lam_h"], "lam_a": model["lam_a"]}
        picks = by_probability(
            player_picks(match, players, data, match["home"], model["lam_h"])
            + player_picks(match, players, data, match["away"], model["lam_a"])
        )
    except (requests.RequestException, KeyError, ValueError) as error:
        st.warning(f"No se pudo cargar la API de Fantasy Premier League: {error}")
        return
    if not picks:
        st.info("Sin datos de jugadores para este partido.")
        return
    refresh_slip(picks)
    st.caption(
        "Estimación por xG/xA y minutos de la temporada. Confirma la alineación; "
        "cambia el partido en la pestaña Equipo."
    )
    market = st.radio(
        "Mercado", ["Todos", "Anota Gol", "1+ Asistencia"], horizontal=True
    )
    shown = [p for p in picks if market in ("Todos", p["market"])]
    limit = len(shown) if st.toggle("Ver todos los jugadores") else 20
    for pick in shown[:limit]:
        pick_card(pick, "player", threshold)


def scan(data: pd.DataFrame, threshold: float, window: timedelta | None) -> list:
    now = datetime.now(timezone.utc)
    teams = set(data["HomeTeam"]) | set(data["AwayTeam"])
    rows = []
    for _, row in upcoming_fixtures().iterrows():
        home, away = row["HomeTeam"], row["AwayTeam"]
        kickoff = fixture_kickoff(row)
        if home not in teams or away not in teams:
            continue
        if kickoff and (kickoff <= now or (window and kickoff > now + window)):
            continue
        referee = "" if pd.isna(row["Referee"]) else str(row["Referee"]).strip()
        match = {
            "home": home,
            "away": away,
            "match": f"{home} vs {away}",
            "referee": referee,
            "kickoff": kickoff,
        }
        picks = team_picks(match, match_model(data, home, away, referee or LEAGUE_REF))
        rows += [p for p in picks if threshold <= p["prob_model"] <= SCAN_MAX_PROB]
    return by_probability(rows)


def render_scanner(data: pd.DataFrame, threshold: float):
    window_label = st.selectbox("Ventana de tiempo", list(SCAN_WINDOWS), index=0)
    if st.button("🔎 Escanear Jornada", type="primary", use_container_width=True):
        st.session_state["scan_results"] = scan(data, threshold, SCAN_WINDOWS[window_label])
    results = st.session_state.get("scan_results")
    if results is None:
        return
    if not results:
        st.info("Sin partidos o mercados sobre la probabilidad mínima.")
        return
    st.caption(f"Top {min(len(results), SCAN_LIMIT)} por probabilidad, hasta {SCAN_MAX_PROB:.0%} (sin ajuste de bajas).")
    for pick in results[:SCAN_LIMIT]:
        if pick["kickoff"]:
            st.caption(f"📅 {local_kickoff(pick['kickoff'])} (México)")
        pick_card(pick, "scan", threshold, show_match=True)


def parlay_builder(bankroll: float):
    slip = st.session_state["slip"]
    now = datetime.now(timezone.utc)
    for key, pick in list(slip.items()):
        if pick["kickoff"] and pick["kickoff"] <= now:
            del slip[key]

    with st.container(border=True):
        st.subheader("🎟️ Armador de Parlay")
        picks = by_probability(list(slip.values()))
        if not picks:
            st.caption("Toca picks en Equipo, Jugadores o Escáner.")
            return

        for p in picks:
            pick_card(p, "slip", 0, show_match=True)

        matches = {}
        for p in picks:
            matches.setdefault(p["match"], []).append(p)

        probability, correlated, assumed = 1.0, [], []
        for name, group in matches.items():
            team = [p for p in group if p["kind"] == "team"]
            players = [p for p in group if p["kind"] == "player"]
            if team:
                legs = [(p["market"], p["pick"], p["prob_model"]) for p in team]
                lam_h, lam_a = team[0]["lam_h"], team[0]["lam_a"]
                probability *= joint_probability(legs, lam_h, lam_a)
                if negative_correlation(legs, lam_h, lam_a):
                    correlated.append(name)
            probability *= float(np.prod([p["prob_model"] for p in players]))
            if players and len(group) > 1:
                assumed.append(name)

        if probability <= 0:
            st.error("Selecciones incompatibles o repetidas en el mismo mercado.")
            return
        for name in correlated:
            st.warning(f"Posible correlación negativa en {name}")
        for name in assumed:
            st.caption(f"{name}: los picks de jugador se calculan como independientes.")

        minimum = min_odds(probability)
        st.metric("Probabilidad Conjunta", f"{probability:.1%}")
        st.metric("Cuota Mínima Rentable", f"@{minimum:.2f}")

        ids = "|".join(sorted(p["key"] for p in picks))
        odds = st.number_input(
            "Cuota que ofrece Novibet",
            min_value=1.01,
            value=None,
            step=0.05,
            format="%.2f",
            key=f"slip_odds_{ids}",
        )
        if odds is None:
            st.caption("Escribe la cuota de Novibet para ver EV, stake y guardar.")
            return

        r = evaluate("Parlay", "", probability, odds, bankroll)
        if r["ev"] > 0:
            st.success(f"Rentable: EV {r['ev']:+.1%}")
        else:
            st.error(f"No rentable: EV {r['ev']:+.1%}")
        st.metric("Stake sugerido (25% Kelly)", f"{r['stake']:.2f}")

        if st.button("💾 Guardar en Bitácora", type="primary", use_container_width=True):
            if len(picks) == 1:
                p = picks[0]
                r["market"], r["pick"] = p["market"], p["pick"]
                register(p["key"], p["home"], p["away"], p["referee"], r)
            else:
                r["pick"] = " + ".join(
                    f"{p['match']}: {p['market']} {p['pick']}" for p in picks
                )
                register(f"parlay_{ids}", " + ".join(matches), "", "", r)


def render_log():
    uploaded = st.file_uploader("Cargar Respaldo (.csv)", type="csv")
    if uploaded and st.session_state.get("uploaded_id") != uploaded.file_id:
        st.session_state["uploaded_id"] = uploaded.file_id
        import_backup(uploaded)

    pending = len(st.session_state["dirty"]) + len(st.session_state["removed"])
    if pending:
        st.warning(f"Cambios sin guardar: {pending}")
    st.button(
        "💾 Guardar Cambios", type="primary", on_click=sync_pending, use_container_width=True
    )

    log = st.session_state["bitacora"]
    if log.empty:
        st.info("La bitácora está vacía.")
        return

    editor_key = f"editor_{st.session_state['log_version']}"
    st.data_editor(
        log,
        key=editor_key,
        hide_index=True,
        column_order=["Resultado", "Selección", "Cuota", "Stake", "Local", "Visita",
                      "Mercado", "Fecha", "Árbitro", "Prob. modelo", "EV"],
        disabled=[c for c in LOG_COLUMNS if c not in ("Resultado", "Cuota", "Stake")],
        column_config={
            "Resultado": st.column_config.SelectboxColumn(options=RESULTS, required=True),
            "Cuota": st.column_config.NumberColumn(min_value=1.01, format="%.2f", required=True),
            "Stake": st.column_config.NumberColumn(min_value=0.0, format="%.2f", required=True),
        },
        on_change=apply_edits,
        args=(editor_key,),
    )

    won = log["Resultado"] == "Ganada"
    lost = log["Resultado"] == "Perdida"
    staked = log.loc[won | lost, "Stake"].sum()
    profit = (log.loc[won, "Stake"] * (log.loc[won, "Cuota"] - 1)).sum()
    profit -= log.loc[lost, "Stake"].sum()
    settled = int(won.sum() + lost.sum())
    st.metric("ROI total", f"{profit / staked:+.1%}" if staked else "Sin datos")
    st.metric("Acierto", f"{won.sum() / settled:.1%}" if settled else "Sin datos")
    st.metric("Ganancia neta", f"{profit:+.2f}")

    st.download_button(
        "Descargar Respaldo (.csv)",
        log.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"bitacora_{date.today().isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
    )


st.session_state.setdefault("bitacora", empty_log())
st.session_state.setdefault("log_version", 0)
st.session_state.setdefault("synced", False)
st.session_state.setdefault("dirty", set())
st.session_state.setdefault("removed", set())
st.session_state.setdefault("slip", {})

st.title("⚽ Cazador de Cuota Mínima")
load_bitacora()

try:
    data = load_data(season_code(date.today()))
except (requests.RequestException, pd.errors.ParserError, KeyError, ValueError) as error:
    st.error(f"No se pudieron cargar los resultados: {error}")
    st.stop()

if data.empty:
    st.warning("La temporada actual aún no tiene partidos.")
    st.stop()

bankroll = st.number_input("Bankroll", min_value=0.0, value=1000.0, step=100.0)
threshold = st.slider("Prob. alta (%)", 50, 80, 60) / 100

tab_team, tab_players, tab_scan, tab_parlay, tab_log = st.tabs(
    ["⚽ Equipo", "🏃 Jugadores PL", "🔎 Escáner", "🎟️ Parlay", "📒 Bitácora"]
)

with tab_team:
    match, model = render_match(data, threshold)

with tab_players:
    render_players(data, match, model, threshold)

with tab_scan:
    render_scanner(data, threshold)

with tab_parlay:
    parlay_builder(bankroll)

with tab_log:
    render_log()

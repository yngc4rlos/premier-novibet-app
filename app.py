import base64
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st
from scipy.stats import nbinom, norm, poisson

BASE_URL = "https://www.football-data.co.uk"
ODDS_URL = "https://api.the-odds-api.com/v4/sports/soccer_epl/odds"
NBA_ODDS_URL = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds/"
NBA_RESULTS_URL = "https://fixturedownload.com/feed/json/nba-{year}"
GITHUB_URL = "https://api.github.com/repos/{repo}/contents/bitacora.csv"
MEXICO_TZ = ZoneInfo("America/Monterrey")
UK_TZ = ZoneInfo("Europe/London")
SOCCER = "⚽ Premier League"
NBA = "🏀 NBA"
NBA_REGIONS = "us,eu"
NBA_MATCHES = 10
NBA_MIN_GAMES = 3
NBA_MIN_STD_MARGIN = 10.0
NBA_MIN_STD_TOTAL = 15.0
EXHAUSTED_CODES = [401, 402, 429]
RETRY_AFTER = timedelta(minutes=15)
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
FIXTURE_COLUMNS = [
    "Date", "Time", "HomeTeam", "AwayTeam", "Referee",
    "B365H", "B365D", "B365A", "B365>2.5", "B365<2.5",
]
API_TEAMS = {
    "AFC Bournemouth": "Bournemouth",
    "Brighton and Hove Albion": "Brighton",
    "Brighton & Hove Albion": "Brighton",
    "Coventry City": "Coventry",
    "Hull City": "Hull",
    "Ipswich Town": "Ipswich",
    "Leeds United": "Leeds",
    "Leicester City": "Leicester",
    "Manchester City": "Man City",
    "Manchester United": "Man United",
    "Newcastle United": "Newcastle",
    "Nottingham Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
}
NBA_TEAMS = {"Los Angeles Clippers": "LA Clippers"}

st.set_page_config(page_title="Value Novibet", page_icon="⚽", layout="centered")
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


@st.cache_data(ttl=43200, show_spinner="Cargando resultados NBA...")
def load_nba_data(year: int) -> pd.DataFrame:
    response = requests.get(
        NBA_RESULTS_URL.format(year=year), headers={"User-Agent": "Mozilla/5.0"}, timeout=30
    )
    response.raise_for_status()
    df = pd.DataFrame(response.json())
    df["Date"] = pd.to_datetime(df["DateUtc"], utc=True)
    return df.sort_values("Date")


@st.cache_data(ttl=3600, show_spinner="Cargando calendario...")
def load_fixtures() -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/fixtures.csv")
    df = df[df["Div"] == "E0"].dropna(subset=["Date", "HomeTeam", "AwayTeam"]).copy()
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    return df.reindex(columns=FIXTURE_COLUMNS)


def request_odds(url: str, api_key: str, regions: str, markets: str):
    response = requests.get(
        url,
        headers={"x-api-key": api_key},
        params={"regions": regions, "markets": markets, "oddsFormat": "decimal"},
        timeout=20,
    )
    response.raise_for_status()
    return response.json(), response.headers.get("x-requests-remaining")


@st.cache_data(ttl=21600, show_spinner="Cargando cuotas...")
def load_odds(api_key: str):
    return request_odds(ODDS_URL, api_key, "eu", "h2h,totals")


@st.cache_data(ttl=21600, show_spinner="Cargando cuotas NBA...")
def load_nba_odds(api_key: str):
    return request_odds(NBA_ODDS_URL, api_key, NBA_REGIONS, "h2h,spreads,totals")


def fetch_odds(sport: str):
    st.session_state["api_events"] = []
    st.session_state["api_exhausted"] = False
    st.session_state["api_error"] = None
    now = datetime.now(timezone.utc)
    blocked = st.session_state["api_blocked"].get(sport)
    if blocked and now < blocked[0]:
        st.session_state["api_exhausted"] = True
        st.session_state["api_error"] = blocked[1]
        return
    loader = load_nba_odds if sport == NBA else load_odds
    try:
        events, remaining = loader(st.secrets["ODDS_API_KEY"])
    except requests.HTTPError as error:
        code = error.response.status_code
    except (requests.RequestException, ValueError, KeyError, FileNotFoundError):
        code = None
    else:
        st.session_state["api_events"] = events
        st.session_state["api_remaining"] = remaining
        st.session_state["api_blocked"].pop(sport, None)
        return
    st.session_state["api_exhausted"] = True
    st.session_state["api_error"] = code
    st.session_state["api_blocked"][sport] = (now + RETRY_AFTER, code)


def show_api_status():
    if st.session_state["api_exhausted"]:
        code = st.session_state["api_error"]
        if code in EXHAUSTED_CODES:
            st.info(
                "ℹ️ Créditos de API agotados por este mes. Modo Respaldo activo "
                "(ingresa momios de Novibet manualmente)."
            )
            st.caption(f"Código HTTP {code}")
        else:
            st.info(
                "ℹ️ The Odds API no disponible. Modo Respaldo activo "
                "(ingresa momios de Novibet manualmente)."
            )
    elif st.session_state.get("api_remaining") is not None:
        st.caption(f"Créditos de API restantes: {st.session_state['api_remaining']}")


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


def median_odds(values: list) -> float:
    return max(round(float(np.median(values)), 2), 1.01)


def derive_double(home: float, draw: float, away: float) -> dict:
    implied = {"1": 1 / home, "X": 1 / draw, "2": 1 / away}
    return {
        pick: max(round(1 / (implied[pick[0]] + implied[pick[1]]), 2), 1.01)
        for pick in ("1X", "X2", "12")
    }


def fallback_odds(home: str, away: str):
    row = fixture_row(home, away)
    if row is None:
        return {}, {}, None
    values = pd.to_numeric(
        row[["B365H", "B365D", "B365A", "B365>2.5", "B365<2.5"]], errors="coerce"
    )
    double, goals = {}, {}
    if values.iloc[:3].gt(1).all():
        double = derive_double(*(float(v) for v in values.iloc[:3]))
    if values.iloc[3:].gt(1).all():
        goals = {2.5: (float(values.iloc[3]), float(values.iloc[4]))}
    return double, goals, fixture_kickoff(row)


def parse_event(event: dict):
    h2h = {"1": [], "X": [], "2": []}
    totals = {}
    names = {event["home_team"]: "1", "Draw": "X", event["away_team"]: "2"}
    for bookmaker in event.get("bookmakers", []):
        for market in bookmaker.get("markets", []):
            for outcome in market.get("outcomes", []):
                if market["key"] == "h2h" and outcome["name"] in names:
                    h2h[names[outcome["name"]]].append(outcome["price"])
                elif market["key"] == "totals" and outcome.get("point") in GOAL_LINES:
                    sides = totals.setdefault(outcome["point"], {"Over": [], "Under": []})
                    sides[outcome["name"]].append(outcome["price"])

    double = {}
    if all(h2h.values()):
        double = derive_double(*(median_odds(h2h[k]) for k in ("1", "X", "2")))

    goals = {
        line: (median_odds(s["Over"]), median_odds(s["Under"]))
        for line, s in totals.items()
        if s["Over"] and s["Under"]
    }
    main_line = max(goals, key=lambda line: len(totals[line]["Over"])) if goals else 2.5
    return double, goals, main_line


def empty_nba_odds() -> dict:
    return {"moneyline": (None, None), "spread": (None,) * 3, "total": (None,) * 3}


def parse_nba_event(event: dict) -> dict:
    home, away = event["home_team"], event["away_team"]
    moneyline = {home: [], away: []}
    spreads, totals = {}, {}
    for bookmaker in event.get("bookmakers", []):
        for market in bookmaker.get("markets", []):
            for outcome in market.get("outcomes", []):
                name, price = outcome["name"], outcome["price"]
                point = outcome.get("point")
                if market["key"] == "h2h" and name in moneyline:
                    moneyline[name].append(price)
                elif point is None or abs(point % 1 - 0.5) > 1e-9:
                    continue
                elif market["key"] == "spreads" and name in (home, away):
                    line = point if name == home else -point
                    sides = spreads.setdefault(line, ([], []))
                    sides[0 if name == home else 1].append(price)
                elif market["key"] == "totals" and name in ("Over", "Under"):
                    sides = totals.setdefault(point, ([], []))
                    sides[0 if name == "Over" else 1].append(price)

    def main(lines: dict):
        valid = {k: v for k, v in lines.items() if v[0] and v[1]}
        if not valid:
            return None, None, None
        line = max(valid, key=lambda k: len(valid[k][0]) + len(valid[k][1]))
        return line, median_odds(valid[line][0]), median_odds(valid[line][1])

    ml = (None, None)
    if all(moneyline.values()):
        ml = (median_odds(moneyline[home]), median_odds(moneyline[away]))
    return {"moneyline": ml, "spread": main(spreads), "total": main(totals)}


def upcoming_events(sport: str = SOCCER):
    names = NBA_TEAMS if sport == NBA else API_TEAMS
    if st.session_state["api_exhausted"]:
        return [], "Modo Respaldo: ingresa las cuotas a mano."
    now = datetime.now(timezone.utc)
    upcoming = []
    for event in st.session_state["api_events"]:
        kickoff = datetime.fromisoformat(event["commence_time"].replace("Z", "+00:00"))
        if kickoff > now:
            upcoming.append(
                (
                    names.get(event["home_team"], event["home_team"]),
                    names.get(event["away_team"], event["away_team"]),
                    kickoff,
                    event,
                )
            )
    return upcoming, None


def match_odds(home: str, away: str):
    if st.session_state["api_exhausted"]:
        double, goals, kickoff = fallback_odds(home, away)
        notice = (
            "Modo Respaldo: cuotas Bet365 de fixtures.csv. Ajústalas a Novibet."
            if double or goals
            else "Modo Respaldo: ingresa las cuotas de Novibet."
        )
        return double, goals, 2.5, kickoff, notice
    events, error = upcoming_events()
    for event_home, event_away, kickoff, event in events:
        if (event_home, event_away) == (home, away):
            double, goals, main_line = parse_event(event)
            if double or goals:
                return double, goals, main_line, kickoff, None
    notice = error or "Este partido aún no tiene cuotas en la API: ingrésalas a mano."
    return {}, {}, 2.5, None, notice


def nba_match_odds(home: str, away: str):
    events, error = upcoming_events(NBA)
    for event_home, event_away, kickoff, event in events:
        if (event_home, event_away) == (home, away):
            return parse_nba_event(event), kickoff, None
    notice = error or "Este partido aún no tiene cuotas en la API: ingrésalas a mano."
    return empty_nba_odds(), None, notice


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


def nba_stats(df: pd.DataFrame, home: str, away: str):
    h = df[df["HomeTeam"] == home].tail(NBA_MATCHES)
    a = df[df["AwayTeam"] == away].tail(NBA_MATCHES)
    if min(len(h), len(a)) < NBA_MIN_GAMES:
        return None
    exp_home = (h["HomeTeamScore"].mean() + a["HomeTeamScore"].mean()) / 2
    exp_away = (a["AwayTeamScore"].mean() + h["AwayTeamScore"].mean()) / 2
    margins = [h["HomeTeamScore"] - h["AwayTeamScore"], a["HomeTeamScore"] - a["AwayTeamScore"]]
    sums = [h["HomeTeamScore"] + h["AwayTeamScore"], a["HomeTeamScore"] + a["AwayTeamScore"]]
    std_margin = np.sqrt(np.mean([s.var() for s in margins]))
    std_total = np.sqrt(np.mean([s.var() for s in sums]))
    return {
        "margin": (exp_home - exp_away, max(float(std_margin), NBA_MIN_STD_MARGIN)),
        "total": (exp_home + exp_away, max(float(std_total), NBA_MIN_STD_TOTAL)),
        "points": (exp_home, exp_away),
        "games": (len(h), len(a)),
    }


def interval_probability(stats: dict, variable: str, low: float, high: float) -> float:
    mean, std = stats[variable]
    return float(max(norm.cdf(high, mean, std) - norm.cdf(low, mean, std), 0.0))


def nba_picks(home: str, away: str, stats: dict, odds: dict) -> list:
    picks = []

    def add(market, pick, price, bounds):
        picks.append((market, pick, interval_probability(stats, *bounds), price, bounds))

    home_ml, away_ml = odds["moneyline"]
    add("Moneyline", f"Gana {home}", home_ml, ("margin", 0, np.inf))
    add("Moneyline", f"Gana {away}", away_ml, ("margin", -np.inf, 0))
    line, home_price, away_price = odds["spread"]
    if line is not None:
        add("Hándicap", f"{home} {line:+.1f}", home_price, ("margin", -line, np.inf))
        add("Hándicap", f"{away} {-line:+.1f}", away_price, ("margin", -np.inf, -line))
    line, over_price, under_price = odds["total"]
    if line is not None:
        add("Total Puntos", f"Más de {line}", over_price, ("total", line, np.inf))
        add("Total Puntos", f"Menos de {line}", under_price, ("total", -np.inf, line))
    return picks


def nba_joint(bounds: list, stats: dict) -> float:
    probability = 1.0
    for variable in ("margin", "total"):
        selected = [b for b in bounds if b[0] == variable]
        if selected:
            low = max(b[1] for b in selected)
            high = min(b[2] for b in selected)
            if high <= low:
                return 0.0
            probability *= interval_probability(stats, variable, low, high)
    return probability


def nba_correlated(bounds: list, stats: dict) -> bool:
    separate = np.prod([interval_probability(stats, *b) for b in bounds])
    return bool(nba_joint(bounds, stats) < 0.97 * separate)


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
    for market, pick, prob, _ in legs:
        if market == "Goles":
            line = float(pick.split()[-1])
            mask &= (i + j > line) if pick.startswith("Más") else (i + j < line)
        elif market == "Doble Oportunidad":
            mask &= {"1X": i >= j, "X2": j >= i, "12": i != j}[pick]
        else:
            if market in used:
                return 0.0
            used.add(market)
            independent *= prob
    return float(matrix[mask].sum()) * independent


def negative_correlation(legs: list, lam_h: float, lam_a: float) -> bool:
    score_legs = [leg for leg in legs if leg[0] in ("Goles", "Doble Oportunidad")]
    separate = np.prod([joint_probability([leg], lam_h, lam_a) for leg in score_legs])
    if len(score_legs) > 1 and joint_probability(score_legs, lam_h, lam_a) < 0.97 * separate:
        return True
    favorite = "1X" if lam_h >= lam_a else "X2"
    backs_favorite = any(m == "Doble Oportunidad" and p == favorite for m, p, _, _ in legs)
    high_corners = any(
        m == "Córners" and p.startswith("Más") and float(p.split()[-1]) >= 10.5
        for m, p, _, _ in legs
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


def semaphore(prob: float, ev: float, threshold: float):
    high = prob >= threshold
    if ev > 0:
        return ("🟢", "Alta prob. con valor") if high else ("⚪", "Valor con prob. baja")
    return ("🟡", "Alta prob. sin valor") if high else ("🔴", "Sin valor")


def scan_row(sport: str, home: str, away: str, kickoff, r: dict, **extra) -> dict:
    return {
        "sport": sport,
        "home": home,
        "away": away,
        "match": f"{home} vs {away}",
        "kickoff": kickoff,
        "key": f"{home}_{away}_{r['market']}_{r['pick']}",
        **extra,
        **r,
    }


def by_probability(rows: list) -> list:
    return sorted(rows, key=lambda x: x["prob_model"], reverse=True)


def scan(data, bankroll: float, threshold: float, window: timedelta | None):
    events, error = upcoming_events()
    limit = datetime.now(timezone.utc) + window if window else None
    teams_home, teams_away = set(data["HomeTeam"]), set(data["AwayTeam"])
    rows = []
    for home, away, kickoff, event in events:
        if limit and kickoff > limit:
            continue
        if home not in teams_home or away not in teams_away:
            continue
        lam_h, lam_a = expected(
            recent(data, "HomeTeam", home), recent(data, "AwayTeam", away), data, "FTHG", "FTAG"
        )
        double, goals, _ = parse_event(event)
        probabilities = double_chance(lam_h, lam_a)
        picks = [("Doble Oportunidad", k, probabilities[k], v) for k, v in double.items()]
        for line, (over, under) in goals.items():
            p_over = over_probability(lam_h + lam_a, line)
            picks += [
                ("Goles", f"Más de {line}", p_over, over),
                ("Goles", f"Menos de {line}", 1 - p_over, under),
            ]
        for pick in picks:
            r = evaluate(*pick, bankroll)
            if r["ev"] > 0 and r["prob_model"] >= threshold:
                rows.append(
                    scan_row(SOCCER, home, away, kickoff, r, lam_h=lam_h, lam_a=lam_a)
                )
    return by_probability(rows), error


def scan_nba(data, bankroll: float, threshold: float, window: timedelta | None):
    events, error = upcoming_events(NBA)
    limit = datetime.now(timezone.utc) + window if window else None
    rows = []
    for home, away, kickoff, event in events:
        if limit and kickoff > limit:
            continue
        stats = nba_stats(data, home, away)
        if stats is None:
            continue
        for market, pick, prob, price, bounds in nba_picks(
            home, away, stats, parse_nba_event(event)
        ):
            if price is None:
                continue
            r = evaluate(market, pick, prob, price, bankroll)
            if r["ev"] > 0 and r["prob_model"] >= threshold:
                rows.append(
                    scan_row(NBA, home, away, kickoff, r, stats=stats, bounds=bounds)
                )
    return by_probability(rows), error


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


def parlay_builder(picks: list, bankroll: float):
    with st.container(border=True):
        st.subheader("🎟️ Armador de Parlay (Picks seleccionados)")
        if len(picks) < 2:
            st.caption("Toca 2 o más picks para armar el parlay.")
            return

        matches = {}
        for p in picks:
            matches.setdefault(p["match"], []).append(p)

        probability, correlated = 1.0, []
        for name, group in matches.items():
            if len(group) == 1:
                probability *= group[0]["prob_model"]
            elif group[0]["sport"] == NBA:
                bounds = [p["bounds"] for p in group]
                probability *= nba_joint(bounds, group[0]["stats"])
                if nba_correlated(bounds, group[0]["stats"]):
                    correlated.append(name)
            else:
                legs = [(p["market"], p["pick"], p["prob_model"], p["odds"]) for p in group]
                lam_h, lam_a = group[0]["lam_h"], group[0]["lam_a"]
                probability *= joint_probability(legs, lam_h, lam_a)
                if negative_correlation(legs, lam_h, lam_a):
                    correlated.append(name)

        for p in picks:
            st.markdown(
                f"- {p['match']}: {p['market']} {p['pick']} "
                f"@ {p['odds']:.2f} ({p['prob_model']:.1%})"
            )

        if probability == 0:
            st.error("Selecciones incompatibles: no pueden ganar a la vez.")
            return
        for name in correlated:
            st.warning(f"Posible correlación negativa en {name}")

        product = round(float(np.prod([p["odds"] for p in picks])), 2)
        ids = "|".join(sorted(p["key"] for p in picks))
        odds = st.number_input(
            "Cuota Total Combinada",
            min_value=1.01,
            value=max(product, 1.01),
            step=0.05,
            format="%.2f",
            key=f"parlay_odds_{ids}_{product}",
        )
        if odds is None:
            return
        if len(matches) < len(picks):
            st.caption("Hay picks del mismo partido: escribe la cuota real que ofrezca Novibet.")

        r = evaluate("Parlay", "", probability, odds, bankroll)
        st.metric("Probabilidad Conjunta del Parlay", f"{probability:.1%}")
        st.metric("Cuota Total Combinada", f"{odds:.2f}")
        st.metric("EV del Parlay", f"{r['ev']:+.1%}")
        st.metric("Edge del Parlay", f"{r['edge']:+.1%}")
        st.metric("Stake sugerido (25% Kelly)", f"{r['stake']:.2f}")

        if st.button(
            "💾 Guardar Parlay en Bitácora", type="primary", use_container_width=True
        ):
            if picks[0]["sport"] == NBA:
                r["market"] = "Parlay NBA"
            r["pick"] = " + ".join(f"{p['match']}: {p['market']} {p['pick']}" for p in picks)
            register(f"parlay_{ids}", " + ".join(matches), "", "", r)


def reset_scan():
    st.session_state.pop("scan_results", None)
    st.session_state.pop("scan_error", None)
    st.session_state["selected_parlay_idx"] = set()


def store_scan(found: list, error):
    st.session_state["scan_results"] = found
    st.session_state["scan_error"] = error
    st.session_state["selected_parlay_idx"] = set()


def render_results(sport: str, bankroll: float, threshold: float):
    results = st.session_state.get("scan_results")
    if results is None:
        return
    if st.session_state.get("scan_error"):
        st.caption(st.session_state["scan_error"])
        return
    if not results:
        st.info("Sin mercados para mostrar.")
        return

    selected = st.session_state["selected_parlay_idx"]
    picks = []
    now = datetime.now(timezone.utc)
    for i, saved in enumerate(results):
        kickoff = saved["kickoff"]
        if kickoff and kickoff <= now:
            selected.discard(i)
            continue
        current = evaluate(
            saved["market"], saved["pick"], saved["prob_model"], saved["odds"], bankroll
        )
        r = {**saved, **current}
        is_selected = i in selected
        market = f"{r['market']}: {r['pick']}"
        if is_selected:
            picks.append(r)
            label = (
                f"✅ SELECCIONADO | {r['match']} | {market} (@{r['odds']:.2f}) — "
                f"Prob: {r['prob_model'] * 100:.1f}%"
            )
        else:
            light, _ = semaphore(r["prob_model"], r["ev"], threshold)
            label = (
                f"{light} {r['match']} | {market} (@{r['odds']:.2f}) — "
                f"Prob: {r['prob_model'] * 100:.1f}% | Edge: {r['edge'] * 100:+.1f}%"
            )
        when = f"📅 {local_kickoff(kickoff)} (México) · " if kickoff else ""
        st.caption(f"{when}Stake {r['stake']:.2f}")
        if st.button(
            label,
            key=f"pick_btn_{i}",
            type="primary" if is_selected else "secondary",
            use_container_width=True,
        ):
            selected ^= {i}
            st.rerun()

    st.caption("Verifica línea y cuota en Novibet antes de apostar.")
    parlay_builder(picks, bankroll)


def jornada(sport: str, schedule: pd.DataFrame, window: timedelta | None) -> list:
    now = datetime.now(timezone.utc)
    games = []
    if sport == NBA:
        pending = schedule[schedule["Date"] > now]
        for _, row in pending.iterrows():
            games.append((row["HomeTeam"], row["AwayTeam"], row["Date"].to_pydatetime()))
    else:
        for _, row in upcoming_fixtures().iterrows():
            kickoff = fixture_kickoff(row)
            if kickoff is None or kickoff > now:
                games.append((row["HomeTeam"], row["AwayTeam"], kickoff))
    if window:
        games = [g for g in games if g[2] is None or g[2] <= now + window]
    return games


def manual_games(sport: str, data: pd.DataFrame, schedule: pd.DataFrame, window) -> list:
    games = jornada(sport, schedule, window)
    teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    valid = [g for g in games if g[0] in teams and g[1] in teams]
    if len(valid) >= 2:
        labels = {
            f"{h} vs {a}" + (f" · {local_kickoff(k)}" if k else ""): (h, a, k)
            for h, a, k in valid
        }
        chosen = st.multiselect(
            "Partidos (2 o 3)", list(labels), max_selections=3, key=f"manual_{sport}"
        )
        return [labels[c] for c in chosen]

    st.caption("Calendario no disponible: elige los equipos.")
    count = st.radio("Número de partidos", [2, 3], horizontal=True, key=f"count_{sport}")
    chosen = []
    for n in range(count):
        home = st.selectbox(
            f"Local {n + 1}", teams, index=None, key=f"manual_home_{sport}_{n}"
        )
        away = st.selectbox(
            f"Visita {n + 1}",
            [t for t in teams if t != home],
            index=None,
            key=f"manual_away_{sport}_{n}",
        )
        if home and away and (home, away, None) not in chosen:
            chosen.append((home, away, None))
    return chosen


def render_manual_scanner(sport, data, schedule, bankroll: float, window):
    games = manual_games(sport, data, schedule, window)
    rows = []
    for home, away, kickoff in games:
        with st.expander(f"{home} vs {away}", expanded=True):
            if sport == NBA:
                stats = nba_stats(data, home, away)
                if stats is None:
                    st.info("No hay juegos suficientes para este cruce.")
                    continue
                odds = nba_inputs(home, away, empty_nba_odds(), "scan")
                for market, pick, prob, price, bounds in nba_picks(home, away, stats, odds):
                    if price:
                        r = evaluate(market, pick, prob, price, bankroll)
                        rows.append(
                            scan_row(NBA, home, away, kickoff, r, stats=stats, bounds=bounds)
                        )
            else:
                lam_h, lam_a = expected(
                    recent(data, "HomeTeam", home),
                    recent(data, "AwayTeam", away),
                    data,
                    "FTHG",
                    "FTAG",
                )
                double, goals, _ = fallback_odds(home, away)
                picks = []
                for pick, prob in double_chance(lam_h, lam_a).items():
                    price = odds_input(
                        st, pick, f"scan_{home}_{away}_dc_{pick}", double.get(pick)
                    )
                    picks.append(("Doble Oportunidad", pick, prob, price))
                picks += over_under(
                    "Goles", lam_h + lam_a, GOAL_LINES, 2.5, 1.0, f"scan_{home}_{away}", goals
                )
                for market, pick, prob, price in picks:
                    if price:
                        r = evaluate(market, pick, prob, price, bankroll)
                        rows.append(
                            scan_row(
                                SOCCER, home, away, kickoff, r, lam_h=lam_h, lam_a=lam_a
                            )
                        )

    if st.button("🔎 Evaluar partidos", type="primary", use_container_width=True):
        if len(games) < 2:
            st.warning("Elige al menos 2 partidos.")
        elif not rows:
            st.warning("Ingresa al menos una cuota.")
        else:
            store_scan(by_probability(rows), None)


def render_scanner(sport: str, data, schedule, bankroll: float, threshold: float):
    window_label = st.selectbox("Ventana de tiempo", list(SCAN_WINDOWS), index=0)
    window = SCAN_WINDOWS[window_label]

    if st.session_state["api_exhausted"]:
        render_manual_scanner(sport, data, schedule, bankroll, window)
    elif st.button("🔎 Escanear Jornada", type="primary", use_container_width=True):
        scanner = scan_nba if sport == NBA else scan
        store_scan(*scanner(data, bankroll, threshold, window))

    render_results(sport, bankroll, threshold)


def odds_input(container, label: str, key: str, value: float | None = None):
    return container.number_input(
        label, min_value=1.01, value=value, step=0.05, format="%.2f", key=f"{key}_{value}"
    )


def over_under(
    market: str,
    mu: float,
    lines: list,
    default: float,
    phi: float,
    match: str,
    prefill: dict | None = None,
):
    line = st.selectbox(
        "Línea", lines, index=lines.index(default), key=f"line_{market}_{match}_{default}"
    )
    p_over = over_probability(mu, line, phi)
    st.caption(f"Esperado: {mu:.2f} | Más: {p_over:.1%} | Menos: {1 - p_over:.1%}")
    values = (prefill or {}).get(line, (None, None))
    left, right = st.columns(2)
    picks = [(left, f"Más de {line}", p_over), (right, f"Menos de {line}", 1 - p_over)]
    return [
        (market, pick, prob, odds_input(col, pick, f"{match}_{market}_{pick}", value))
        for (col, pick, prob), value in zip(picks, values)
    ]


def render_ranking(
    selections: list,
    match_id: str,
    home: str,
    away: str,
    referee: str,
    bankroll: float,
    threshold: float,
    prefix: str = "",
) -> list:
    st.subheader("Ranking")
    results = by_probability(
        [evaluate(m, p, prob, odds, bankroll) for m, p, prob, odds in selections if odds]
    )
    if not results:
        st.info("Ingresa al menos una cuota para ver el ranking.")

    parlay = []
    for r in results:
        light, status = semaphore(r["prob_model"], r["ev"], threshold)
        entry_key = f"{match_id}_{r['market']}_{r['pick']}"
        with st.container(border=True):
            st.markdown(f"**{light} {r['market']}: {r['pick']}** @ {r['odds']:.2f}")
            st.markdown(
                f"Modelo **{r['prob_model']:.1%}** | Implícita {r['implied']:.1%}  \n"
                f"Edge {r['edge']:+.1%} | EV {r['ev']:+.1%}  \n"
                f"{status} | Stake sugerido (25% Kelly) **{r['stake']:.2f}**"
            )
            if st.checkbox("Añadir a combinada", key=f"parlay_{entry_key}"):
                parlay.append((r["market"], r["pick"], r["prob_model"], r["odds"]))
            if st.button(
                "Guardar en Bitácora", key=f"log_{entry_key}", use_container_width=True
            ):
                row = {**r, "market": f"{prefix}{r['market']}"}
                register(entry_key, home, away, referee, row)
    return parlay


def render_match(data: pd.DataFrame, bankroll: float, threshold: float):
    teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    home_team = st.selectbox("Equipo Local", teams)
    away_team = st.selectbox("Equipo Visita", [t for t in teams if t != home_team])
    match_id = f"{home_team}_{away_team}"

    home_adj = st.selectbox(f"Bajas: {home_team}", ADJUSTMENTS, key=f"adj_h_{match_id}")
    away_adj = st.selectbox(f"Bajas: {away_team}", ADJUSTMENTS, key=f"adj_a_{match_id}")

    designated = designated_referee(home_team, away_team)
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
    st.caption(
        f"Designado en fixtures.csv: {designated}"
        if designated
        else "Árbitro aún no publicado: puedes elegirlo manualmente."
    )

    home_games = recent(data, "HomeTeam", home_team)
    away_games = recent(data, "AwayTeam", away_team)

    goals_h, goals_a = expected(home_games, away_games, data, "FTHG", "FTAG")
    goals_h *= (0.88 if home_adj == NO_ATTACK else 1) * (1.12 if away_adj == NO_DEFENSE else 1)
    goals_a *= (0.88 if away_adj == NO_ATTACK else 1) * (1.12 if home_adj == NO_DEFENSE else 1)
    corners_h, corners_a = expected(home_games, away_games, data, "HC", "AC")
    corner_totals = data["HC"] + data["AC"]
    corner_phi = corner_totals.var() / corner_totals.mean() if len(data) > 1 else 1.0

    card_base = home_games["Cards_H"].mean() + away_games["Cards_A"].mean()
    league_cards = (data["Cards_H"] + data["Cards_A"]).mean()
    ref_games = data[data["Referee"] == referee]
    ref_total = (ref_games["Cards_H"] + ref_games["Cards_A"]).sum()
    ref_average = (ref_total + REF_SHRINK * league_cards) / (len(ref_games) + REF_SHRINK)
    cards_mu = max(card_base * ref_average / max(league_cards, 0.01), 0.05)

    st.subheader("Cuotas Novibet")
    double_odds, goal_odds, goal_line, kickoff, notice = match_odds(home_team, away_team)
    if kickoff:
        st.caption(f"📅 {local_kickoff(kickoff)} (México)")
    st.caption(
        notice
        or "Goles y Doble Oportunidad: mediana de casas EU. Ajusta a la cuota exacta de Novibet."
    )
    selections = []

    with st.expander("🥅 Goles", expanded=True):
        selections += over_under(
            "Goles", goals_h + goals_a, GOAL_LINES, goal_line, 1.0, match_id, goal_odds
        )

    with st.expander("🤝 Doble Oportunidad"):
        probabilities = double_chance(goals_h, goals_a)
        st.caption(" | ".join(f"{k}: {v:.1%}" for k, v in probabilities.items()))
        for column, (pick, prob) in zip(st.columns(3), probabilities.items()):
            odds = odds_input(column, pick, f"{match_id}_dc_{pick}", double_odds.get(pick))
            selections.append(("Doble Oportunidad", pick, prob, odds))

    with st.expander("🚩 Córners"):
        selections += over_under(
            "Córners", corners_h + corners_a, [7.5, 8.5, 9.5, 10.5, 11.5, 12.5], 9.5,
            corner_phi, match_id,
        )

    with st.expander("🟨 Tarjetas"):
        if referee == LEAGUE_REF:
            st.caption(f"Promedio de liga: {league_cards:.2f} tarjetas por partido")
        elif ref_games.empty:
            st.caption(f"{referee}: sin partidos esta temporada, se usa el promedio de liga")
        else:
            st.caption(
                f"{referee}: {ref_total / len(ref_games):.2f} tarjetas "
                f"en {len(ref_games)} partidos"
            )
        selections += over_under(
            "Tarjetas", cards_mu, [1.5, 2.5, 3.5, 4.5, 5.5, 6.5], 3.5, 1.0, match_id
        )

    parlay = render_ranking(
        selections, match_id, home_team, away_team, referee, bankroll, threshold
    )
    st.caption(
        f"Muestra: {len(home_games)} partidos (local) y {len(away_games)} (visita). "
        "Tarjetas = amarillas + rojas; verifica la regla de conteo en Novibet."
    )
    return (
        f"{home_team} vs {away_team}",
        parlay,
        lambda legs: joint_probability(legs, goals_h, goals_a),
        lambda legs: negative_correlation(legs, goals_h, goals_a),
    )


def line_input(label: str, key: str, value: float | None):
    line = st.number_input(label, value=value, step=1.0, format="%.1f", key=f"{key}_{value}")
    if line is not None and abs(line % 1 - 0.5) > 1e-9:
        st.warning("Usa una línea terminada en .5")
        return None
    return line


def nba_inputs(home: str, away: str, api: dict, prefix: str) -> dict:
    key = f"{prefix}_{home}_{away}"
    st.markdown("**🏆 Moneyline**")
    moneyline = tuple(
        odds_input(st, f"Gana {team}", f"nba_ml_{key}_{team}", price)
        for team, price in zip((home, away), api["moneyline"])
    )

    st.markdown("**📏 Hándicap**")
    api_line, home_price, away_price = api["spread"]
    line = line_input(f"Línea de {home}", f"nba_spread_{key}", api_line)
    if line != api_line:
        home_price = away_price = None
    spread = (
        line,
        odds_input(st, f"Cuota {home}", f"nba_sh_{key}_{line}", home_price),
        odds_input(st, f"Cuota {away}", f"nba_sa_{key}_{line}", away_price),
    )

    st.markdown("**🔢 Total de Puntos**")
    api_line, over_price, under_price = api["total"]
    line = line_input("Línea total", f"nba_total_{key}", api_line)
    if line != api_line:
        over_price = under_price = None
    total = (
        line,
        odds_input(st, "Cuota Más", f"nba_over_{key}_{line}", over_price),
        odds_input(st, "Cuota Menos", f"nba_under_{key}_{line}", under_price),
    )
    return {"moneyline": moneyline, "spread": spread, "total": total}


def render_nba_match(data: pd.DataFrame, bankroll: float, threshold: float):
    teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    home = st.selectbox("Equipo Local", teams, key="nba_home")
    away = st.selectbox("Equipo Visita", [t for t in teams if t != home], key="nba_away")
    match_id = f"{home}_{away}"

    stats = nba_stats(data, home, away)
    if stats is None:
        st.info(f"Se necesitan al menos {NBA_MIN_GAMES} juegos de local y visita.")
        return f"{home} vs {away}", [], lambda legs: 0.0, lambda legs: False

    api, kickoff, notice = nba_match_odds(home, away)
    if kickoff:
        st.caption(f"📅 {local_kickoff(kickoff)} (México)")
    st.caption(notice or "Mediana de casas US/EU. Ajusta a la línea y cuota de Novibet.")
    st.markdown(
        f"Esperado: **{stats['points'][0]:.1f} - {stats['points'][1]:.1f}** | "
        f"Margen {stats['margin'][0]:+.1f} | Total {stats['total'][0]:.1f}"
    )

    picks = nba_picks(home, away, stats, nba_inputs(home, away, api, "match"))
    bounds = {pick: b for _, pick, _, _, b in picks}
    parlay = render_ranking(
        [p[:4] for p in picks], match_id, home, away, "", bankroll, threshold, "NBA "
    )
    st.caption(f"Muestra: {stats['games'][0]} juegos (local) y {stats['games'][1]} (visita).")
    return (
        f"{home} vs {away}",
        parlay,
        lambda legs: nba_joint([bounds[leg[1]] for leg in legs], stats),
        lambda legs: nba_correlated([bounds[leg[1]] for leg in legs], stats),
    )


def render_combined(match: str, parlay: list, joint, correlated):
    st.subheader(match)
    if not 2 <= len(parlay) <= 3:
        st.info("Marca 2 o 3 mercados en el Ranking de la pestaña Partido.")
        return
    probability = joint(parlay)
    if probability == 0:
        st.error("Selecciones incompatibles: no pueden ganar a la vez.")
        return
    combined = float(np.prod([leg[3] for leg in parlay]))
    for market, pick, _, odds in parlay:
        st.markdown(f"- {market}: {pick} @ {odds:.2f}")
    st.markdown(
        f"Probabilidad **{probability:.1%}** | Cuota {combined:.2f}  \n"
        f"EV {probability * combined - 1:+.1%}"
    )
    st.caption("Usa la cuota real de la combinada en Novibet; puede diferir del producto.")
    if correlated(parlay):
        st.warning("Posible correlación negativa")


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
st.session_state.setdefault("selected_parlay_idx", set())
st.session_state.setdefault("api_blocked", {})

sport = st.radio("Deporte", [SOCCER, NBA], horizontal=True, on_change=reset_scan)
st.title("🏀 NBA Value" if sport == NBA else "⚽ Premier League Value")
load_bitacora()

try:
    if sport == NBA:
        today = date.today()
        schedule = load_nba_data(today.year if today.month >= 8 else today.year - 1)
        data = schedule.dropna(subset=["HomeTeamScore", "AwayTeamScore"])
    else:
        data = load_data(season_code(date.today()))
        schedule = None
except (requests.RequestException, pd.errors.ParserError, KeyError, ValueError) as error:
    st.error(f"No se pudieron cargar los resultados: {error}")
    st.stop()

if data.empty:
    st.warning("La temporada actual aún no tiene partidos.")
    st.stop()

fetch_odds(sport)
show_api_status()

if sport == NBA:
    latest = data["Date"].max().astimezone(MEXICO_TZ)
    st.caption(f"Último resultado en los datos: {latest:%d/%m/%Y}")

bankroll = st.number_input("Bankroll", min_value=0.0, value=1000.0, step=100.0)
threshold = st.slider("Prob. alta (%)", 50, 80, 60) / 100

tab_match, tab_scan, tab_combined, tab_log = st.tabs(
    ["⚽ Partido", "🔎 Escáner", "🎟️ Combinada", "📒 Bitácora"]
)

with tab_match:
    renderer = render_nba_match if sport == NBA else render_match
    match_name, match_parlay, match_joint, match_correlated = renderer(data, bankroll, threshold)

with tab_scan:
    render_scanner(sport, data, schedule, bankroll, threshold)

with tab_combined:
    render_combined(match_name, match_parlay, match_joint, match_correlated)

with tab_log:
    render_log()

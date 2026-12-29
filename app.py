import io
from datetime import date

import numpy as np
import pandas as pd
import requests
import streamlit as st
from scipy.stats import nbinom, poisson

BASE_URL = "https://www.football-data.co.uk"
ODDS_URL = "https://api.the-odds-api.com/v4/sports/soccer_epl/odds"
LEAGUE_REF = "Promedio Liga"
N_MATCHES = 8
REF_SHRINK = 5
KELLY_FRACTION = 0.25
GOAL_LINES = [0.5, 1.5, 2.5, 3.5, 4.5, 5.5]
REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HC", "AC", "HY", "AY", "HR", "AR"]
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

st.set_page_config(page_title="PL Value Novibet", page_icon="⚽", layout="centered")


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


@st.cache_data(ttl=3600, show_spinner="Buscando árbitro...")
def load_fixtures() -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/fixtures.csv")
    df = df[df["Div"] == "E0"].dropna(subset=["Date", "HomeTeam", "AwayTeam"]).copy()
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    return df[["Date", "HomeTeam", "AwayTeam", "Referee"]]


@st.cache_data(ttl=21600, show_spinner="Cargando cuotas...")
def load_odds(api_key: str) -> list:
    response = requests.get(
        ODDS_URL,
        headers={"x-api-key": api_key},
        params={"regions": "eu", "markets": "h2h,totals", "oddsFormat": "decimal"},
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def designated_referee(home: str, away: str):
    try:
        fixtures = load_fixtures()
    except (requests.RequestException, pd.errors.ParserError, KeyError, ValueError):
        return None
    match = fixtures[
        (fixtures["HomeTeam"] == home)
        & (fixtures["AwayTeam"] == away)
        & (fixtures["Date"] >= pd.Timestamp(date.today()))
    ].dropna(subset=["Referee"])
    if match.empty:
        return None
    return str(match.iloc[0]["Referee"]).strip() or None


def team_name(name: str) -> str:
    return API_TEAMS.get(name, name)


def median_odds(values: list) -> float:
    return max(round(float(np.median(values)), 2), 1.01)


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
        implied = {k: 1 / median_odds(v) for k, v in h2h.items()}
        for pick in ("1X", "X2", "12"):
            double[pick] = max(round(1 / (implied[pick[0]] + implied[pick[1]]), 2), 1.01)

    goals = {
        line: (median_odds(s["Over"]), median_odds(s["Under"]))
        for line, s in totals.items()
        if s["Over"] and s["Under"]
    }
    main_line = max(goals, key=lambda line: len(totals[line]["Over"])) if goals else 2.5
    return double, goals, main_line


def match_odds(home: str, away: str):
    empty = ({}, {}, 2.5)
    try:
        events = load_odds(st.secrets["ODDS_API_KEY"])
        now = pd.Timestamp.now(tz="UTC")
        for event in events:
            if (
                team_name(event["home_team"]) == home
                and team_name(event["away_team"]) == away
                and pd.Timestamp(event["commence_time"]) > now
            ):
                double, goals, main_line = parse_event(event)
                if double or goals:
                    return double, goals, main_line, None
    except (KeyError, FileNotFoundError):
        return *empty, "API Key o datos de cuotas no disponibles: ingresa las cuotas a mano."
    except (requests.RequestException, ValueError, TypeError):
        return *empty, "The Odds API no respondió: ingresa las cuotas a mano."
    return *empty, "Este partido aún no tiene cuotas en la API: ingrésalas a mano."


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


def double_chance(lam_h: float, lam_a: float) -> dict:
    goals = np.arange(11)
    matrix = np.outer(poisson.pmf(goals, lam_h), poisson.pmf(goals, lam_a))
    matrix /= matrix.sum()
    return {
        "1X": float(np.tril(matrix).sum()),
        "X2": float(np.triu(matrix).sum()),
        "12": float(1 - np.trace(matrix)),
    }


def evaluate(market: str, pick: str, prob: float, odds: float, bankroll: float) -> dict:
    ev = prob * odds - 1
    kelly = ev / (odds - 1) if ev > 0 else 0.0
    return {
        "market": market,
        "pick": pick,
        "prob": prob,
        "odds": odds,
        "implied": 1 / odds,
        "edge": prob - 1 / odds,
        "ev": ev,
        "stake": bankroll * kelly * KELLY_FRACTION,
    }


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


st.title("⚽ Premier League Value")

try:
    data = load_data(season_code(date.today()))
except (requests.RequestException, pd.errors.ParserError, KeyError, ValueError) as error:
    st.error(f"No se pudo cargar el CSV de football-data.co.uk: {error}")
    st.stop()

if data.empty:
    st.warning("La temporada actual aún no tiene partidos.")
    st.stop()

teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
home_team = st.selectbox("Equipo Local", teams)
away_team = st.selectbox("Equipo Visita", [t for t in teams if t != home_team])

designated = designated_referee(home_team, away_team)
referees = set(data["Referee"].dropna())
if designated:
    referees.add(designated)
options = [LEAGUE_REF] + sorted(referees)
referee = st.selectbox(
    "Árbitro",
    options,
    index=options.index(designated) if designated else 0,
    key=f"ref_{home_team}_{away_team}_{designated}",
)
st.caption(
    f"Designado en fixtures.csv: {designated}"
    if designated
    else "Árbitro aún no publicado: puedes elegirlo manualmente."
)

col_bank, col_threshold = st.columns(2)
bankroll = col_bank.number_input("Bankroll", min_value=0.0, value=1000.0, step=100.0)
threshold = col_threshold.slider("Prob. alta (%)", 50, 80, 60) / 100

home_games = recent(data, "HomeTeam", home_team)
away_games = recent(data, "AwayTeam", away_team)
match_id = f"{home_team}_{away_team}"

goals_h, goals_a = expected(home_games, away_games, data, "FTHG", "FTAG")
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
double_odds, goal_odds, goal_line, odds_notice = match_odds(home_team, away_team)
st.caption(
    odds_notice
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
            f"{referee}: {ref_total / len(ref_games):.2f} tarjetas en {len(ref_games)} partidos"
        )
    selections += over_under(
        "Tarjetas", cards_mu, [1.5, 2.5, 3.5, 4.5, 5.5, 6.5], 3.5, 1.0, match_id
    )

tab_ranking, tab_log = st.tabs(["📊 Ranking", "📒 Bitácora"])
log = st.session_state.setdefault("log", {})

results = sorted(
    (evaluate(m, p, prob, odds, bankroll) for m, p, prob, odds in selections if odds),
    key=lambda r: r["prob"],
    reverse=True,
)

if not results:
    tab_ranking.info("Ingresa al menos una cuota para ver el ranking.")

for r in results:
    high = r["prob"] >= threshold
    if r["ev"] > 0:
        light = "🟢" if high else "⚪"
        status = "Alta prob. con valor" if high else "Valor con prob. baja"
    else:
        light = "🟡" if high else "🔴"
        status = "Alta prob. sin valor" if high else "Sin valor"
    with tab_ranking.container(border=True):
        st.markdown(f"**{light} {r['market']}: {r['pick']}** @ {r['odds']:.2f}")
        st.markdown(
            f"Modelo **{r['prob']:.1%}** | Implícita {r['implied']:.1%}  \n"
            f"Edge {r['edge']:+.1%} | EV {r['ev']:+.1%}  \n"
            f"{status} | Stake sugerido (25% Kelly) **{r['stake']:.2f}**"
        )
        entry_key = f"{match_id}_{r['market']}_{r['pick']}"
        if r["stake"] > 0 and st.button("Registrar", key=f"log_{entry_key}"):
            log[entry_key] = {
                "Fecha": date.today().isoformat(),
                "Local": home_team,
                "Visita": away_team,
                "Árbitro": referee,
                "Mercado": r["market"],
                "Selección": r["pick"],
                "Cuota": r["odds"],
                "Prob. modelo": round(r["prob"], 4),
                "EV": round(r["ev"], 4),
                "Stake": round(r["stake"], 2),
            }
            st.toast("Registrado en la bitácora")

with tab_log:
    if log:
        log_df = pd.DataFrame(list(log.values()))
        st.dataframe(log_df, hide_index=True)
        st.download_button(
            "Descargar CSV",
            log_df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"bitacora_{date.today().isoformat()}.csv",
            mime="text/csv",
        )
    else:
        st.info("Registra una selección con EV > 0 desde el Ranking.")

st.caption(
    f"Muestra: {len(home_games)} partidos (local) y {len(away_games)} (visita). "
    "Tarjetas = amarillas + rojas; verifica la regla de conteo en Novibet."
)

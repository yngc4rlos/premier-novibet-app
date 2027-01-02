import base64
from contextlib import contextmanager
import hashlib
import hmac
import html
import inspect
import io
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components
from scipy.stats import nbinom, norm, poisson

BASE_URL = "https://www.football-data.co.uk"
FPL_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
GITHUB_URL = "https://api.github.com/repos/{repo}/contents/{path}"
USERS_FILE = "usuarios.json"
PUT_ATTEMPTS = 3  # intento inicial y reintentos si el sha quedó viejo
LEGACY_LOG = "bitacora.csv"
OWNER_USER = "carlos"
DEFAULT_BANKROLL = 1000.0
INACTIVITY_DAYS = 30
TOUCH_SECONDS = 600  # no reescribir last_active más de una vez cada 10 min
# True: la purga AUTOMÁTICA da 30 días de gracia a perfiles anteriores sin last_active.
# False: los elimina de inmediato. La limpieza manual siempre es estricta.
AUTO_GRACE = True
MAX_ATTEMPTS, LOCK_SECONDS = 5, 300
MEXICO_TZ = ZoneInfo("America/Monterrey")
UK_TZ = ZoneInfo("Europe/London")
TODAY = "Todo el día"
SCAN_WINDOWS = {
    "Esta semana (Próximos 3 días)": timedelta(days=3),
    "Próximas 24 horas (Hoy / Mañana)": timedelta(hours=24),
    "Todos los disponibles": None,
    TODAY: None,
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
# Supuestos del ajuste implícito por bajas ofensivas
ABSENCE_WEIGHT = 0.5   # el relevo cubre la mitad de la producción perdida
ABSENCE_CAP = 0.12     # recorte máximo de goles esperados
ABSENCE_DAYS = 45      # bajas más antiguas ya pesan en el historial del equipo
REPORT_DAYS = 10       # el estado de FPL solo describe la jornada próxima
RESULTS = ["Pendiente", "Ganada", "Perdida", "Nula", "Eliminar"]
LOG_COLUMNS = [
    "ID", "Fecha", "Local", "Visita", "Árbitro", "Mercado", "Selección",
    "Cuota", "Prob. modelo", "EV", "Stake", "Resultado", "Ganancia_Neta", "Registrado",
]
NUMERIC_COLUMNS = ["Cuota", "Prob. modelo", "EV", "Stake", "Ganancia_Neta"]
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

SOCCER = "⚽ Premier League"
NBA = "🏀 NBA"
BREF_URL = "https://www.basketball-reference.com/leagues"
NBA_SEASON = 2027
EASTERN_TZ = ZoneInfo("America/New_York")
NBA_MATCHES = 10
NBA_MIN_GAMES = 3
NBA_MIN_STD_MARGIN = 10.0
NBA_MIN_STD_TOTAL = 15.0
NBA_SPREADS = [-5.5, -2.5, 2.5, 5.5]
NBA_TOTAL_OFFSETS = [-6, 0, 6]
NBA_PLAYER_MIN_GAMES = 3
NBA_PLAYER_MIN_MINUTES = 10
# mercado: (columna, desviación = factor * raíz(promedio), separación entre líneas)
NBA_PROPS = {"Puntos": ("PTS", 1.6, 4), "Rebotes": ("TRB", 1.15, 2), "Asistencias": ("AST", 1.1, 2)}
NBA_CODES = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BRK",
    "Charlotte Hornets": "CHO", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHO",
    "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR", "Utah Jazz": "UTA", "Washington Wizards": "WAS",
}

ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
CATEGORIES = {
    "Todos": None,
    "Goles/Puntos": {"Goles", "Ambos Anotan", "Total Puntos"},
    "Doble Op./Hándicap": {"Doble Oportunidad", "Hándicap", "Moneyline"},
    "Córners/Tarjetas": {"Córners", "Tarjetas"},
    "Jugadores": set(),
}
CARD_LIMIT = 24
NFL = "🏈 NFL"
NFL_URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
LOGO_NFL = "https://a.espncdn.com/i/teamlogos/nfl/500/{}.png"
NFL_PHOTO = "https://a.espncdn.com/i/headshots/nfl/players/full/{}.png"
NFL_MATCHES = 8
NFL_MIN_GAMES = 3
NFL_MIN_STD_MARGIN = 13.0
NFL_MIN_STD_TOTAL = 10.0
NFL_SPREADS = [-6.5, -3.5, -2.5, 2.5, 3.5, 6.5]
NFL_TOTAL_OFFSETS = [-6, -3, 0, 3, 6]
NFL_TD_PRIOR, NFL_TD_WEIGHT = 0.2, 3
# mercado: (columna, posiciones, promedio mínimo, desviación mínima, separación entre líneas)
NFL_PROPS = {
    "Yardas por Pase": ("pass_yds", {"QB"}, 50, 45.0, 25),
    "Yardas por Tierra": ("rush_yds", {"RB", "FB"}, 10, 20.0, 10),
    "Yardas por Recepción": ("rec_yds", {"WR", "TE"}, 10, 20.0, 10),
}
NFL_TEAMS = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL",
    "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
    "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL",
    "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
    "Los Angeles Rams": "LAR", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN",
    "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT",
    "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
    "Tennessee Titans": "TEN", "Washington Commanders": "WSH",
}
ESPN_SOCCER_TEAMS = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams"
LOGO_SOCCER = "https://a.espncdn.com/i/teamlogos/soccer/500/{}.png"
LOGO_NBA = "https://a.espncdn.com/i/teamlogos/nba/500/{}.png"
PL_PHOTOS = [
    "https://resources.premierleague.com/premierleague/photos/players/110x140/p{}.png",
    "https://resources.premierleague.com/premierleague25/photos/players/110x140/{}.png",
]
NBA_PHOTO = "https://a.espncdn.com/i/headshots/nba/players/full/{}.png"
PLACEHOLDER = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" fill="#21262d"/><circle cx="32" cy="24" r="12" fill="#6e7681"/>'
    '<path d="M10 62c2-16 12-22 22-22s20 6 22 22z" fill="#6e7681"/></svg>'
)
# Respaldo si ESPN no responde con la lista de equipos
SOCCER_IDS = {
    "Arsenal": 359, "Aston Villa": 362, "Bournemouth": 349, "Brentford": 337,
    "Brighton": 331, "Burnley": 379, "Chelsea": 363, "Coventry": 388,
    "Crystal Palace": 384, "Everton": 368, "Fulham": 370, "Hull": 306, "Ipswich": 373,
    "Leeds": 357, "Leicester": 375, "Liverpool": 364, "Man City": 382, "Man United": 360,
    "Newcastle": 361, "Nott'm Forest": 393, "Southampton": 376, "Sunderland": 366,
    "Tottenham": 367, "West Ham": 371, "Wolves": 380,
}
NBA_LOGO_CODES = {
    "BRK": "bkn", "CHO": "cha", "GSW": "gs", "NOP": "no", "NYK": "ny", "PHO": "phx",
    "SAS": "sa", "UTA": "utah", "WAS": "wsh",
}
CALENDAR_DAYS = 4  # hoy y los siguientes 3 días

CSS = """
<style>
.stApp,[data-testid="stHeader"]{background:#0e1117;color:#e6edf3}
.stApp h1,.stApp h2,.stApp h3,.stApp p,.stApp label,.stApp summary,
[data-testid="stMetricValue"]{color:#e6edf3}
[data-testid="stCaptionContainer"] p{color:#8b949e}
.block-container{padding:3.5rem .8rem 4rem}
[class*="st-key-card_"]{background:#161b22;border:1px solid #30363d;border-radius:14px;
  box-shadow:0 2px 10px rgba(0,0,0,.35);padding:.75rem}
[data-testid="stExpander"] details{background:#161b22;border:1px solid #30363d;border-radius:14px}
.stButton button,.stDownloadButton button,.stFormSubmitButton button,[data-testid="stPopover"] button{width:100%;
  min-height:2.75rem;border-radius:14px;background:#161b22;color:#e6edf3;border:1px solid #30363d}
.stButton button[kind="primary"],[data-testid="stBaseButton-primary"]{background:#1f6f43;
  border-color:#3fb950;color:#fff}
[class*="st-key-match_"] button{min-height:5.2rem;box-shadow:0 2px 10px rgba(0,0,0,.35)}
[class*="st-key-match_"] button p{font-size:.85rem;line-height:1.35}
[class*="st-key-row_"] [data-testid="stHorizontalBlock"]{flex-wrap:nowrap;gap:.5rem}
[class*="st-key-row_"] [data-testid="stColumn"]{min-width:0;flex:1 1 0;width:0}
[data-testid="stPopoverBody"]{background:#161b22;border:1px solid #30363d;border-radius:14px}
[data-testid^="stBaseButton-segmented_control"],[data-testid^="stBaseButton-pills"]{
  background:#161b22;color:#e6edf3;border-color:#30363d;border-radius:999px}
[data-testid="stBaseButton-segmented_controlActive"],[data-testid="stBaseButton-pillsActive"]{
  background:#1f6f43;color:#fff;border-color:#3fb950}
div[data-baseweb="select"]>div,div[data-baseweb="input"],div[data-baseweb="base-input"],
.stNumberInput input,.stNumberInput button{background:#0e1117;color:#e6edf3}
.badge{display:inline-block;padding:.18rem .6rem;border-radius:999px;font-weight:700;
  font-size:.9rem;white-space:nowrap}
.badge.high{background:#12361f;color:#56d364;border:1px solid #2ea043}
.badge.mid{background:#3a2d0c;color:#e3b341;border:1px solid #9e6a03}
.mk{color:#8b949e;font-size:.75rem;text-transform:uppercase;letter-spacing:.04em}
.pk{font-weight:600;margin:.1rem 0 .45rem}
.hero{background:linear-gradient(135deg,#161b22,#1c2733);border:1px solid #30363d;
  border-radius:14px;padding:1rem;text-align:center;font-weight:700;font-size:1.15rem}
.hero small{display:block;color:#8b949e;font-weight:400;font-size:.8rem}
.hero .teams{display:flex;align-items:center;justify-content:space-around;gap:.5rem}
.hero .team{flex:1;min-width:0}
.hero .team img{width:64px;height:64px;object-fit:contain;display:block;margin:0 auto .3rem}
.hero .vs{color:#8b949e;font-size:.9rem}
[class*="st-key-match_"] button img{height:1.6rem;max-height:none;vertical-align:middle}
.player{display:flex;align-items:center;gap:.7rem;margin-bottom:.4rem}
.player img{width:58px;height:58px;object-fit:cover;object-position:top;border-radius:50%;
  background:#21262d;border:1px solid #30363d;flex:none}
</style>
"""

st.set_page_config(page_title="Cazador de Cuota Mínima", page_icon="⚽", layout="centered")
EV_MARGEN = 0.03

# ===== Semáforo de probabilidad (ajusta aquí los tramos) =====
PROB_GREEN = 0.70  # verde: desde este valor
PROB_YELLOW = 0.50  # amarillo: desde este valor y bajo PROB_GREEN; debajo, rojo
PROB_COLORES = {"high": "#16A34A", "mid": "#D97706", "low": "#DC2626"}


def prob_level(prob: float) -> str:
    return "high" if prob >= PROB_GREEN else "mid" if prob >= PROB_YELLOW else "low"


def prob_color(prob: float) -> str:
    return PROB_COLORES[prob_level(prob)]


def prob_dot(prob: float) -> str:
    return {"high": "🟢", "mid": "🟡", "low": "🔴"}[prob_level(prob)]


def prob_bar(prob: float) -> str:
    width = min(max(prob, 0.0), 1.0) * 100
    return (
        f'<div class="prob"><div>Prob. <em class="pt {prob_level(prob)}">{prob:.1%}</em></div>'
        f'<div class="track"><div style="width:{width:.1f}%;background:{prob_color(prob)}">'
        "</div></div></div>"
    )


def _activar_semaforo():
    global market_card, parlay_builder
    card_original, parlay_original = market_card, parlay_builder

    def market_card(pick, prefix, threshold, bankroll, show_match=False):
        rentables = st.session_state.setdefault("rentables", {})
        odds = st.session_state.get(f"odds_{prefix}_{pick['key']}")
        if odds is None and pick["key"] in rentables:
            odds = rentables[pick["key"]][1]
        if odds is None:
            ESTADO_CARD[f"{prefix}_{pick['key']}"] = (
                f"Sin cuota · rentable arriba de @{pick['min_odds']:.2f}"
            )
        else:
            ev = pick["prob_model"] * odds - 1
            if ev >= EV_MARGEN:
                estado = "🟢 Rentable"
                rentables[pick["key"]] = (pick, odds)
            else:
                estado = "🟡 Al límite" if ev >= 0 else "🔴 No rentable"
                rentables.pop(pick["key"], None)
            ESTADO_CARD[f"{prefix}_{pick['key']}"] = f"{estado} · @{odds:.2f} · EV {ev:+.1%}"
        card_original(pick, prefix, threshold, bankroll, show_match)

    def agregar(picks):
        slip = st.session_state["slip"]
        partidos = {p["match"] for p in slip.values()}
        for p in picks:
            if p["match"] not in partidos:
                slip[p["key"]] = p
                partidos.add(p["match"])

    def parlay_builder(bankroll):
        ahora = datetime.now(timezone.utc)
        candidatos = [
            (p["prob_model"] * odds - 1, odds, p)
            for p, odds in st.session_state.get("rentables", {}).values()
            if not p["kickoff"] or p["kickoff"] > ahora
        ]
        candidatos.sort(key=lambda c: c[0], reverse=True)
        with seccion(f"🟢 Picks rentables ({len(candidatos)})"):
            if not candidatos:
                st.caption("Captura cuotas en los mercados para llenar esta lista.")
            else:
                for ev, odds, p in candidatos:
                    st.markdown(
                        f"{p['match']} · {p['market']} {p['pick']} · "
                        f"@{odds:.2f} · EV {ev:+.1%}"
                    )
                st.button(
                    "⚡ Agregar el mejor de cada partido",
                    key="auto_rentables",
                    width="stretch",
                    on_click=agregar,
                    args=([c[2] for c in candidatos],),
                )
        parlay_original(bankroll)


class _StSemaforo:
    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def tabs(self, labels, *args, **kwargs):
        if "🎟️ Parlay" in labels:
            _activar_semaforo()
        return self._real.tabs(labels, *args, **kwargs)
st = _StSemaforo(st)
st.markdown(CSS, unsafe_allow_html=True)
APP_VERSION = "0.3.0"


def _americana_activa():
    return st.session_state.get("fmt_cuota") == "Americana"


def _a_americana(d):
    if d <= 1:
        return f"@{d:.2f}"
    if d >= 2:
        return f"+{int(np.ceil((d - 1) * 100 - 1e-9))}"
    return f"-{int(np.floor(100 / (d - 1) + 1e-9))}"


def _a_decimal(a):
    if a is None or abs(a) < 100:
        return None
    d = 1 + (a / 100 if a > 0 else 100 / -a)
    return d if d >= 1.01 else None


def _convertir(texto):
    if not _americana_activa() or not isinstance(texto, str):
        return texto
    return re.sub(r"@(\d+\.\d{2})", lambda m: _a_americana(float(m[1])), texto)


def _formatear_boletos():
    global ticket_html
    original = ticket_html

    def ticket_html(row):
        salida = original(row)
        if _americana_activa():
            salida = salida.replace(f"@{row['Cuota']:.2f}", _a_americana(row["Cuota"]), 1)
        return salida


class _StCuotas:
    def __init__(self, real):
        self._st = real

    def __getattr__(self, name):
        return getattr(self._st, name)

    def button(self, label, *args, **kwargs):
        return self._st.button(_convertir(label), *args, **kwargs)

    def markdown(self, body, *args, **kwargs):
        return self._st.markdown(_convertir(body), *args, **kwargs)

    def caption(self, body, *args, **kwargs):
        return self._st.caption(_convertir(body), *args, **kwargs)

    def metric(self, label, value, *args, **kwargs):
        return self._st.metric(label, _convertir(value), *args, **kwargs)

    def plotly_chart(self, figure, *args, **kwargs):
        for trace in figure.data:
            if trace.text is not None:
                trace.text = [_convertir(t) for t in trace.text]
        return self._st.plotly_chart(figure, *args, **kwargs)

    def number_input(self, label, *args, **kwargs):
        key = kwargs.get("key") or ""
        if not key.startswith(("odds_", "slip_odds_")):
            return self._st.number_input(label, *args, **kwargs)
        estado = self._st.session_state
        cuotas = estado.setdefault("cuotas", {})
        if not _americana_activa():
            if key not in estado and key in cuotas:
                estado[key] = cuotas[key]
            d = self._st.number_input(label, *args, **kwargs)
            if d is None:
                cuotas.pop(key, None)
            else:
                cuotas[key] = d
            return d
        self._st.fragment(_teclado_americano)(key, label)
        return cuotas.get(key)


def _tecla(buf: str, tecla: str):
    valor = st.session_state.get(buf, "")
    if tecla in ("-", "+"):
        valor = tecla + valor.lstrip("+-")
    elif tecla == "⌫":
        valor = valor[:-1]
    elif tecla == "C":
        valor = ""
    elif tecla == ".":
        if "." not in valor and valor.lstrip("+-"):
            valor += "."
    elif len(valor) < 8:
        valor += tecla
    st.session_state[buf] = valor


def _teclado_americano(key: str, label: str):
    """Teclado propio: no hay campo de texto, así que no se abre el del móvil."""
    buf, safe = f"buf_{key}", re.sub(r"[^a-zA-Z0-9_-]", "-", key)
    cuotas = st.session_state.setdefault("cuotas", {})
    if buf not in st.session_state:
        actual = cuotas.get(key)
        st.session_state[buf] = _a_americana(actual) if actual else ""
    st.caption(f"{label} (americana)")
    st.markdown(
        '<div style="font-size:1.5rem;font-weight:800;text-align:right;padding:.3rem .8rem;'
        'border:1px solid var(--line);border-radius:12px">'
        f"{st.session_state[buf] or '—'}</div>",
        unsafe_allow_html=True,
    )
    filas = (("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("-", "0", "+"), (".", "⌫", "C"))
    nombres = {"-": "\\-", "+": "\\+", "C": "Limpiar"}
    for n, fila in enumerate(filas):
        with st.container(key=f"row_kp{n}_{safe}"):
            for columna, tecla in zip(st.columns(3), fila):
                columna.button(
                    nombres.get(tecla, tecla), key=f"kp_{n}_{fila.index(tecla)}_{key}",
                    width="stretch", on_click=_tecla, args=(buf, tecla),
                )
    if st.button("Aplicar", key=f"kp_ok_{key}", type="primary", width="stretch"):
        try:
            decimal = _a_decimal(float(st.session_state[buf]))
        except ValueError:
            decimal = None
        if st.session_state[buf] and decimal is None:
            st.caption("Usa +100 o más, o entre -10000 y -100.")
            return
        if decimal is None:
            cuotas.pop(key, None)
            st.session_state.pop(key, None)
        else:
            cuotas[key] = st.session_state[key] = decimal
        st.rerun()


st = _StCuotas(st)
st.markdown(
    """<style>
.appbar{display:none!important}
.block-container::before{content:"⚽ Cazador de Cuota · v__V__"!important;display:block;
  text-align:center;font-weight:800}
.block-container::after{content:"v__V__"!important;display:block;text-align:center;
  color:#64748B;font-size:.75rem}
</style>""".replace("__V__", APP_VERSION),
    unsafe_allow_html=True,
)


def seccion(titulo: str):
    """Bloque siempre visible con título (sustituye a los acordeones)."""
    caja = st.container(border=True)
    with caja:
        st.markdown(f"**{titulo}**")
    return caja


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
def load_data(season: str, div: str = "E0") -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/mmz4281/{season}/{div}.csv")
    df = df.dropna(subset=REQUIRED).copy()
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    df["Cards_H"] = df["HY"] + df["HR"]
    df["Cards_A"] = df["AY"] + df["AR"]
    if "Referee" not in df.columns:
        df["Referee"] = np.nan
    df["Referee"] = df["Referee"].map(lambda v: v.strip() if isinstance(v, str) else np.nan)
    return df.sort_values("Date")


@st.cache_data(ttl=3600, show_spinner="Cargando calendario...")
def load_fixtures(div: str = "E0") -> pd.DataFrame:
    df = fetch_csv(f"{BASE_URL}/fixtures.csv")
    df = df[df["Div"] == div].dropna(subset=["Date", "HomeTeam", "AwayTeam"]).copy()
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
    players["read_at"] = datetime.now(timezone.utc)
    return players[players["element_type"].isin([1, 2, 3, 4])]


_DIV_ACTIVA = []  # liga que se está evaluando en el escáner global


def liga_elegida() -> str:
    """Chip de fútbol elegido; puede ser "ALL"."""
    return st.session_state.get("liga", "E0")


def liga() -> str:
    """Código football-data real: nunca devuelve "ALL"."""
    if _DIV_ACTIVA:
        return _DIV_ACTIVA[-1]
    elegida = liga_elegida()
    if elegida != "ALL":
        return elegida
    chosen = st.session_state.get("selected", {}).get(SOCCER) or {}
    return chosen.get("div") or "E0"


@contextmanager
def en_liga(div: str):
    _DIV_ACTIVA.append(div)
    try:
        yield
    finally:
        _DIV_ACTIVA.pop()


def ligas_de(group: str) -> dict:
    """{código: nombre} de las ligas reales del deporte, sin "ALL"."""
    return {code: name for name, code in LIGAS[group].items() if code != "ALL"}


def upcoming_fixtures(div: str = None) -> pd.DataFrame:
    try:
        fixtures = load_fixtures(div or liga())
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
    home_factor: float = 1.0,
    away_factor: float = 1.0,
) -> dict:
    home_games = recent(data, "HomeTeam", home)
    away_games = recent(data, "AwayTeam", away)
    lam_h, lam_a = expected(home_games, away_games, data, "FTHG", "FTAG")
    lam_h *= home_factor
    lam_a *= away_factor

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


def net_profit(log: pd.DataFrame) -> np.ndarray:
    won = log["Resultado"] == "Ganada"
    lost = log["Resultado"] == "Perdida"
    return np.select(
        [won, lost], [log["Stake"] * (log["Cuota"] - 1), -log["Stake"]], 0.0
    ).round(2)


def normalize_log(df: pd.DataFrame) -> pd.DataFrame:
    df = df.reindex(columns=LOG_COLUMNS)
    for column in LOG_COLUMNS:
        if column in NUMERIC_COLUMNS:
            df[column] = pd.to_numeric(df[column], errors="coerce").fillna(0.0)
        else:
            df[column] = df[column].fillna("").astype(str)
    df["Ganancia_Neta"] = net_profit(df)
    return df


def parse_log(raw: bytes) -> pd.DataFrame:
    text = raw.decode("utf-8-sig")
    if len(text.strip().splitlines()) < 2:
        return empty_log()
    df = pd.read_csv(io.StringIO(text), dtype={"ID": str})
    df.columns = df.columns.str.strip()
    if "ID" not in df.columns:
        raise KeyError("ID")
    return normalize_log(df)


def combine_logs(base: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    frames = [normalize_log(f) for f in (base, new) if not f.empty]
    if not frames:
        return empty_log()
    merged = pd.concat(frames, ignore_index=True)
    # Cada boleto conserva su posición original aunque se actualice.
    order = merged["ID"].drop_duplicates()
    latest = merged.drop_duplicates("ID", keep="last").set_index("ID")
    return latest.loc[order].reset_index().reindex(columns=LOG_COLUMNS)


def github_request(method: str, path: str, **kwargs) -> requests.Response:
    return requests.request(
        method,
        GITHUB_URL.format(repo=st.secrets["GITHUB_REPO"], path=path),
        headers={
            "Authorization": f"token {st.secrets['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "Cache-Control": "no-cache",
        },
        timeout=20,
        **kwargs,
    )


def read_github_file(path: str):
    """Devuelve (contenido, sha); (None, None) si el archivo no existe."""
    response = github_request("GET", path)
    if response.status_code == 404:
        return None, None
    response.raise_for_status()
    payload = response.json()
    if payload.get("encoding") != "base64":
        raise ValueError("Formato no soportado")
    return base64.b64decode(payload["content"]), payload["sha"]


def write_github_file(path: str, content: bytes, sha) -> requests.Response:
    body = {
        "message": f"Actualizar {path}",
        "content": base64.b64encode(content).decode("ascii"),
    }
    if sha:
        body["sha"] = sha
    return github_request("PUT", path, json=body)


def update_github_file(path: str, build) -> bool:
    """GET, build(contenido) y PUT; ante 409/422 repite todo con el sha más reciente.

    build recibe el contenido actual (None si no existe) y devuelve los bytes a
    escribir, o None para no escribir. Se vuelve a llamar en cada reintento para no
    pisar cambios guardados por otra sesión.
    """
    for attempt in range(PUT_ATTEMPTS):
        raw, sha = read_github_file(path)
        content = build(raw)
        if content is None:
            return False
        response = write_github_file(path, content, sha)
        if response.status_code not in (409, 422) or attempt == PUT_ATTEMPTS - 1:
            break
        time.sleep(attempt + 1)
    response.raise_for_status()
    return True


def log_path(user: str = "") -> str:
    return f"bitacora_{user or st.session_state['current_user']}.csv"


def read_bitacora_from_github():
    raw, sha = read_github_file(log_path())
    return (empty_log() if raw is None else parse_log(raw)), sha


def github_error(error: Exception) -> str:
    if isinstance(error, requests.HTTPError):
        return f"GitHub respondió {error.response.status_code}: revisa token, repositorio y archivo."
    if isinstance(error, requests.RequestException):
        return "No hubo conexión con GitHub."
    if isinstance(error, (KeyError, FileNotFoundError)):
        return "Faltan GITHUB_TOKEN, GITHUB_REPO o columnas en el archivo."
    return "El archivo de GitHub tiene un formato no válido."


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
    merged = empty_log()

    def build(raw):
        nonlocal merged
        remote = empty_log() if raw is None else parse_log(raw)
        merged = combine_logs(remote, df)
        merged = merged[~merged["ID"].isin(removed)].reset_index(drop=True)
        return merged.to_csv(index=False).encode("utf-8-sig")

    if not touch_activity():
        st.error("No se guardó: este perfil ya no existe.")
        return False
    try:
        update_github_file(log_path(), build)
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


def read_users():
    raw, sha = read_github_file(USERS_FILE)
    users = {} if raw is None else json.loads(raw.decode("utf-8-sig"))
    if not isinstance(users, dict):
        raise ValueError("usuarios.json no válido")
    return users, sha


def update_users(change) -> bool:
    """Aplica change(users) sobre la versión más reciente; False si change la rechaza."""
    def build(raw):
        users = {} if raw is None else json.loads(raw.decode("utf-8-sig"))
        if not isinstance(users, dict):
            raise ValueError("usuarios.json no válido")
        if change(users) is False:
            return None
        return json.dumps(users, ensure_ascii=False, indent=2).encode("utf-8")

    return update_github_file(USERS_FILE, build)


def hash_pin(pin: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{pin}".encode("utf-8")).hexdigest()


def ensure_user_log(user: str):
    """Crea bitacora_{usuario}.csv si falta; el dueño hereda bitacora.csv."""
    def build(raw):
        if raw is not None:
            return None
        log = empty_log()
        if user == OWNER_USER:
            legacy, _ = read_github_file(LEGACY_LOG)
            if legacy is not None:
                log = parse_log(legacy)
        return log.to_csv(index=False).encode("utf-8-sig")

    update_github_file(log_path(user), build)


# ===== Actividad y limpieza por inactividad =====
PURGE_ERRORS = (requests.RequestException, KeyError, FileNotFoundError, ValueError, OSError)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_utc(value):
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def touch_activity(force: bool = False) -> bool:
    """Sella last_active; False solo si el perfil ya no existe o se está eliminando."""
    user = st.session_state.get("current_user")
    if not user or (not force and time.time() - st.session_state.get("touched_at", 0) < TOUCH_SECONDS):
        return True
    exists = False

    def change(users: dict):
        nonlocal exists
        record = users.get(user)
        exists = record is not None and not record.get("purge")
        if not exists:
            return False
        record["last_active"] = utc_now()

    try:
        update_users(change)
    except PURGE_ERRORS:
        return True  # sin conexión: se reintenta en la siguiente acción
    if exists:
        st.session_state["touched_at"] = time.time()
    return exists


@st.cache_resource
def last_purge() -> dict:
    return {}


def safe_user(user) -> bool:
    return (isinstance(user, str) and user != OWNER_USER
            and re.fullmatch(r"[a-z0-9]{1,20}", user) is not None)


def is_inactive(record, days: int, grace: bool) -> bool:
    if not isinstance(record, dict):
        return True
    if record.get("purge"):
        return True  # purga anterior incompleta
    if grace and "last_active" not in record:
        return False
    last = parse_utc(record.get("last_active"))
    return last is None or datetime.now(timezone.utc) - last > timedelta(days=days)


def user_files(user: str, names: list) -> list:
    if not safe_user(user):
        return []
    pattern = re.compile(rf"bitacora_{user}\.csv|(?:draft|parlay)_{user}\..+|tmp_{user}_.*")
    return sorted(n for n in names if n != LEGACY_LOG and pattern.fullmatch(n))


def cleanup_inactive_profiles(days: int = INACTIVITY_DAYS, dry_run: bool = False,
                              grace: bool = False, only=None) -> dict:
    """Elimina perfiles inactivos y sus archivos; con dry_run solo los lista."""
    report = {"when": utc_now(), "users": [], "files": [], "logs": 0, "errors": []}
    users = read_users()[0]
    targets = [u for u, r in users.items()
               if safe_user(u) and is_inactive(r, days, grace)
               and (only is None or u in only)]
    if grace and not dry_run:
        def stamp(current: dict):
            pending = [r for u, r in current.items()
                       if safe_user(u) and isinstance(r, dict) and "last_active" not in r]
            for r in pending:
                r["last_active"] = utc_now()
            return bool(pending)

        update_users(stamp)
    if not targets:
        return report
    response = github_request("GET", "")
    response.raise_for_status()
    remote = [item["name"] for item in response.json() if item.get("type") == "file"]
    local = [n for n in os.listdir(".") if os.path.isfile(n)]
    for user in sorted(targets):
        found = user_files(user, remote)
        local_found = user_files(user, local)
        if dry_run:
            report["users"].append(user)
            report["files"] += sorted(set(found) | set(local_found))
            continue
        marked = False

        def mark(current: dict):
            nonlocal marked
            # Se revalida con la versión más reciente: pudo volver a entrar.
            marked = user in current and is_inactive(current[user], days, grace)
            if not marked:
                return False
            current[user] = {**(current[user] if isinstance(current[user], dict) else {}),
                             "purge": True}

        try:
            update_users(mark)
            if not marked:
                continue
            for name in found:
                _, sha = read_github_file(name)
                if sha:
                    github_request(
                        "DELETE", name, json={"message": f"Purga: {name}", "sha": sha}
                    ).raise_for_status()
            for name in local_found:
                os.remove(name)
            update_users(lambda current: current.pop(user, None) is not None)
        except PURGE_ERRORS as error:
            report["errors"].append(f"{user}: {github_error(error)}")
            continue
        deleted = set(found) | set(local_found)
        report["users"].append(user)
        report["files"] += sorted(deleted)
        report["logs"] += f"bitacora_{user}.csv" in deleted
    return report


def run_purge(**options):
    try:
        report = cleanup_inactive_profiles(**options)
    except PURGE_ERRORS as error:
        report = {"when": utc_now(), "users": [], "files": [], "logs": 0,
                  "errors": [github_error(error)]}
    last_purge().clear()
    last_purge().update(report)


def auto_purge():
    if not st.session_state.get("purge_done"):
        st.session_state["purge_done"] = True
        run_purge(grace=AUTO_GRACE)


def reset_session():
    done = st.session_state.get("purge_done", False)
    st.session_state.clear()
    st.session_state["purge_done"] = done


def start_session(user: str, bankroll: float):
    reset_session()
    st.session_state["current_user"] = user
    st.session_state["saved_bankroll"] = float(bankroll)


def create_profile(user: str, pin: str):
    """Devuelve un mensaje de error, o None si la sesión quedó iniciada."""
    if not re.fullmatch(r"[a-z0-9]{3,20}", user):
        return "Usuario: de 3 a 20 letras o números, sin espacios ni acentos."
    if not re.fullmatch(r"[0-9]{4}", pin):
        return "El PIN debe tener exactamente 4 dígitos."
    salt = secrets.token_hex(16)
    record = {"salt": salt, "pin": hash_pin(pin, salt), "bankroll": DEFAULT_BANKROLL,
              "last_active": utc_now()}

    def add(users: dict):
        if user in users:
            return False
        users[user] = record

    try:
        if user in read_users()[0]:
            return "Ese usuario ya existe."
        ensure_user_log(user)
        if not update_users(add):
            return "Ese usuario ya existe."
    except (requests.RequestException, KeyError, FileNotFoundError, ValueError) as error:
        return github_error(error)
    start_session(user, DEFAULT_BANKROLL)


@st.cache_resource
def failed_logins() -> dict:
    return {}


def log_in(user: str, pin: str):
    """Devuelve un mensaje de error, o None si la sesión quedó iniciada."""
    attempts = failed_logins()
    count, since = attempts.get(user, (0, 0.0))
    if count >= MAX_ATTEMPTS:
        if time.time() - since < LOCK_SECONDS:
            return "Demasiados intentos. Espera 5 minutos."
        count = 0
    try:
        record = read_users()[0].get(user)
        valid = record is not None and hmac.compare_digest(
            hash_pin(pin, record["salt"]), record["pin"]
        )
        if not valid:
            attempts[user] = (count + 1, time.time())
            return "Usuario o PIN incorrectos."
        if record.get("purge"):
            return "Este perfil se está eliminando por inactividad."
        ensure_user_log(user)
    except (requests.RequestException, KeyError, FileNotFoundError, ValueError) as error:
        return github_error(error)
    attempts.pop(user, None)
    start_session(user, record.get("bankroll", DEFAULT_BANKROLL))
    touch_activity(force=True)


def save_bankroll():
    user, value = st.session_state["current_user"], float(st.session_state["bankroll"])

    def change(users: dict):
        if user not in users:
            return False
        users[user]["bankroll"] = value

    try:
        saved = update_users(change)
    except (requests.RequestException, KeyError, FileNotFoundError, ValueError) as error:
        st.error(f"No se guardó el bankroll. {github_error(error)}")
        return
    if saved:
        st.session_state["saved_bankroll"] = value
        st.toast("✅ Bankroll guardado")
    else:
        st.error("No se guardó el bankroll: tu perfil ya no existe.")


def log_out():
    pending = st.session_state["dirty"] or st.session_state["removed"]
    if pending and not st.session_state.get("force_logout"):
        sync_pending()
        if st.session_state["dirty"] or st.session_state["removed"]:
            st.session_state["force_logout"] = True
            st.warning("Hay cambios sin guardar. Toca Salir otra vez para descartarlos.")
            return
    reset_session()


def auth_form(key: str, label: str, action):
    with st.form(key, border=False):
        user = st.text_input("Usuario", max_chars=20, key=f"{key}_user")
        pin = st.text_input("PIN (4 dígitos)", type="password", max_chars=4, key=f"{key}_pin")
        sent = st.form_submit_button(label, type="primary", width="stretch")
    if sent:
        error = action(user.strip().lower(), pin)
        if error:
            st.error(error)
        else:
            st.rerun()


def render_auth():
    with st.container(border=True, key="card_auth"):
        st.subheader("⚽ Cazador de Cuota Mínima")
        login_tab, signup_tab = st.tabs(["🔑 Iniciar Sesión", "📝 Crear Perfil"])
        with login_tab:
            auth_form("login", "Entrar", log_in)
        with signup_tab:
            auth_form("signup", "Crear Perfil", create_profile)


def mexico_now() -> str:
    return datetime.now(MEXICO_TZ).strftime("%d/%m/%Y %H:%M")


# Selector jerárquico: deporte -> liga
LIGAS = {
    "Fútbol": {
        "Todas": "ALL",
        "Bundesliga": "D1", "Premier League": "E0", "LaLiga": "SP1",
        "Liga Portugal": "P1", "Ligue 1": "F1", "Serie A": "I1",
    },
    "Baloncesto": {"Todas": "ALL", "NBA": NBA},
    "Fútbol Americano": {"Todas": "ALL", "NFL": NFL},
}
LIGA_CORTA = {"D1": "BUN", "E0": "PRE", "SP1": "LAL", "P1": "POR", "F1": "L1", "I1": "SA"}
ICONO_GLOBAL = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" '
    'stroke="#4ADE80" stroke-width="2.5"><circle cx="24" cy="24" r="19"/>'
    '<ellipse cx="24" cy="24" rx="9" ry="19"/><path d="M5 24h38M9 13h30M9 35h30"/></svg>'
)
LOGOS_LIGA_US = {
    NBA: "https://a.espncdn.com/i/teamlogos/leagues/500/nba.png",
    NFL: "https://a.espncdn.com/i/teamlogos/leagues/500/nfl.png",
}


# Logo oscuro de KwickSlip (WebP con fondo negro puro, para mix-blend-mode: screen)
LOGO_KWICKSLIP = (
    "UklGRkoWAABXRUJQVlA4ID4WAABwXQCdASprAWYAPikQh0KhoQk1AxAMAUJZ27hbyD4cX91O4H7lZXBx1/afyA/z"
    "PaA8wD9B/6d+Qvaa8wH6sf5H+x9gD0AP5r/aOsA9AD9gPTP/3f90+Cn9hP+l/ifgC/kP9MzXP+e/iP+w3yW8Vfn3"
    "4tfup5l/pv6f+Mv9m/7X+Q01f4x9WfoX9s/Yv+2f9L/h+0B1QH5FfAL+E/xX+lf0/9mv67/y/9nzLOk/5r/T+oL6"
    "v/Nv8Z/af2j/wH7e9I/1k/x35IfQB/Gv5r/ePyh/xf//+mv9L4q32v/m+wB/LP6f/m/8d+53+O+lL98/1/+E/cf/"
    "Lf//3p/lH9x/0v+a/c3/Kf/////oJ/HP5t/if7b/kv+n/fP/7/yvu29jH7Mexz+uP3/lyAGS+Tetdu1K1kO+2n6g"
    "fWJxSBfJAvkgXyQLvtAL4W076T1xt+KH3qh1KyhfH8kdybkoUiFch87oSyaadFGQ9IsRk+tfleKcDPLDal9YI8nH"
    "hhCpSoK3cL4lnRkEL2KbvGZ59qWztIJ69+3s+UtUteyWy+qbU7tjYQ/sQp9noKDlkZEnzbC4RvsM9oOjmW6fF85/"
    "S1bOHMtwtdBQ3ykqvtBmL5YIlkF1uAhMBoCVpfT5clMB8ZRUSB0K/uiS9JW93r7Qizp5I1P9XooCdPGLm++dEuJc"
    "X+o5AG97rszTjmDy4ZskZILQ+rh/wewDekB8CRUJd97nixzjbRJXMaEakLw+UNRPYw8tU3MUKXdmw2eXrpDJ4qp6"
    "kTGBMHpacVX4Ho5TKVBsT30qlZBRiWgEaGJNy4DciVDpFuYWXIv6UrbLtJLC1ICrWUeKBRrm4ayojLnEusshEdCu"
    "ZMm8v2Yw1ldg/R8Ryfw2dGISINQrc9tRxTh6WgvG98LN/cRvQktjxfQhmKWcmkiXR15nrP6iKNKZXlu52k7ukV//"
    "8a4DHhCsj9W4YyB+yCkC+SBfJAvjGA+xSotfcMrXgVS9uWHGUC2NRLa0ltaS2tJbVIAA/vrWZUHiVhZFGkxO7so4"
    "NhaJTT1sDyAFkvJ7l/40DAVYl6Md8AqjGJQWpc1ePaAldYoZVFlVzL6JsKgaHAo8daFK/lhZX+FZKJx9EDyLJft6"
    "Xz+7mF/z+h5xEKv52qlQ9+7xmMEec/spSTwaeUjj1bQ6rSwoMjETTOcH1XvRg18SNdRQLUz+CgZSf1ubm8aKUvaA"
    "Jf14l1w5P6hibMjW0cqJr0Gy4NsBlUHm4BEvzi1jZyDuarrzl0kecRMS/ukpZsRytqGbLOC1POIFakKMecdhSp86"
    "wp2xD8pZZFzeMVqdK2mFbqGWqhP+5Ox+Vj69HgRZ9d58mbDv0uE0DYP//KoqKGMJIKXVwVcRf/93/jl0wgDieOZo"
    "r/8Hu/N0i8cl0thNqz88cM9yqwgMv3qwn169YKajJu6wZ/SEL/wQ3nT4iaOz5GBHqsl82RiNzCTugKDcb+kgIsOo"
    "TB+Q51GlEIfaQn/CYw2+TqHg+OCTuL6y51VslWg0dJS5uv8GKf4ne8yWMb6mGAwpPuG1Mb6nNMGnbdkW4Y36iXCb"
    "CU7dzRGRS/Vzgbhaj0hxBh2zloucU1fwYpPaklFiu3x4229wmF+LVtiEWhAy2NnkEsTpH7ICYU5uNx7G8g6r4WPE"
    "CmcRavk0KJJ40ECnlkkTSMn6KEFoylStRhvlvCPAahyaUS/FCDIUuMCCBMM5ttFerPyD02UINeGrGI33j0bXWaTf"
    "zMeuMTyIt7blLVctEit1XxOas4/4j5sgejUMAp1Ui0yd4OTAkloR2xyXp/i1bYhFn4lE/ROnEMo5iHZtbtP1sQNc"
    "y05oxyxVTQZ20foEqmx5tQSZLPr+MvCQrNbFqpZdknW31IZOaGoD8Pi6JVRJ8RDJdCI3fdLxH9M+dgReeROm+Sjn"
    "RfTrR6DsnZyTgT6e/MQAJPS+MaY7J2AEwu2dNlAd82FVgbLXuxD4JCzYFjmDVdsXN2fTKipanB9B4N/6F/FcDV7R"
    "umcVup4hUwnBfRMAqh4yW7iNWt7S2v+6yv1Hk/GZTWo8P8UgUIqQyxlMZ//0DYimeLooNiDFJEffcCLIiBu0v9gK"
    "61CSbYc5LkApUcvaKQR+Un03j7yg9jtbkrOtKQf/X2lWnjrFxdWnPNlOWkJtHxhQM4X/Fxhv1jVNdHPj5OkK5+qy"
    "rQX/J3UEBJDvFYGAkbIsfpnShWwzLC8HOdOs9cf5f8DlkqGRWev8wtJVMYf5vYcbtJCzDiAmF/0Cx5kQooSEsZjr"
    "P6b5Ie8UHPN4evcO047YceASzORkcYIS/eUq05qRXXBakKcuMhdDjHf8esfmbbD7aaLxhy+5jZTPAu6ZoxwRnMWe"
    "zTvvHZp53MHXUFEdKjBJxWPWSruiiYdjGw/apVdXcxLh6L/R3x1A6HyL8LcEZT1bFM7gWU+BuxUNZJVcwuRITnSN"
    "izvneeAquEpHVdsH0WL6NbqHdd/S4sLfbiG/El4run4+WvkJj9C79fVwDuyHY4581ZxkmqngjY7bHx9/HrZcTs6i"
    "0KpuOuh4kVn1o1HKFoVCd2I+eLEQgsa80cu0wcIuf4YJRWZ5ZXudPGx5phJIaYZ5zswthAwDlL0G+bbPvJBajiRJ"
    "Mg0yARhtcyAXI7cLftpw1MgxxyRf33FFntKqw663h7aKJilbX9MX/WKTYh500lFkjF2q+fZjdcPYeC9nLeqOdNoe"
    "oq3Oe8r169u6+M25agSN7A7dxV0VBof84yl9lqIFqVFnJXEjRRveCxZIaxjFuEtdBfiLBhF6HlkkXNVZf4yUpgWM"
    "Bx9tY7VOp3XC5s+k5g74JoR0ZZUMvGWiqZ+6APQhbyJty1j9SbU8MmfDWYO7ZUYlM105SO/8TBBq1HvnC7W+7XWj"
    "awlg7RHPPDdiovs/0UtlcQWsQZbNsEGvQrBQSrM6nla8gqOlGQs84PWWwcPzW1Uk6MtKqg67Z1RlOBT41/W6xbGf"
    "7+pt9E3akh7tYCIpVLbVgI/YAqmybUb8d5UUHwopKFDmCir2X2Uj6NZ95OcIe4gGX8ThCHoTMJ+TZ6anTbFmiXLf"
    "OA+B+dMoJ4i/1YZ73tmJNSvXS8j6OiRz9pQNfszSeD9U8D9RamqnbKwOLHEcT4kI6v/zJ9RQWfSIxnXpz0+qjyTZ"
    "q58hvhuTqvVVtga+fKrSfqyf1lhTa0TPburYzP3IxGyc9Vuq08GFLHLcXkY5ipNB+3RTjjzSCVyw4rrHJIImrQOq"
    "OZZCEsSuwxK6a1H52DdsXHXuKIK2VciMJjVKGhH8jQUrdn5B5jj9fekkoKYF6bzn5CncZBelBONe/+s1gkpe023A"
    "0d6l71jzpmvmWLTNcKoqzmGgcPnF/EUuT0bzAAKQLedLKWdAvXlMeWRg5PODksIjvZUzS8sypnXbTByXBZiDtkwW"
    "MiINdWtAVo0GtVtrLKwdyRA40lHqpBlYNSgDnf5AbZkEX8R+wQfkFaPktk+knkmxmMnktJMzdxiT91LYeEGaLUdF"
    "ppdSODrovTHynQHviy1qn20wPnOq7NIFGtl32MMlgI7tltFr+6Qnfn4gpvG0fbfpJ+Lv8ta1c7h09hk1rvKv9vXX"
    "c0xABUb8iBX6HiIZAS2WWCARLlbTb1twsG1FyKRaTvPsG4mVAc0BfyIVRgy3bRztxfUlUxDrv0LjbvG8M/HQTlQQ"
    "op11UCQBQAjQ7G7s8YesnMAQUQSwpvKc87n4u7BzzOiR7y8KWQcRT5YWKrqJN7kMUm/jdD5hudLK3vVn+ki/md/k"
    "fGcq2wl608KXVg6NHZHOqrQVTjBLdF+lDkLhH/jJbDPm8J/ii66ur0OqRgYU8v3dijCFQkS8rr/8XZXeu3VszNW4"
    "PPfd2n8jqSp5K+BbVCwrfesadGX0bLV0zFKFtTUtmCpCS5VoebYjEV+TCj6Z69Up8NvChpDIvkmop4PslM+THhkH"
    "x694oY/R38LTf4kOvvwmLmoGk2ti9l/WBL6ZMr8O3nsRitZmhgWDap28V0S9P/i7obwUvuERnRm3fKiKdUnxk2rM"
    "fBgxXgHugpfjlfnpaJcs/G75AlnOFpVQNCXKWYcw2srnXensj+FDhQ2MrdeyR+7EsY09QvGNcpza2jKkPWflrfxs"
    "qGfW2hwxn75F52837MG4YpLzdQStVjR8C67cM4D8hqxdZmCV93J5kXRr4XlkCtnMd+s10mSk+FjP2c8oIyz/BQcJ"
    "0QD4NuislqdelWoSr+mCkn5ARDT2ALw7AgK4QqP/44DNWjDPtZE8UfToW+lfFpN1XlDDmsbY9bhk3IvuYPOT7/9F"
    "WJtf/CDlCLJvaYyPqCijnuT2n8aFm+r6qlSCGhvjEVsegoWp952CMcpJXPAEqNRIBV3/n8JRFNXQKy8HowzGzX8R"
    "mPdXUYG+5hUgQmBKO7S48fDg/kUqBXt+iZyhE4g31xmulZaZFDNc3Oycd3YcLDI2OsjZbuZw7uJki8cUn0MVczC9"
    "77DqBP7q/bE6U77+hq5+Qg8IwAD5OfMPhAfNqB0uk8wmBayW4y+mHCBlZkoIvyIIa1aUgwFEc8O/+VVOigGYuB0N"
    "c7FydwvHseXN4inNnzxCp2qFo5HjGcDrsT8XYszs/2jljI8Fr/GEaWo9a1BZjE/s2nXp4LGE7X/2rMKCQ6BnjkBV"
    "TLjd4Jz60kaOZHAxKCAtq25H9LUSx2+lnQ73b+VXb3ObWvkSAzEjdkawtema5NydZzIxnb66FWVT0BsBJGvJ6oxX"
    "/6mOv/heIbm2Eq+6SAcKyAklDNWSEo0xluHjC59pFxZTQ3tHo9+kkQ/pb+F/a+Ex9GLVoZm0etMcD11wI2InYTC7"
    "f3/99a5fEWjEgDy9ODfBJm5FttKcDFINtgtdg/2D8ohTvlrn7FzgqfxpvxJVMGKG2AFNOne4B+7jLaBjpj5K2KBY"
    "hAEFLq9KEmn+PNpuu2Oici1ieX2vCiRo7MoCaM1L0YA60j1tMyQofBcMmbeqfj5hqvKSAVWajwZxOcu8QE9Auac1"
    "/7qtcvkt5+VdQk8OtaEXII8k2UOXMjVJNxlwYbDTxO10Svrng0oxQm1Xzdp3rfIg0rxYURzxr7MHO6t7Av2KFYfe"
    "0foaXXUJ4v1k2rPArsw73MN+k2elBPV64lJVhnMFcmwsZUl0TJRcyg0gB+iiosTwXCQrv34eUHhKnAGPv/ERoG/g"
    "N6PdD2b/79qDt4/q4iUoeFazuW4SXfgCyFXCCGtdBhKPoAhq+MWWA06ap5RPhZjULUAdBxlDymVIH5L3Z2eUvw6U"
    "k/ARImieHOCdjow6fINAa2r8/Wsji/6d9W+SAeTcehRfYKjs8yYgZhinxFDMktnqd0at0ZVc1/xvjzaU+saNt9kn"
    "Bosx7g9BPJoH9glh7ZfTzCXvD+dChcxM0yhUNqDnxDZ81rzDyrLjODFHeaAwZ6iyMd3pKLw0YR3aah6B2WCS0dVg"
    "24XBlyslQSwyl4YKUqnn750D3SlPl7P5zR7z4UU1/qAXhhFqogEecbEDwf17njmJPeUf+4KWmEAIricDNLQ9gIBZ"
    "xh2vJirWdx2R7a06mxyFtTwYvrM+1TcFjXCftPWHjadnTIG2TP5lws4aIzs0z/VXYytvdsr9VZBcevNpIs9zCH5U"
    "Y1DBguTiUq0mwUGMehlwoLAc3IePCQriowoDsIL509Rf939FqAT/JG8QmxzwvRK8eXGr27L8QVwLphlK56W12d0D"
    "x+nXxa0xOXM8Ysf7AnJF7/EQ0VOsrjdxApacxV6YmtguclcXCN6M1ln+JrLLb19EXy7z+UOBiuWGcRgV2PJqtPJn"
    "ikWOPTZ6ET3Wi+N8Z0HQLEOdkKC+Zbupkc9Y/0KKwadMWPV+08y24T6LYd3SCPM4QiUPenbUpruYlWlFT11ZlfRL"
    "9FwR5F9Tk77DnAIraJaqPTqC9nLg/YuBNCQRpT/BVei+O1yijVldyOIc4uSX3Je4ewQzkqIhFYiiySbdoHhOYlmU"
    "qT3v6XS9fZhZKUgcs11tQ6tKTBjXwMVA8660Lo7DnUOJtRqIbpXrZpzfft+q9yqUNIALRXRrswZduB9aoDc+MkZh"
    "CP9X4JZIocJ5Jk34wZZ+DK5k6HoPUpUpizlgdFgyVAQGXhbW0wTOTYXc2TprLOMds2qDo6y7SCjAm+vI7IbbToW/"
    "UiiBOLrE3YHn0b7gQy0YLC1UDEkAryZLV5OeOVhHKr1ck2lFFmz3+jeJFTJIkuuL4b25ArsxGljHTOSzVzT4S45F"
    "fJSiTtJG1HeE8zNmvgKzLu+sLZRIw+4r+q//3bQ+0VvkygekMHJjdN8MwMTrOPbDKWWfhKnxHtgRV798kyo0uRY2"
    "vRZ+xALJLIAD/dW/T+MmEY/uJas7WeJUM9a/YAUow3acgYQPZKew4hQssDoG/hqxzWe8QxXftEmBmmuu1WqUdE+d"
    "7t5RaNDgEQBKvPQD6JEjoKswzNXmGZkBBA0ZuD8Xtv1OVLptIOgsav1hYGtaAfo4oUyV+E5JwS/qqK+aGXltYvXr"
    "Udw06R5/zgPpP6jeF74QhhIZACT5uLgnLN7d3NSqoTKdHDFEFwvsASPyGyUS0s2SG72dDa9d8A69gDSpSQfh6yXK"
    "BPsz3KzU2RDcA1IKD6qvzqDutyDxraUxaSVro5qBUUpqmhr+IFLjYS8SBpcZ8o6UHuZfqWs0iXGE02IZyjoJfeT8"
    "I+o0YDiKP+6x2l3s3V5SNwQV2BpmZkq42C06f3LEPetY5xsArxSv/HMq9UfgW7KPPrJ9qjyDBFxI94s+kv19FZHy"
    "aFznyxyVZvlDztvq8if6I/S+/3Bwlt/t/KzOqcdppzazGiKRWlfui/GDykccpZarHj6iesPUiYdsayGClw5VU1if"
    "Sb3pskouEke4sMbDMyA9c/4grktzxgF4qzDjkfFKK9d5o6JPwlSKO+GKySyKvMmOwAsy/Vv5PxVL1Ndl1sJ12f38"
    "QI8vzZF2+WO1BTykNe+64Kfe6nQ8Lj9xzfS4rrojQSFPKtTZAC3JD+PgmRYCw0ESkrYo/zHc3kbQgH53Ay0RecMP"
    "329/Js8wA2u5WvfEBpumrE8atxJmdfkWhCUNMK1mf2acJYC6iqgiIbnBdwB9EjwjyucpeiWgR/k70B3NjNo0QDS3"
    "pkp9+R/Sw8v0BjTa4c5FTt2Vc6xrgPHuB9PHx8Tao2Kun9T0ch+Uf81dquOgeOvFjgthYWjkdT+ksqwvZ+37gYLn"
    "m3spe9ctSIKPJu6Byw7BYA2e/8qlhxwojahtRKkkSM1W3Ln8lbuylRyO/rq7RvlR2XswQqX8lFqR12CAPxylnnFS"
    "SO6eEiLZK0Rt1aw7t8D0D2ZTthOezeamaxWtcLCcEt2O9C1qVe39S2yjfY5Vi1lRO5tabUpMbl07ixF7Uy0m2jel"
    "q1e+xF465TpT46FFldOGNgWI/ydBk41z0bmqQmrbe/HUOGl9zBCfBVjPb1E8WwVY5xeHJcaBTCf1LsHgesFfTKmG"
    "EPyo/XSnHEyAzJN+u3rqkUO7fDogSeskkief4Ch9GCCpf5qW0hvwpdWamEjIASH+BxFLkYh/0tgRHkG0SxhdG5b5"
    "wEMIiOhzsWgCA15Qxmv+2ju3gEAR1Olv0AVBwQBob5tyvbJAAAA="
)


def logo_html() -> str:
    """Logo embebido; si el dato está dañado o el navegador no lo pinta, texto."""
    try:
        valido = base64.b64decode(LOGO_KWICKSLIP, validate=True).startswith(b"RIFF")
    except ValueError:
        valido = False
    if not valido:
        return '<span class="ks-text">KwickSlip</span>'
    return f'<img class="ks-logo" src="data:image/webp;base64,{LOGO_KWICKSLIP}" alt="KwickSlip">'


def ejecutar_js(codigo: str):
    """Corre JavaScript sobre la página, en versiones nuevas y anteriores de Streamlit."""
    if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
        st.html(f"<script>{codigo}</script>", unsafe_allow_javascript=True)
    else:  # en un iframe: el documento de la app es el del padre
        components.html(
            "<script>const s=window.parent.document.createElement('script');"
            f"s.textContent={json.dumps(codigo)};"
            "window.parent.document.body.appendChild(s);s.remove();</script>",
            height=0,
        )


def respaldo_avatares():
    """Cambia por la silueta cualquier avatar cuya imagen no cargue."""
    ejecutar_js(
        "(()=>{const S=" + json.dumps(PLACEHOLDER) + ";"
        "const fix=e=>{if(e&&e.matches&&e.matches('img.ks-avatar')&&e.getAttribute('src')!==S)e.src=S};"
        "if(!window.ksAvatar){window.ksAvatar=true;"
        "document.addEventListener('error',ev=>fix(ev.target),true)}"
        "document.querySelectorAll('img.ks-avatar').forEach(e=>{if(e.complete&&!e.naturalWidth)fix(e)})})();"
    )


def boton_arriba():
    """Flecha global; el script la muestra solo al bajar."""
    st.markdown(
        '<a class="ed-up" href="#top-edgedesk" target="_self" aria-label="Volver arriba">↑</a>',
        unsafe_allow_html=True,
    )
    ejecutar_js(_JS_ARRIBA)


# "Volver arriba": escuchas instalados una sola vez por página
_JS_ARRIBA = """
if (!window.edArriba) {
  window.edArriba = true;
  document.addEventListener("click", function (e) {
    if (!e.target.closest(".ed-up")) return;
    e.preventDefault();
    const inicio = document.getElementById("top-edgedesk");
    if (inicio) inicio.scrollIntoView({behavior: "smooth", block: "start"});
    const main = document.querySelector('[data-testid="stMain"]');
    if (main) main.scrollTo({top: 0, behavior: "smooth"});
    window.scrollTo({top: 0, behavior: "smooth"});
  }, true);

  // La clase va en la raíz del documento para que sobreviva a los redibujos
  let pendiente = false;
  const revisar = function () {
    pendiente = false;
    const contenedores = document.querySelectorAll(
      '[data-testid="stMain"], [data-testid="stAppViewContainer"]');
    let y = Math.max(window.scrollY, document.documentElement.scrollTop, document.body.scrollTop);
    contenedores.forEach(function (c) { y = Math.max(y, c.scrollTop); });
    document.documentElement.classList.toggle("ed-visible", y > 240);
  };
  const alDesplazar = function () {
    if (!pendiente) { pendiente = true; requestAnimationFrame(revisar); }
  };
  // En captura: recibe también el scroll de los contenedores internos
  document.addEventListener("scroll", alDesplazar, {capture: true, passive: true});
  window.addEventListener("scroll", alDesplazar, {passive: true});
  window.addEventListener("resize", alDesplazar, {passive: true});
  revisar();
}
"""

# Abre la pestaña Análisis y la deja justo debajo de la barra pegada
_JS_ANALISIS = """
(function (turno) {
  let intentos = 0;
  function saltar() {
    const tab = Array.from(document.querySelectorAll('[role="tab"]'))
      .find(t => t.textContent.trim() === "Análisis");
    if (!tab) { if (++intentos < 40) setTimeout(saltar, 150); return; }
    tab.click();
    setTimeout(function () {
      const main = document.querySelector('[data-testid="stMain"]');
      const barra = document.querySelector(".st-key-barra");
      const limite = barra ? 60 + barra.offsetHeight : 60;
      const delta = tab.getBoundingClientRect().top - limite - 8;
      if (main) main.scrollBy({top: delta, behavior: "smooth"});
    }, 350);
  }
  saltar();
})(TURNO);
"""


def render_filters():
    """Expander de bankroll y filtro del escáner; devuelve (bankroll, umbral)."""
    with st.expander("⚙️ Bankroll y filtros"):
        st.session_state.setdefault("bankroll", st.session_state["saved_bankroll"])
        bankroll = st.number_input(
            "Bankroll", min_value=0.0, step=100.0, key="bankroll", on_change=save_bankroll
        )
        threshold = st.slider(
            "Prob. mínima del escáner (%)", 50, 80, round(PROB_GREEN * 100), key="threshold"
        ) / 100
    return bankroll, threshold


LEAGUE_LOGOS = {"D1": 10, "E0": 23, "SP1": 15, "P1": 14, "F1": 9, "I1": 12}


TSDB_LEAGUES = {
    "D1": (4331, "bundesliga"), "E0": (4328, "premier"), "SP1": (4335, "la liga"),
    "P1": (4344, "primeira"), "F1": (4334, "ligue 1"), "I1": (4332, "serie a"),
}


@st.cache_data(ttl=86400, show_spinner=False)
def league_badge(code: str) -> str:
    """Escudo vigente de TheSportsDB; un fallo de red no se guarda en caché."""
    league_id, expected_name = TSDB_LEAGUES[code]
    response = requests.get(
        "https://www.thesportsdb.com/api/v1/json/123/lookupleague.php",
        params={"id": league_id}, timeout=4,
    )
    response.raise_for_status()
    league = (response.json().get("leagues") or [{}])[0]
    badge = league.get("strBadge")
    if not badge or expected_name not in (league.get("strLeague") or "").lower():
        raise ValueError("escudo no disponible")
    return badge + "/small"


@st.cache_data(ttl=3600, show_spinner=False)
def league_logo(code: str) -> str:
    """Markdown del logo: escudo vigente, si no ESPN, si no solo el nombre."""
    if code == "ALL":
        return f"![]({ICONO_GLOBAL}) "
    if code in LOGOS_LIGA_US:
        return f"![]({LOGOS_LIGA_US[code]}) "
    try:
        url = league_badge(code)
    except (requests.RequestException, ValueError, KeyError, AttributeError):
        url = f"https://a.espncdn.com/i/leaguelogos/soccer/500/{LEAGUE_LOGOS[code]}.png"
        if resolve_photo((url,)) == PLACEHOLDER:
            return ""
    return f"![]({url}) "


_LG = 'html body .stApp [class*="st-key-row_lg"] button'
LEAGUE_CSS = (
    f"<style>{_LG}{{background:transparent!important;border:0!important;"
    "border-bottom:3px solid transparent!important;border-radius:0!important;"
    "box-shadow:none!important;padding:.3rem 0!important}"
    f'{_LG}[data-testid^="stBaseButton-primary"]{{border-bottom-color:#16A34A!important}}'
    f"{_LG} p{{display:flex;flex-direction:column;align-items:center;gap:.25rem;"
    "text-align:center;font-size:.74rem;line-height:1.2;color:var(--text)!important}"
    f"{_LG} img{{height:3rem!important;width:4.5rem!important;max-width:100%!important;"
    "max-height:none!important;object-fit:contain!important;background:transparent!important;"
    "border:0;border-radius:0!important;padding:0!important;"
    "filter:drop-shadow(0 0 1px rgba(255,255,255,.85)) "
    "drop-shadow(0 0 1px rgba(255,255,255,.6))}"
    f"{_LG}{{min-height:5.2rem!important}}</style>"
)


def pick_league(state_key: str, name: str):
    st.session_state[state_key] = name


def league_chips(leagues: dict, state_key: str) -> str:
    names = list(leagues)
    current = st.session_state.get(state_key)
    if current not in names:
        # Fútbol conserva su liga; los demás arrancan en su primera liga real.
        current = next(
            (n for n, c in leagues.items() if c == liga_elegida()),
            next(n for n, c in leagues.items() if c != "ALL"),
        )
        st.session_state[state_key] = current
    st.markdown(LEAGUE_CSS, unsafe_allow_html=True)
    for row in range(0, len(names), 3):
        with st.container(key=f"row_lg{row}"):
            for column, name in zip(st.columns(3), names[row:row + 3]):
                column.button(
                    league_logo(leagues[name]) + name,
                    key=f"lg_{leagues[name]}",
                    type="primary" if name == current else "secondary",
                    width="stretch",
                    on_click=pick_league,
                    args=(state_key, name),
                )
    return current


def render_user_bar():
    """Encabezado, barra fija y filtros; devuelve (deporte, bankroll, umbral)."""
    st.session_state.setdefault("last_sync_time", mexico_now())
    if st.session_state.pop("just_refreshed", False):
        st.toast("✅ Estadísticas y calendarios actualizados")
    st.markdown('<div id="top-edgedesk"></div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="ed-title">{logo_html()} <span class="ed-ver">v{APP_VERSION}</span></div>',
        unsafe_allow_html=True,
    )
    with st.container(key="barra"):
        with st.container(key="row_user"):
            name, leave = st.columns([2, 1], vertical_alignment="center")
            name.markdown(f"👤 Perfil: **{st.session_state['current_user']}**")
            leave.button("🚪 Salir", key="logout", width="stretch", on_click=log_out)
        st.segmented_control(
            "Formato de cuota", ["Decimal", "Americana"], default="Decimal",
            key="fmt_cuota", label_visibility="collapsed",
        )
        group = st.selectbox(
            "Deporte", list(LIGAS), key="sport_group", label_visibility="collapsed"
        )
        league = league_chips(LIGAS[group], f"league_{group}")
    bankroll, threshold = render_filters()
    if st.button("🔄 Actualizar Datos", key="refresh", width="stretch"):
        st.cache_data.clear()
        st.session_state.pop("scan_results", None)
        st.session_state["last_sync_time"] = mexico_now()
        st.session_state["just_refreshed"] = True
        st.rerun()
    st.caption(f"🕒 Última actualización: {st.session_state['last_sync_time']} (CST)")
    choice = LIGAS[group][league]
    st.session_state["global"] = choice == "ALL"
    if group != "Fútbol":
        if choice == "ALL":
            # El partido abierto decide qué datos se cargan.
            codes = list(ligas_de(group))
            opened = st.session_state.get("match_open")
            choice = opened if opened in codes else codes[0]
        return choice, bankroll, threshold
    if choice != liga_elegida():
        st.session_state["liga"] = choice
        st.session_state["selected"].pop(SOCCER, None)
        for key in ("scan_results", "match_open"):
            st.session_state.pop(key, None)
    return SOCCER, bankroll, threshold


def sync_pending():
    log = st.session_state["bitacora"]
    save_bitacora_to_github(log[log["ID"].isin(st.session_state["dirty"])])


def set_result(entry_id: str, result: str):
    log = st.session_state["bitacora"].copy()
    log.loc[log["ID"] == entry_id, "Resultado"] = result
    log["Ganancia_Neta"] = net_profit(log)
    st.session_state["bitacora"] = log
    st.session_state["dirty"].add(entry_id)
    sync_pending()


def delete_entry(entry_id: str):
    log = st.session_state["bitacora"]
    st.session_state["removed"].add(entry_id)
    st.session_state["dirty"].discard(entry_id)
    st.session_state["bitacora"] = log[log["ID"] != entry_id].reset_index(drop=True)
    sync_pending()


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
        "Ganancia_Neta": 0.0,
        "Registrado": mexico_now(),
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


def bref_page(path: str) -> str:
    response = requests.get(
        f"{BREF_URL}/{path}",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        timeout=30,
    )
    response.raise_for_status()
    return response.content.decode("utf-8", errors="replace")


def nba_tipoff(day: pd.Timestamp, start) -> datetime:
    try:
        hour = datetime.strptime(str(start).strip().upper() + "M", "%I:%M%p").time()
    except ValueError:
        hour = datetime.strptime("23:59", "%H:%M").time()
    return datetime.combine(day.date(), hour, tzinfo=EASTERN_TZ)


@st.cache_data(ttl=43200, show_spinner="Cargando calendario NBA...")
def load_nba_games() -> pd.DataFrame:
    first = f"NBA_{NBA_SEASON}_games.html"
    index = bref_page(first)
    months = list(dict.fromkeys(re.findall(rf"NBA_{NBA_SEASON}_games-[a-z0-9-]+\.html", index)))
    pages = [] if months else [index]
    for month in months:
        time.sleep(1)
        pages.append(bref_page(month))
    frames = [pd.read_html(io.StringIO(page), attrs={"id": "schedule"})[0] for page in pages]
    raw = pd.concat(frames, ignore_index=True)
    df = pd.DataFrame(
        {
            "Date": pd.to_datetime(raw["Date"], format="%a, %b %d, %Y", errors="coerce"),
            "Start": raw.get("Start (ET)"),
            "HomeTeam": raw["Home/Neutral"],
            "AwayTeam": raw["Visitor/Neutral"],
            "HomeScore": pd.to_numeric(raw["PTS.1"], errors="coerce"),
            "AwayScore": pd.to_numeric(raw["PTS"], errors="coerce"),
        }
    )
    return df.dropna(subset=["Date", "HomeTeam", "AwayTeam"]).sort_values("Date")


@st.cache_data(ttl=43200, show_spinner="Cargando jugadores NBA...")
def load_nba_players() -> pd.DataFrame:
    page = bref_page(f"NBA_{NBA_SEASON}_per_game.html")
    df = pd.read_html(io.StringIO(page), attrs={"id": "per_game_stats"})[0]
    df = df.rename(columns={"Tm": "Team"})
    for column in ("G", "MP", "PTS", "TRB", "AST"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.dropna(subset=["Player", "Team", "G", "PTS"])
    df = df[df["Team"].isin(NBA_CODES.values())]
    # Jugadores traspasados: se conserva el último equipo listado.
    return df.drop_duplicates("Player", keep="last")


def espn_team(name: str) -> str:
    """Traduce un nombre de ESPN al nombre usado en la app (por el apodo, que es único)."""
    words = str(name).split()
    if not words:
        return ""
    nicknames = {team.split()[-1].lower(): team for team in NBA_CODES}
    return nicknames.get(words[-1].lower(), str(name))


@st.cache_data(ttl=10800, show_spinner="Cargando marcador NBA...")
def load_espn_scoreboard(dates: str) -> list:
    response = requests.get(
        f"{ESPN_URL}/scoreboard",
        params={"dates": dates, "limit": 1000},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    response.raise_for_status()
    games = []
    for event in response.json().get("events", []):
        try:
            competition = event["competitions"][0]
            sides = {c["homeAway"]: c for c in competition["competitors"]}
            home = espn_team(sides["home"]["team"]["displayName"])
            away = espn_team(sides["away"]["team"]["displayName"])
            if home not in NBA_CODES or away not in NBA_CODES:
                continue
            status = event["status"]["type"]
            games.append(
                {
                    "id": event["id"],
                    "home": home,
                    "away": away,
                    "kickoff": datetime.fromisoformat(event["date"].replace("Z", "+00:00")),
                    "state": status.get("state"),
                    "completed": bool(status.get("completed")),
                    "preseason": event.get("season", {}).get("type") == 1,
                    "home_score": pd.to_numeric(sides["home"].get("score"), errors="coerce"),
                    "away_score": pd.to_numeric(sides["away"].get("score"), errors="coerce"),
                }
            )
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return games


@st.cache_data(ttl=43200, show_spinner="Cargando historial NBA (ESPN)...")
def load_espn_history(today: date) -> pd.DataFrame:
    rows = []
    start = date(NBA_SEASON - 1, 10, 1)
    while start <= today:
        following = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = following - timedelta(days=1)
        for game in load_espn_scoreboard(f"{start:%Y%m%d}-{end:%Y%m%d}"):
            if game["preseason"]:
                continue
            local = game["kickoff"].astimezone(EASTERN_TZ)
            done = game["completed"]
            rows.append(
                {
                    "Date": pd.Timestamp(local.date()),
                    "Start": local.strftime("%I:%M%p").lstrip("0")[:-1].lower(),
                    "HomeTeam": game["home"],
                    "AwayTeam": game["away"],
                    "HomeScore": game["home_score"] if done else np.nan,
                    "AwayScore": game["away_score"] if done else np.nan,
                    "EventId": game["id"],
                }
            )
        start = following
    if not rows:
        raise ValueError("ESPN sin partidos")
    return pd.DataFrame(rows).drop_duplicates("EventId").sort_values("Date")


@st.cache_data(ttl=43200, show_spinner="Cargando datos NBA...")
def load_nba_history(today: date):
    try:
        games = load_nba_games()
        if games.empty:
            raise ValueError("Calendario vacío")
        return games, "Basketball-Reference"
    except (requests.RequestException, ImportError, KeyError, IndexError, ValueError):
        return load_espn_history(today), "ESPN"


@st.cache_data(ttl=43200, show_spinner=False)
def load_espn_box(event_id: str) -> list:
    response = requests.get(
        f"{ESPN_URL}/summary",
        params={"event": event_id},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    response.raise_for_status()
    rows = []
    for block in response.json().get("boxscore", {}).get("players", []):
        team = espn_team(block["team"]["displayName"])
        for table in block.get("statistics", []):
            labels = table.get("names") or table.get("labels") or []
            for athlete in table.get("athletes", []):
                values = dict(zip(labels, athlete.get("stats", [])))
                minutes = pd.to_numeric(values.get("MIN"), errors="coerce")
                if not minutes > 0:
                    continue
                rows.append(
                    {
                        "Player": athlete["athlete"]["displayName"],
                        "Team": team,
                        "MP": float(minutes),
                        "PTS": pd.to_numeric(values.get("PTS"), errors="coerce"),
                        "TRB": pd.to_numeric(values.get("REB"), errors="coerce"),
                        "AST": pd.to_numeric(values.get("AST"), errors="coerce"),
                    }
                )
    return rows


@st.cache_data(ttl=43200, show_spinner="Cargando jugadores (ESPN)...")
def load_espn_players(home: str, away: str, today: date) -> pd.DataFrame:
    history = load_espn_history(today).dropna(subset=["HomeScore", "AwayScore"])
    frames = []
    for team in (home, away):
        played = history[(history["HomeTeam"] == team) | (history["AwayTeam"] == team)]
        rows = []
        for event_id in played["EventId"].tail(NBA_MATCHES):
            rows += [r for r in load_espn_box(event_id) if r["Team"] == team]
        if rows:
            stats = pd.DataFrame(rows).groupby("Player", as_index=False).agg(
                G=("MP", "size"), MP=("MP", "mean"), PTS=("PTS", "mean"),
                TRB=("TRB", "mean"), AST=("AST", "mean"),
            )
            frames.append(stats.assign(Team=NBA_CODES[team]))
    if not frames:
        raise ValueError("ESPN sin estadísticas de jugadores")
    return pd.concat(frames, ignore_index=True)


@st.cache_data(ttl=3600, show_spinner=False)
def bref_players_or_none():
    try:
        return load_nba_players()
    except (requests.RequestException, ImportError, KeyError, IndexError, ValueError):
        return None


def nba_stats(games: pd.DataFrame, home: str, away: str):
    played = games.dropna(subset=["HomeScore", "AwayScore"])
    h = played[played["HomeTeam"] == home].tail(NBA_MATCHES)
    a = played[played["AwayTeam"] == away].tail(NBA_MATCHES)
    if min(len(h), len(a)) < NBA_MIN_GAMES:
        return None
    exp_home = (h["HomeScore"].mean() + a["HomeScore"].mean()) / 2
    exp_away = (a["AwayScore"].mean() + h["AwayScore"].mean()) / 2
    margins = [h["HomeScore"] - h["AwayScore"], a["HomeScore"] - a["AwayScore"]]
    sums = [h["HomeScore"] + h["AwayScore"], a["HomeScore"] + a["AwayScore"]]
    std_margin = np.sqrt(np.mean([s.var() for s in margins]))
    std_total = np.sqrt(np.mean([s.var() for s in sums]))
    return {
        "margin": (exp_home - exp_away, max(float(std_margin), NBA_MIN_STD_MARGIN)),
        "total": (exp_home + exp_away, max(float(std_total), NBA_MIN_STD_TOTAL)),
        "points": (exp_home, exp_away),
        "games": (len(h), len(a)),
    }


def interval_probability(distribution: tuple, low: float, high: float) -> float:
    mean, std = distribution
    return float(max(norm.cdf(high, mean, std) - norm.cdf(low, mean, std), 0.0))


def nba_pick(match: dict, market: str, pick: str, curve: tuple, bounds: tuple,
             kind: str = "team", **extra) -> dict:
    prob = max(interval_probability(curve, *bounds[-2:]), 0.001)
    result = make_pick(match, market, pick, prob, kind)
    result.update(key=f"NBA_{result['key']}", sport="nba", bounds=bounds, **extra)
    return result


def nba_team_picks(match: dict, stats: dict) -> list:
    home, away = match["home"], match["away"]
    match = {**match, "stats": stats}
    options = [
        ("Moneyline", f"Gana {home}", ("margin", 0, np.inf)),
        ("Moneyline", f"Gana {away}", ("margin", -np.inf, 0)),
    ]
    for line in NBA_SPREADS:
        options += [
            ("Hándicap", f"{home} {line:+.1f}", ("margin", -line, np.inf)),
            ("Hándicap", f"{away} {-line:+.1f}", ("margin", -np.inf, -line)),
        ]
    base = np.floor(stats["total"][0]) + 0.5
    for offset in NBA_TOTAL_OFFSETS:
        line = float(base + offset)
        options += [
            ("Total Puntos", f"Más de {line}", ("total", line, np.inf)),
            ("Total Puntos", f"Menos de {line}", ("total", -np.inf, line)),
        ]
    return by_probability(
        [nba_pick(match, m, p, stats[b[0]], b) for m, p, b in options]
    )


def nba_player_picks(match: dict, player: pd.Series, factor: float) -> list:
    picks = []
    for market, (column, spread, step) in NBA_PROPS.items():
        mean = float(player[column]) * (factor if column == "PTS" else 1.0)
        if not mean > 0:
            continue
        distribution = (mean, max(spread * float(np.sqrt(mean)), 1.0))
        base = np.floor(mean) + 0.5
        for offset in (-step, 0, step):
            line = float(base + offset)
            if line <= 0:
                continue
            for side, bounds in (("Más", (line, np.inf)), ("Menos", (-np.inf, line))):
                name = f"{player['Player']} {side} de {line}"
                picks.append(
                    nba_pick(
                        match, market, name, distribution, bounds, kind="player",
                        player=player["Player"], distribution=distribution,
                    )
                )
    return by_probability([p for p in picks if MIN_PROB <= p["prob_model"] <= MAX_PROB])


def nba_joint(legs: list) -> float:
    groups = {}
    independent = 1.0
    for leg in legs:
        if leg.get("bounds") is None:
            independent *= leg["prob_model"]
            continue
        if leg["kind"] == "team":
            variable, low, high = leg["bounds"]
            key, distribution = variable, leg["stats"][variable]
        else:
            low, high = leg["bounds"]
            key, distribution = (leg["player"], leg["market"]), leg["distribution"]
        current = groups.get(key, (distribution, -np.inf, np.inf))
        groups[key] = (distribution, max(current[1], low), min(current[2], high))
    probability = 1.0
    for distribution, low, high in groups.values():
        probability *= interval_probability(distribution, low, high) if high > low else 0.0
    return probability * independent


def save_single(pick: dict, odds: float, bankroll: float):
    r = evaluate(pick["market"], pick["pick"], pick["prob_model"], odds, bankroll)
    if pick.get("sport") in ("nba", "nfl"):
        r["market"] = f"{pick['sport'].upper()} {r['market']}"
    register(pick["key"], pick["home"], pick["away"], pick["referee"], r)


def next_tipoff(games: pd.DataFrame, home: str, away: str):
    now = datetime.now(timezone.utc)
    pending = games[
        (games["HomeTeam"] == home) & (games["AwayTeam"] == away) & games["HomeScore"].isna()
    ]
    for _, row in pending.iterrows():
        kickoff = nba_tipoff(row["Date"], row["Start"])
        if kickoff > now:
            return kickoff
    return None


def plain_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    words = "".join(c for c in text if c.isalnum() or c == " ").split()
    return " ".join(w for w in words if w not in ("jr", "sr", "ii", "iii", "iv"))


ESPN_LEAGUES = {
    "E0": "eng.1", "SP1": "esp.1", "F1": "fra.1", "D1": "ger.1", "I1": "ita.1", "P1": "por.1",
}
# Nombres de football-data que ESPN escribe distinto
ESPN_ALIASES = {
    "Ath Madrid": "Atletico Madrid", "Ath Bilbao": "Athletic Club", "Sociedad": "Real Sociedad",
    "Betis": "Real Betis", "Celta": "Celta Vigo", "Vallecano": "Rayo Vallecano",
    "Espanol": "Espanyol", "Paris SG": "Paris Saint-Germain", "St Etienne": "Saint-Etienne",
    "M'gladbach": "Borussia Monchengladbach", "Dortmund": "Borussia Dortmund",
    "Leverkusen": "Bayer Leverkusen", "Ein Frankfurt": "Eintracht Frankfurt",
    "FC Koln": "FC Cologne", "Inter": "Internazionale", "Milan": "AC Milan", "Roma": "AS Roma",
    "Sp Lisbon": "Sporting CP", "Sp Braga": "Braga", "Verona": "Hellas Verona",
}
TEAM_PLACEHOLDER = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<path d="M32 4l24 8v18c0 16-10 25-24 30C18 55 8 46 8 30V12z" fill="#6e7681"/></svg>'
)


@st.cache_data(ttl=86400, show_spinner=False)
def load_soccer_ids(div: str = "E0") -> dict:
    aliases = {
        **FPL_TEAMS, "Wolverhampton Wanderers": "Wolves", "West Ham United": "West Ham",
        "Brighton & Hove Albion": "Brighton", "Leicester City": "Leicester",
    }
    url = ESPN_SOCCER_TEAMS.replace("eng.1", ESPN_LEAGUES[div])
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    response.raise_for_status()
    ids = {}
    for item in response.json()["sports"][0]["leagues"][0]["teams"]:
        team = item["team"]
        if div == "E0":
            ids[aliases.get(team["displayName"], team["displayName"])] = team["id"]
            continue
        for field in ("displayName", "shortDisplayName", "name", "location"):
            if team.get(field):
                ids.setdefault(plain_name(team[field]), team["id"])
    return ids


def soccer_logo(team: str, div: str):
    try:
        ids = load_soccer_ids(div)
    except (requests.RequestException, KeyError, IndexError, ValueError):
        ids = {}
    if div == "E0":
        ids = {**SOCCER_IDS, **ids}
    else:
        team = plain_name(ESPN_ALIASES.get(team, team))
    return LOGO_SOCCER.format(ids[team]) if team in ids else None


def team_logo(team: str, div: str = None) -> str:
    if team in NFL_TEAMS:
        return LOGO_NFL.format(NFL_TEAMS[team].lower())
    if team in NBA_CODES:
        code = NBA_CODES[team]
        return LOGO_NBA.format(NBA_LOGO_CODES.get(code, code.lower()))
    # Sin div se busca en todas las ligas, empezando por la activa.
    divs = [div] if div else list(dict.fromkeys([liga(), *ligas_de("Fútbol")]))
    for code in divs:
        url = soccer_logo(team, code)
        if url:
            return url
    return TEAM_PLACEHOLDER


@st.cache_data(ttl=86400, show_spinner=False)
def resolve_photo(candidates: tuple) -> str:
    """Primera foto que existe; si ninguna, la silueta genérica."""
    for url in candidates:
        try:
            response = requests.head(
                url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4, allow_redirects=True
            )
        except requests.RequestException:
            return url
        if response.status_code not in (403, 404):
            return url
    return PLACEHOLDER


def pl_photo_urls(players: pd.DataFrame) -> dict:
    if "code" not in players.columns:
        return {}
    return {
        f"{p['web_name']} ({p['team_name']})": pl_photos(p["code"])
        for _, p in players.dropna(subset=["code"]).iterrows()
    }


@st.cache_data(ttl=86400, show_spinner=False)
def load_nba_ids(team: str) -> dict:
    code = NBA_CODES[team]
    response = requests.get(
        f"{ESPN_URL}/teams/{NBA_LOGO_CODES.get(code, code.lower())}/roster",
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    response.raise_for_status()
    ids = {}
    for entry in response.json().get("athletes", []):
        for athlete in entry.get("items", [entry]):
            name = athlete.get("fullName") or athlete.get("displayName")
            if name and athlete.get("id"):
                ids[plain_name(name)] = athlete["id"]
    return ids


def nba_photo_urls(team: str, player: str) -> tuple:
    try:
        espn_id = load_nba_ids(team).get(plain_name(player))
    except (requests.RequestException, KeyError, ValueError, AttributeError):
        espn_id = None
    return (NBA_PHOTO.format(espn_id),) if espn_id else ()


DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read_data_json(filename: str) -> tuple:
    """(contenido, estado); un archivo ausente o dañado nunca rompe la app."""
    try:
        with open(os.path.join(DATA_DIR, filename), encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}, "sin archivo"
    except (OSError, ValueError):
        return {}, "archivo ilegible o JSON inválido"
    if not isinstance(data, (dict, list)):
        return {}, "formato no reconocido"
    return data, ""


def person_key(name) -> str:
    """Sin acentos ni mayúsculas; guiones y guiones bajos cuentan como espacio."""
    return plain_name(re.sub(r"[-_]+", " ", str(name)))


def team_key(team) -> str:
    """Misma clave para "Espanol"/"Espanyol", "Ath Madrid"/"Atletico Madrid", etc."""
    aliases = {person_key(k): person_key(v) for k, v in ESPN_ALIASES.items()}
    aliases.update({
        "atletico de madrid": "atletico madrid", "athletic bilbao": "athletic club",
        "rcd espanyol": "espanyol", "fc barcelona": "barcelona",
    })
    key = person_key(team)
    return aliases.get(key, key)


def league_slug(value) -> str:
    """Acepta "esp.1" o el código interno "SP1"."""
    text = str(value or "").strip()
    return ESPN_LEAGUES.get(text.upper(), text.lower())


def team_entries(value) -> list:
    """Registros de un bloque de equipo: lista, {jugador: dato} o {"injuries": ...}."""
    if isinstance(value, list):
        return [r for r in value if isinstance(r, dict) and r.get("name")]
    if not isinstance(value, dict):
        return []
    nested = [value[k] for k in ("players", "injuries") if k in value]
    if nested:
        return [r for block in nested for r in team_entries(block)]
    return [
        player_record(name, data) for name, data in value.items()
        if isinstance(data, (str, dict)) and name != "updated_at"
    ]


def player_record(name, data) -> dict:
    extra = data if isinstance(data, dict) else {"value": data}
    return {**extra, "name": extra.get("name") or str(name)}


def data_records(data) -> list:
    """(liga, equipo, registro, fecha) desde el formato plano y el formato por liga."""
    found = []

    def add(slug, team, records, updated):
        found.extend(
            (slug, team, r, r.get("updated_at") or updated) for r in records if team
        )

    def flat(block, slug, updated):
        if isinstance(block, list):
            for r in block:
                if isinstance(r, dict) and r.get("name"):
                    add(slug or league_slug(r.get("league")), r.get("team"), [r], updated)
            return
        if not isinstance(block, dict):
            return
        for key, value in block.items():
            key = str(key)
            parts = key.split(":", 2)
            labelled = re.fullmatch(r"(.+) \((.+)\)", key)
            if key in ("updated_at", "leagues"):
                continue
            if key in ("teams", "players"):
                flat(value, slug, updated)
            elif len(parts) == 3:  # "slug:equipo:jugador"
                add(league_slug(parts[0]), parts[1], [player_record(parts[2], value)], updated)
            elif labelled:  # "Jugador (Equipo)"
                add(slug, labelled.group(2), [player_record(labelled.group(1), value)], updated)
            else:  # "Equipo": ...
                add(slug, key, team_entries(value), updated)

    top = data.get("updated_at") if isinstance(data, dict) else None
    flat(data, "", top)
    leagues = data.get("leagues") if isinstance(data, dict) else None
    for slug, block in (leagues.items() if isinstance(leagues, dict) else ()):
        if isinstance(block, dict):
            flat(block.get("teams", {}), league_slug(slug), block.get("updated_at") or top)
    return found


def safe_url(value) -> str:
    ok = isinstance(value, str) and value.startswith(("https://", "http://"))
    return value if ok and not set(value) & set('"<> ') else ""


def photo_of(record: dict) -> str:
    return next(
        (u for k in ("url", "photo", "headshot", "value") if (u := safe_url(record.get(k)))), ""
    )


@st.cache_data(ttl=900, show_spinner=False)
def load_photo_cache() -> tuple:
    data, state = read_data_json("player_photos.json")
    photos = {}
    for slug, team, record, _ in data_records(data):
        url = photo_of(record)
        if url:
            photos[(slug, team_key(team), person_key(record["name"]))] = url
    return photos, state


@st.cache_data(ttl=900, show_spinner=False)
def load_injury_cache() -> tuple:
    data, state = read_data_json("injuries_cache.json")
    teams = {}
    for slug, team, record, updated in data_records(data):
        players = teams.setdefault((slug, team_key(team)), {})
        players[person_key(record["name"])] = (record, updated)
    return teams, state


def cached_photo(label: str) -> str:
    found = re.fullmatch(r"(.+) \((.+)\)", label)
    if not found:
        return PLACEHOLDER
    name, team = found.groups()
    photos = load_photo_cache()[0]
    key = (team_key(team), person_key(name))
    url = photos.get((ESPN_LEAGUES[liga()], *key)) or photos.get(("", *key))
    return resolve_photo((url,)) if url else PLACEHOLDER


def avatar_url(player: dict) -> str:
    url = resolve_photo(tuple(player.get("photo_urls", ())))
    if url == PLACEHOLDER:
        url = web_photo(player.get("name", ""))
    if url == PLACEHOLDER:
        url = cached_photo(player.get("name", ""))
    if url == PLACEHOLDER:
        photo_log("Sin foto", player.get("name", "?"))
    return url


def photo_log(message: str, detail: str):
    """Aviso solo si DEBUG_FOTOS = true en los secrets."""
    try:
        enabled = bool(st.secrets.get("DEBUG_FOTOS", False))
    except Exception:  # sin archivo de secrets
        enabled = False
    if enabled:
        logging.getLogger("fotos").warning("%s: %s", message, detail)


@st.cache_data(ttl=86400, show_spinner=False)
def search_photo(name: str, team: str) -> str:
    """TheSportsDB sin distinguir acentos; exige nombre y club."""
    clubs = {plain_name(team), plain_name(ESPN_ALIASES.get(team, team))} - {""}
    for query in dict.fromkeys((name, plain_name(name))):
        response = requests.get(
            "https://www.thesportsdb.com/api/v1/json/123/searchplayers.php",
            params={"p": query}, timeout=5,
        )
        response.raise_for_status()  # un límite de peticiones no queda en caché
        for player in response.json().get("player") or []:
            other = plain_name(player.get("strTeam") or "")
            if (player.get("strSport") == "Soccer" and other
                    and plain_name(player.get("strPlayer") or "") == plain_name(name)
                    and any(c in other or other in c for c in clubs)):
                photos = (player.get("strCutout"), player.get("strThumb"))
                return resolve_photo(tuple(u for u in photos if u))
    return PLACEHOLDER


def web_photo(label: str) -> str:
    """Segunda fuente para "Nombre (Equipo)"."""
    found = re.fullmatch(r"(.+) \((.+)\)", label)
    if not found:
        return PLACEHOLDER
    try:
        return search_photo(*found.groups())
    except (requests.RequestException, ValueError, AttributeError) as error:
        photo_log("Fallo al buscar foto", f"{label}: {type(error).__name__}")
        return PLACEHOLDER


def render_player_avatar(player: dict, size: int = 38) -> str:
    """Avatar circular único; sin foto (o si falla la carga) queda la silueta gris."""
    return (
        f'<img class="ks-avatar" src="{avatar_url(player)}" '
        f'alt="" style="width:{size}px;height:{size}px;border-radius:50%;object-fit:cover;'
        'object-position:top;flex:none">'
    )


def pl_photos(code) -> tuple:
    return () if pd.isna(code) else tuple(u.format(int(code)) for u in PL_PHOTOS)


def player_header(urls: tuple, title: str, subtitle: str) -> str:
    return (
        f'<div class="player">{render_player_avatar({"photo_urls": urls, "name": title})}'
        f'<div><div class="mk">{html.escape(subtitle)}</div>'
        f'<div class="pk">{html.escape(title)}</div></div></div>'
    )


def bar_chart(title: str, rows: list, key: str):
    """rows: (etiqueta, probabilidad). Barras ordenadas de mayor a menor."""
    rows = sorted(rows, key=lambda r: r[1], reverse=True)
    probs = [float(r[1]) for r in rows]
    figure = go.Figure(
        go.Bar(
            x=probs,
            y=[r[0] for r in rows],
            orientation="h",
            text=[f"{p:.1%} · @{min_odds(max(p, 0.001)):.2f}" for p in probs],
            textposition="outside",
            cliponaxis=False,
            marker_color=[prob_color(p) for p in probs],
            hovertemplate="%{y}: %{x:.1%}<extra></extra>",
        )
    )
    figure.update_layout(
        title={"text": title, "font": {"size": 15}},
        template="plotly_dark",
        paper_bgcolor="#161b22",
        plot_bgcolor="#161b22",
        height=70 + 34 * len(rows),
        margin={"l": 8, "r": 8, "t": 44, "b": 8},
        xaxis={"range": [0, 1.55], "visible": False, "fixedrange": True},
        yaxis={"autorange": "reversed", "automargin": True, "fixedrange": True},
        showlegend=False,
    )
    st.plotly_chart(
        figure, width="stretch", theme=None, key=key,
        config={"displayModeBar": False},
    )


def pl_charts(model: dict):
    lam_h, lam_a = model["lam_h"], model["lam_a"]

    def lines(mu: float, values: list, phi: float = 1.0) -> list:
        rows = []
        for line in values:
            over = over_probability(mu, line, phi)
            rows += [(f"Más de {line}", over), (f"Menos de {line}", 1 - over)]
        return rows

    bar_chart("🥅 Goles", lines(lam_h + lam_a, [1.5, 2.5, 3.5]), "chart_goals")
    bar_chart("🤝 Doble Oportunidad", list(double_chance(lam_h, lam_a).items()), "chart_double")
    bar_chart(
        "🚩 Córners",
        lines(model["corners"], [7.5, 8.5, 9.5, 10.5], model["corner_phi"]),
        "chart_corners",
    )
    bar_chart("🟨 Tarjetas", lines(model["cards"], [2.5, 3.5, 4.5]), "chart_cards")


def nba_charts(picks: list, icon: str = "🏀"):
    for title, market, key in (
        (f"{icon} Total de puntos", "Total Puntos", "chart_total"),
        ("📏 Hándicaps", "Hándicap", "chart_spread"),
    ):
        bar_chart(
            title, [(p["pick"], p["prob_model"]) for p in picks if p["market"] == market], key
        )


def toggle_pick(pick: dict):
    slip = st.session_state["slip"]
    if slip.pop(pick["key"], None) is None:
        slip[pick["key"]] = pick


def refresh_slip(picks: list):
    slip = st.session_state["slip"]
    for pick in picks:
        if pick["key"] in slip:
            slip[pick["key"]] = pick


ESTADO_CARD = {}  # texto de cuota/EV que se pinta en la cabecera


def market_card(pick: dict, prefix: str, threshold: float, bankroll: float,
                show_match: bool = False):
    uid = f"{prefix}_{pick['key']}"
    selected = pick["key"] in st.session_state["slip"]
    level = prob_level(pick["prob_model"])
    title = pick["market"] + (f" · {pick['match']}" if show_match else "")
    if show_match and pick.get("league"):
        title = f"{pick['league']} · {title}"
    with st.container(border=True, key=f"card_{uid}"):
        if pick["kind"] == "player":
            head = player_header(pick.get("photo_urls", ()), pick["pick"], title)
        else:
            head = (
                f'<div class="mk">{html.escape(title)}</div>'
                f'<div class="pk">{html.escape(pick["pick"])}</div>'
            )
        if prefix in ("scan", "usscan") and pick["kickoff"]:
            head = f'<div class="mk">📅 {local_kickoff(pick["kickoff"])} (México)</div>{head}'
        head += f'<div class="est">{html.escape(ESTADO_CARD.get(uid, ""))}</div>'
        st.markdown(
            f'{head}<span class="badge {level}">Cuota mín. &gt; @{pick["min_odds"]:.2f}</span>',
            unsafe_allow_html=True,
        )
        st.markdown(prob_bar(pick["prob_model"]), unsafe_allow_html=True)
        with st.container(key=f"row_{uid}"):
            left, right = st.columns(2)
            left.button(
                "✅ En Parlay" if selected else "➕ Parlay",
                key=f"add_{uid}",
                type="primary" if selected else "secondary",
                width="stretch",
                on_click=toggle_pick,
                args=(pick,),
            )
            with right.popover("💰 Cuota", width="stretch"):
                odds = st.number_input(
                    "Cuota Casino", min_value=1.01, value=None, step=0.05,
                    format="%.2f", key=f"odds_{uid}",
                )
                if odds is None:
                    st.caption("Escribe la cuota para ver EV y stake.")
                else:
                    r = evaluate(
                        pick["market"], pick["pick"], pick["prob_model"], odds, bankroll
                    )
                    st.markdown(
                        f"EV **{r['ev']:+.1%}** · Stake 25% Kelly **{r['stake']:.2f}**"
                    )
                    if st.button("💾 Guardar en Bitácora", key=f"save_{uid}",
                                 width="stretch"):
                        save_single(pick, odds, bankroll)


def show_cards(picks: list, prefix: str, threshold: float, bankroll: float):
    if not picks:
        st.info("Sin mercados en esta categoría.")
        return
    show_all = len(picks) <= CARD_LIMIT or st.toggle(
        f"Ver los {len(picks)} mercados", key=f"all_{prefix}"
    )
    for pick in picks if show_all else picks[:CARD_LIMIT]:
        market_card(pick, prefix, threshold, bankroll)


def select_match(sport: str, home: str, away: str, referee: str, kickoff,
                 div: str = None):
    if sport == SOCCER and not div and liga_elegida() != "ALL":
        div = liga_elegida()
    st.session_state["selected"][sport] = {
        "home_team": home, "away_team": away, "referee": referee, "kickoff": kickoff,
        "div": div,
    }
    st.session_state["home_team"] = home
    st.session_state["away_team"] = away
    st.session_state["referee"] = referee
    st.session_state["match_open"] = sport


def pl_calendar(data: pd.DataFrame) -> list:
    now = datetime.now(timezone.utc)
    teams = set(data["HomeTeam"]) | set(data["AwayTeam"])
    games = []
    for _, row in upcoming_fixtures().iterrows():
        kickoff = fixture_kickoff(row)
        if kickoff is None or kickoff <= now:
            continue
        if row["HomeTeam"] not in teams or row["AwayTeam"] not in teams:
            continue
        referee = "" if pd.isna(row["Referee"]) else str(row["Referee"]).strip()
        games.append((row["HomeTeam"], row["AwayTeam"], referee, kickoff))
    return sorted(games, key=lambda g: g[3])[:10]


def nba_calendar():
    """Partidos por jugar de hoy y los siguientes 3 días (hora de México)."""
    now = datetime.now(timezone.utc)
    today = now.astimezone(MEXICO_TZ).date()
    games, errors = {}, []
    for offset in range(CALENDAR_DAYS):
        day = today + timedelta(days=offset)
        try:
            events = load_espn_scoreboard(f"{day:%Y%m%d}")
        except (requests.RequestException, KeyError, ValueError) as error:
            errors.append(f"{day:%d/%m}: {type(error).__name__} {error}")
            continue
        for g in events:
            if g["state"] == "pre" and g["kickoff"] > now:
                games[g["id"]] = (g["home"], g["away"], "", g["kickoff"])
    return sorted(games.values(), key=lambda g: g[3]), errors


def day_label(day: date) -> str:
    today = datetime.now(MEXICO_TZ).date()
    if day == today:
        return "Hoy"
    if day == today + timedelta(days=1):
        return "Mañana"
    names = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    return f"{names[day.weekday()]} {day:%d/%m}"


def manual_picker(sport: str, teams: list):
    home = st.selectbox("Local", teams, key=f"manual_home_{sport}")
    away = st.selectbox(
        "Visita", [t for t in teams if t != home], key=f"manual_away_{sport}"
    )
    st.button(
        "Analizar cruce",
        key=f"manual_go_{sport}",
        width="stretch",
        on_click=select_match,
        args=(sport, home, away, "", None),
    )


def match_list(sport: str, games: list, first_index: int):
    # En modo global cada partido trae un 5.º dato: div (fútbol) o liga (EE. UU.).
    for index, (home, away, referee, kickoff, *extra) in enumerate(games, first_index):
        origin = extra[0] if extra else None
        game_sport = sport if sport == SOCCER or not origin else origin
        div = origin if sport == SOCCER else None
        chosen = st.session_state["selected"].get(game_sport)
        active = (
            bool(chosen)
            and (chosen["home_team"], chosen["away_team"]) == (home, away)
            and (not div or chosen.get("div") == div)
        )
        badge = ""
        if origin:
            short = LIGA_CORTA.get(origin, origin.split()[-1])
            badge = f'<br><span class="sf-lg">{html.escape(short)}</span>'
        with st.container(key=f"row_sf_{index}"):
            when, teams_column = st.columns([1, 5], vertical_alignment="center")
            when.markdown(
                f'<div class="sf-time">{kickoff.astimezone(MEXICO_TZ):%H:%M}{badge}</div>',
                unsafe_allow_html=True,
            )
            teams_column.button(
                f"![]({team_logo(home, div)}) {home}  \n![]({team_logo(away, div)}) {away}",
                key=f"match_{index}",
                type="primary" if active else "secondary",
                width="stretch",
                on_click=select_match,
                args=(game_sport, home, away, referee, kickoff, div),
            )


def render_calendar(sport: str, games: list, teams: list, manual: bool = True):
    if not games and not manual:
        st.caption("📅 No hay partidos por jugar hoy.")
        return
    if not games:
        with st.container(border=True, key="card_manual"):
            st.caption("📅 Calendario sin partidos por ahora. Elige el cruce abajo.")
            with st.expander("🔍 Buscar otro cruce manual"):
                manual_picker(sport, teams)
        return
    if manual:
        days = {}
        for game in games:
            days.setdefault(game[3].astimezone(MEXICO_TZ).date(), []).append(game)
        sections = [(None, day_label(day), found) for day, found in days.items()]
    else:
        # Modo global: una sección por liga, en el orden de LIGAS y por hora.
        sections = [
            (code, name, sorted((g for g in games if g[4] == code), key=lambda g: g[3]))
            for code, name in ligas_de(st.session_state["sport_group"]).items()
        ]
        sections = [section for section in sections if section[2]]
    index = 0
    for number, (code, title, day_games) in enumerate(sections):
        count = len(day_games)
        label = f"{title} · {count} {'partido' if count == 1 else 'partidos'}"
        if code:
            with st.container(key=f"lghead_{number}"):
                st.markdown(f"{league_logo(code)}**{label}**")
        else:
            st.markdown(f'<div class="sf-day">{label}</div>', unsafe_allow_html=True)
        with st.container(key=f"sflist_{number}"):
            match_list(sport, day_games, index)
        index += count
    if manual:
        with st.expander("🔍 Buscar otro cruce manual"):
            manual_picker(sport, teams)


def hero(match: dict):
    when = f"{local_kickoff(match['kickoff'])} (México)" if match["kickoff"] else "Sin fecha"
    home, away = (
        f'<div class="team"><img src="{team_logo(match[side])}" alt="">'
        f"{html.escape(match[side])}</div>"
        for side in ("home", "away")
    )
    st.markdown(
        f'<div class="hero"><div class="teams">{home}<div class="vs">vs</div>{away}</div>'
        f"<small>{when}</small></div>",
        unsafe_allow_html=True,
    )


def category_picker() -> str:
    return st.segmented_control(
        "Mercados", [c for c in CATEGORIES if c != "Jugadores"], default="Todos",
        key="dlg_category",
        label_visibility="collapsed",
    ) or "Todos"


@st.cache_data(ttl=30, show_spinner=False)
def fetch_live_match_stats(match: dict) -> dict:
    """Punto de conexión para una futura API en vivo.

    Sin proveedor devuelve stats=None: nunca inventa marcadores. Al conectar uno,
    devolver en "stats" un diccionario {nombre: valor} tomado del feed.
    """
    return {"stats": None, "read_at": datetime.now(timezone.utc)}


def live_panel(match: dict):
    st.button("Actualizar", key="live_refresh", on_click=fetch_live_match_stats.clear)
    live = fetch_live_match_stats(match)
    if live["stats"]:
        for name, value in live["stats"].items():
            st.text(f"{name}: {value}")
    else:
        st.info("Sin señal en vivo")
    st.caption(f"Última lectura: {live['read_at'].astimezone(MEXICO_TZ):%H:%M:%S} (México)")


def match_scan(picks: list, threshold: float, bankroll: float):
    results = by_probability(
        [p for p in picks if threshold <= p["prob_model"] <= SCAN_MAX_PROB]
    )[:SCAN_LIMIT]
    if not results:
        st.info("Sin mercados de este partido sobre la probabilidad mínima.")
        return
    st.caption("Escribe la cuota en 💰 para ver EV y stake.")
    for pick in results:
        market_card(pick, "dlg", threshold, bankroll)


def fpl_or_none():
    try:
        return load_fpl()
    except (requests.RequestException, KeyError, ValueError):
        return None


def injury_report(team: str, kickoff) -> dict:
    """Bajas reales de FPL y el factor que se aplica a los goles esperados."""
    report = {"rows": [], "factor": 1.0, "read_at": None}
    now = datetime.now(timezone.utc)
    if liga() != "E0" or not kickoff or not -1 <= (kickoff - now).days < REPORT_DAYS:
        return report
    squad = fpl_or_none()
    if squad is None:
        return report
    squad = squad[squad["team_name"] == team]
    if squad.empty:
        return report
    report["read_at"] = squad["read_at"].iloc[0] if "read_at" in squad else now
    attack = squad["expected_goals"].fillna(0) + squad["expected_assists"].fillna(0)
    total, lost = attack.sum(), 0.0
    for index, player in squad[squad["status"].isin(["i", "d", "s"])].iterrows():
        chance = player["chance_of_playing_next_round"]
        if pd.isna(chance):
            chance = 50 if player["status"] == "d" else 0
        share = float(attack[index] / total) if total > 0 else 0.0
        added = parse_utc(player.get("news_added"))
        recent = added is not None and (now - added).days <= ABSENCE_DAYS
        if recent:
            lost += share * (1 - chance / 100)
        if player["element_type"] <= 2:
            level = "Sin estimar (defensa)"
        else:
            level = "Alto" if share >= 0.20 else "Medio" if share >= 0.08 else "Bajo"
        report["rows"].append({
            "name": player["web_name"],
            "photo_urls": pl_photos(player.get("code")),
            "status": {"i": "Lesionado", "d": "Duda", "s": "Suspendido"}[player["status"]],
            "detail": (f"Impacto {level} · {share:.0%} del ataque · "
                       + ("en el cálculo" if recent else "ya en el historial")),
        })
    report["factor"] = 1 - min(ABSENCE_WEIGHT * lost, ABSENCE_CAP)
    return report


@st.cache_data(ttl=3600, show_spinner=False)
def nfl_injuries(team: str) -> dict:
    payload = nfl_get(f"teams/{NFL_TEAMS[team].lower()}/roster")
    rows = []
    for group in payload.get("athletes", []):
        for athlete in group.get("items", [group]):
            for injury in athlete.get("injuries", []):
                rows.append({
                    "name": athlete.get("displayName", "Sin nombre"),
                    "photo_urls": (NFL_PHOTO.format(athlete.get("id")),),
                    "status": str(injury.get("status", "")),
                    "detail": "Fuera de los props; no ajusta el marcador",
                })
    # ESPN "Active" no es una baja
    rows = [r for r in rows if r["status"].lower() != "active"]
    return {"rows": rows, "factor": 1.0, "read_at": datetime.now(timezone.utc)}


def render_injuries(sport: str, home: str, away: str, kickoff):
    for team in (home, away):
        st.markdown(f"**{html.escape(team)}**")
        if sport == SOCCER:
            report, _ = soccer_injuries(team, kickoff)
        elif sport == NFL:
            try:
                report = nfl_injuries(team)
            except (requests.RequestException, KeyError, ValueError):
                report = {"rows": [], "factor": 1.0, "read_at": None}
        else:
            report = {"rows": [], "factor": 1.0, "read_at": None}
        for row in report["rows"]:
            st.markdown(
                f'<div class="player">{render_player_avatar({**row, "name": f"{row['name']} ({team})"})}<div class="prob">'
                f'<b>{html.escape(row["name"])}</b> · {html.escape(row["status"])}<br>'
                f'{html.escape(row["detail"])}</div></div>',
                unsafe_allow_html=True,
            )
        if not report["rows"]:
            st.info("Sin reporte de bajas confirmado")
        if sport == SOCCER and report["factor"] < 1:
            st.caption(f"Ya reflejado: goles esperados {report['factor'] - 1:+.1%}")


@st.cache_data(ttl=86400, show_spinner=False)
def espn_team_id(div: str, team: str):
    """ID del club por nombre exacto; ante la duda no devuelve ninguno."""
    url = ESPN_SOCCER_TEAMS.replace("eng.1", ESPN_LEAGUES[div])
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    response.raise_for_status()
    clubs = [i["team"] for i in response.json()["sports"][0]["leagues"][0]["teams"]]
    wanted = team_key(team)
    for field in ("displayName", "shortDisplayName", "name", "location"):
        found = [c["id"] for c in clubs if c.get(field) and team_key(c[field]) == wanted]
        if len(found) == 1:
            return found[0]
    return None


@st.cache_data(ttl=900, show_spinner="Cargando plantilla...")
def load_espn_roster(div: str, team: str) -> dict:
    """Plantilla cruda de ESPN, compartida por Jugadores y Lesionados."""
    team_id = espn_team_id(div, team)
    if not team_id:
        raise ValueError("club no encontrado en ESPN")
    url = ESPN_SOCCER_TEAMS.replace("eng.1", ESPN_LEAGUES[div])
    response = requests.get(
        f"{url}/{team_id}/roster", headers={"User-Agent": "Mozilla/5.0"}, timeout=20
    )
    response.raise_for_status()
    payload = response.json()
    if str((payload.get("team") or {}).get("id", team_id)) != str(team_id):
        raise ValueError("la fuente devolvió la plantilla de otro club")
    athletes = [
        athlete
        for entry in payload.get("athletes", [])
        for athlete in entry.get("items", [entry])
        if str((athlete.get("team") or athlete.get("defaultTeam") or {}).get("id") or team_id)
        == str(team_id)
    ]
    return {"id": team_id, "athletes": athletes, "read_at": datetime.now(timezone.utc)}


def espn_roster_or_reason(div: str, team: str) -> tuple:
    try:
        return load_espn_roster(div, team), ""
    except requests.HTTPError as error:
        return None, f"error HTTP {error.response.status_code} en la fuente"
    except requests.RequestException as error:
        return None, f"sin conexión con la fuente ({type(error).__name__})"
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return None, str(error) or type(error).__name__


def headshot_urls(athlete: dict) -> tuple:
    """Solo la URL que trae la fuente; nunca se construye una."""
    shot = athlete.get("headshot")
    href = shot.get("href") if isinstance(shot, dict) else shot
    return (href,) if isinstance(href, str) and href.startswith("http") else ()


def load_espn_squad(div: str, team: str) -> pd.DataFrame:
    """Plantilla de ESPN con las mismas columnas que usa el modelo de FPL."""
    roster, _ = espn_roster_or_reason(div, team)
    if roster is None:
        return pd.DataFrame()
    rows = []
    for athlete in roster["athletes"]:
        splits = (athlete.get("statistics") or {}).get("splits") or {}
        stats = {
            item.get("name"): float(item.get("value") or 0)
            for category in splits.get("categories", [])
            for item in category.get("stats", [])
        }
        name = athlete.get("displayName") or athlete.get("fullName")
        if not name or not stats:
            continue
        played = stats.get("appearances", 0)
        bench = min(stats.get("subIns", 0), played)
        position = (athlete.get("position") or {}).get("abbreviation", "")
        photo = headshot_urls(athlete)
        goals, assists = stats.get("totalGoals", 0), stats.get("goalAssists", 0)
        rows.append(
            {
                "web_name": name, "team_name": team, "photo": photo,
                "element_type": 1 if position == "G" else 3,
                "status": "i" if athlete.get("injuries") else "a",
                "chance_of_playing_next_round": np.nan,
                "starts": played - bench,
                # ESPN no publica minutos ni xG: se estiman
                "minutes": (played - bench) * 80 + bench * 20,
                "goals_scored": goals, "assists": assists,
                "expected_goals": goals, "expected_assists": assists,
            }
        )
    return pd.DataFrame(rows)


def espn_player_picks(match: dict, model: dict, data: pd.DataFrame) -> list:
    home, away = match["home"], match["away"]
    frames = [load_espn_squad(liga(), team) for team in (home, away)]
    frames = [f for f in frames if not f.empty]
    if not frames:
        return []
    squad = pd.concat(frames, ignore_index=True)
    # Un mismo jugador en ambas plantillas indica datos cruzados: se descarta
    squad = squad[~squad["web_name"].duplicated(keep=False)]
    st.session_state["espn_squad"] = squad
    extended = {**match, "lam_h": model["lam_h"], "lam_a": model["lam_a"]}
    photos = {f"{p['web_name']} ({p['team_name']})": tuple(p["photo"]) for _, p in squad.iterrows()}
    picks = player_picks(extended, squad, data, home, model["lam_h"])
    picks += player_picks(extended, squad, data, away, model["lam_a"])
    return [{**p, "photo_urls": photos.get(p["pick"], ())} for p in picks]


def retry_sources():
    for cached in (load_espn_roster, espn_team_id, load_fpl, resolve_photo, search_photo,
                   load_photo_cache, load_injury_cache):
        cached.clear()


def players_status(team: str, players: list):
    div = liga()
    mine = sum(p["pick"].endswith(f"({team})") for p in players)
    if div == "E0":
        squad = fpl_or_none()
        if squad is None:
            st.caption(f"eng.1 · FPL · {team}: no se pudo leer la fuente")
            return
        squad = squad[squad["team_name"] == team]
        reason = "" if mine else (
            "club no encontrado en FPL" if squad.empty
            else "ningún jugador cumple el mínimo para un prop"
        )
        st.caption(
            f"eng.1 · FPL · {team}: {len(squad)} jugadores · {mine} props"
            + (f" · {reason}" if reason else "")
        )
        return
    slug = ESPN_LEAGUES[div]
    roster, error = espn_roster_or_reason(div, team)
    if roster is None:
        st.caption(f"{slug} · {team}: {error}")
        return
    athletes = roster["athletes"]
    squad = load_espn_squad(div, team)
    photos = sum(bool(headshot_urls(a)) for a in athletes)
    reasons = []
    if not mine:
        if not athletes:
            reasons.append("plantilla vacía en fuente")
        elif squad.empty:
            reasons.append("sin estadísticas en fuente")
        elif (squad["minutes"] < PLAYER_MIN_MINUTES).all():
            reasons.append(f"nadie llega a {PLAYER_MIN_MINUTES} min estimados")
        elif not squad["goals_scored"].sum() or not squad["assists"].sum():
            reasons.append("sin goles o asistencias en fuente")
        else:
            reasons.append("ningún jugador cumple el mínimo para un prop")
    if athletes and not photos:
        reasons.append("sin campo headshot en fuente")
    st.caption(
        f"{slug} · {team} (id {roster['id']}): {len(athletes)} en plantilla · "
        f"{len(squad)} con estadísticas · {photos} con headshot · {mine} props"
        + "".join(f" · {r}" for r in reasons)
    )


def soccer_injuries(team: str, kickoff) -> tuple:
    """En vivo primero; sin bajas, usa data/injuries_cache.json. No altera el modelo."""
    report, line = live_injuries(team, kickoff)
    if report["rows"]:
        return report, line
    teams, state = load_injury_cache()
    key = team_key(team)
    # La entrada de la liga actual pisa a la plana si el jugador está en ambas
    cached = {**teams.get(("", key), {}), **teams.get((ESPN_LEAGUES[liga()], key), {})}
    rows = [
        {
            "name": (re.sub(r"[-_]+", " ", str(r["name"])).title()
                     if str(r["name"]).islower() else str(r["name"])),
            "status": str(r.get("status") or r.get("value") or "Baja reportada"),
            "detail": str(r.get("detail") or "Sin detalle"),
            "photo_urls": tuple(u for u in (photo_of({**r, "value": None}),) if u),
        }
        for r, _ in cached.values()
    ]
    if not rows:
        return report, f"{line} · respaldo: {state or 'sin bajas para este equipo'}"
    dates = [d for d in (parse_utc(u) for _, u in cached.values()) if d]
    read_at = min(dates) if dates else None
    dated = "" if read_at else " sin fecha"
    return (
        {"rows": rows, "factor": 1.0, "read_at": read_at},
        f"{line} · mostrando {len(rows)} del respaldo local{dated} (verifica vigencia)",
    )


def live_injuries(team: str, kickoff) -> tuple:
    """(reporte en vivo, línea de estado)."""
    div = liga()
    slug = ESPN_LEAGUES[div]
    empty = {"rows": [], "factor": 1.0, "read_at": None}
    if div == "E0":
        report = injury_report(team, kickoff)
        rows = report["rows"]
        if rows:
            reason = ""
        elif not kickoff:
            reason = "partido sin hora: no se consulta"
        elif not -1 <= (kickoff - datetime.now(timezone.utc)).days < REPORT_DAYS:
            reason = f"fuera de la ventana de reporte ({REPORT_DAYS} días)"
        elif fpl_or_none() is None:
            reason = "no se pudo leer FPL"
        else:
            reason = "sin reporte de bajas en fuente"
        source = f"{slug} · FPL"
    else:
        roster, reason = espn_roster_or_reason(div, team)
        source = slug
        if roster is None:
            return empty, f"{source} · {team}: {reason}"
        rows = []
        for athlete in roster["athletes"]:
            name = athlete.get("displayName") or athlete.get("fullName")
            injuries = athlete.get("injuries")
            if not name or not injuries:
                continue
            item = injuries[0] if isinstance(injuries, list) else injuries
            details = item.get("details") or {}
            rows.append({
                "name": name, "photo_urls": headshot_urls(athlete),
                "status": str(item.get("status") or "Baja reportada"),
                "detail": str(item.get("shortComment") or details.get("type")
                              or "Sin detalle en fuente"),
            })
        report = {"rows": rows, "factor": 1.0, "read_at": roster["read_at"]}
        if not rows:
            has_field = any("injuries" in a for a in roster["athletes"])
            reason = ("sin reporte de bajas en fuente" if has_field
                      else "sin campo de bajas en fuente")
    line = f"{source} · {team}: {len(rows)} bajas" + (f" · {reason}" if reason else "")
    if rows and not any(r["photo_urls"] for r in rows):
        line += " · sin campo headshot en fuente"
    return report, line


def render_pl_analysis(data: pd.DataFrame, chosen: dict, bankroll: float, threshold: float):
    home, away = chosen["home_team"], chosen["away_team"]
    kickoff = chosen["kickoff"]
    if kickoff is None:
        row = fixture_row(home, away)
        kickoff = None if row is None else fixture_kickoff(row)
    header = st.container()

    analysis_tab, markets_tab, scan_tab, players_tab, stats_tab, injuries_tab = st.tabs(
        ["Análisis", "Mercados", "Escáner/EV", "Jugadores", "Estadísticas",
         "Lesionados e impacto"]
    )
    with injuries_tab:
        render_injuries(SOCCER, chosen["home_team"], chosen["away_team"], chosen["kickoff"] if chosen["kickoff"] else kickoff)
    referee = chosen["referee"] or designated_referee(home, away) or LEAGUE_REF
    with analysis_tab:
        st.caption(
            "Árbitro: "
            + (referee if referee != LEAGUE_REF else "sin designar (promedio de la liga)")
        )

    model = match_model(
        data, home, away, referee,
        injury_report(home, kickoff)["factor"], injury_report(away, kickoff)["factor"],
    )
    match = {
        "home": home,
        "away": away,
        "match": f"{home} vs {away}",
        "referee": "" if referee == LEAGUE_REF else referee,
        "kickoff": kickoff,
    }
    with header:
        hero(match)
    with analysis_tab:
        st.caption(
            f"Goles esperados {model['lam_h']:.2f} - {model['lam_a']:.2f} · Muestra "
            f"{model['games'][0]}/{model['games'][1]} · Apuesta solo si Casino paga más."
        )
        pl_charts(model)
    team = team_picks(match, model)
    refresh_slip(team)
    players = []
    try:
        if liga() == "E0":
            squad = load_fpl()
            extended = {**match, "lam_h": model["lam_h"], "lam_a": model["lam_a"]}
            players = player_picks(extended, squad, data, home, model["lam_h"])
            players += player_picks(extended, squad, data, away, model["lam_a"])
            photos = pl_photo_urls(squad)
            players = [{**p, "photo_urls": photos.get(p["pick"], ())} for p in players]
        else:
            players = espn_player_picks(match, model, data)
    except (requests.RequestException, KeyError, ValueError) as error:
        players_tab.warning(f"No se pudieron cargar los jugadores: {error}")
    refresh_slip(players)
    with markets_tab:
        wanted = CATEGORIES[category_picker()]
        show_cards(
            by_probability([p for p in team if wanted is None or p["market"] in wanted]),
            "plteam", threshold, bankroll,
        )
        st.caption("Tarjetas = amarillas + rojas; verifica la regla de conteo en Casino.")
    with scan_tab:
        match_scan(team + players, threshold, bankroll)
    with players_tab:
        if players:
            prop = st.pills(
                "Jugadores", ["Anota Gol", "1+ Asistencia"], default="Anota Gol",
                key="pl_prop", label_visibility="collapsed",
            ) or "Anota Gol"
            st.caption(
                "Estimación por xG/xA y minutos. Confirma la alineación."
                if liga() == "E0" else
                "Estimación con goles y asistencias de ESPN; minutos aproximados, sin xG. "
                "Confirma la alineación."
            )
            show_cards(by_probability([p for p in players if p["market"] == prop]),
                       "pl", threshold, bankroll)
        else:
            st.info("Sin estadísticas de jugadores disponibles.")
    with stats_tab:
        live_panel(match)


def render_nba_squad(games: pd.DataFrame, match: dict, stats, bankroll: float,
                     threshold: float):
    home, away = match["home"], match["away"]
    codes = [NBA_CODES[home], NBA_CODES[away]]
    players, source = bref_players_or_none(), "Basketball-Reference (temporada)"
    if players is None:
        try:
            players = load_espn_players(home, away, datetime.now(MEXICO_TZ).date())
            source = f"ESPN (últimos {NBA_MATCHES} juegos)"
        except (requests.RequestException, KeyError, IndexError, ValueError) as error:
            st.warning(f"No se pudieron cargar los jugadores NBA: {error}")
            return
    squad = players[
        players["Team"].isin(codes)
        & (players["G"] >= NBA_PLAYER_MIN_GAMES)
        & (players["MP"] >= NBA_PLAYER_MIN_MINUTES)
    ].sort_values("PTS", ascending=False)
    if squad.empty:
        st.info("Sin datos de jugadores para este partido.")
        return
    labels = {f"{row['Player']} ({row['Team']})": row for _, row in squad.iterrows()}
    key = f"nba_player_{home}_{away}"
    first = next(iter(labels))
    name = st.pills(
        "Jugador", list(labels)[:10], default=first, key=key, label_visibility="collapsed"
    ) or first
    player = labels[name]

    factor = 1.0
    if stats:
        side = 0 if player["Team"] == codes[0] else 1
        team = home if side == 0 else away
        scored = pd.concat(
            [
                games.loc[games["HomeTeam"] == team, "HomeScore"],
                games.loc[games["AwayTeam"] == team, "AwayScore"],
            ]
        ).mean()
        if scored > 0:
            factor = float(np.clip(stats["points"][side] / scored, 0.9, 1.1))

    st.caption(
        f"{name}: {player['PTS']:.1f} pts · {player['TRB']:.1f} reb · {player['AST']:.1f} ast "
        f"en {player['G']:.0f} juegos · {source}. Desviación estimada. Confirma que juegue."
    )
    full_name = player["Player"]
    urls = nba_photo_urls(home if player["Team"] == codes[0] else away, full_name)
    st.markdown(player_header(urls, full_name, player["Team"]), unsafe_allow_html=True)
    picks = [{**p, "photo_urls": urls} for p in nba_player_picks(match, player, factor)]
    refresh_slip(picks)
    show_cards(picks, "nbaplayer", threshold, bankroll)


def render_nba_analysis(games: pd.DataFrame, chosen: dict, bankroll: float, threshold: float):
    home, away = chosen["home_team"], chosen["away_team"]
    match = {
        "home": home,
        "away": away,
        "match": f"{home} vs {away}",
        "referee": "",
        "kickoff": chosen["kickoff"] or next_tipoff(games, home, away),
    }
    hero(match)
    stats = nba_stats(games, home, away)
    if stats:
        st.caption(
            f"Esperado {stats['points'][0]:.1f} - {stats['points'][1]:.1f} · Margen "
            f"{stats['margin'][0]:+.1f} · Total {stats['total'][0]:.1f} · Muestra "
            f"{stats['games'][0]}/{stats['games'][1]}"
        )
    analysis_tab, markets_tab, scan_tab, players_tab, stats_tab, injuries_tab = st.tabs(
        ["Análisis", "Mercados", "Escáner/EV", "Jugadores", "Estadísticas",
         "Lesionados e impacto"]
    )
    with injuries_tab:
        render_injuries(NBA, chosen["home_team"], chosen["away_team"], chosen["kickoff"])
    picks = nba_team_picks(match, stats) if stats else []
    refresh_slip(picks)
    short = f"Se necesitan al menos {NBA_MIN_GAMES} juegos de local y visita."
    with markets_tab:
        category = category_picker()
        wanted = CATEGORIES[category]
        if category == "Córners/Tarjetas":
            st.info("Esta categoría es solo de fútbol.")
        elif not picks:
            st.info(short)
        else:
            show_cards(
                [p for p in picks if wanted is None or p["market"] in wanted],
                "nbateam", threshold, bankroll,
            )
    with scan_tab:
        match_scan(picks, threshold, bankroll)
    with players_tab:
        render_nba_squad(games, match, stats, bankroll, threshold)
    with stats_tab:
        live_panel(match)
    with analysis_tab:
        if picks:
            nba_charts(picks)
        else:
            st.info(short)


def nfl_get(path: str, **params) -> dict:
    response = requests.get(
        f"{NFL_URL}/{path}", params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=30
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=10800, show_spinner="Cargando NFL...")
def load_nfl_board(year: int = 0, season_type: int = 0, week: int = 0) -> dict:
    params = {"dates": year, "seasontype": season_type, "week": week} if week else {}
    payload = nfl_get("scoreboard", **params)
    games = []
    for event in payload.get("events", []):
        try:
            sides = {c["homeAway"]: c for c in event["competitions"][0]["competitors"]}
            home = sides["home"]["team"]["displayName"]
            away = sides["away"]["team"]["displayName"]
            if home not in NFL_TEAMS or away not in NFL_TEAMS:
                continue
            status = event["status"]["type"]
            games.append(
                {
                    "id": event["id"],
                    "home": home,
                    "away": away,
                    "kickoff": datetime.fromisoformat(event["date"].replace("Z", "+00:00")),
                    "state": status.get("state"),
                    "completed": bool(status.get("completed")),
                    "home_score": pd.to_numeric(sides["home"].get("score"), errors="coerce"),
                    "away_score": pd.to_numeric(sides["away"].get("score"), errors="coerce"),
                }
            )
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    season = payload.get("season") or {}
    return {
        "year": season.get("year", 0),
        "type": season.get("type", 2),
        "week": (payload.get("week") or {}).get("number", 1),
        "games": games,
    }


def nfl_calendar():
    """Partidos por jugar de la semana; si ya terminaron, los de la siguiente."""
    now = datetime.now(timezone.utc)

    def pending(board: dict) -> list:
        return sorted(
            [
                (g["home"], g["away"], "", g["kickoff"])
                for g in board["games"]
                if g["state"] == "pre" and g["kickoff"] > now
            ],
            key=lambda g: g[3],
        )

    try:
        board = load_nfl_board()
        games = pending(board)
        if not games and board["type"] in (2, 3):
            season_type, week = board["type"], board["week"] + 1
            if season_type == 2 and week > 18:
                season_type, week = 3, 1
            games = pending(load_nfl_board(board["year"], season_type, week))
    except (requests.RequestException, KeyError, ValueError) as error:
        return [], [f"{type(error).__name__} {error}"]
    return games, []


@st.cache_data(ttl=10800, show_spinner="Cargando resultados NFL...")
def load_nfl_history() -> pd.DataFrame:
    board = load_nfl_board()
    weeks = []
    if board["type"] == 2:
        weeks = [(2, w) for w in range(1, board["week"] + 1)]
    elif board["type"] >= 3:
        weeks = [(2, w) for w in range(1, 19)]
        weeks += [(3, w) for w in range(1, min(board["week"], 5) + 1)]
    rows = []
    for season_type, week in weeks:
        for g in load_nfl_board(board["year"], season_type, week)["games"]:
            done = g["completed"]
            rows.append(
                {
                    "Date": g["kickoff"],
                    "HomeTeam": g["home"],
                    "AwayTeam": g["away"],
                    "HomeScore": g["home_score"] if done else np.nan,
                    "AwayScore": g["away_score"] if done else np.nan,
                    "EventId": g["id"],
                }
            )
    columns = ["Date", "HomeTeam", "AwayTeam", "HomeScore", "AwayScore", "EventId"]
    return pd.DataFrame(rows, columns=columns).drop_duplicates("EventId").sort_values("Date")


def nfl_stats(games: pd.DataFrame, home: str, away: str):
    played = games.dropna(subset=["HomeScore", "AwayScore"])
    h = played[played["HomeTeam"] == home].tail(NFL_MATCHES)
    a = played[played["AwayTeam"] == away].tail(NFL_MATCHES)
    if min(len(h), len(a)) < NFL_MIN_GAMES:
        return None
    exp_home = (h["HomeScore"].mean() + a["HomeScore"].mean()) / 2
    exp_away = (a["AwayScore"].mean() + h["AwayScore"].mean()) / 2
    margins = [h["HomeScore"] - h["AwayScore"], a["HomeScore"] - a["AwayScore"]]
    sums = [h["HomeScore"] + h["AwayScore"], a["HomeScore"] + a["AwayScore"]]
    std_margin = np.sqrt(np.mean([s.var() for s in margins]))
    std_total = np.sqrt(np.mean([s.var() for s in sums]))
    return {
        "margin": (exp_home - exp_away, max(float(std_margin), NFL_MIN_STD_MARGIN)),
        "total": (exp_home + exp_away, max(float(std_total), NFL_MIN_STD_TOTAL)),
        "points": (exp_home, exp_away),
        "games": (len(h), len(a)),
    }


def nfl_pick(match: dict, market: str, pick: str, prob: float, kind: str = "team",
             **extra) -> dict:
    result = make_pick(match, market, pick, max(prob, 0.001), kind)
    result.update(key=f"NFL_{result['key']}", sport="nfl", **extra)
    return result


def nfl_team_picks(match: dict, stats: dict) -> list:
    home, away = match["home"], match["away"]
    match = {**match, "stats": stats}
    options = [
        ("Moneyline", f"Gana {home}", ("margin", 0, np.inf)),
        ("Moneyline", f"Gana {away}", ("margin", -np.inf, 0)),
    ]
    for line in NFL_SPREADS:
        options += [
            ("Hándicap", f"{home} {line:+.1f}", ("margin", -line, np.inf)),
            ("Hándicap", f"{away} {-line:+.1f}", ("margin", -np.inf, -line)),
        ]
    base = np.floor(stats["total"][0]) + 0.5
    for offset in NFL_TOTAL_OFFSETS:
        line = float(base + offset)
        options += [
            ("Total Puntos", f"Más de {line}", ("total", line, np.inf)),
            ("Total Puntos", f"Menos de {line}", ("total", -np.inf, line)),
        ]
    return by_probability(
        [
            nfl_pick(match, m, p, interval_probability(stats[b[0]], b[1], b[2]), bounds=b)
            for m, p, b in options
        ]
    )


@st.cache_data(ttl=43200, show_spinner=False)
def load_nfl_roster(team: str) -> dict:
    payload = nfl_get(f"teams/{NFL_TEAMS[team].lower()}/roster")
    roster = {}
    for group in payload.get("athletes", []):
        for athlete in group.get("items", [group]):
            statuses = {str(i.get("status", "")).lower() for i in athlete.get("injuries", [])}
            if statuses & {"out", "injured reserve", "doubtful"}:
                continue
            position = (athlete.get("position") or {}).get("abbreviation", "")
            roster[str(athlete.get("id"))] = position
    return roster


@st.cache_data(ttl=43200, show_spinner=False)
def load_nfl_box(event_id: str) -> list:
    payload = nfl_get("summary", event=event_id)
    rows = {}
    for block in payload.get("boxscore", {}).get("players", []):
        team = block["team"]["displayName"]
        for table in block.get("statistics", []):
            category = table.get("name")
            if category not in ("passing", "rushing", "receiving"):
                continue
            labels = table.get("labels", [])
            for entry in table.get("athletes", []):
                values = dict(zip(labels, entry.get("stats", [])))
                athlete = entry["athlete"]
                row = rows.setdefault(
                    str(athlete["id"]),
                    {
                        "id": str(athlete["id"]), "name": athlete["displayName"], "team": team,
                        "event": event_id, "pass_yds": 0.0, "rush_yds": 0.0,
                        "rec_yds": 0.0, "td": 0.0,
                    },
                )
                yards = pd.to_numeric(values.get("YDS"), errors="coerce")
                column = {"passing": "pass_yds", "rushing": "rush_yds", "receiving": "rec_yds"}
                row[column[category]] = 0.0 if pd.isna(yards) else float(yards)
                if category != "passing":
                    scored = pd.to_numeric(values.get("TD"), errors="coerce")
                    row["td"] += 0.0 if pd.isna(scored) else float(scored)
    return list(rows.values())


@st.cache_data(ttl=10800, show_spinner="Cargando jugadores NFL...")
def load_nfl_players(home: str, away: str) -> pd.DataFrame:
    history = load_nfl_history().dropna(subset=["HomeScore", "AwayScore"])
    frames = []
    for team in (home, away):
        played = history[(history["HomeTeam"] == team) | (history["AwayTeam"] == team)]
        rows = []
        for event_id in played["EventId"].tail(NFL_MATCHES):
            rows += [r for r in load_nfl_box(event_id) if r["team"] == team]
        if not rows:
            continue
        roster = load_nfl_roster(team)
        frame = pd.DataFrame(rows)
        frame["position"] = frame["id"].map(roster)
        frames.append(frame.dropna(subset=["position"]))
    if not frames:
        raise ValueError("ESPN sin estadísticas de jugadores")
    return pd.concat(frames, ignore_index=True)


def nfl_td_picks(match: dict, players: pd.DataFrame) -> list:
    picks = []
    for (player_id, name, team), games in players.groupby(["id", "name", "team"]):
        if len(games) < NFL_MIN_GAMES or games["position"].iloc[0] not in (
            "QB", "RB", "FB", "WR", "TE",
        ):
            continue
        rate = (games["td"].sum() + NFL_TD_PRIOR * NFL_TD_WEIGHT) / (len(games) + NFL_TD_WEIGHT)
        prob = float(poisson.sf(0, rate))
        picks.append(
            nfl_pick(
                match, "Anytime TD", f"{name} ({NFL_TEAMS[team]})", prob, kind="player",
                photo_urls=(NFL_PHOTO.format(player_id),),
            )
        )
    return by_probability(picks)


def nfl_eligible(players: pd.DataFrame, market: str) -> dict:
    column, positions, minimum, _, _ = NFL_PROPS[market]
    found = []
    for (player_id, name, team), games in players.groupby(["id", "name", "team"]):
        if len(games) >= NFL_MIN_GAMES and games["position"].iloc[0] in positions:
            mean = games[column].mean()
            if mean >= minimum:
                found.append((mean, f"{name} ({NFL_TEAMS[team]})", player_id, games))
    found.sort(key=lambda item: item[0], reverse=True)
    return {label: (player_id, games) for _, label, player_id, games in found}


def nfl_yard_picks(match: dict, market: str, label: str, player_id: str,
                   games: pd.DataFrame) -> list:
    column, _, _, floor, step = NFL_PROPS[market]
    mean = float(games[column].mean())
    distribution = (mean, max(float(games[column].std()), floor))
    base = np.floor(mean) + 0.5
    picks = []
    for offset in (-step, 0, step):
        line = float(base + offset)
        if line <= 0:
            continue
        for side, bounds in (("Más", (line, np.inf)), ("Menos", (-np.inf, line))):
            picks.append(
                nfl_pick(
                    match, market, f"{label} {side} de {line}",
                    interval_probability(distribution, *bounds), kind="player",
                    bounds=bounds, player=player_id, distribution=distribution,
                    photo_urls=(NFL_PHOTO.format(player_id),),
                )
            )
    return by_probability(picks)


def render_nfl_squad(match: dict, bankroll: float, threshold: float):
    try:
        players = load_nfl_players(match["home"], match["away"])
    except (requests.RequestException, KeyError, IndexError, ValueError) as error:
        st.warning(f"No se pudieron cargar los jugadores NFL: {error}")
        return
    market = st.pills(
        "Mercado de jugador", ["Anytime TD", *NFL_PROPS], default="Anytime TD",
        key="nfl_prop", label_visibility="collapsed",
    ) or "Anytime TD"
    st.caption(f"Últimos {NFL_MATCHES} juegos (ESPN). Confirma titulares y lesiones.")
    if market == "Anytime TD":
        picks = nfl_td_picks(match, players)
    else:
        labels = nfl_eligible(players, market)
        if not labels:
            st.info("Sin jugadores con muestra suficiente.")
            return
        first = next(iter(labels))
        label = st.pills(
            "Jugador", list(labels), default=first, label_visibility="collapsed",
            key=f"nfl_player_{market}_{match['match']}",
        ) or first
        picks = nfl_yard_picks(match, market, label, *labels[label])
    refresh_slip(picks)
    show_cards(picks, "nflplayer", threshold, bankroll)


def nfl_kickoff(games: pd.DataFrame, home: str, away: str):
    now = datetime.now(timezone.utc)
    pending = games[(games["HomeTeam"] == home) & (games["AwayTeam"] == away)]
    upcoming = [d.to_pydatetime() for d in pending["Date"] if d > now]
    return upcoming[0] if upcoming else None


def render_nfl_analysis(games: pd.DataFrame, chosen: dict, bankroll: float, threshold: float):
    home, away = chosen["home_team"], chosen["away_team"]
    match = {
        "home": home,
        "away": away,
        "match": f"{home} vs {away}",
        "referee": "",
        "kickoff": chosen["kickoff"] or nfl_kickoff(games, home, away),
    }
    hero(match)
    stats = nfl_stats(games, home, away)
    short = f"Se necesitan al menos {NFL_MIN_GAMES} juegos de local y visita."
    if stats:
        st.caption(
            f"Esperado {stats['points'][0]:.1f} - {stats['points'][1]:.1f} · Margen "
            f"{stats['margin'][0]:+.1f} · Total {stats['total'][0]:.1f} · Muestra "
            f"{stats['games'][0]}/{stats['games'][1]}"
        )
    picks = nfl_team_picks(match, stats) if stats else []
    analysis_tab, markets_tab, scan_tab, players_tab, stats_tab, injuries_tab = st.tabs(
        ["Análisis", "Mercados", "Escáner/EV", "Jugadores", "Estadísticas",
         "Lesionados e impacto"]
    )
    with injuries_tab:
        render_injuries(NFL, chosen["home_team"], chosen["away_team"], chosen["kickoff"])
    refresh_slip(picks)
    with markets_tab:
        category = category_picker()
        wanted = CATEGORIES[category]
        if category == "Córners/Tarjetas":
            st.info("Esta categoría es solo de fútbol.")
        elif not picks:
            st.info(short)
        else:
            show_cards(
                [p for p in picks if wanted is None or p["market"] in wanted],
                "nflteam", threshold, bankroll,
            )
    with scan_tab:
        match_scan(picks, threshold, bankroll)
    with players_tab:
        render_nfl_squad(match, bankroll, threshold)
    with stats_tab:
        live_panel(match)
    with analysis_tab:
        if picks:
            bar_chart(
                "🏆 Ganador",
                [(p["pick"], p["prob_model"]) for p in picks if p["market"] == "Moneyline"],
                "chart_winner",
            )
            nba_charts(picks, "🏈")
        else:
            st.info(short)


def is_today(kickoff) -> bool:
    """Fecha calendario de Monterrey; sin horario válido no cuenta."""
    if not kickoff:
        return False
    return kickoff.astimezone(MEXICO_TZ).date() == datetime.now(MEXICO_TZ).date()


def scan(data: pd.DataFrame, threshold: float, window: timedelta | None,
         today_only: bool = False) -> list:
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
        if today_only and not is_today(kickoff):
            continue
        referee = "" if pd.isna(row["Referee"]) else str(row["Referee"]).strip()
        match = {
            "home": home,
            "away": away,
            "match": f"{home} vs {away}",
            "referee": referee,
            "kickoff": kickoff,
        }
        picks = team_picks(match, match_model(
            data, home, away, referee or LEAGUE_REF,
            injury_report(home, match["kickoff"])["factor"],
            injury_report(away, match["kickoff"])["factor"],
        ))
        rows += [p for p in picks if threshold <= p["prob_model"] <= SCAN_MAX_PROB]
    return by_probability(rows)


def render_scanner(data: pd.DataFrame, threshold: float, bankroll: float):
    window_label = st.selectbox("Ventana de tiempo", list(SCAN_WINDOWS), index=0)
    if st.button("🔎 Escanear Jornada", type="primary", width="stretch"):
        st.session_state["scan_results"] = scan(
            data, threshold, SCAN_WINDOWS[window_label], window_label == TODAY
        )
        st.session_state["scan_window"] = window_label
    results = st.session_state.get("scan_results")
    if results is None or st.session_state.get("scan_window") != window_label:
        return
    if window_label == TODAY:
        now = datetime.now(timezone.utc)
        results = [p for p in results if is_today(p["kickoff"]) and p["kickoff"] > now]
        if not results:
            st.caption("No hay partidos por jugar hoy que cumplan el filtro.")
            return
    if not results:
        st.info("Sin partidos o mercados sobre la probabilidad mínima.")
        return
    st.caption(f"Top {min(len(results), SCAN_LIMIT)} por probabilidad, hasta {SCAN_MAX_PROB:.0%} (sin ajuste de bajas).")
    for pick in results[:SCAN_LIMIT]:
        market_card(pick, "scan", threshold, bankroll, show_match=True)


# ===== Tarjetas de ticket (Parlay y Bitácora) =====
def sport_name(match: str, market: str = "", sport: str = "") -> str:
    teams = match.split(" vs ")
    if sport == "nba" or "NBA" in market or all(t in NBA_CODES for t in teams):
        return "NBA"
    if sport == "nfl" or "NFL" in market or all(t in NFL_TEAMS for t in teams):
        return "NFL"
    return "Fútbol"


BALLS = {"Fútbol": "&#9917;", "NBA": "&#127936;", "NFL": "&#127944;"}
MARKS = {"won": "&#10003;", "lost": "&#215;"}


def leg_html(leg: dict) -> str:
    badge = f'<span class="chip">{leg["badge"]}</span>' if leg["badge"] else ""
    return (
        f'<div class="pick"><span><i class="st {leg["dot"]}">{MARKS.get(leg["dot"], "")}</i>'
        f'{leg.get("ball", "")}<b>{html.escape(leg["pick"])}</b></span>'
        f'<b>{leg.get("odds", "")}</b></div>'
        f'<div class="mkt">{html.escape(leg["market"])}</div>{badge}'
    )


def card_html(legs: list, side: str, extra: str, when: str, ticket_id: str,
              tone: str = "", style: str = "") -> str:
    groups = {}
    for leg in legs:
        groups.setdefault(leg["match"], []).append(leg)
    body = ""
    for match, items in groups.items():
        ball = BALLS[items[0]["sport"]]
        if len(items) == 1:
            inner = leg_html({**items[0], "ball": f"{ball} "})
        else:
            dots = [leg["dot"] for leg in items]
            state = "lost" if "lost" in dots else "won" if set(dots) == {"won"} else ""
            inner = (
                f'<div class="pick"><span><i class="st {state}">{MARKS.get(state, "")}</i>'
                f"{ball} <b>Creador</b></span></div>"
                + "".join(f'<div class="node">{leg_html(leg)}</div>' for leg in items)
            )
        body += (f'<div class="game">{inner}<div class="teams">'
                 f'{html.escape(match.replace(" vs ", " - "))}</div></div>')
    count = len(legs)
    title = "Acumulador" if count > 1 else "Sencilla"
    noun = "opciones" if count > 1 else "opción"
    return (
        f'<div {style}class="ticket {tone}"><details class="box" open><summary>'
        f'<div><b>{title}</b><br><span class="count">{count} {noun}</span></div>'
        f'<div class="side">{side}</div></summary>{body}{extra}</details>'
        f'<div class="foot">{when}<br>#{ticket_id}</div></div>'
    )


def short_id(entry_id: str) -> str:
    return hashlib.sha1(entry_id.encode("utf-8")).hexdigest()[:6].upper()


def slip_card(picks: list, probability: float, r=None) -> str:
    legs = []
    for p in picks:
        odds = _cuota_de(p, "slip")
        legs.append({
            "match": p["match"], "market": p["market"], "pick": p["pick"],
            "sport": sport_name(p["match"], p["market"], p.get("sport", "")),
            "dot": prob_level(p["prob_model"]),
            "badge": f'<em class="pt {prob_level(p["prob_model"])}">{p["prob_model"]:.0%}</em>',
            "odds": f"@{odds:.2f}" if odds else "",
        })
    extra = ""
    if r is None:
        side = f"<b>Mín. @{min_odds(probability):.2f}</b>" if probability > 0 else "<b>—</b>"
        side += "<span>Falta la cuota</span>"
    else:
        side = (
            f"<b>@{r['odds']:.2f}</b><span>Apuesta <b>{money(r['stake'])}</b></span>"
            f"<span><em class=\"pill\">Posible retorno</em> "
            f"<b>{money(r['stake'] * r['odds'])}</b></span>"
        )
        extra = f'<div class="stats">EV {r["ev"]:+.1%}</div>'
    keys = "|".join(sorted(p["key"] for p in picks))
    entry = f"parlay_{keys}" if len(picks) > 1 else picks[0]["key"]
    color = prob_color(max(probability, 0.0))
    return card_html(
        legs, side, extra, f"En construcción · {mexico_now()} CST",
        short_id(f"{date.today().isoformat()}_{entry}"), style=f'style="--tone:{color}" ',
    )


def joint_slip(picks: list):
    """Probabilidad conjunta del boleto y sus avisos."""
    matches = {}
    for p in picks:
        matches.setdefault(p["match"], []).append(p)

    probability, correlated, assumed = 1.0, [], []
    for name, group in matches.items():
        if group[0].get("sport") in ("nba", "nfl"):
            joint = nba_joint(group)
            probability *= joint
            separate = float(np.prod([p["prob_model"] for p in group]))
            if len(group) > 1:
                if joint < 0.97 * separate:
                    correlated.append(name)
                if any(p["kind"] == "player" for p in group):
                    assumed.append(name)
            continue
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
    return matches, probability, correlated, assumed


def parlay_builder(bankroll: float):
    slip = st.session_state["slip"]
    now = datetime.now(timezone.utc)
    for key, pick in list(slip.items()):
        if pick["kickoff"] and pick["kickoff"] <= now:
            del slip[key]

    with st.container(border=True, key="card_parlay"):
        st.subheader("🎟️ Armador de Parlay")
        picks = by_probability(list(slip.values()))
        if not picks:
            st.caption("Toca picks para armar el parlay.")
            return

        st.markdown(LOG_CSS, unsafe_allow_html=True)
        preview = st.empty()
        for p in picks:
            st.button(
                f"✕ Quitar: {p['market']} {p['pick']} · {p['match']}",
                key=f"drop_{p['key']}", width="stretch",
                on_click=toggle_pick, args=(p,),
            )
        st.button("Limpiar boleto", key="slip_clear", width="stretch", on_click=slip.clear)
        if st.toggle("Detalle y cuotas por selección", key="slip_detail"):
            for p in picks:
                market_card(p, "slip", 0, bankroll, show_match=True)

        matches, probability, correlated, assumed = joint_slip(picks)

        preview.markdown(slip_card(picks, probability), unsafe_allow_html=True)
        if probability <= 0:
            st.error("Selecciones incompatibles o repetidas en el mismo mercado.")
            return
        for name in correlated:
            st.warning(f"Posible correlación negativa en {name}")
        for name in assumed:
            st.caption(f"{name}: los picks de jugador se calculan como independientes.")

        minimum = min_odds(probability)
        with st.container(key=f"prob_{prob_level(probability)}"):
            st.metric("Probabilidad Conjunta", f"{probability:.1%}")
        st.metric("Cuota Mínima Rentable", f"@{minimum:.2f}")

        ids = "|".join(sorted(p["key"] for p in picks))
        odds = st.number_input(
            "Cuota que ofrece Casino",
            min_value=1.01,
            value=None,
            step=0.05,
            format="%.2f",
            key=f"slip_odds_{ids}",
        )
        if odds is None:
            st.caption("Escribe la cuota de Casino para ver EV, stake y guardar.")
            return

        r = evaluate("Parlay", "", probability, odds, bankroll)
        preview.markdown(slip_card(picks, probability, r), unsafe_allow_html=True)
        if r["ev"] > 0:
            st.success(f"Rentable: EV {r['ev']:+.1%}")
        else:
            st.error(f"No rentable: EV {r['ev']:+.1%}")
        st.metric("Stake sugerido (25% Kelly)", f"{r['stake']:.2f}")

        if st.button("💾 Guardar en Bitácora", type="primary", width="stretch"):
            if len(picks) == 1:
                save_single(picks[0], odds, bankroll)
            else:
                r["pick"] = " + ".join(
                    f"{p['match']}: {p['market']} {p['pick']}" for p in picks
                )
                sports = {p.get("sport") for p in picks}
                if sports in ({"nba"}, {"nfl"}):
                    r["market"] = f"Parlay {sports.pop().upper()}"
                register(f"parlay_{ids}", " + ".join(matches), "", "", r)


LOG_CSS = """
<style>
.log-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.5rem}
.log-summary div{background:#161b22;border:1px solid #30363d;border-radius:10px;
  padding:.55rem .25rem;text-align:center}
.log-summary small{display:block;color:#8b949e;font-size:.72rem}
.log-summary b{font-size:1.05rem;overflow-wrap:anywhere}
div[role="dialog"]{background:#161b22;color:#e6edf3;border:1px solid #30363d}
div[role="dialog"] p,div[role="dialog"] h2{color:#e6edf3}
html body .stApp div.ticket.ticket{--tone:#e3b341;background:transparent!important;
  border:0!important;padding:0!important;margin-top:.8rem;overflow-wrap:anywhere}
.ticket.won{--tone:#16A34A}
.ticket.lost{--tone:#DC2626}
.ticket.void{--tone:#8b949e}
.ticket .box{background:#171A21;border:1px solid #30363d;border-radius:12px;overflow:hidden}
.ticket summary{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.5rem;
  list-style:none;cursor:pointer;background:#1c2a3f;padding:.7rem .75rem}
.ticket summary::-webkit-details-marker{display:none}
.ticket .count{display:inline-block;margin-top:.35rem;background:#263750;border-radius:8px;
  padding:.15rem .5rem;font-size:.82rem;font-weight:700}
.ticket .count::after{content:" \25BE"}
.ticket details[open] .count::after{content:" \25B4"}
.ticket .side{display:flex;flex-direction:column;align-items:flex-end;font-size:.85rem;
  line-height:1.55}
.ticket .pill{font-style:normal;background:#1d6fd1;color:#fff;border-radius:5px;
  padding:0 .35rem}
.ticket .game{padding:.65rem .75rem;border-top:1px solid #30363d}
.ticket .pick{display:flex;justify-content:space-between;gap:.5rem}
.ticket .st{display:inline-block;width:1.05rem;height:1.05rem;margin-right:.4rem;
  border-radius:50%;border:2px solid #8b949e;color:#fff;font-style:normal;font-size:.75rem;
  font-weight:800;line-height:.85rem;text-align:center;vertical-align:-.15rem}
.ticket .st.won,.ticket .st.high{background:#16A34A;border-color:#16A34A}
.ticket .st.lost,.ticket .st.low{background:#DC2626;border-color:#DC2626}
.ticket .st.mid{background:#D97706;border-color:#D97706}
.ticket .mkt,.ticket .foot{color:#9CA3AF;font-size:.8rem}
.ticket .chip{display:inline-block;background:#262b35;border-radius:5px;padding:0 .5rem;
  font-size:.78rem;font-weight:700}
.ticket .node{position:relative;margin-left:.4rem;padding:.3rem 0 0 1.1rem}
.ticket .node::before{content:"";position:absolute;left:0;top:.7rem;width:.5rem;
  height:.5rem;border:2px solid #9CA3AF;border-radius:50%}
.ticket .node:not(:nth-last-child(2))::after{content:"";position:absolute;left:.28rem;
  top:1.45rem;bottom:-.6rem;border-left:2px solid #9CA3AF}
.ticket .teams{margin-top:.45rem;font-weight:700;font-size:.85rem}
.ticket .stats{border-top:1px solid #30363d;padding:.45rem .75rem;font-size:.78rem}
.ticket .state{color:var(--tone);font-weight:700}
.ticket .foot{padding:.25rem .4rem 0;font-size:.7rem}
[class*="st-key-row_log_"] button{padding:.25rem}
[class*="st-key-row_log_"] button p{font-size:.8rem;white-space:nowrap}
</style>
"""
TICKET_TONES = {"Ganada": "won", "Perdida": "lost", "Nula": "void"}


def money(value: float, signed: bool = False) -> str:
    sign = "-" if value < 0 else "+" if signed else ""
    # &#36; evita que Markdown interprete dos signos "$" como fórmula.
    return f"{sign}&#36;{abs(value):,.2f}"


def ticket_html(row: pd.Series) -> str:
    result, market = row["Resultado"], row["Mercado"]
    if row["Visita"]:
        parts = [(f"{row['Local']} vs {row['Visita']}",
                  market.removeprefix("NBA ").removeprefix("NFL "), row["Selección"])]
    else:
        parts = []
        for text in row["Selección"].split(" + "):
            match, found, rest = text.partition(": ")
            parts.append((match, rest, result) if found else (row["Local"], text, result))
    # Solo se guarda el resultado del boleto: en un parlay perdido no se sabe qué pata falló.
    if result == "Ganada":
        dot = "won"
    elif result == "Perdida" and len(parts) == 1:
        dot = "lost"
    elif result == "Pendiente" and len(parts) == 1:
        dot = prob_level(row["Prob. modelo"])
    else:
        dot = ""
    single = bool(row["Visita"])
    legs = [{"match": m, "pick": b if single else k, "market": k if single else "",
             "badge": "", "dot": dot, "sport": sport_name(m, market)} for m, k, b in parts]
    label, amount = {
        "Ganada": ("Retorno", row["Stake"] * row["Cuota"]),
        "Perdida": ("Retorno", 0.0),
        "Nula": ("Devuelto", row["Stake"]),
    }.get(result, ("Posible retorno", row["Stake"] * row["Cuota"]))
    side = (
        f"<b>@{row['Cuota']:.2f}</b><span>Apuesta <b>{money(row['Stake'])}</b></span>"
        f'<span><em class="pill">{label}</em> <b>{money(amount)}</b></span>'
    )
    extra = (
        f'<div class="stats"><span class="state">{html.escape(result)}</span> · '
        f"Neto {money(row['Ganancia_Neta'], signed=True)} · EV {row['EV']:+.1%} · Prob. "
        f'<em class="pt {prob_level(row["Prob. modelo"])}">{row["Prob. modelo"]:.0%}</em></div>'
    )
    when = f"{row['Registrado']} CST" if row.get("Registrado") else row["Fecha"]
    return card_html(legs, side, extra, html.escape(when), short_id(row["ID"]),
                     TICKET_TONES.get(result, ""))


def log_summary(log: pd.DataFrame) -> str:
    won = log["Resultado"] == "Ganada"
    lost = log["Resultado"] == "Perdida"
    settled = int(won.sum() + lost.sum())
    staked = log.loc[won | lost, "Stake"].sum()
    balance = float(net_profit(log).sum())
    hit_rate = f"{won.sum() / settled:.1%}" if settled else "—"
    roi = f"{balance / staked:+.1%}" if staked else "—"
    cells = "".join(
        f"<div><small>{label}</small><b>{value}</b></div>"
        for label, value in (
            ("Balance Neto", money(balance, signed=True)),
            ("Acierto Real", hit_rate),
            ("ROI", roi),
        )
    )
    return f'<div class="log-summary">{cells}</div>'


def ask_confirmation(entry_id: str, action: str, label: str):
    st.session_state["confirm_action"] = {"id": entry_id, "action": action, "label": label}


def cancel_confirmation():
    st.session_state.pop("confirm_action", None)


@st.dialog("Confirmar acción", on_dismiss=cancel_confirmation)
def confirm_dialog():
    pending = st.session_state.get("confirm_action")
    if not pending:
        return
    text = f"¿Confirmas marcar el boleto [{pending['label']}] como [{pending['action']}]?"
    st.markdown(f"<p>{html.escape(text)}</p>", unsafe_allow_html=True)
    with st.container(key="row_confirm"):
        left, right = st.columns(2)
        confirm = left.button(
            "✔️ Confirmar", key="confirm_yes", type="primary", width="stretch"
        )
        cancel = right.button("✖️ Cancelar", key="confirm_no", width="stretch")
    if confirm:
        if pending["action"] == "Eliminar":
            delete_entry(pending["id"])
        else:
            set_result(pending["id"], pending["action"])
    if confirm or cancel:
        cancel_confirmation()
        st.rerun()


def render_log():
    st.markdown(LOG_CSS, unsafe_allow_html=True)
    summary = st.container()

    _formatear_boletos()
    with seccion("📂 Respaldo"):
        uploaded = st.file_uploader("Cargar Respaldo (.csv)", type="csv")
        if uploaded and st.session_state.get("uploaded_id") != uploaded.file_id:
            st.session_state["uploaded_id"] = uploaded.file_id
            import_backup(uploaded)
        log = st.session_state["bitacora"]
        if not log.empty:
            st.download_button(
                "Descargar Respaldo (.csv)",
                log.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"bitacora_{st.session_state['current_user']}_{date.today().isoformat()}.csv",
                mime="text/csv",
                width="stretch",
            )

    pending = len(st.session_state["dirty"]) + len(st.session_state["removed"])
    if pending:
        st.warning(f"Cambios sin guardar: {pending}")
        st.button(
            "💾 Guardar Cambios", type="primary", on_click=sync_pending, width="stretch"
        )

    log = st.session_state["bitacora"]
    if log.empty:
        st.info("La bitácora está vacía.")
        return

    with summary:
        st.markdown(log_summary(log), unsafe_allow_html=True)

    # Más reciente primero; dentro del mismo día, el último registrado arriba.
    ordered = log.iloc[::-1].sort_values("Fecha", ascending=False, kind="stable")
    for _, row in ordered.iterrows():
        entry_id = row["ID"]
        match = f"{row['Local']} vs {row['Visita']}" if row["Visita"] else row["Local"]
        label = f"{match} / {row['Mercado']}"
        st.markdown(ticket_html(row), unsafe_allow_html=True)
        with st.container(key=f"row_log_{entry_id}"):
            won, lost, delete = st.columns(3)
            won.button(
                "✅ Ganada", key=f"won_{entry_id}", width="stretch",
                on_click=ask_confirmation, args=(entry_id, "Ganada", label),
            )
            lost.button(
                "❌ Perdida", key=f"lost_{entry_id}", width="stretch",
                on_click=ask_confirmation, args=(entry_id, "Perdida", label),
            )
            delete.button(
                "🗑️ Borrar", key=f"delete_{entry_id}", width="stretch",
                on_click=ask_confirmation, args=(entry_id, "Eliminar", label),
            )

    if st.session_state.get("confirm_action"):
        confirm_dialog()

# ===== Jugadores desplegados por equipo =====
_show_cards = show_cards
_nba_squad = render_nba_squad
_nfl_squad = render_nfl_squad

def team_title(team: str, side: str):
    st.markdown(
        f'<div class="player"><img src="{team_logo(team)}" alt="" '
        'style="object-fit:contain;border-radius:0;background:none;border:0">'
        f'<div><div class="mk">{side}</div><div class="pk">{html.escape(team)}</div></div></div>',
        unsafe_allow_html=True,
    )

def quick_player(urls: tuple, name: str, stats: str, picks: list, threshold: float):
    with st.container(border=True, key=f"card_quick_{picks[0]['key']}"):
        st.markdown(player_header(urls, name, stats), unsafe_allow_html=True)
        for pick in picks:
            selected = pick["key"] in st.session_state["slip"]
            light = prob_dot(pick["prob_model"])
            detail = pick["pick"].split(name)[-1].strip()
            st.button(
                f"{'✅' if selected else '➕'} {light} {pick['market']} {detail} · "
                f"{pick['prob_model']:.0%} · mín @{pick['min_odds']:.2f}",
                key=f"quick_{pick['key']}",
                type="primary" if selected else "secondary",
                width="stretch",
                on_click=toggle_pick,
                args=(pick,),
            )

def show_cards(picks: list, prefix: str, threshold: float, bankroll: float):
    if prefix != "pl" or not picks or any(p["kind"] != "player" for p in picks):
        _show_cards(picks, prefix, threshold, bankroll)
        return
    squad = load_fpl() if liga() == "E0" else st.session_state.get("espn_squad", pd.DataFrame())
    info = {f"{p['web_name']} ({p['team_name']})": p for _, p in squad.iterrows()}
    for side, team in (("Local", picks[0]["home"]), ("Visita", picks[0]["away"])):
        team_title(team, side)
        top = by_probability([p for p in picks if p["pick"].endswith(f"({team})")])[:6]
        if not top:
            st.caption("Sin jugadores con muestra suficiente.")
        for pick in top:
            player = info.get(pick["pick"])
            stats = ""
            if player is not None:
                stats = (
                    f"{player['goals_scored']:.0f} goles · {player['assists']:.0f} asist · "
                    f"{player['minutes']:.0f} min"
                )
            quick_player(pick.get("photo_urls", ()), pick["pick"], stats, [pick], threshold)


def render_nba_squad(games: pd.DataFrame, match: dict, stats, bankroll: float,
                     threshold: float):
    home, away = match["home"], match["away"]
    players = bref_players_or_none()
    if players is None:
        try:
            players = load_espn_players(home, away, datetime.now(MEXICO_TZ).date())
        except (requests.RequestException, KeyError, IndexError, ValueError) as error:
            st.warning(f"No se pudieron cargar los jugadores NBA: {error}")
            return
    for index, (side, team) in enumerate((("Local", home), ("Visita", away))):
        team_title(team, side)
        squad = players[
            (players["Team"] == NBA_CODES[team])
            & (players["G"] >= NBA_PLAYER_MIN_GAMES)
            & (players["MP"] >= NBA_PLAYER_MIN_MINUTES)
        ].sort_values("PTS", ascending=False).head(4)
        if squad.empty:
            st.caption("Sin datos de jugadores.")
            continue
        factor = 1.0
        if stats:
            scored = pd.concat(
                [
                    games.loc[games["HomeTeam"] == team, "HomeScore"],
                    games.loc[games["AwayTeam"] == team, "AwayScore"],
                ]
            ).mean()
            if scored > 0:
                factor = float(np.clip(stats["points"][index] / scored, 0.9, 1.1))
        for _, player in squad.iterrows():
            name = player["Player"]
            urls = nba_photo_urls(team, name)
            options = [{**p, "photo_urls": urls} for p in nba_player_picks(match, player, factor)]
            refresh_slip(options)
            best = []
            for market in NBA_PROPS:
                overs = [p for p in options if p["market"] == market and p["bounds"][1] == np.inf]
                if not overs:
                    continue
                strong = [p for p in overs if p["prob_model"] >= threshold]
                best.append(
                    max(strong, key=lambda p: p["bounds"][0]) if strong
                    else max(overs, key=lambda p: p["prob_model"])
                )
            if best:
                averages = (
                    f"{player['PTS']:.1f} pts · {player['TRB']:.1f} reb · "
                    f"{player['AST']:.1f} ast"
                )
                quick_player(urls, name, averages, best, threshold)
# ===== Iconos discretos y nombres completos (solo cambia lo visible) =====
_EMOJIS = re.compile(
    "(?:[⚽🏀🏈📊🔎🎟📒🎯🏆🥅🤝🚩🟨📏📅🕒🔍⚙📂💾🔄🚪👤💰🔑📝⚡⚠👆])\ufe0f? ?"
)
_SIMBOLOS = {"➕": "+", "✅": "✓", "✔️": "✓", "❌": "✕", "✖️": "✕", "🗑️": "−"}


# Abreviaturas de football-data.co.uk. Solo cambian lo que se ve; las claves
# y logos siguen con el nombre original. Aplicarlas dos veces no duplica nada.
_NOMBRES = [
    (re.compile(patron), nombre) for patron, nombre in (
        (r"\bEspanol\b", "Espanyol"),
        (r"\bAth Madrid\b", "Atlético de Madrid"),
        (r"\bAth Bilbao\b", "Athletic Club"),
        (r"(?<!Real )\bSociedad\b", "Real Sociedad"),
        (r"(?<!Real )\bBetis\b", "Real Betis"),
        (r"\bCelta\b(?! de Vigo)", "Celta de Vigo"),
        (r"(?<!Rayo )\bVallecano\b", "Rayo Vallecano"),
        (r"\bParis SG\b", "Paris Saint-Germain"),
        (r"\bM(?:'|&#x27;)gladbach\b", "B. Mönchengladbach"),
        (r"\bEin Frankfurt\b", "Eintracht Frankfurt"),
        (r"\bFC Koln\b", "FC Köln"),
        (r"\bSp Lisbon\b", "Sporting CP"),
        (r"\bSp Braga\b", "SC Braga"),
    )
]


def _limpiar(texto):
    if not isinstance(texto, str):
        return texto
    for emoji, simbolo in _SIMBOLOS.items():
        texto = texto.replace(emoji, simbolo)
    texto = _EMOJIS.sub("", texto)
    for corto in ("Nott'm Forest", "Nott&#x27;m Forest"):
        texto = texto.replace(corto, "Nottingham Forest")
    for patron, nombre in _NOMBRES:
        texto = patron.sub(nombre, texto)
    return "Premier League" if texto == "Premier" else texto


class _Iconos:
    def __init__(self, real):
        self._obj = real

    def __enter__(self):
        return self._obj.__enter__()

    def __exit__(self, *args):
        return self._obj.__exit__(*args)

    def __getattr__(self, name):
        attr = getattr(self._obj, name)
        if name == "columns":
            return lambda *a, **k: [_Iconos(c) for c in attr(*a, **k)]
        if name == "tabs":
            return lambda labels, *a, **k: attr([_limpiar(t) for t in labels], *a, **k)
        if name in ("selectbox", "segmented_control", "pills"):
            def elegir(*a, **k):
                formato = k.get("format_func") or str
                k["format_func"] = lambda v: _limpiar(formato(v))
                return attr(*a, **k)
            return elegir
        if name == "plotly_chart":
            def grafica(figura, *a, **k):
                if figura.layout.title.text:
                    figura.layout.title.text = _limpiar(figura.layout.title.text)
                figura.update_yaxes(labelalias={
                    str(v): _limpiar(str(v))
                    for trace in figura.data
                    for v in (trace.y if trace.y is not None else ())
                    if isinstance(v, str)
                })
                return attr(figura, *a, **k)
            return grafica
        if name in (
            "button", "form_submit_button", "download_button", "file_uploader",
            "popover", "expander", "markdown", "caption", "subheader", "info",
            "warning", "error", "success", "toast", "metric",
        ):
            return lambda *a, **k: attr(*[_limpiar(x) for x in a], **k)
        return attr


def _instalar_iconos():
    global st
    capa, base = None, st
    # Se coloca debajo de semáforo y cuotas, que así siguen viendo los textos originales
    while type(base).__name__ in ("_StCuotas", "_StSemaforo"):
        capa = base
        base = capa.__dict__.get("_st", capa.__dict__.get("_real"))
    if capa is None:
        st = _Iconos(base)
    else:
        capa.__dict__["_st" if "_st" in capa.__dict__ else "_real"] = _Iconos(base)


_instalar_iconos()
if "APP_VERSION" in globals():
    st.markdown(
        '<style>.block-container::before{content:"Cazador de Cuota · v'
        + APP_VERSION + '"!important}</style>',
        unsafe_allow_html=True,
    )


# ===== Tema, estado activo, consultor rápido y versión =====
APP_VERSION = "0.5.0"
_VERDE, _AMBAR, _ROJO = "#16A34A", "#D97706", "#DC2626"
_OSCURO = "color-scheme:dark;--bg:#0E1116;--card:#171A21;--line:#2A2F3A;--text:#F3F4F6;--muted:#9CA3AF"
_CLARO = "color-scheme:light;--bg:#F7F7F5;--card:#FFFFFF;--line:#D1D5DB;--text:#111827;--muted:#4B5563"
# § se vuelve !important solo si aún existe el CSS azul anterior, para poder vencerlo
_CSS_TEMA = """<style>
VARIABLES
html body .stApp,html body [data-testid="stHeader"]{background:var(--bg)§;color:var(--text)§}
html body .stApp :is(h1,h2,h3,p,li,label,summary,small,b,[data-testid="stMetricValue"]){color:var(--text)§}
html body .stApp [data-testid="stCaptionContainer"] p,html body .stApp :is(.mk,.vs),
html body .stApp :is(.hero,.log-summary,.ticket .line) :is(small,span){color:var(--muted)§}
html body .stApp :is([class*="st-key-card_"],[data-testid="stExpander"] details,[data-testid="stMetric"],
  [data-testid="stPlotlyChart"],[data-testid="stFileUploaderDropzone"],.hero,.log-summary div,.ticket){
  background:var(--card)§;border-color:var(--line)§}
html body .stApp .ticket{border-left-color:var(--tone)§}
html body .stApp .ticket :is(.state,.net b){color:var(--tone)§}
html body :is([data-testid="stPopoverBody"],div[role="dialog"],[data-baseweb="popover"] ul,li[role="option"]){
  background:var(--card)§;color:var(--text)§;border-color:var(--line)§}
html body :is([data-testid="stPopoverBody"],div[role="dialog"]) :is(p,h2,label,small){color:var(--text)§}
html body :is([data-baseweb="select"]>div,[data-baseweb="input"],[data-baseweb="base-input"],input,
  .stNumberInput button){background:var(--bg)§;color:var(--text)§;border-color:var(--line)§}
html body [data-baseweb="select"] :is(div,span,svg){color:var(--text)§}
html body .stApp button:not([role="tab"]),
html body :is([data-testid="stPopoverBody"],div[role="dialog"]) button{
  background:var(--card)§;color:var(--text)§;border-color:var(--line)§}
html body .stApp button:is([data-testid$="Active"],[kind$="Active"],[aria-checked="true"],
  [aria-pressed="true"],[data-testid^="stBaseButton-primary"]),
html body div[role="dialog"] button[data-testid^="stBaseButton-primary"]{
  background:#15803D§;border-color:#16A34A§;color:#fff§}
html body .stApp button:is([data-testid$="Active"],[kind$="Active"],[aria-checked="true"],
  [aria-pressed="true"],[data-testid^="stBaseButton-primary"]) :is(p,span,b),
html body div[role="dialog"] button[data-testid^="stBaseButton-primary"] p{color:#fff§}
html body .stApp [data-baseweb="tab"][aria-selected="true"] p{color:var(--text)§}
html body .stApp :is([data-baseweb="tab-highlight"],[data-testid="stSlider"] [role="slider"],
  [data-testid="stProgress"] [role="progressbar"]>div>div>div){background:#16A34A§}
html body .stApp .badge{background:var(--card)§;color:var(--text)§;border:1px solid var(--line)§}
html body .stApp .js-plotly-plot text{fill:var(--text)§}
html body .stApp .js-plotly-plot .main-svg{background:transparent§}
html body .stApp .js-plotly-plot .bg{fill:transparent§}
html body .js-plotly-plot path[style*="rgb(46, 160, 67)"]{fill:#16A34A§}
html body .js-plotly-plot path[style*="rgb(158, 106, 3)"]{fill:#D97706§}
html body .block-container::before{content:"Cazador de Cuota · vNUM"!important;color:var(--text)§}
html body .block-container::after{content:"vNUM"!important}
</style>"""


def _aplicar_tema():
    opciones = ["Dispositivo", "Oscuro", "Claro"]
    guardado = st.query_params.get("tema", "Dispositivo")
    tema = st.segmented_control(
        "Tema", opciones, key="tema",
        default=guardado if guardado in opciones else "Dispositivo",
    ) or "Dispositivo"
    st.query_params["tema"] = tema
    if tema == "Dispositivo":
        variables = (
            ":root{" + _OSCURO + "}"
            "@media (prefers-color-scheme: light){:root{" + _CLARO + "}}"
        )
    else:
        variables = ":root{" + (_OSCURO if tema == "Oscuro" else _CLARO) + "}"
    css = _CSS_TEMA.replace("VARIABLES", variables).replace("NUM", APP_VERSION)
    css = css.replace("§", "!important" if "DRAFTEA_CSS" in globals() else "")
    st.markdown(css, unsafe_allow_html=True)


def _cuota_de(pick: dict, prefix: str = ""):
    clave = f"odds_{prefix}_{pick['key']}"
    cuotas = st.session_state.get("cuotas", {})
    cuota = cuotas.get(clave) or st.session_state.get(clave)
    if cuota:
        return cuota
    return next(
        (v for k, v in cuotas.items()
         if k.startswith("odds_") and k.endswith("_" + pick["key"])),
        None,
    )


def _color_ev(ev: float) -> str:
    return _VERDE if ev >= 0.03 else _AMBAR if ev >= 0 else _ROJO


def _consultor(pick: dict, prefix: str = ""):
    cuota = _cuota_de(pick, prefix)
    prob = pick["prob_model"]
    riesgo = {"high": "bajo", "mid": "medio", "low": "alto"}[prob_level(prob)]
    if not cuota:
        juicio = f"Falta la cuota: solo conviene si pagan @{pick['min_odds']:.2f} o más."
    else:
        ev = prob * cuota - 1
        if ev >= 0.03:
            juicio = f"🟢 Buena: EV {ev:+.1%}, pagan por encima de lo que pide el modelo."
        elif ev >= 0:
            juicio = f"🟡 Marginal: EV {ev:+.1%}, un pequeño error del modelo borra la ventaja."
        else:
            juicio = f"🔴 Mala: EV {ev:+.1%}, pagan menos de la cuota mínima."
    extra = " Confirma que el jugador sea titular." if pick["kind"] == "player" else ""
    st.markdown(
        f"**Consultor:** prob. {prob:.0%} · mínima rentable @{pick['min_odds']:.2f}  \n"
        f"{juicio}  \n"
        f"Riesgo {riesgo}: según el modelo falla {1 - prob:.0%} de las veces.{extra}"
    )


_card_sin_consultor = market_card


def market_card(pick, prefix, threshold, bankroll, show_match=False):
    _card_sin_consultor(pick, prefix, threshold, bankroll, show_match)
    cuota = _cuota_de(pick, prefix)
    if cuota:
        clase = re.sub(r"[^a-zA-Z0-9_-]", "-", f"card_{prefix}_{pick['key']}".strip())
        color = _color_ev(pick["prob_model"] * cuota - 1)
        st.markdown(
            f"<style>html body .stApp .st-key-{clase}"
            f"{{border-left:6px solid {color}!important}}</style>",
            unsafe_allow_html=True,
        )
    if pick["key"] in st.session_state.get("slip", {}):
        _consultor(pick, prefix)


_card_completa = market_card


def market_card(pick, prefix, threshold, bankroll, show_match=False):
    with st.container(key=f"mc_{prefix}_{pick['key']}"):
        _card_completa(pick, prefix, threshold, bankroll, show_match)


_ticket_sin_semaforo = ticket_html


def ticket_html(row):
    color = {"Ganada": _VERDE, "Perdida": _ROJO, "Nula": "#6B7280"}.get(
        row["Resultado"], _color_ev(row["EV"])
    )
    return _ticket_sin_semaforo(row).replace(
        '<div class="ticket ', f'<div style="--tone:{color}" class="ticket ', 1
    )


if "quick_player" in globals():
    _quick_sin_consultor = quick_player

    def quick_player(urls, name, stats, picks, threshold):
        _quick_sin_consultor(urls, name, stats, picks, threshold)
        for pick in picks:
            if pick["key"] in st.session_state.get("slip", {}):
                _consultor(pick)


# ===== v0.5.1: modo oscuro fijo y contraste =====
APP_VERSION = "0.5.1"
st.query_params.pop("tema", None)
_CSS_CONTRASTE = """<style>
html body .stApp [data-testid="stWidgetLabel"] :is(p,span),
html body .stApp [data-testid="stRadio"] label :is(p,div){color:#F3F4F6!important}
html body .stApp button,html body div[role="dialog"] button{
  background:#171A21!important;color:#F3F4F6!important;border-color:#4B5563!important}
html body .stApp button :is(p,span,div,b,svg),
html body div[role="dialog"] button :is(p,span,div,b,svg){
  color:inherit!important;-webkit-text-fill-color:currentColor!important}
html body .stApp button:is([data-testid$="Active"],[kind$="Active"],[aria-checked="true"],
  [aria-pressed="true"],[data-selected="true"],[data-testid^="stBaseButton-primary"]),
html body .stApp [role="radiogroup"] [data-selected="true"],
html body div[role="dialog"] button[data-testid^="stBaseButton-primary"]{
  background:#15803D!important;color:#FFFFFF!important;border-color:#22C55E!important}
html body .stApp [role="radiogroup"] [data-selected="true"] :is(p,span,div){color:#FFFFFF!important}
html body .stApp [role="tab"]{background:transparent!important;border:0!important}
html body .stApp [role="tab"] :is(p,span,div){color:#CBD5E1!important}
html body .stApp [role="tab"][aria-selected="true"]{background:#15803D!important;
  border-radius:8px 8px 0 0;padding-left:.5rem;padding-right:.5rem}
html body .stApp [role="tab"][aria-selected="true"] :is(p,span,div){color:#FFFFFF!important}
html body .stApp :is([data-testid="stAlert"],[data-testid="stAlertContainer"]){
  background:#1C1F26!important;border-radius:8px}
html body .stApp :is([data-testid="stAlert"],[data-testid="stAlertContainer"]) :is(div,p,span,li,svg){
  color:#F3F4F6!important}
html body [data-testid="stToast"]{background:#1C1F26!important}
html body [data-testid="stToast"] :is(div,p,span){color:#F3F4F6!important}
html body .stApp input::placeholder{color:#9CA3AF!important}
html body .stApp [data-testid="stExpander"] summary{background:#171A21!important;color:#F3F4F6!important}
html body .stApp :is([data-testid="stTextInputRootElement"],[data-testid="stTextInputRootElement"] *){
  background-color:#0E1116!important;color:#F3F4F6!important}
html body .stApp [data-testid="stCaptionContainer"]{opacity:1!important}
</style>"""
st.markdown(
    _CSS_TEMA.replace("VARIABLES", ":root{" + _OSCURO + "}")
    .replace("NUM", APP_VERSION)
    .replace("§", "!important"),
    unsafe_allow_html=True,
)
st.markdown(_CSS_CONTRASTE, unsafe_allow_html=True)


# ===== v0.5.8: EdgeDesk, radio limpio, guía y espaciado =====
APP_VERSION = "0.5.32"
st.set_page_config(page_title="KwickSlip")


def render_auth():
    with st.container(border=True, key="card_auth"):
        st.markdown(f'<div class="ed-title">{logo_html()}</div>', unsafe_allow_html=True)
        login_tab, signup_tab = st.tabs(["🔑 Iniciar Sesión", "📝 Crear Perfil"])
        with login_tab:
            auth_form("login", "Entrar", log_in)
        with signup_tab:
            auth_form("signup", "Crear Perfil", create_profile)


st.markdown(
    """<style>
html body .stApp [data-testid="stRadio"] [role="radiogroup"] [data-selected="true"]{
  background:transparent!important;border:0!important;box-shadow:none!important}
html body .block-container::before{content:none!important;display:none!important}
/* Encabezado y barra pegada */
.ed-title{font-size:2rem;font-weight:800;line-height:1.1;text-align:left}
.ed-title .ed-ver{font-size:.7rem;font-weight:600;color:#9CA3AF;border:1px solid #2A2F3A;
  border-radius:99px;padding:.1rem .45rem;vertical-align:middle}
html body .stApp [data-testid="stVerticalBlock"]>:is(.st-key-barra,:has(>.st-key-barra)){
  position:sticky;top:3.75rem;z-index:990;background:#0E1116}
html body .stApp .st-key-barra{gap:.35rem;padding:.35rem 0;border-bottom:1px solid #2A2F3A}
html body .stApp .st-key-barra button{min-height:2.1rem!important}
html body .stApp .st-key-row_sport [data-testid="stColumn"]:last-child{flex:1.7 1 0!important}
/* Los bloques que solo traen estilos no deben ocupar espacio */
html body [data-testid="stElementContainer"]:has([data-testid="stMarkdownContainer"]>style:only-child){
  display:none}
html body .stApp a.ed-up{position:fixed;right:1rem;
  bottom:calc(5rem + env(safe-area-inset-bottom,0px));z-index:999;width:2.9rem;height:2.9rem;
  display:flex;align-items:center;justify-content:center;border-radius:50%;
  background:#15803D;border:1px solid #22C55E;color:#fff!important;font-size:1.35rem;
  font-weight:800;text-decoration:none!important;box-shadow:0 4px 14px rgba(0,0,0,.45);
  opacity:0;pointer-events:none;visibility:hidden;
  transition:opacity .25s ease,visibility .25s ease}
html.ed-visible body .stApp a.ed-up{opacity:1;pointer-events:auto;visibility:visible}
html body .stApp .ed-title img.ks-logo{height:32px;width:auto;max-width:80%;
  border-radius:8px;mix-blend-mode:screen;vertical-align:middle;color:#fff;font-size:1.6rem}
html body .stApp .st-key-card_auth{margin-top:1rem}
html body .stApp .st-key-card_auth{padding-top:1.25rem}
html body .stApp .st-key-card_auth .ed-title{margin:4px 0 14px 2px}
.ks-text{font-size:1.9rem;font-weight:800;vertical-align:middle}
.sf-day{font-size:.8rem;font-weight:700;text-transform:uppercase;color:#9CA3AF;
  border-bottom:1px solid #2A2F3A;padding:.5rem 0 .25rem}
html body .block-container::after{content:"v__V__"!important;order:1000;
  display:block!important;text-align:center;margin-top:2.5rem!important}
html body .block-container{padding-bottom:calc(4rem + env(safe-area-inset-bottom,0px))!important}
/* Encabezado de liga en el calendario global */
html body .stApp [class*="st-key-lghead_"]{border-bottom:1px solid #2A2F3A;padding:.5rem 0 .25rem}
html body .stApp [class*="st-key-lghead_"] p{font-size:.85rem;margin:0}
html body .stApp [class*="st-key-lghead_"] img{height:1.5rem!important;width:1.5rem!important;
  object-fit:contain;margin-right:.45rem;vertical-align:middle;background:transparent!important;
  filter:drop-shadow(0 0 1px rgba(255,255,255,.85))}
/* Calendario compacto */
html body .stApp [class*="st-key-sflist_"]{gap:0!important}
html body .stApp [class*="st-key-row_sf_"]{border-bottom:1px solid #2A2F3A;padding:.15rem 0}
html body .stApp [class*="st-key-row_sf_"] [data-testid="stColumn"]:first-child{
  flex:0 0 3rem!important;width:3rem!important}
.sf-lg{display:inline-block;font-size:.58rem;line-height:1.2;padding:0 .2rem;border:1px solid #2A2F3A;border-radius:4px;color:#9CA3AF}
.sf-time{font-size:.78rem;color:#9CA3AF;text-align:center;border-right:1px solid #2A2F3A;
  padding:.45rem .3rem .45rem 0}
html body .stApp [class*="st-key-match_"] button[data-testid^="stBaseButton"]{
  min-height:0!important;box-shadow:none!important;border:0!important;border-radius:8px!important;
  border-left:3px solid transparent!important;background:transparent!important;
  color:#F3F4F6!important;padding:.3rem .5rem!important;justify-content:flex-start!important}
html body .stApp [class*="st-key-match_"] button[data-testid^="stBaseButton-primary"]{
  border-left-color:#16A34A!important;background:rgba(22,163,74,.16)!important}
html body .stApp [class*="st-key-match_"] button *{
  text-align:left!important;justify-content:flex-start!important}
html body .stApp [class*="st-key-match_"] button p{font-size:.85rem;line-height:1.7;margin:0}
html body .stApp [class*="st-key-match_"] button img{
  height:1.05rem!important;width:1.05rem;object-fit:contain;margin-right:.35rem}
/* Semáforo de probabilidad */
html body .stApp .badge.high{background:#12361F!important;color:#4ADE80!important;
  border-color:#16A34A!important}
html body .stApp .badge.mid{background:#3A2A0C!important;color:#FBBF24!important;
  border-color:#D97706!important}
html body .stApp .badge.low{background:#3B1414!important;color:#F87171!important;
  border-color:#DC2626!important}
html body .stApp em.pt{font-style:normal;font-weight:700}
html body .stApp em.pt.high,html body .stApp .st-key-prob_high [data-testid="stMetricValue"] *{
  color:#4ADE80!important}
html body .stApp em.pt.mid,html body .stApp .st-key-prob_mid [data-testid="stMetricValue"] *{
  color:#FBBF24!important}
html body .stApp em.pt.low,html body .stApp .st-key-prob_low [data-testid="stMetricValue"] *{
  color:#F87171!important}
.prob{margin:.55rem 0 .35rem;font-size:.85rem}
.prob .track{height:6px;border-radius:99px;background:#2A2F3A;overflow:hidden;margin-top:.25rem}
.prob .track div{height:100%}
/* Selecciones en 2 columnas compactas */
html body :is(.stApp,[role="dialog"]) [data-testid="stVerticalBlock"]:has(>[class*="st-key-mc_"],>div>[class*="st-key-mc_"]){
  display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px!important;
  align-items:start}
html body :is(.stApp,[role="dialog"]) [data-testid="stVerticalBlock"]:has(>[class*="st-key-mc_"],>div>[class*="st-key-mc_"])>*{
  grid-column:1/-1;min-width:0;width:100%!important}
html body :is(.stApp,[role="dialog"]) [data-testid="stVerticalBlock"]>:is([class*="st-key-mc_"],:has(>[class*="st-key-mc_"])){
  grid-column:auto!important}
@media (max-width:359px){
  html body :is(.stApp,[role="dialog"]) [data-testid="stVerticalBlock"]:has(>[class*="st-key-mc_"],>div>[class*="st-key-mc_"]){
    grid-template-columns:minmax(0,1fr)}}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"]{gap:.25rem!important;min-width:0;overflow-wrap:anywhere}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] [class*="st-key-card_"]{padding:.5rem!important;
  gap:.3rem!important}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] p{font-size:.75rem;line-height:1.35;margin-bottom:0}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] .mk{font-size:.68rem;line-height:1.25}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] .pk{font-size:.9rem;line-height:1.25;margin:.1rem 0}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] .badge{font-size:.65rem;padding:.05rem .35rem}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] .prob{margin:0;font-size:.7rem}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] .prob .track{height:3px;margin-top:.1rem}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] img:not(.ks-avatar){width:2.2rem!important;height:2.2rem!important;
  object-fit:cover}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] [data-testid="stHorizontalBlock"]{gap:.25rem}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] button{min-height:1.9rem!important;min-width:0;
  padding:.15rem .2rem!important}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] button p{font-size:.72rem;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] [data-testid="stPopover"] button [data-testid="stIconMaterial"]{
  display:none}
html body :is(.stApp,[role="dialog"]) [class*="st-key-mc_"] [data-testid="stMarkdownContainer"]{
  margin-bottom:0!important}
html body :is(.stApp,[role="dialog"]) .est{font-size:.68rem;line-height:1.3;color:#9CA3AF}
/* El modal se monta fuera de .stApp: se le aplica aquí el tema oscuro */
html body [role="dialog"]{background:#0E1117!important;color:#F3F4F6!important}
html body [role="dialog"] :is(h2,p,label,.pk,.team,[role="tab"] p){color:#F3F4F6!important}
html body [role="dialog"] :is(.mk,.est,small,[data-testid="stCaptionContainer"] p){
  color:#9CA3AF!important}
html body [role="dialog"] button:not([kind="primary"]):not([role="tab"]){
  background-color:#171A21;border-color:#30363d;color:#F3F4F6}
html body [role="dialog"] .prob{color:#F3F4F6!important}
html body [role="dialog"] .pt.high{color:#4ade80!important}
html body [role="dialog"] .pt.mid{color:#fbbf24!important}
html body [role="dialog"] .pt.low{color:#f87171!important}
html body [role="dialog"] [data-testid^="stAlert"]{background:#171A21!important;border-radius:8px}
html body [role="dialog"] [data-testid^="stAlert"] :is(p,div){color:#F3F4F6!important}
/* Boleto flotante: Quitar a la derecha */
html body .stApp [class*="st-key-row_leg_"] [data-testid="stColumn"]:last-child{
  flex:0 0 auto!important;width:auto!important;margin-left:auto}
html body .stApp [class*="st-key-row_leg_"] button{white-space:nowrap;min-height:2rem!important}
/* La guía se crea aquí, pero se muestra al final de la página */
html body .block-container [data-testid="stVerticalBlock"]>:is(.st-key-guia,:has(>.st-key-guia)){
  order:999;margin-top:1.5rem}
</style>""".replace("__V__", APP_VERSION),
    unsafe_allow_html=True,
)
with st.container(key="guia"):
    with seccion("Guía rápida"):
        st.markdown(
            "1. Elige deporte y toca un partido.\n"
            "2. Escribe la cuota y revisa el semáforo de EV: 🟢 buena, 🟡 marginal, 🔴 mala.\n"
            "3. Agrega selecciones y arma tu parlay en **Parlay**.\n"
            "4. Registra la apuesta y marca su resultado en **Bitácora**."
        )


auto_purge()
if not touch_activity():
    reset_session()

if st.session_state.get("current_user") is None:
    render_auth()
    boton_arriba()
    st.stop()

st.session_state.setdefault("bitacora", empty_log())
st.session_state.setdefault("log_version", 0)
st.session_state.setdefault("synced", False)
st.session_state.setdefault("dirty", set())
st.session_state.setdefault("removed", set())
st.session_state.setdefault("slip", {})
st.session_state.setdefault("selected", {})
sport, bankroll, threshold = render_user_bar()
load_bitacora()

data, source = None, ""
try:
    if sport == NBA:
        data, source = load_nba_history(datetime.now(MEXICO_TZ).date())
    elif sport == NFL:
        data = load_nfl_history()
    else:
        data = load_data(season_code(date.today()), liga())
except (requests.RequestException, pd.errors.ParserError, ImportError, KeyError,
        IndexError, ValueError) as error:
    st.error(f"No se pudieron cargar los resultados: {error}")

if data is not None and data.empty:
    st.warning("La temporada actual aún no tiene partidos.")
    data = None


# ===== Modo global "Todas": solo partidos de hoy =====
# Para sumar una liga: añádela a LIGAS y registra aquí sus fuentes.
US_SOURCES = {
    NBA: {
        "teams": NBA_CODES, "calendar": nba_calendar,
        "history": lambda: load_nba_history(datetime.now(MEXICO_TZ).date())[0],
        "stats": nba_stats, "picks": nba_team_picks,
    },
    NFL: {
        "teams": NFL_TEAMS, "calendar": nfl_calendar,
        "history": load_nfl_history,
        "stats": nfl_stats, "picks": nfl_team_picks,
    },
}
DATA_ERRORS = (requests.RequestException, pd.errors.ParserError, ImportError, KeyError,
               IndexError, ValueError)


def pending_today(kickoff) -> bool:
    return bool(kickoff) and is_today(kickoff) and kickoff > datetime.now(timezone.utc)


def soccer_today() -> list:
    games = []
    for div in ligas_de("Fútbol"):
        for _, row in upcoming_fixtures(div).iterrows():
            kickoff = fixture_kickoff(row)
            if not pending_today(kickoff):
                continue
            referee = "" if pd.isna(row["Referee"]) else str(row["Referee"]).strip()
            games.append((row["HomeTeam"], row["AwayTeam"], referee, kickoff, div))
    return sorted(games, key=lambda g: g[3])


def us_today(group: str) -> tuple:
    games, errors = [], []
    for code, name in ligas_de(group).items():
        if code not in US_SOURCES:
            continue
        found, failed = US_SOURCES[code]["calendar"]()
        games += [(*g[:4], code) for g in found if pending_today(g[3])]
        errors += [f"{name}: {message}" for message in failed]
    return sorted(games, key=lambda g: g[3]), errors


def global_soccer_picks(threshold: float) -> tuple:
    rows, failed = [], []
    for div, name in ligas_de("Fútbol").items():
        fixtures = upcoming_fixtures(div)
        if not any(pending_today(fixture_kickoff(row)) for _, row in fixtures.iterrows()):
            continue
        try:
            history = load_data(season_code(date.today()), div)
            if history.empty:
                continue
            with en_liga(div):
                found = scan(history, threshold, None, today_only=True)
        except DATA_ERRORS:
            failed.append(name)
            continue
        rows += [{**p, "league": name} for p in found]
    return by_probability(rows), failed


def global_us_picks(group: str, games: list, threshold: float) -> tuple:
    rows, failed = [], []
    for code, name in ligas_de(group).items():
        own = [g[:4] for g in games if g[4] == code]
        if not own:
            continue
        try:
            history = US_SOURCES[code]["history"]()
            if history is None or history.empty:
                failed.append(name)
                continue
            found = us_scan(code, history, own, threshold)
        except DATA_ERRORS:
            failed.append(name)
            continue
        rows += [{**p, "league": name} for p in found]
    return by_probability(rows), failed


def render_global_scanner(group: str, games: list, threshold: float, bankroll: float):
    if group == "Fútbol":
        results, failed = global_soccer_picks(threshold)
        prefix = "scan"
    else:
        results, failed = global_us_picks(group, games, threshold)
        prefix = "usscan"
    if failed:
        st.caption("Sin resultados disponibles para: " + ", ".join(failed))
    if not results:
        st.info("No hay mercados de partidos de hoy sobre la probabilidad mínima.")
        return
    results = results[:SCAN_LIMIT]
    refresh_slip(results)
    st.caption(f"Hoy, todas las ligas · Top {len(results)} por probabilidad.")
    for pick in results:
        market_card(pick, prefix, threshold, bankroll, show_match=True)


group = st.session_state["sport_group"]
is_global = st.session_state["global"]
teams, errors = [], []
if is_global and sport == SOCCER:
    if data is not None:
        teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    games = soccer_today()
    render_calendar(sport, games, teams, manual=False)
elif is_global:
    teams = sorted(US_SOURCES[sport]["teams"])
    games, errors = us_today(group)
    render_calendar(sport, games, teams, manual=False)
    if errors:
        st.caption("ESPN no respondió · " + errors[0][:160])
elif sport == NBA:
    teams = sorted(NBA_CODES)
    games, errors = nba_calendar()
    render_calendar(sport, games, teams)
    if errors:
        st.caption("ESPN no respondió · " + errors[0][:160])
    if source == "ESPN":
        st.caption("Resultados NBA desde ESPN (Basketball-Reference no disponible).")
elif sport == NFL:
    teams = sorted(NFL_TEAMS)
    games, errors = nfl_calendar()
    render_calendar(sport, games, teams)
    if errors:
        st.caption("ESPN no respondió · " + errors[0][:160])
elif data is not None:
    teams = sorted(set(data["HomeTeam"]) | set(data["AwayTeam"]))
    render_calendar(sport, pl_calendar(data), teams)

# ===== Escáner para Premier, NBA y NFL =====
def us_scan(sport: str, data: pd.DataFrame, games: list, threshold: float) -> list:
    stats_of, picks_of = US_SOURCES[sport]["stats"], US_SOURCES[sport]["picks"]
    now = datetime.now(timezone.utc)
    best = {}
    for home, away, _, kickoff in games:
        if kickoff and kickoff <= now:
            continue
        stats = stats_of(data, home, away)
        if stats is None:
            continue
        match = {
            "home": home, "away": away, "match": f"{home} vs {away}",
            "referee": "", "kickoff": kickoff,
        }
        for pick in picks_of(match, stats):
            if threshold <= pick["prob_model"] <= SCAN_MAX_PROB:
                side = re.sub(r"[+-]?\d+(\.\d+)?$", "", pick["pick"]).strip()
                # picks_of ya viene ordenado: se queda la línea más probable de cada lado
                best.setdefault((match["match"], pick["market"], side), pick)
    return by_probability(list(best.values()))


def render_us_scanner(sport: str, data: pd.DataFrame, games: list, threshold: float,
                      bankroll: float):
    chosen = st.session_state["selected"].get(sport)
    scope = st.radio(
        "Alcance", ["Toda la jornada", TODAY, "Partido seleccionado"],
        horizontal=True, key=f"us_scope_{sport}",
    )
    if scope == "Partido seleccionado":
        if chosen is None:
            st.info("👆 Toca un partido del calendario.")
            return
        games = [(chosen["home_team"], chosen["away_team"], "", chosen["kickoff"])]
    if scope == TODAY:
        now = datetime.now(timezone.utc)
        games = [g for g in games if is_today(g[3]) and g[3] > now]
        if not games:
            st.caption("No hay partidos por jugar hoy.")
            return
    state = f"us_scan_{sport}"
    signature = (scope, threshold, tuple((g[0], g[1]) for g in games))
    if st.button("🔎 Escanear", key=f"us_go_{sport}", type="primary", width="stretch"):
        st.session_state[state] = (signature, us_scan(sport, data, games, threshold))
    saved = st.session_state.get(state)
    if saved is None or saved[0] != signature:
        return
    now = datetime.now(timezone.utc)
    results = [p for p in saved[1] if not p["kickoff"] or p["kickoff"] > now][:SCAN_LIMIT]
    if not results:
        st.info("Sin mercados sobre la probabilidad mínima o faltan juegos en la muestra.")
        return
    refresh_slip(results)
    st.caption("Ordenado por probabilidad. Escribe la cuota en 💰 para ver el EV.")
    for pick in results:
        market_card(pick, "usscan", threshold, bankroll, show_match=True)


# ===== Revisión de perfiles (solo OWNER_USER, solo lectura) =====
REVIEW_TAB = "👥 Revisión de perfiles"
RESULTS_FILTER = ["Pendiente", "Ganada", "Perdida", "Nula"]


@st.cache_data(ttl=60, show_spinner=False)
def review_profiles() -> list:
    users = read_users()[0]
    valid = (user for user in users if re.fullmatch(r"[a-z0-9]{1,20}", user))
    # Los demás perfiles en orden alfabético y el dueño al final.
    return sorted(valid, key=lambda user: (user == OWNER_USER, user))


@st.cache_data(ttl=60, show_spinner=False)
def review_log(user: str) -> pd.DataFrame:
    if not re.fullmatch(r"[a-z0-9]{1,20}", user):
        raise ValueError("Perfil no válido")
    raw, _ = read_github_file(log_path(user))
    # bitacora.csv es solo del dueño: nunca se usa como respaldo de otro perfil.
    if raw is None and user == OWNER_USER:
        raw, _ = read_github_file(LEGACY_LOG)
    return empty_log() if raw is None else parse_log(raw)


def review_summary(log: pd.DataFrame) -> str:
    won = log["Resultado"] == "Ganada"
    lost = log["Resultado"] == "Perdida"
    settled = int(won.sum() + lost.sum())
    staked = log.loc[won | lost, "Stake"].sum()
    balance = float(net_profit(log).sum())
    hits = f"{int(won.sum())}/{settled} ({won.sum() / settled:.0%})" if settled else "—"
    cells = "".join(
        f"<div><small>{label}</small><b>{value}</b></div>"
        for label, value in (
            ("Picks", len(log)),
            ("Aciertos", hits),
            ("ROI", f"{balance / staked:+.1%}" if staked else "—"),
            ("Ganancia Neta", money(balance, signed=True)),
        )
    )
    return (
        '<div class="log-summary" style="grid-template-columns:repeat(2,minmax(0,1fr))">'
        f"{cells}</div>"
    )


def review_table(log: pd.DataFrame, ascending: bool) -> str:
    cell = "padding:.4rem .25rem;border-bottom:1px solid #2A2F3A;vertical-align:top"
    # Dentro del mismo día manda el orden de registro del archivo.
    base = log if ascending else log.iloc[::-1]
    ordered = base.sort_values("Fecha", ascending=ascending, kind="stable")
    rows = []
    for _, row in ordered.iterrows():
        match = f"{row['Local']} vs {row['Visita']}" if row["Visita"] else row["Local"]
        rows.append(
            f'<tr><td style="{cell}"><b>{html.escape(match)}</b><br>'
            f"{html.escape(row['Selección'])}<br>"
            f"<small>{html.escape(row['Fecha'])} · @{row['Cuota']:.2f} · "
            f"{money(row['Stake'])}</small></td>"
            f'<td style="{cell};text-align:right;white-space:nowrap">'
            f"{html.escape(row['Resultado'])}<br>"
            f"<b>{money(row['Ganancia_Neta'], signed=True)}</b></td></tr>"
        )
    return (
        '<table style="width:100%;border-collapse:collapse;font-size:.85rem;'
        'overflow-wrap:anywhere">'
        f'<tr><th style="{cell};text-align:left">Pick</th>'
        f'<th style="{cell};text-align:right">Resultado</th></tr>'
        f'{"".join(rows)}</table>'
    )


def render_purge():
    if st.session_state.get("current_user") != OWNER_USER:
        return
    with st.expander(f"🧹 Limpieza por inactividad (> {INACTIVITY_DAYS} días)"):
        report = last_purge()
        if report:
            when = parse_utc(report["when"]).astimezone(MEXICO_TZ)
            st.caption(f"Última purga: {when:%d/%m/%Y %H:%M} (CST)")
            st.text(f"Usuarios eliminados: {', '.join(report['users']) or 'ninguno'}\n"
                    f"Bitácoras borradas: {report['logs']}")
            for message in report["errors"]:
                st.warning(message)
        if st.button("Ejecutar limpieza ahora", key="purge_preview", width="stretch"):
            try:
                st.session_state["purge_plan"] = cleanup_inactive_profiles(dry_run=True)
            except PURGE_ERRORS as error:
                st.error(github_error(error))
        plan = st.session_state.get("purge_plan")
        if plan is None:
            return
        if not plan["users"]:
            st.info("No hay perfiles inactivos.")
            return
        st.text("Se eliminarán:\n" + "\n".join(plan["users"])
                + "\n\nArchivos:\n" + ("\n".join(plan["files"]) or "ninguno"))
        with st.container(key="row_confirm_purge"):
            left, right = st.columns(2)
            confirm = left.button("Confirmar", key="purge_yes", type="primary", width="stretch")
            cancel = right.button("Cancelar", key="purge_no", width="stretch")
        if confirm:
            run_purge(only=set(plan["users"]))
            review_profiles.clear()
            review_log.clear()
        if confirm or cancel:
            st.session_state.pop("purge_plan", None)
            st.rerun()


def render_review():
    if st.session_state.get("current_user") != OWNER_USER:
        return
    render_purge()
    errors = (requests.RequestException, KeyError, FileNotFoundError, ValueError)
    try:
        profiles = review_profiles()
    except errors as error:
        st.error(github_error(error))
        return
    if not profiles:
        st.info("Todavía no hay otros perfiles.")
        return
    user = st.selectbox("Perfil a revisar", profiles, key="review_user")
    try:
        log = review_log(user)
    except errors as error:
        st.error(github_error(error))
        return
    if log.empty:
        st.info("Este perfil aún no tiene boletos.")
        return
    st.markdown(review_summary(log), unsafe_allow_html=True)
    order = st.selectbox(
        "Orden", ["Más recientes primero", "Más antiguos primero"], key="review_order"
    )
    state = st.selectbox("Estado", ["Todos", *RESULTS_FILTER], key="review_state")
    shown = log if state == "Todos" else log[log["Resultado"] == state]
    if shown.empty:
        st.info(f"No hay boletos con estado {state}.")
        return
    st.caption(f"Mostrando {len(shown)} de {len(log)} boletos.")
    st.markdown(
        review_table(shown, order == "Más antiguos primero"), unsafe_allow_html=True
    )


# ===== Boleto flotante (bottom sheet) =====
def toggle_sheet():
    st.session_state["sheet_open"] = not st.session_state.get("sheet_open", False)


def clear_slip():
    st.session_state["slip"].clear()
    st.session_state["sheet_open"] = False


def open_parlay():
    st.session_state["sheet_open"] = False
    st.session_state["ir_parlay"] = st.session_state.get("ir_parlay", 0) + 1
    st.session_state["salto_parlay"] = True


def sheet_summary(picks: list):
    """(texto de cuota/EV, probabilidad) sin guardar nada."""
    matches, probability, _, _ = joint_slip(picks)
    key = "slip_odds_" + "|".join(sorted(p["key"] for p in picks))
    odds = st.session_state.get("cuotas", {}).get(key) or st.session_state.get(key)
    mark = ""
    if not odds and len(matches) == len(picks):
        legs = [_cuota_de(p, "slip") for p in picks]
        if all(legs):
            odds, mark = float(np.prod(legs)), "≈ "
    if probability <= 0:
        return "Incompatible", 0.0
    if not odds:
        return f"Mín. @{min_odds(probability):.2f}", probability
    return f"{mark}@{odds:.2f} · EV {probability * odds - 1:+.1%}", probability


def render_sheet():
    picks = by_probability(list(st.session_state["slip"].values()))
    if not picks:
        st.session_state["sheet_open"] = False
        return
    opened = st.session_state.get("sheet_open", False)
    price, probability = sheet_summary(picks)
    height = "height:62dvh;overflow-y:auto;" if opened else ""
    arrow = "calc(62dvh + 12px" if opened else "calc(6rem"
    st.markdown(
        "<style>html body .stApp .st-key-sheet{position:fixed;left:0;right:0;margin:0 auto;"
        "width:min(100%,46rem);bottom:env(safe-area-inset-bottom,0px);z-index:998;"
        f"background:#171A21;border-top:3px solid {prob_color(probability)};"
        f"border-radius:14px 14px 0 0;padding:.5rem .75rem 2.6rem;gap:.4rem;{height}"
        "box-shadow:0 -6px 20px rgba(0,0,0,.5)}"
        "html body .stApp .st-key-sheet>*{flex-shrink:0}"
        f"html body .stApp .st-key-sheet_toggle button::before{{content:'';width:.75rem;"
        f"height:.75rem;border-radius:50%;margin-right:.5rem;background:{prob_color(probability)}}}"
        f"html body .stApp a.ed-up.ed-up{{bottom:{arrow} + env(safe-area-inset-bottom,0px))}}"
        "html body .stApp .block-container{padding-bottom:"
        "calc(9rem + env(safe-area-inset-bottom,0px))!important}</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="sheet"):
        count = f"{len(picks)} {'selección' if len(picks) == 1 else 'selecciones'}"
        st.button(
            f"{count} · {price} · {'Ocultar' if opened else 'Ver'}",
            key="sheet_toggle", width="stretch", on_click=toggle_sheet,
        )
        if not opened:
            return
        for p in picks:
            with st.container(key=f"row_leg_{p['key']}"):
                text, action = st.columns([4, 1], vertical_alignment="center")
                text.markdown(
                    f'<div class="prob"><b>{html.escape(p["pick"])}</b> · '
                    f'{html.escape(p["market"])}<br>{html.escape(p["match"])} · '
                    f'<em class="pt {prob_level(p["prob_model"])}">{p["prob_model"]:.0%}</em></div>',
                    unsafe_allow_html=True,
                )
                action.button("✕ Quitar", key=f"sheet_drop_{p['key']}",
                              on_click=toggle_pick, args=(p,))
        with st.container(key="row_sheet"):
            left, right = st.columns(2)
            left.button("Limpiar borrador", key="sheet_clear", width="stretch",
                        on_click=clear_slip)
            right.button("Abrir Parlay", key="sheet_open_parlay", type="primary",
                         width="stretch", on_click=open_parlay)


def close_match():
    st.session_state.pop("match_open", None)


@st.dialog("Partido", width="large", on_dismiss=close_match)
def match_dialog(sport: str, data: pd.DataFrame, teams: list, bankroll: float,
                 threshold: float):
    chosen = st.session_state["selected"].get(sport)
    count = len(st.session_state["slip"])
    if st.button(f"Cerrar · boleto: {count}", key="dlg_close", width="stretch"):
        close_match()
        st.rerun()
    if chosen is None or chosen["home_team"] not in teams or chosen["away_team"] not in teams:
        st.info("Aún no hay resultados de estos equipos.")
    elif sport == NBA:
        render_nba_analysis(data, chosen, bankroll, threshold)
    elif sport == NFL:
        render_nfl_analysis(data, chosen, bankroll, threshold)
    else:
        render_pl_analysis(data, chosen, bankroll, threshold)


names = ["🔎 Escáner", "🎟️ Parlay", "📒 Bitácora"]
if st.session_state["current_user"] == OWNER_USER:
    names.append(REVIEW_TAB)
tabs = dict(zip(names, st.tabs(names)))

if is_global:
    with tabs["🔎 Escáner"]:
        render_global_scanner(group, games, threshold, bankroll)
elif sport != SOCCER and data is not None:
    with tabs["🔎 Escáner"]:
        render_us_scanner(sport, data, games, threshold, bankroll)

elif sport == SOCCER and data is not None:
    with tabs["🔎 Escáner"]:
        render_scanner(data, threshold, bankroll)

with tabs["🎟️ Parlay"]:
    parlay_builder(bankroll)

with tabs["📒 Bitácora"]:
    render_log()

if REVIEW_TAB in tabs:
    with tabs[REVIEW_TAB]:
        render_review()

render_sheet()
boton_arriba()
respaldo_avatares()
if st.session_state.get("match_open"):
    if st.session_state["match_open"] != sport or data is None:
        close_match()
    elif not st.session_state.get("confirm_action"):
        match_dialog(sport, data, teams, bankroll, threshold)
if st.session_state.pop("salto_parlay", False):
    ejecutar_js(_JS_ANALISIS.replace('"Análisis"', '"Parlay"')
                .replace("TURNO", str(st.session_state["ir_parlay"])))
if st.session_state.pop("salto_pendiente", False):
    # El número de turno cambia el contenido para que el script vuelva a ejecutarse
    ejecutar_js(_JS_ANALISIS.replace("TURNO", str(st.session_state["ir_analisis"])))

"""PlayPulse - generation d'une telemetrie de jeu realiste et insertion dans Cassandra.

Exemples :
    python ingest/seed.py --reset                           # 300 joueurs, 21 jours, graine 42
    python ingest/seed.py --players 1000 --days 28 --reset  # volumes plus gros
    python ingest/seed.py --dry-run                         # genere + stats, sans Cassandra

Ce que le script simule (detail dans le README, section "Realisme du seed") :
  1. des joueurs repartis inegalement entre 5 regions (45 % en EU) et 3 plateformes ;
  2. trois segments caches : fidele, occasionnel et decrocheur (20 % par defaut) ;
  3. un rythme journalier en heure LOCALE (creux la nuit, pic 18h-23h) et un
     week-end plus actif ;
  4. des sessions coherentes : login -> 1..N parties -> logout (ou crash) ;
  5. une latence tiree d'une loi normale propre a la region et a la plateforme ;
  6. des decrocheurs dont l'activite baisse jusqu'a s'arreter (churn predictible),
     plus des joueurs que les crashs ou le lag font decrocher ("frustration") :
     au total ~26 % des joueurs arretent avant la fin de la periode (defaut) ;
  7. du bruit pour que ce ne soit pas trivial : fideles qui arretent d'un coup
     ou font une pause, decrocheurs qui reviennent, nouveaux inscrits.
Tous les tirages passent par deux generateurs initialises avec --seed :
la meme commande produit exactement les memes donnees (UUID compris).

Conventions : les horodatages sont en UTC ; la colonne "day" est le jour UTC
de l'evenement (event_ts.date()).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np

# =============================================================================
# 1. Parametres du monde simule
# =============================================================================

# Regions : part des joueurs, decalage horaire (heure locale = UTC + offset ;
# simplification : un decalage fixe par region, sans heure d'ete, alors que
# JP/KR sont a +9, IN a +5h30 et l'Australie de l'Est a +11 en novembre),
# latence ~ N(moyenne, ecart-type) en ms, pays et repartition des plateformes.
# Les serveurs du studio sont surtout en Europe et en Amerique du Nord :
# l'Amerique du Sud et l'Oceanie sont plus loin, donc plus lentes.
REGIONS = {
    "EU":   {"share": 0.45, "utc_offset": 1, "latency": (38, 9),
             "countries": {"FR": 0.30, "DE": 0.22, "GB": 0.18, "ES": 0.12, "IT": 0.10, "PL": 0.08},
             "platforms": {"PC": 0.48, "mobile": 0.32, "console": 0.20}},
    "NA":   {"share": 0.25, "utc_offset": -5, "latency": (52, 12),
             "countries": {"US": 0.78, "CA": 0.14, "MX": 0.08},
             "platforms": {"PC": 0.42, "mobile": 0.30, "console": 0.28}},
    "ASIA": {"share": 0.15, "utc_offset": 8, "latency": (68, 15),
             "countries": {"JP": 0.30, "KR": 0.25, "SG": 0.15, "IN": 0.15, "PH": 0.15},
             "platforms": {"PC": 0.30, "mobile": 0.62, "console": 0.08}},
    "SA":   {"share": 0.10, "utc_offset": -3, "latency": (95, 22),
             "countries": {"BR": 0.60, "AR": 0.20, "CL": 0.10, "CO": 0.10},
             "platforms": {"PC": 0.35, "mobile": 0.55, "console": 0.10}},
    "OCE":  {"share": 0.05, "utc_offset": 10, "latency": (120, 26),
             "countries": {"AU": 0.80, "NZ": 0.20},
             "platforms": {"PC": 0.45, "mobile": 0.35, "console": 0.20}},
}

# Plateformes : surcout de latence (Wi-Fi / 4G sur mobile) et probabilite de
# crash par partie. Le client mobile plante environ 4 fois plus que le PC.
PLATFORMS = {
    "PC":      {"latency_extra": 0,  "crash_per_match": 0.012},
    "console": {"latency_extra": 6,  "crash_per_match": 0.008},
    "mobile":  {"latency_extra": 22, "crash_per_match": 0.045},
}

# Segments (verite terrain, jamais utilisee comme feature) :
#   sessions_per_day    : moyenne de la loi de Poisson du nombre de sessions par jour
#   matches_per_session : nombre moyen de parties par session
#   purchase_prob       : probabilite d'achat apres chaque partie (achats rares)
#   signup_mean_days    : anciennete moyenne (les decrocheurs sont plus recents)
SEGMENTS = {
    "fidele":      {"sessions_per_day": 1.50, "matches_per_session": 3.2, "purchase_prob": 0.025,
                    "signup_mean_days": 420,
                    "modes": {"ranked": 0.40, "battle_royale": 0.25, "quick": 0.20, "coop": 0.15}},
    "occasionnel": {"sessions_per_day": 0.45, "matches_per_session": 1.8, "purchase_prob": 0.010,
                    "signup_mean_days": 250,
                    "modes": {"quick": 0.45, "battle_royale": 0.30, "coop": 0.15, "ranked": 0.10}},
    "decrocheur":  {"sessions_per_day": 1.10, "matches_per_session": 2.4, "purchase_prob": 0.012,
                    "signup_mean_days": 90,
                    "modes": {"quick": 0.35, "battle_royale": 0.30, "ranked": 0.20, "coop": 0.15}},
}
CHURN_SEGMENT = "decrocheur"

# Facteurs de risque de decrochage : une latence elevee (SA, OCE) et les crashs
# du client mobile frustrent les joueurs. Ils jouent a deux niveaux :
#  1. au depart, ils augmentent la probabilite d'etre tire comme decrocheur ;
#  2. pendant la simulation, CHAQUE crash et chaque session tres laggee donnent
#     une petite chance au joueur de commencer a decrocher ("frustration").
#     C'est ce mecanisme qui rend crashs et latence visibles dans les evenements.
CHURN_RISK_REGION = {"EU": 0.90, "NA": 1.00, "ASIA": 1.10, "SA": 1.35, "OCE": 1.50}
CHURN_RISK_PLATFORM = {"PC": 0.85, "console": 0.90, "mobile": 1.30}
CRASH_QUIT_PROB = 0.08     # apres un crash : 8 % de chances de commencer a decrocher
LAG_THRESHOLD_MS = 130     # session "tres laggee" : latence de base > 130 ms
LAG_QUIT_PROB = 0.03       # apres une telle session : 3 % de chances

# Bruit volontaire : sans lui, "decrocheur" et "churn" seraient synonymes et le
# modele atteindrait ~99 % (signal d'alerte de la grille de correction).
NEW_PLAYER_SHARE = 0.08    # joueurs qui s'inscrivent PENDANT la periode
FIDELE_QUIT_PROB = 0.05    # fidele qui arrete d'un coup (sans baisse prealable)
FIDELE_BREAK_PROB = 0.12   # fidele qui fait une pause de 2 a 4 jours
COMEBACK_PROB = 0.15       # decrocheur qui revient quelques jours apres son arret
COMEBACK_LEVEL = 0.5       # ... avec une activite reduite de moitie

# Modes de jeu : duree d'une partie en secondes (moyenne, ecart-type, min, max)
# et score moyen d'une partie de duree moyenne pour un joueur de niveau 1.0.
GAME_MODES = {
    "quick":         {"duration": (420, 90, 180, 720),    "score": 900},
    "ranked":        {"duration": (1260, 240, 600, 2100), "score": 2400},
    "battle_royale": {"duration": (1080, 420, 120, 1800), "score": 1500},
    "coop":          {"duration": (1500, 300, 720, 2400), "score": 2000},
}

# Prix de la boutique (EUR) et frequence relative : beaucoup de petits achats.
PRICES = [Decimal("0.99"), Decimal("2.99"), Decimal("4.99"), Decimal("9.99"),
          Decimal("19.99"), Decimal("49.99")]
PRICE_WEIGHTS = [0.30, 0.28, 0.20, 0.13, 0.07, 0.02]

# Rythme journalier en HEURE LOCALE : poids relatif de chaque heure (0h..23h)
# pour l'heure de debut d'une session. Creux la nuit, pic de 18h a 23h ;
# le week-end, l'apres-midi est aussi tres actif.
HOURLY_WEIGHTS_WEEKDAY = [
    0.60, 0.30, 0.15, 0.10, 0.10, 0.15,   # 0h-5h   nuit
    0.35, 0.60, 0.70, 0.70, 0.75, 0.90,   # 6h-11h  matinee
    1.30, 1.20, 0.90, 0.90, 1.20, 1.80,   # 12h-17h pause dejeuner, sortie des cours
    3.20, 4.00, 4.60, 4.80, 3.80, 2.00,   # 18h-23h PIC DU SOIR
]
HOURLY_WEIGHTS_WEEKEND = [
    0.90, 0.50, 0.25, 0.15, 0.10, 0.15,
    0.25, 0.40, 0.70, 1.00, 1.40, 1.70,
    2.00, 2.20, 2.30, 2.40, 2.60, 2.90,
    3.60, 4.20, 4.60, 4.70, 4.00, 2.60,
]
# Multiplicateur du nombre de sessions selon le jour (lundi=0 ... dimanche=6)
WEEKDAY_FACTOR = {0: 0.90, 1: 0.90, 2: 1.00, 3: 0.92, 4: 1.10, 5: 1.45, 6: 1.35}

MAX_MATCHES_PER_SESSION = 8
LAG_SPIKE_PROB = 0.03         # pic de lag ponctuel (latence x1.8 a x3.5)
ANOMALY_MISSING_PROB = 0.002  # latence non mesuree (champ absent)
ANOMALY_TIMEOUT_PROB = 0.002  # valeur sentinelle 9999 ms envoyee par le client en timeout
TIMEOUT_SENTINEL_MS = 9999

PSEUDO_ADJ = ["Shadow", "Swift", "Lucky", "Brave", "Silent", "Crazy", "Mighty", "Frozen",
              "Golden", "Iron", "Neon", "Pixel", "Rapid", "Cosmic", "Wild", "Dark",
              "Happy", "Lazy", "Fierce", "Clever"]
PSEUDO_NOUN = ["Fox", "Wolf", "Tiger", "Falcon", "Panda", "Dragon", "Ninja", "Knight",
               "Ghost", "Raven", "Shark", "Viper", "Bear", "Owl", "Lynx", "Comet",
               "Golem", "Pirate", "Wizard", "Otter"]

EVENT_TYPES = ["login", "match_start", "match_end", "purchase", "crash", "logout"]


# =============================================================================
# 2. Structures de donnees
#    (dataclass = classe dont Python ecrit lui-meme le constructeur)
# =============================================================================

@dataclass
class Player:
    player_id: uuid.UUID
    pseudo: str
    country: str
    region: str
    platform: str
    signup_date: date
    segment: str = "occasionnel"
    skill: float = 1.0                    # niveau de jeu (influence le score), non stocke
    signup_index: int = -1                # jour d'inscription relatif au debut (negatif = avant)
    # Calendrier d'activite (en jours depuis le debut de la periode, None = sans objet)
    decline_start: float | None = None    # debut de la baisse d'activite
    stop_day: float | None = None         # arret complet
    comeback_day: float | None = None     # retour (activite reduite)
    break_start: float | None = None      # pause d'un fidele
    break_days: int = 0
    quit_reason: str | None = None        # "crash" ou "lag" si la frustration l'a fait decrocher


@dataclass
class GameSession:
    session_id: uuid.UUID
    player: Player
    start: datetime                       # UTC
    end: datetime                         # UTC (dernier evenement)
    events: list[dict] = field(default_factory=list)
    crashed: bool = False
    base_latency: float = 0.0             # latence "typique" de la session (avant bruit)


# =============================================================================
# 3. Fonctions utilitaires de tirage aleatoire
# =============================================================================

def random_uuid(rng: random.Random) -> uuid.UUID:
    """UUID v4 tire avec le generateur seede (uuid.uuid4() ne serait pas
    reproductible : il lit l'alea du systeme)."""
    return uuid.UUID(int=rng.getrandbits(128), version=4)


def weighted_choice(rng: random.Random, weights: dict):
    """Tire une cle d'un dictionnaire {valeur: poids}."""
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def to_ms(dt: datetime) -> datetime:
    """Tronque a la milliseconde : c'est la precision d'un timestamp Cassandra,
    on garde ainsi en memoire exactement la valeur qui sera stockee."""
    return dt.replace(microsecond=(dt.microsecond // 1000) * 1000)


# =============================================================================
# 4. Generation des joueurs et de leur calendrier d'activite
# =============================================================================

def generate_players(n: int, start: date, days: int, churn_share: float,
                     rng: random.Random, np_rng: np.random.Generator) -> list[Player]:
    """Cree n joueurs : region, pays, plateforme, segment, inscription, calendrier."""
    players = []
    for _ in range(n):
        region = weighted_choice(rng, {r: cfg["share"] for r, cfg in REGIONS.items()})
        cfg = REGIONS[region]
        players.append(Player(
            player_id=random_uuid(rng),
            pseudo=f"{rng.choice(PSEUDO_ADJ)}{rng.choice(PSEUDO_NOUN)}{rng.randint(1, 999)}",
            country=weighted_choice(rng, cfg["countries"]),
            region=region,
            platform=weighted_choice(rng, cfg["platforms"]),
            signup_date=start,                     # fixee plus bas
            skill=clip(rng.gauss(1.0, 0.25), 0.4, 1.8),
        ))

    # Decrocheurs : EXACTEMENT churn_share * n joueurs, tires sans remise avec une
    # probabilite proportionnelle au risque (region x plateforme).
    n_churn = round(churn_share * n)
    risk = np.array([CHURN_RISK_REGION[p.region] * CHURN_RISK_PLATFORM[p.platform] for p in players])
    churn_idx = set(np_rng.choice(n, size=n_churn, replace=False, p=risk / risk.sum()).tolist())

    for i, p in enumerate(players):
        if i in churn_idx:
            p.segment = CHURN_SEGMENT
        else:
            p.segment = "fidele" if rng.random() < 0.45 else "occasionnel"

        # Inscription : quelques joueurs arrivent pendant la periode ; les autres
        # sont plus anciens (loi exponentielle, les decrocheurs sont souvent recents).
        if rng.random() < NEW_PLAYER_SHARE:
            p.signup_index = rng.randrange(days)
        else:
            seniority = 1 + int(np_rng.exponential(SEGMENTS[p.segment]["signup_mean_days"]))
            p.signup_index = -min(seniority, 3 * 365)
        p.signup_date = start + timedelta(days=p.signup_index)
        first_day = max(0, p.signup_index)

        if p.segment == CHURN_SEGMENT:
            # Activite normale, puis baisse lineaire jusqu'a l'arret, a des jours varies.
            p.decline_start = first_day + rng.uniform(0.10, 0.45) * days
            p.stop_day = p.decline_start + rng.uniform(0.15, 0.40) * days
            if rng.random() < COMEBACK_PROB:
                p.comeback_day = p.stop_day + rng.uniform(2, 5)
        elif p.segment == "fidele":
            if rng.random() < FIDELE_QUIT_PROB:
                p.stop_day = rng.uniform(0.35, 0.95) * days
                p.decline_start = p.stop_day          # arret brutal, sans baisse
            elif rng.random() < FIDELE_BREAK_PROB:
                p.break_start = rng.uniform(0, days - 3)
                p.break_days = rng.randint(2, 4)
    return players


def activity_factor(player: Player, day: float) -> float:
    """Multiplicateur d'activite pour un jour donne (1 = normal, 0 = ne joue pas).

    Le calendrier de chaque joueur est lu dans cet ordre :
    pas encore inscrit -> pause -> revenu -> arrete -> en baisse -> normal.
    """
    if day < player.signup_index:
        return 0.0
    if player.break_start is not None and player.break_start <= day < player.break_start + player.break_days:
        return 0.0
    if player.stop_day is None:
        return 1.0
    if player.comeback_day is not None and day >= player.comeback_day:
        return COMEBACK_LEVEL
    if day >= player.stop_day:
        return 0.0
    if day < player.decline_start:
        return 1.0
    # baisse lineaire entre decline_start (1.0) et stop_day (0.0)
    return 1.0 - (day - player.decline_start) / (player.stop_day - player.decline_start)


# =============================================================================
# 5. Generation des sessions et des evenements
# =============================================================================

def sample_latency(base: float, rng: random.Random) -> int | None:
    """Latence d'un evenement : base de la session + bruit + pics de lag + anomalies."""
    u = rng.random()
    if u < ANOMALY_MISSING_PROB:
        return None                                  # mesure absente
    if u < ANOMALY_MISSING_PROB + ANOMALY_TIMEOUT_PROB:
        return TIMEOUT_SENTINEL_MS                   # timeout du client
    latency = base + rng.gauss(0, 6)
    if rng.random() < LAG_SPIKE_PROB:
        latency *= rng.uniform(1.8, 3.5)             # pic de lag
    return int(max(5, latency))


def make_event(session: GameSession, when: datetime, event_type: str, base_latency: float,
               rng: random.Random, game_mode=None, match_duration_s=None, score=None,
               amount_eur=None) -> dict:
    """Construit un evenement (un dict = une ligne de events_by_player_day).

    Les champs sans objet restent a None (ex. amount_eur hors achat) : a
    l'insertion ils ne sont pas ecrits du tout (voir insert_all).
    """
    ts = to_ms(when + timedelta(milliseconds=rng.randint(0, 999)))
    player = session.player
    return {
        "player_id": player.player_id, "day": ts.date(), "event_ts": ts,
        "event_type": event_type, "session_id": session.session_id,
        "game_mode": game_mode, "match_duration_s": match_duration_s,
        "score": score, "amount_eur": amount_eur,
        "latency_ms": sample_latency(base_latency, rng),
        # colonnes utiles aux agregats (non inserees dans la table d'evenements)
        "region": player.region, "platform": player.platform,
    }


def simulate_session(player: Player, start_utc: datetime,
                     rng: random.Random, np_rng: np.random.Generator) -> GameSession:
    """Une session coherente : login -> 1..N parties (+ achats rares) -> logout.

    Un crash interrompt la partie en cours ET la session : pas de match_end ni
    de logout dans ce cas (c'est ce qu'on observe dans de vrais logs).
    """
    seg = SEGMENTS[player.segment]
    platform_cfg = PLATFORMS[player.platform]
    session = GameSession(session_id=random_uuid(rng), player=player, start=start_utc, end=start_utc)

    # Latence de base de la session : loi normale propre a la region (+ plateforme)
    mu, sd = REGIONS[player.region]["latency"]
    base_latency = max(8.0, rng.gauss(mu + platform_cfg["latency_extra"], sd))
    session.base_latency = base_latency

    t = start_utc
    session.events.append(make_event(session, t, "login", base_latency, rng))
    n_matches = min(MAX_MATCHES_PER_SESSION, 1 + int(np_rng.poisson(seg["matches_per_session"] - 1)))

    for _ in range(n_matches):
        t += timedelta(seconds=clip(rng.gauss(75, 30), 15, 300))       # lobby / matchmaking
        mode = weighted_choice(rng, seg["modes"])
        session.events.append(make_event(session, t, "match_start", base_latency, rng, game_mode=mode))

        mean, std, low, high = GAME_MODES[mode]["duration"]
        duration = int(clip(rng.gauss(mean, std), low, high))
        if rng.random() < platform_cfg["crash_per_match"]:
            t += timedelta(seconds=int(duration * rng.uniform(0.1, 0.9)))
            session.events.append(make_event(session, t, "crash", base_latency, rng, game_mode=mode))
            session.crashed = True
            break                                                       # session interrompue

        t += timedelta(seconds=duration)
        expected = GAME_MODES[mode]["score"] * player.skill * (duration / mean) ** 0.5
        score = max(0, int(rng.gauss(expected, 0.25 * GAME_MODES[mode]["score"])))
        session.events.append(make_event(session, t, "match_end", base_latency, rng,
                                         game_mode=mode, match_duration_s=duration, score=score))

        if rng.random() < seg["purchase_prob"]:                         # achat rare
            t += timedelta(seconds=rng.randint(5, 40))
            price = rng.choices(PRICES, weights=PRICE_WEIGHTS)[0]
            session.events.append(make_event(session, t, "purchase", base_latency, rng, amount_eur=price))

    if not session.crashed:
        t += timedelta(seconds=clip(rng.gauss(45, 20), 5, 180))
        session.events.append(make_event(session, t, "logout", base_latency, rng))
    session.end = session.events[-1]["event_ts"]
    return session


def generate_sessions(players: list[Player], start: date, days: int,
                      rng: random.Random, np_rng: np.random.Generator) -> list[GameSession]:
    """Genere toutes les sessions de la periode [start, start + days[ (UTC).

    On raisonne en heure locale (le joueur joue le soir chez lui) puis on
    convertit en UTC pour le stockage. On parcourt un jour local de plus de
    chaque cote pour couvrir les fuseaux horaires, et on ne garde que les
    sessions entierement comprises dans la periode UTC.
    """
    period_start = datetime.combine(start, datetime.min.time())
    period_end = period_start + timedelta(days=days)
    sessions = []
    for player in players:
        seg = SEGMENTS[player.segment]
        offset = timedelta(hours=REGIONS[player.region]["utc_offset"])
        last_end = period_start - timedelta(days=2)
        for d in range(-1, days + 1):
            local_day = start + timedelta(days=d)
            weekend = local_day.weekday() >= 5
            # Nombre de sessions du jour ~ Poisson(rythme du segment x jour x calendrier)
            expected = (seg["sessions_per_day"] * WEEKDAY_FACTOR[local_day.weekday()]
                        * activity_factor(player, d + 0.5))
            n_sessions = int(np_rng.poisson(expected))
            if n_sessions == 0:
                continue
            hourly = HOURLY_WEIGHTS_WEEKEND if weekend else HOURLY_WEIGHTS_WEEKDAY
            local_starts = sorted(
                datetime.combine(local_day, datetime.min.time())
                + timedelta(hours=rng.choices(range(24), weights=hourly)[0],
                            minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
                for _ in range(n_sessions))
            for local_start in local_starts:
                start_utc = local_start - offset             # heure locale -> UTC
                # Un joueur ne peut pas avoir deux sessions simultanees (cela
                # garantit aussi des event_ts distincts dans sa partition).
                if start_utc < last_end + timedelta(minutes=2):
                    start_utc = last_end + timedelta(seconds=rng.randint(120, 1800))
                session = simulate_session(player, start_utc, rng, np_rng)
                last_end = session.end
                if session.start >= period_start and session.end < period_end:
                    sessions.append(session)
                    apply_frustration(player, session, d, rng)
    return sessions


def apply_frustration(player: Player, session: GameSession, day: int, rng: random.Random) -> None:
    """Un crash ou une session tres laggee peut faire decrocher le joueur.

    Si le joueur n'a pas deja un arret programme, on lance une baisse
    d'activite des le lendemain, jusqu'a l'arret 3 a 8 jours plus tard.
    """
    if player.stop_day is not None:
        return
    if session.crashed and rng.random() < CRASH_QUIT_PROB:
        player.quit_reason = "crash"
    elif session.base_latency > LAG_THRESHOLD_MS and rng.random() < LAG_QUIT_PROB:
        player.quit_reason = "lag"
    else:
        return
    player.decline_start = day + 1
    player.stop_day = player.decline_start + rng.uniform(3, 8)


# =============================================================================
# 6. Agregats derives des evenements (metriques serveur et compteurs)
# =============================================================================

def compute_metrics(sessions: list[GameSession], start: date, days: int) -> list[tuple]:
    """Lignes de metrics_by_region_hour, calculees a partir des evenements.

    players_online : joueurs distincts dont une session chevauche l'heure.
    avg / p95      : latences valides des evenements emis pendant l'heure.
    Les metriques sont donc coherentes avec les evenements stockes.
    """
    online = defaultdict(set)
    latencies = defaultdict(list)
    for s in sessions:
        hour = s.start.replace(minute=0, second=0, microsecond=0)
        while hour <= s.end:
            online[(s.player.region, hour.date(), hour.hour)].add(s.player.player_id)
            hour += timedelta(hours=1)
        for e in s.events:
            lat = e["latency_ms"]
            if lat is not None and lat != TIMEOUT_SENTINEL_MS:
                latencies[(e["region"], e["day"], e["event_ts"].hour)].append(lat)

    rows = []
    for region in REGIONS:
        for d in range(days):
            day = start + timedelta(days=d)
            for hour in range(24):
                key = (region, day, hour)
                values = latencies.get(key)
                avg = round(float(np.mean(values)), 2) if values else None
                p95 = round(float(np.percentile(values, 95)), 2) if values else None
                rows.append((region, day, hour, len(online.get(key, ())), avg, p95))
    return rows


def compute_counters(events: list[dict]) -> dict[tuple, Counter]:
    """Increments de counters_by_region_day : {(region, day): Counter}.

    On agrege en Python puis on envoie UN increment par (region, jour) plutot
    qu'un "+1" par evenement : 105 requetes au lieu de ~20 000.
    """
    counters = defaultdict(Counter)
    for e in events:
        c = counters[(e["region"], e["day"])]
        if e["event_type"] == "login":
            c["sessions"] += 1
        elif e["event_type"] == "match_start":
            c["matches"] += 1
        elif e["event_type"] == "purchase":
            c["purchases"] += 1
            c["revenue_cents"] += int(e["amount_eur"] * 100)
        elif e["event_type"] == "crash":
            c["crashes"] += 1
    return counters


# =============================================================================
# 7. Insertion dans Cassandra (requetes preparees + execution concurrente)
# =============================================================================

CQL_INSERT_PLAYER = (
    "INSERT INTO players (player_id, pseudo, country, region, platform, signup_date, segment) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)")
CQL_INSERT_PLAYER_BY_REGION = (
    "INSERT INTO players_by_region (region, platform, player_id, pseudo, country, signup_date) "
    "VALUES (?, ?, ?, ?, ?, ?)")
CQL_INSERT_EVENT = (
    "INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, "
    "game_mode, match_duration_s, score, amount_eur, latency_ms) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
CQL_INSERT_METRIC = (
    "INSERT INTO metrics_by_region_hour (region, day, hour, players_online, avg_latency_ms, "
    "p95_latency_ms) VALUES (?, ?, ?, ?, ?, ?)")
CQL_UPDATE_COUNTERS = (
    "UPDATE counters_by_region_day SET sessions = sessions + ?, matches = matches + ?, "
    "purchases = purchases + ?, crashes = crashes + ?, revenue_cents = revenue_cents + ? "
    "WHERE region = ? AND day = ?")
TABLES = ["players", "players_by_region", "events_by_player_day",
          "metrics_by_region_hour", "counters_by_region_day"]


def run_concurrent(session, statement, params: list, concurrency: int, label: str) -> float:
    """Execute une requete preparee pour chaque jeu de parametres, en parallele.

    execute_concurrent_with_args garde au plus `concurrency` requetes en vol :
    bien plus rapide qu'une boucle de session.execute() (qui attend chaque
    reponse), sans surcharger un coordinateur comme le ferait un gros BATCH.
    """
    from cassandra.concurrent import execute_concurrent_with_args

    t0 = time.perf_counter()
    chunk = 10_000                       # par paquets, pour afficher la progression
    for i in range(0, len(params), chunk):
        execute_concurrent_with_args(session, statement, params[i:i + chunk],
                                     concurrency=concurrency, raise_on_first_error=True)
        if len(params) > chunk:
            print(f"    {label} : {fmt_int(min(i + chunk, len(params))):>7} / {fmt_int(len(params))}")
    return time.perf_counter() - t0


def insert_all(session, players, events, metrics, counters, consistency: str,
               concurrency: int) -> dict[str, tuple[int, float]]:
    """Insere tout et renvoie {table: (nb de lignes, duree en s)}."""
    from cassandra import ConsistencyLevel
    from cassandra.concurrent import execute_concurrent
    from cassandra.query import UNSET_VALUE, BatchStatement, BatchType

    cl = ConsistencyLevel.name_to_value[consistency]
    # Une requete preparee est analysee une seule fois par le cluster ; ensuite
    # on n'envoie que les valeurs (plus rapide, et pas d'injection CQL possible).
    prepared = {name: session.prepare(cql) for name, cql in {
        "player": CQL_INSERT_PLAYER, "player_by_region": CQL_INSERT_PLAYER_BY_REGION,
        "event": CQL_INSERT_EVENT, "metric": CQL_INSERT_METRIC, "counters": CQL_UPDATE_COUNTERS,
    }.items()}
    for stmt in prepared.values():
        stmt.consistency_level = cl

    def unset(value):
        # None -> UNSET : la colonne n'est pas ecrite. Ecrire un null creerait
        # un tombstone (marqueur de suppression) inutile a chaque evenement.
        return UNSET_VALUE if value is None else value

    timings = {}

    # Joueurs : un petit BATCH LOGGED par joueur, sur 2 tables -> players et
    # players_by_region restent coherentes meme si le coordinateur tombe.
    # (Un batch par joueur, pas un batch geant : ce n'est pas un outil de volume.)
    t0 = time.perf_counter()
    batches = []
    for p in players:
        batch = BatchStatement(batch_type=BatchType.LOGGED, consistency_level=cl)
        batch.add(prepared["player"], (p.player_id, p.pseudo, p.country, p.region, p.platform,
                                       p.signup_date, p.segment))
        batch.add(prepared["player_by_region"], (p.region, p.platform, p.player_id, p.pseudo,
                                                 p.country, p.signup_date))
        batches.append((batch, ()))
    execute_concurrent(session, batches, concurrency=min(concurrency, 32), raise_on_first_error=True)
    timings["players + players_by_region (batch logged)"] = (len(players), time.perf_counter() - t0)

    event_params = [(e["player_id"], e["day"], e["event_ts"], e["event_type"], e["session_id"],
                     unset(e["game_mode"]), unset(e["match_duration_s"]), unset(e["score"]),
                     unset(e["amount_eur"]), unset(e["latency_ms"])) for e in events]
    timings["events_by_player_day"] = (
        len(event_params), run_concurrent(session, prepared["event"], event_params, concurrency, "events"))

    metric_params = [(r, d, h, n, unset(avg), unset(p95)) for (r, d, h, n, avg, p95) in metrics]
    timings["metrics_by_region_hour"] = (
        len(metric_params), run_concurrent(session, prepared["metric"], metric_params, concurrency, "metrics"))

    counter_params = [(c["sessions"], c["matches"], c["purchases"], c["crashes"], c["revenue_cents"],
                       region, day) for (region, day), c in sorted(counters.items())]
    timings["counters_by_region_day"] = (
        len(counter_params), run_concurrent(session, prepared["counters"], counter_params, concurrency, "counters"))
    return timings


def reset_tables(session) -> None:
    """Vide les tables. Indispensable avant de rejouer le seed, car les
    compteurs s'additionneraient (un UPDATE n = n + x n'est pas idempotent).
    TRUNCATE exige que les 2 noeuds soient en ligne."""
    for table in TABLES:
        session.execute(f"TRUNCATE {table}", timeout=120)


# =============================================================================
# 8. Statistiques descriptives
# =============================================================================

def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def describe(values) -> str:
    arr = np.asarray(values, dtype=float)
    return (f"{arr.mean():>9.1f} {arr.std(ddof=1):>11.1f} {arr.min():>8.0f} "
            f"{arr.max():>8.0f} {np.median(arr):>9.1f}")


def valid_latency(e: dict) -> bool:
    return e["latency_ms"] is not None and e["latency_ms"] != TIMEOUT_SENTINEL_MS


def print_stats(players: list[Player], sessions: list[GameSession], events: list[dict], days: int) -> None:
    n = len(players)
    print("\n=== Statistiques descriptives ===")
    print(f"Joueurs : {n}   Sessions : {fmt_int(len(sessions))}   Evenements : {fmt_int(len(events))}")

    by_region = Counter(p.region for p in players)
    print("Joueurs par region     : " + ", ".join(
        f"{r} {by_region[r]} ({by_region[r] / n:.0%})" for r in REGIONS))
    by_platform = Counter(p.platform for p in players)
    print("Joueurs par plateforme : " + ", ".join(
        f"{k} {v} ({v / n:.0%})" for k, v in by_platform.most_common()))
    by_segment = Counter(p.segment for p in players)
    print("Segments (verite terrain, jamais une feature) : " + ", ".join(
        f"{k} {by_segment[k]} ({by_segment[k] / n:.0%})" for k in SEGMENTS))

    new_players = [p for p in players if p.signup_index >= 0]
    late = sum(p.signup_index >= days - 5 for p in new_players)
    reasons = Counter(p.quit_reason for p in players if p.quit_reason)
    stopping = sum(p.stop_day is not None and p.stop_day < days for p in players)
    print(f"Frustration : {reasons['crash']} joueurs decrochent apres un crash, {reasons['lag']} apres du lag")
    print(f"Joueurs dont l'activite s'arrete avant la fin : {stopping} ({stopping / n:.0%})")
    print(f"Bruit : {sum(p.segment == 'fidele' and p.stop_day is not None and not p.quit_reason for p in players)} "
          f"fideles arretent d'un coup, {sum(p.break_start is not None for p in players)} font une pause, "
          f"{sum(p.comeback_day is not None for p in players)} decrocheurs reviennent, "
          f"{len(new_players)} inscrits pendant la periode (dont {late} dans les 5 derniers jours)")

    by_type = Counter(e["event_type"] for e in events)
    print("\nEvenements par type :")
    for t in EVENT_TYPES:
        print(f"  {t:<12} {fmt_int(by_type[t]):>8}")

    lat = [e["latency_ms"] for e in events if valid_latency(e)]
    durations = [e["match_duration_s"] for e in events if e["event_type"] == "match_end"]
    print(f"\n{'':<22}{'moyenne':>9} {'ecart-type':>11} {'min':>8} {'max':>8} {'mediane':>9}")
    print(f"{'latency_ms (valides)':<22}{describe(lat)}")
    print(f"{'match_duration_s':<22}{describe(durations)}")

    print("\nLatence par region (ms) : moyenne / mediane / p95")
    for region in REGIONS:
        reg_lat = [e["latency_ms"] for e in events if e["region"] == region and valid_latency(e)]
        if reg_lat:
            print(f"  {region:<5} {np.mean(reg_lat):6.1f} / {np.median(reg_lat):6.1f} / "
                  f"{np.percentile(reg_lat, 95):6.1f}")

    missing = sum(e["latency_ms"] is None for e in events)
    timeouts = sum(e["latency_ms"] == TIMEOUT_SENTINEL_MS for e in events)
    print(f"\nAnomalies injectees (a nettoyer dans l'analyse) : latence absente {missing}, "
          f"timeouts {TIMEOUT_SENTINEL_MS} ms {timeouts}")
    crashed = sum(s.crashed for s in sessions)
    print(f"Sessions terminees par un crash : {crashed} ({crashed / len(sessions):.1%})")


# =============================================================================
# 9. Programme principal
# =============================================================================

def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Genere une telemetrie de jeu realiste et l'insere dans Cassandra.")
    parser.add_argument("--players", type=int, default=300, help="nombre de joueurs (defaut 300)")
    parser.add_argument("--days", type=int, default=21, help="nombre de jours simules (defaut 21)")
    parser.add_argument("--start", "--start-date", dest="start_date", type=date.fromisoformat,
                        default=date(2026, 11, 2),
                        help="premier jour de la periode, AAAA-MM-JJ (defaut 2026-11-02, un lundi)")
    parser.add_argument("--seed", type=int, default=42, help="graine aleatoire (defaut 42)")
    parser.add_argument("--churn-share", type=float, default=0.20,
                        help="part de decrocheurs programmes (defaut 0.20) ; la frustration "
                             "(crashs, lag) en ajoute ~6 %%, soit ~26 %% de joueurs qui arretent")
    parser.add_argument("--contact-points", default=None,
                        help="noeuds Cassandra (defaut 127.0.0.1:9042,127.0.0.1:9043)")
    parser.add_argument("--keyspace", default="playpulse")
    parser.add_argument("--consistency", default="ONE", choices=["ONE", "QUORUM", "ALL"],
                        help="niveau de coherence des ecritures (defaut ONE)")
    parser.add_argument("--concurrency", type=int, default=64,
                        help="requetes en vol simultanement (defaut 64)")
    parser.add_argument("--reset", action="store_true",
                        help="vider les tables avant insertion (indispensable pour rejouer le seed)")
    parser.add_argument("--dry-run", action="store_true",
                        help="generer et afficher les statistiques sans toucher a Cassandra")
    args = parser.parse_args(argv)
    if args.days < 7:
        parser.error("--days doit valoir au moins 7 (5 jours de cible churn + historique)")
    if not 0 < args.churn_share < 1:
        parser.error("--churn-share doit etre compris entre 0 et 1")
    return args


def generate(args: argparse.Namespace):
    """Genere joueurs, sessions et evenements de facon deterministe."""
    rng = random.Random(args.seed)              # tirages "simples" (gauss, choices...)
    np_rng = np.random.default_rng(args.seed)   # lois de Poisson, exponentielle, tirage pondere
    players = generate_players(args.players, args.start_date, args.days, args.churn_share, rng, np_rng)
    sessions = generate_sessions(players, args.start_date, args.days, rng, np_rng)
    events = [e for s in sessions for e in s.events]
    return players, sessions, events


def write_manifest(args, players, events, path: Path) -> None:
    """Parametres du jeu de donnees, relus par les notebooks et l'API."""
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "start_date": args.start_date.isoformat(),
        "end_date": (args.start_date + timedelta(days=args.days - 1)).isoformat(),
        "days": args.days, "players": len(players), "events": len(events),
        "seed": args.seed, "churn_share": args.churn_share,
        "regions": list(REGIONS), "utc_offsets": {r: c["utc_offset"] for r, c in REGIONS.items()},
    }
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv=None) -> int:
    args = parse_args(argv)
    end_date = args.start_date + timedelta(days=args.days - 1)
    print(f"PlayPulse seed : {args.players} joueurs, {args.days} jours "
          f"({args.start_date} -> {end_date}, jours UTC), graine {args.seed}")

    t0 = time.perf_counter()
    players, sessions, events = generate(args)
    metrics = compute_metrics(sessions, args.start_date, args.days)
    counters = compute_counters(events)
    print(f"Generation : {fmt_int(len(events))} evenements en {time.perf_counter() - t0:.1f} s")

    if not args.dry_run:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from db import get_session

        session = get_session(args.keyspace, args.contact_points)
        if args.reset:
            print("TRUNCATE des tables (--reset)...")
            reset_tables(session)
        elif session.execute("SELECT region FROM counters_by_region_day LIMIT 1").one():
            print("[!] Des compteurs existent deja : sans --reset ils vont s'additionner.")

        print(f"Insertion (consistency {args.consistency}, concurrence {args.concurrency})...")
        t0 = time.perf_counter()
        timings = insert_all(session, players, events, metrics, counters, args.consistency, args.concurrency)
        total = time.perf_counter() - t0
        session.cluster.shutdown()

        print("\n=== Temps d'insertion ===")
        for table, (rows, seconds) in timings.items():
            print(f"  {table:<44} {fmt_int(rows):>8} lignes  {seconds:6.2f} s  "
                  f"({fmt_int(round(rows / seconds))} lignes/s)")
        print(f"  {'TOTAL':<44} {fmt_int(sum(r for r, _ in timings.values())):>8} lignes  {total:6.2f} s")
        write_manifest(args, players, events,
                       Path(__file__).resolve().parent.parent / "output" / "seed_manifest.json")

    print_stats(players, sessions, events, args.days)
    if len(events) < 20_000 or args.players < 300 or args.days < 21:
        print("\n[!] Volumes inferieurs au minimum du sujet (300 joueurs, 21 jours, 20 000 evenements).")
    if args.dry_run:
        print("\n--dry-run : aucune insertion.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

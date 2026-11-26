"""Tests du generateur (sans Cassandra) : reproductibilite et realisme.

Lancement : python -m pytest -q
"""
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ingest"))
import seed  # noqa: E402


@pytest.fixture(scope="module")
def data():
    args = seed.parse_args([])                     # 300 joueurs, 21 jours, graine 42
    players, sessions, events = seed.generate(args)
    return args, players, sessions, events


def test_volumes_minimaux(data):
    args, players, sessions, events = data
    assert len(players) >= 300 and args.days >= 21 and len(events) >= 20_000
    assert {p.region for p in players} == {"EU", "NA", "SA", "ASIA", "OCE"}


def test_reproductible_avec_la_meme_graine(data):
    _, players, _, events = data
    players2, _, events2 = seed.generate(seed.parse_args([]))
    assert [p.player_id for p in players] == [p.player_id for p in players2]
    assert [(e["player_id"], e["event_ts"]) for e in events] == [(e["player_id"], e["event_ts"]) for e in events2]


def test_graine_differente_donnees_differentes(data):
    _, players, _, _ = data
    other = seed.generate(seed.parse_args(["--seed", "7"]))[0]
    assert [p.player_id for p in players] != [p.player_id for p in other]


def test_part_de_decrocheurs(data):
    args, players, _, _ = data
    share = sum(p.segment == seed.CHURN_SEGMENT for p in players) / len(players)
    assert 0.20 <= share <= 0.30
    # decrocheurs programmes + frustration + fideles qui arretent : toujours ~20-30 %
    stopping = sum(p.stop_day is not None and p.stop_day < args.days for p in players) / len(players)
    assert 0.20 <= stopping <= 0.31


def test_la_frustration_vient_surtout_des_crashs_mobiles(data):
    _, players, _, _ = data
    crash_quitters = [p for p in players if p.quit_reason == "crash"]
    assert crash_quitters, "le mecanisme de frustration doit se declencher"
    mobile_share = sum(p.platform == "mobile" for p in crash_quitters) / len(crash_quitters)
    assert mobile_share > sum(p.platform == "mobile" for p in players) / len(players)


def test_sessions_coherentes(data):
    _, _, sessions, _ = data
    for s in sessions:
        types = [e["event_type"] for e in s.events]
        assert types[0] == "login"
        assert types[-1] in ("logout", "crash")
        assert ("crash" in types) == s.crashed
        # chaque partie terminee a commence ; seule une partie crashee n'a pas de fin
        assert types.count("match_start") == types.count("match_end") + types.count("crash")
        ts = [e["event_ts"] for e in s.events]
        assert ts == sorted(ts)


def test_amount_eur_seulement_sur_les_achats(data):
    _, _, _, events = data
    for e in events:
        assert (e["amount_eur"] is not None) == (e["event_type"] == "purchase")


def test_cle_primaire_unique(data):
    """(player_id, day, event_ts) est la cle primaire : aucun doublon possible."""
    _, _, _, events = data
    keys = [(e["player_id"], e["day"], e["event_ts"]) for e in events]
    assert len(keys) == len(set(keys))


def test_pic_du_soir_en_heure_locale_pour_chaque_region(data):
    _, _, sessions, _ = data
    by_region = defaultdict(Counter)
    for s in sessions:
        local = s.start + timedelta(hours=seed.REGIONS[s.player.region]["utc_offset"])
        by_region[s.player.region][local.hour] += 1
    for region, hours in by_region.items():
        evening = sum(hours[h] for h in range(18, 24)) / sum(hours.values())
        assert evening > 0.5, region
        assert 18 <= max(hours, key=hours.get) <= 23, region


def test_week_end_plus_actif(data):
    _, _, sessions, _ = data
    # jour de la semaine en heure LOCALE du joueur (c'est la que se joue le week-end)
    per_weekday = Counter((s.start + timedelta(hours=seed.REGIONS[s.player.region]["utc_offset"])).weekday()
                          for s in sessions)
    weekdays = np.mean([per_weekday[d] for d in range(5)])
    weekend = np.mean([per_weekday[d] for d in (5, 6)])
    assert weekend > 1.15 * weekdays


def test_latence_depend_de_la_region(data):
    _, _, _, events = data
    mean = {r: np.mean([e["latency_ms"] for e in events if e["region"] == r and seed.valid_latency(e)])
            for r in seed.REGIONS}
    assert mean["EU"] < mean["NA"] < mean["ASIA"] < mean["SA"] < mean["OCE"]


def test_crashs_plus_frequents_sur_mobile(data):
    _, _, _, events = data
    def crash_rate(platform):
        c = Counter(e["event_type"] for e in events if e["platform"] == platform)
        return c["crash"] / c["match_start"]
    assert crash_rate("mobile") > 2 * crash_rate("PC")


def test_activite_des_decrocheurs_baisse(data):
    args, players, sessions, _ = data
    churners = {p.player_id for p in players if p.segment == seed.CHURN_SEGMENT}
    week1_end = args.start_date + timedelta(days=7)
    week3_start = args.start_date + timedelta(days=14)
    churner_days = [s.start.date() for s in sessions if s.player.player_id in churners]
    first_week = sum(d < week1_end for d in churner_days)
    last_week = sum(d >= week3_start for d in churner_days)
    assert last_week < 0.4 * first_week

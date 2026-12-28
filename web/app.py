"""PlayPulse - API Flask et tableau de bord Chart.js (bonus du sujet, §3.5).

    python web/app.py            puis ouvrir http://127.0.0.1:5000

Routes demandees par le sujet :
    GET /api/regions/<region>/metrics?day=AAAA-MM-JJ   courbe horaire + compteurs
    GET /api/players/<player_id>/churn-risk            risque de churn d'un joueur
Routes utiles au tableau de bord :
    GET /                         tableau de bord (templates/dashboard.html)
    GET /api/players/at-risk?region=EU&day=...   joueurs encore actifs, du plus au moins a risque
    GET /api/churn/summary?day=...        nombre de joueurs par niveau de risque et par region
    GET /api/churn/model          evaluation du modele (output/churn_report.json, ecrit par le notebook)
Le parametre facultatif day (du 17/11 au 22/11) calcule le risque "a ce jour-la" : les features
sont prises sur les 16 jours qui precedent. Sans day, ce sont les scores du notebook (22/11).
    GET /api/regions              synthese des 5 regions (output/stats_regions.json)
    GET /api/cluster              etat des noeuds vu par le driver (aucune requete CQL)
    GET /carte                    carte Folium (output/carte_regions.html)

Chaque requete Cassandra lit une partition (cle complete), avec des requetes
preparees : la meme regle que dans tout le projet.
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from cassandra.concurrent import execute_concurrent_with_args
from flask import Flask, abort, jsonify, render_template, request, send_file

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingest"))
from db import get_session, rows_to_df  # noqa: E402

REGIONS = ["EU", "NA", "ASIA", "SA", "OCE"]
EVENT_TYPES = ["login", "match_start", "match_end", "purchase", "crash", "logout"]
TIMEOUT_MS = 9999                      # valeur sentinelle du client : ce n'est pas une latence

MANIFEST = json.loads((ROOT / "output" / "seed_manifest.json").read_text(encoding="utf-8"))
START = date.fromisoformat(MANIFEST["start_date"])
END = date.fromisoformat(MANIFEST["end_date"])
UTC_OFFSET = MANIFEST["utc_offsets"]
MODEL = joblib.load(ROOT / "output" / "churn_model.joblib")   # ecrit par notebooks/02_churn.ipynb
# Premier jour qui dispose d'une fenetre complete de features (16 jours d'historique)
SCORE_START = START + timedelta(days=MODEL["window_days"] - 1)

CQL = {
    "metrics": "SELECT hour, players_online, avg_latency_ms, p95_latency_ms "
               "FROM metrics_by_region_hour WHERE region = ? AND day = ?",
    "counters": "SELECT day, sessions, matches, purchases, crashes, revenue_cents "
                "FROM counters_by_region_day WHERE region = ? AND day >= ? AND day <= ?",
    "player": "SELECT player_id, pseudo, country, region, platform, signup_date "
              "FROM players WHERE player_id = ?",
    "events": "SELECT event_ts, event_type, session_id, latency_ms, amount_eur "
              "FROM events_by_player_day WHERE player_id = ? AND day = ?",
    "players_region": "SELECT player_id, pseudo, country, region, platform, signup_date "
                      "FROM players_by_region WHERE region = ?",
}

app = Flask(__name__)


@lru_cache(maxsize=1)
def cassandra():
    """Session et requetes preparees, creees une seule fois (a la 1re requete)."""
    session = get_session()
    return session, {name: session.prepare(cql) for name, cql in CQL.items()}


@app.errorhandler(400)
@app.errorhandler(404)
def json_error(error):
    return jsonify({"error": error.description}), error.code


def parse_day(raw: str | None) -> date:
    """Jour demande (AAAA-MM-JJ), par defaut le dernier jour de la periode."""
    if not raw:
        return END
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        abort(400, "day doit etre au format AAAA-MM-JJ")
    if not START <= day <= END:
        abort(400, f"day doit etre compris entre {START} et {END}")
    return day


def parse_score_day(raw: str | None) -> date:
    """Jour auquel on calcule le risque de churn : il faut 16 jours d'historique avant lui."""
    day = parse_day(raw)
    if day < SCORE_START:
        abort(400, f"le risque se calcule du {SCORE_START} au {END} (16 jours d'historique necessaires)")
    return day


def score_window(day: date) -> tuple[datetime, datetime, list[date]]:
    """Fenetre des features : les 16 jours qui se terminent le jour choisi (inclus)."""
    window_end = datetime.combine(day + timedelta(days=1), time.min)
    window_start = window_end - timedelta(days=MODEL["window_days"])
    days = [(window_start + timedelta(days=i)).date() for i in range(MODEL["window_days"])]
    return window_start, window_end, days


def too_recent(player, window_end: datetime) -> bool:
    """Comme dans le notebook : un inscrit des 5 derniers jours n'est pas note (parcours d'accueil)."""
    return player.signup_date.date() >= (window_end - timedelta(days=MODEL["target_days"])).date()


# ---------------------------------------------------------------------------
# GET /api/regions/<region>/metrics
# ---------------------------------------------------------------------------
@app.get("/api/regions/<region>/metrics")
def region_metrics(region: str):
    region = region.upper()
    if region not in REGIONS:
        abort(404, f"region inconnue (attendu : {', '.join(REGIONS)})")
    day = parse_day(request.args.get("day"))
    session, stmts = cassandra()

    # 1 partition (region, day) : les 24 heures de la journee
    hourly = [{"hour_utc": r.hour, "hour_local": (r.hour + UTC_OFFSET[region]) % 24,
               "players_online": r.players_online,
               "avg_latency_ms": r.avg_latency_ms, "p95_latency_ms": r.p95_latency_ms}
              for r in session.execute(stmts["metrics"], (region, day))]

    # 1 partition region : les compteurs de toute la periode (plage sur day)
    daily = sorted(({"day": r.day.date().isoformat(), "sessions": r.sessions, "matches": r.matches,
                     "purchases": r.purchases, "crashes": r.crashes,
                     "revenue_eur": round((r.revenue_cents or 0) / 100, 2)}
                    for r in session.execute(stmts["counters"], (region, START, END))),
                   key=lambda d: d["day"])
    return jsonify({
        "region": region, "day": day.isoformat(), "utc_offset": UTC_OFFSET[region],
        "period": {"start": START.isoformat(), "end": END.isoformat()},
        "hourly": hourly,
        "day_totals": next((d for d in daily if d["day"] == day.isoformat()), None),
        "daily": daily,
    })


# ---------------------------------------------------------------------------
# GET /api/players/<player_id>/churn-risk
# ---------------------------------------------------------------------------
def player_features(events: pd.DataFrame, player, window_start: datetime, window_end: datetime) -> dict:
    """Memes features que build_features() dans notebooks/02_churn.ipynb, pour UN joueur."""
    window_days = (window_end - window_start).days
    tenure = (window_end - datetime.combine(player.signup_date.date(), time.min)).days
    features = {"n_sessions": 0, "days_since_last_session": min(tenure, window_days), "avg_session_min": 0.0,
                "sessions_last7_share": 0.0, "crash_rate": 0.0, "n_purchases": 0,
                "avg_latency_ms": np.nan, "tenure_days": tenure, "is_mobile": int(player.platform == "mobile")}
    if events.empty:
        return features
    events = events.assign(event_ts=pd.to_datetime(events["event_ts"]))
    obs = events[(events["event_ts"] >= window_start) & (events["event_ts"] < window_end)
                 & events["event_type"].isin(EVENT_TYPES)]
    if obs.empty:
        return features
    sessions = obs.groupby("session_id")["event_ts"].agg(["min", "max"])
    counts = obs["event_type"].value_counts()
    latency = obs.loc[obs["latency_ms"] < TIMEOUT_MS, "latency_ms"]
    features.update({
        "n_sessions": len(sessions),
        "days_since_last_session": (window_end - sessions["min"].max()).total_seconds() / 86400,
        "avg_session_min": ((sessions["max"] - sessions["min"]).dt.total_seconds() / 60).mean(),
        "sessions_last7_share": (sessions["min"] >= window_end - timedelta(days=7)).mean(),
        "crash_rate": counts.get("crash", 0) / counts["match_start"] if counts.get("match_start", 0) else 0.0,
        "n_purchases": int(counts.get("purchase", 0)),
        "avg_latency_ms": latency.mean() if len(latency) else np.nan,
    })
    return features


def spend(events: pd.DataFrame) -> float:
    """Depense du joueur sur la fenetre : sert a chiffrer une campagne, ce n'est PAS une feature."""
    if events.empty:
        return 0.0
    return round(float(events.loc[events["event_type"] == "purchase", "amount_eur"].astype(float).sum()), 2)


def real_probability(score):
    """Probabilite corrigee. class_weight="balanced" gonfle les scores (il fait comme si les deux classes
    etaient aussi nombreuses) : on ramene les cotes au taux de churn du train, comme dans le notebook."""
    return score * MODEL["prior"] / (score * MODEL["prior"] + 1 - score)


def daily_activity(events: pd.DataFrame, days: list[date]) -> list[dict]:
    """Sessions, parties et crashs du joueur, jour par jour (graphique de la fiche joueur).

    Aucune lecture en plus : on reutilise les 16 partitions deja lues pour les features.
    """
    if events.empty:
        return [{"day": d.isoformat(), "sessions": 0, "matches": 0, "crashes": 0} for d in days]
    by_day = events.assign(day=pd.to_datetime(events["event_ts"]).dt.date).groupby("day")
    activity = []
    for d in days:
        ev = by_day.get_group(d) if d in by_day.groups else events.iloc[0:0]
        activity.append({"day": d.isoformat(), "sessions": int(ev["session_id"].nunique()),
                         "matches": int((ev["event_type"] == "match_start").sum()),
                         "crashes": int((ev["event_type"] == "crash").sum())})
    return activity


def explain(x: pd.DataFrame) -> list[dict]:
    """Contribution de chaque feature au score : coefficient x valeur standardisee."""
    scaler = MODEL["model"].named_steps["standardscaler"]
    coefs = MODEL["model"].named_steps["logisticregression"].coef_[0]
    z = (x.iloc[0].to_numpy() - scaler.mean_) / scaler.scale_
    parts = [{"feature": f, "value": round(float(v), 3), "contribution": round(float(c), 3)}
             for f, v, c in zip(MODEL["features"], x.iloc[0], z * coefs)]
    return sorted(parts, key=lambda p: abs(p["contribution"]), reverse=True)


@app.get("/api/players/<player_id>/churn-risk")
def churn_risk(player_id: str):
    try:
        pid = uuid.UUID(player_id)
    except ValueError:
        abort(400, "player_id doit etre un UUID")
    day = parse_score_day(request.args.get("day"))
    session, stmts = cassandra()
    player = session.execute(stmts["player"], (pid,)).one()
    if player is None:
        abort(404, "joueur inconnu")

    # Meme fenetre que le scoring du notebook : les 16 jours qui finissent le jour choisi
    window_start, window_end, days = score_window(day)
    if too_recent(player, window_end):
        return jsonify({
            "player_id": str(pid), "pseudo": player.pseudo, "region": player.region,
            "platform": player.platform, "country": player.country,
            "churn_probability": None, "risk_level": "nouveau joueur",
            "message": f"inscrit le {player.signup_date.date()} : trop recent pour etre note "
                       "(parcours d'accueil dedie, comme dans le notebook)",
        })

    results = execute_concurrent_with_args(session, stmts["events"], [(pid, d) for d in days])
    events = rows_to_df(row for _, result in results for row in result)

    features = player_features(events, player, window_start, window_end)
    activity = daily_activity(events, days)
    if np.isnan(features["avg_latency_ms"]):        # aucune mesure : moyenne de la region
        features["avg_latency_ms"] = region_latency()[player.region]
    x = pd.DataFrame([features])[MODEL["features"]]
    proba = float(MODEL["model"].predict_proba(x)[0, 1])
    # memes bornes que pd.cut dans le notebook : ]0 ; 0,3] faible, ]0,3 ; 0,6] moyen, au-dela eleve
    level = "faible" if proba <= 0.3 else "moyen" if proba <= 0.6 else "eleve"
    return jsonify({
        "player_id": str(pid), "pseudo": player.pseudo, "region": player.region,
        "platform": player.platform, "country": player.country,
        "window": {"start": window_start.date().isoformat(), "end": day.isoformat()},
        "churn_probability": round(proba, 4), "risk_level": level,
        "corrected_probability": round(real_probability(proba), 4), "spend_eur": spend(events),
        "features": {k: (round(float(v), 3) if isinstance(v, float) else v) for k, v in features.items()},
        "explanation": explain(x),
        "activity": activity,
        "model": {"type": "LogisticRegression (StandardScaler)", "trained_cutoff": MODEL["trained_cutoff"],
                  "target": f"aucune session pendant les {MODEL['target_days']} jours suivants"},
    })


@lru_cache(maxsize=1)
def region_stats() -> dict:
    """Statistiques par region ecrites par ingest/export_json.py (calculees depuis Cassandra)."""
    return json.loads((ROOT / "output" / "stats_regions.json").read_text(encoding="utf-8"))


def region_latency() -> dict:
    return {r["region"]: r["avg_latency_ms"] for r in region_stats()["regions"]}


# ---------------------------------------------------------------------------
# Liste des joueurs a risque (scores calcules par le notebook) et tableau de bord
# ---------------------------------------------------------------------------
@app.get("/api/players/at-risk")
def players_at_risk():
    limit = min(max(request.args.get("limit", default=10, type=int), 1), 500)
    scores = scores_at(parse_score_day(request.args.get("day")))
    if "days_since_last_session" in scores:          # campagne : joueurs encore actifs
        scores = scores[scores["days_since_last_session"] <= 7]
    region = request.args.get("region", "").upper()
    if region:                                       # filtre facultatif sur une region
        if region not in REGIONS:
            abort(404, f"region inconnue (attendu : {', '.join(REGIONS)})")
        scores = scores[scores["region"] == region]
    top = scores.sort_values("churn_proba", ascending=False).head(limit)
    return jsonify([{"player_id": r.player_id, "pseudo": r.pseudo, "region": r.region,
                     "platform": r.platform, "churn_probability": round(float(r.churn_proba), 4),
                     "corrected_probability": round(float(r.p_churn), 4), "spend_eur": float(r.spend_eur),
                     "days_since_last_session": round(float(r.days_since_last_session), 1)}
                    for r in top.itertuples()])


def churn_scores() -> pd.DataFrame:
    # keep_default_na=False : sinon pandas lit la region "NA" (Amerique du Nord)
    # comme une valeur manquante et l'API renverrait NaN (JSON invalide).
    return pd.read_csv(ROOT / "output" / "churn_scores.csv", keep_default_na=False)


@lru_cache(maxsize=8)
def scores_at(day: date) -> pd.DataFrame:
    """Risque de churn de tous les joueurs, calcule au jour choisi.

    Au dernier jour, on reprend les scores du notebook (identiques, et deja testes).
    Sinon on recalcule : 5 partitions players_by_region, puis toutes les partitions
    (joueur, jour) de la fenetre lues en parallele, comme le notebook (cle complete,
    sans ALLOW FILTERING). Le resultat est garde en memoire pour ce jour.
    """
    if day == END:
        return churn_scores()
    session, stmts = cassandra()
    window_start, window_end, days = score_window(day)
    players = [p for r in REGIONS for p in session.execute(stmts["players_region"], (r,))
               if not too_recent(p, window_end)]
    keys = [(p.player_id, d) for p in players for d in days]
    results = execute_concurrent_with_args(session, stmts["events"], keys, concurrency=100)
    rows_by_player = {}
    for (pid, _), (_, rows) in zip(keys, results):
        rows_by_player.setdefault(pid, []).extend(rows)

    table = []
    for p in players:
        events = rows_to_df(rows_by_player.get(p.player_id, []))
        features = player_features(events, p, window_start, window_end)
        if np.isnan(features["avg_latency_ms"]):        # aucune mesure : moyenne de la region
            features["avg_latency_ms"] = region_latency()[p.region]
        table.append({"player_id": str(p.player_id), "pseudo": p.pseudo, "region": p.region,
                      "platform": p.platform, "spend_eur": spend(events), **features})
    scores = pd.DataFrame(table)
    scores["churn_proba"] = MODEL["model"].predict_proba(scores[MODEL["features"]])[:, 1]
    scores["p_churn"] = real_probability(scores["churn_proba"])
    # memes bornes que le notebook : ]0 ; 0,3] faible, ]0,3 ; 0,6] moyen, au-dela eleve
    scores["risque"] = pd.cut(scores["churn_proba"], [0, 0.3, 0.6, 1], labels=["faible", "moyen", "eleve"],
                              include_lowest=True).astype(str)
    return scores


@app.get("/api/churn/summary")
def churn_summary():
    """Nombre de joueurs notes par niveau de risque, au total et par region."""
    day = parse_score_day(request.args.get("day"))
    scores = scores_at(day)
    levels = ["faible", "moyen", "eleve"]
    counts = scores.groupby(["region", "risque"]).size()
    return jsonify({
        "day": day.isoformat(), "levels": levels,
        "total": {lv: int((scores["risque"] == lv).sum()) for lv in levels},
        "by_region": {r: {lv: int(counts.get((r, lv), 0)) for lv in levels} for r in REGIONS},
        "active_7d": int((scores["days_since_last_session"] <= 7).sum()) if "days_since_last_session" in scores else None,
    })


@app.get("/api/churn/model")
def churn_model():
    """Evaluation du modele telle que calculee par le notebook : aucun chiffre n'est recopie a la main."""
    path = ROOT / "output" / "churn_report.json"
    if not path.exists():
        abort(404, "rapport absent : executer notebooks/02_churn.ipynb")
    return jsonify(json.loads(path.read_text(encoding="utf-8")))


@app.get("/api/regions")
def regions_summary():
    """Synthese des 5 regions pour comparer la region choisie aux autres."""
    stats = region_stats()
    keep = ["region", "players", "players_by_platform", "sessions", "matches", "purchases", "crashes",
            "crash_rate_per_match", "revenue_eur", "avg_latency_ms", "median_hourly_p95_latency_ms",
            "peak_players_online", "peak_hour_local"]
    return jsonify({"period": stats["period"], "totals": stats["totals"],
                    "regions": [{k: r.get(k) for k in keep} for r in stats["regions"]]})


@app.get("/api/cluster")
def cluster_status():
    """Etat des noeuds tel que le driver le voit (metadonnees du cluster, pas de requete CQL)."""
    session, _ = cassandra()
    meta = session.cluster.metadata
    keyspace = meta.keyspaces.get(session.keyspace)
    nodes = [{"address": f"{h.endpoint.address}:{h.endpoint.port}", "up": bool(h.is_up),
              "datacenter": h.datacenter, "rack": h.rack, "version": str(h.release_version)}
             for h in meta.all_hosts()]
    return jsonify({
        "cluster": meta.cluster_name, "keyspace": session.keyspace,
        # NetworkTopologyStrategy : facteur de replication par datacenter, ex. {"dc1": 2}
        "replication": {"class": type(keyspace.replication_strategy).__name__,
                        "factors": getattr(keyspace.replication_strategy, "dc_replication_factors", {})}
        if keyspace else None,
        "consistency": "ONE",                      # niveau par defaut de ingest/db.py
        "nodes": sorted(nodes, key=lambda n: n["address"]),
    })


@app.get("/")
def dashboard():
    return render_template("dashboard.html", regions=REGIONS, start=START.isoformat(), end=END.isoformat(),
                           score_start=SCORE_START.isoformat())


@app.get("/carte")
def carte():
    # Carte Folium exportee par notebooks/01_analyse.ipynb, affichee dans l'onglet "Carte des regions"
    path = ROOT / "output" / "carte_regions.html"
    if not path.exists():
        abort(404, "carte absente : executer notebooks/01_analyse.ipynb")
    return send_file(path)


if __name__ == "__main__":
    # 127.0.0.1 : accessible seulement depuis cette machine (serveur de developpement)
    app.run(host="127.0.0.1", port=5000, debug=False)

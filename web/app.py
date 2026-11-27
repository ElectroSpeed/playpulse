"""PlayPulse - API Flask et tableau de bord Chart.js (bonus du sujet, §3.5).

    python web/app.py            puis ouvrir http://127.0.0.1:5000

Routes demandees par le sujet :
    GET /api/regions/<region>/metrics?day=AAAA-MM-JJ   courbe horaire + compteurs
    GET /api/players/<player_id>/churn-risk            risque de churn d'un joueur
Routes utiles au tableau de bord :
    GET /                         tableau de bord (templates/dashboard.html)
    GET /api/players/at-risk      joueurs encore actifs les plus a risque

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
from flask import Flask, abort, jsonify, render_template, request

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

CQL = {
    "metrics": "SELECT hour, players_online, avg_latency_ms, p95_latency_ms "
               "FROM metrics_by_region_hour WHERE region = ? AND day = ?",
    "counters": "SELECT day, sessions, matches, purchases, crashes, revenue_cents "
                "FROM counters_by_region_day WHERE region = ? AND day >= ? AND day <= ?",
    "player": "SELECT player_id, pseudo, country, region, platform, signup_date "
              "FROM players WHERE player_id = ?",
    "events": "SELECT event_ts, event_type, session_id, latency_ms "
              "FROM events_by_player_day WHERE player_id = ? AND day = ?",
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
    session, stmts = cassandra()
    player = session.execute(stmts["player"], (pid,)).one()
    if player is None:
        abort(404, "joueur inconnu")

    # Comme dans le notebook : un joueur inscrit pendant les derniers jours n'a pas
    # assez d'historique pour etre note -> pas de score, parcours d'accueil.
    window_end = datetime.combine(END + timedelta(days=1), time.min)
    if player.signup_date.date() >= (window_end - timedelta(days=MODEL["target_days"])).date():
        return jsonify({
            "player_id": str(pid), "pseudo": player.pseudo, "region": player.region,
            "platform": player.platform, "country": player.country,
            "churn_probability": None, "risk_level": "nouveau joueur",
            "message": f"inscrit le {player.signup_date.date()} : trop recent pour etre note "
                       "(parcours d'accueil dedie, comme dans le notebook)",
        })

    # Meme fenetre que le scoring du notebook : les N derniers jours de la periode
    window_start = window_end - timedelta(days=MODEL["window_days"])
    days = [(window_start + timedelta(days=i)).date() for i in range(MODEL["window_days"])]
    results = execute_concurrent_with_args(session, stmts["events"], [(pid, d) for d in days])
    events = rows_to_df(row for _, result in results for row in result)

    features = player_features(events, player, window_start, window_end)
    if np.isnan(features["avg_latency_ms"]):        # aucune mesure : moyenne de la region
        features["avg_latency_ms"] = region_latency()[player.region]
    x = pd.DataFrame([features])[MODEL["features"]]
    proba = float(MODEL["model"].predict_proba(x)[0, 1])
    # memes bornes que pd.cut dans le notebook : ]0 ; 0,3] faible, ]0,3 ; 0,6] moyen, au-dela eleve
    level = "faible" if proba <= 0.3 else "moyen" if proba <= 0.6 else "eleve"
    return jsonify({
        "player_id": str(pid), "pseudo": player.pseudo, "region": player.region,
        "platform": player.platform, "country": player.country,
        "window": {"start": window_start.date().isoformat(), "end": END.isoformat()},
        "churn_probability": round(proba, 4), "risk_level": level,
        "features": {k: (round(float(v), 3) if isinstance(v, float) else v) for k, v in features.items()},
        "explanation": explain(x),
        "model": {"type": "LogisticRegression (StandardScaler)", "trained_cutoff": MODEL["trained_cutoff"],
                  "target": f"aucune session pendant les {MODEL['target_days']} jours suivants"},
    })


@lru_cache(maxsize=1)
def region_latency() -> dict:
    stats = json.loads((ROOT / "output" / "stats_regions.json").read_text(encoding="utf-8"))
    return {r["region"]: r["avg_latency_ms"] for r in stats["regions"]}


# ---------------------------------------------------------------------------
# Liste des joueurs a risque (scores calcules par le notebook) et tableau de bord
# ---------------------------------------------------------------------------
@app.get("/api/players/at-risk")
def players_at_risk():
    limit = min(max(request.args.get("limit", default=10, type=int), 1), 50)
    # keep_default_na=False : sinon pandas lit la region "NA" (Amerique du Nord)
    # comme une valeur manquante et l'API renverrait NaN (JSON invalide).
    scores = pd.read_csv(ROOT / "output" / "churn_scores.csv", keep_default_na=False)
    if "days_since_last_session" in scores:          # campagne : joueurs encore actifs
        scores = scores[scores["days_since_last_session"] <= 7]
    top = scores.sort_values("churn_proba", ascending=False).head(limit)
    return jsonify([{"player_id": r.player_id, "pseudo": r.pseudo, "region": r.region,
                     "platform": r.platform, "churn_probability": round(float(r.churn_proba), 4)}
                    for r in top.itertuples()])


@app.get("/")
def dashboard():
    return render_template("dashboard.html", regions=REGIONS, start=START.isoformat(), end=END.isoformat())


if __name__ == "__main__":
    # 127.0.0.1 : accessible seulement depuis cette machine (serveur de developpement)
    app.run(host="127.0.0.1", port=5000, debug=False)

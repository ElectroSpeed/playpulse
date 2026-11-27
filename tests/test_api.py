"""Tests de l'API Flask (bonus). Necessitent le cluster demarre et le seed charge ;
sinon ils sont ignores (skip), les tests du generateur restant executables seuls.

Lancement : python -m pytest -q
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))


@pytest.fixture(scope="module")
def client():
    try:
        import app as webapp
        webapp.cassandra()                       # ouvre la connexion
    except Exception as exc:                     # cluster absent, modele non entraine...
        pytest.skip(f"API indisponible : {exc}")
    return webapp.app.test_client()


def test_metrics_region(client):
    res = client.get("/api/regions/eu/metrics?day=2026-11-14")
    assert res.status_code == 200
    body = res.get_json()
    assert body["region"] == "EU" and len(body["hourly"]) == 24
    assert len(body["daily"]) == 21 and body["day_totals"]["day"] == "2026-11-14"
    # heure locale = heure UTC + 1 en Europe
    assert all(h["hour_local"] == (h["hour_utc"] + 1) % 24 for h in body["hourly"])


def test_metrics_erreurs(client):
    assert client.get("/api/regions/MARS/metrics").status_code == 404
    assert client.get("/api/regions/EU/metrics?day=14-11-2026").status_code == 400
    assert client.get("/api/regions/EU/metrics?day=2030-01-01").status_code == 400


def test_churn_risk_erreurs(client):
    assert client.get("/api/players/pas-un-uuid/churn-risk").status_code == 400
    assert client.get("/api/players/00000000-0000-4000-8000-00000000dead/churn-risk").status_code == 404


def test_nouveau_joueur_non_note(client):
    """Comme dans le notebook, un inscrit des 5 derniers jours n'est pas note."""
    sys.path.insert(0, str(ROOT / "ingest"))
    import seed
    args = seed.parse_args([])
    players, _, _ = seed.generate(args)
    newcomer = next(p for p in players if p.signup_index >= args.days - 5)
    body = client.get(f"/api/players/{newcomer.player_id}/churn-risk").get_json()
    assert body["churn_probability"] is None and body["risk_level"] == "nouveau joueur"


def test_joueurs_a_risque_region_na_preservee(client):
    """Piege pandas : la chaine "NA" (Amerique du Nord) ne doit pas devenir NaN."""
    res = client.get("/api/players/at-risk?limit=50")
    assert res.status_code == 200
    rows = res.get_json()
    assert rows and all(r["region"] in {"EU", "NA", "ASIA", "SA", "OCE"} for r in rows)
    assert any(r["region"] == "NA" for r in rows)


def test_churn_risk_identique_au_notebook(client):
    """L'API recalcule les features en direct : elle doit retrouver le score du notebook."""
    scores = pd.read_csv(ROOT / "output" / "churn_scores.csv").head(40)
    compared = 0
    for row in scores.itertuples():
        body = client.get(f"/api/players/{row.player_id}/churn-risk").get_json()
        if body["features"]["n_sessions"] == 0:   # latence imputee differemment : on ne compare pas
            continue
        assert body["churn_probability"] == pytest.approx(row.churn_proba, abs=1e-3)
        compared += 1
    assert compared >= 30

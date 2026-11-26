"""Export JSON des statistiques par region (lecture des tables d'agregats).

    python ingest/export_json.py                     # -> output/stats_regions.json
    python -m json.tool output/stats_regions.json    # verification : JSON valide

Sources (une lecture par partition, aucun ALLOW FILTERING) :
  players_by_region       1 partition par region      -> joueurs, plateformes
  counters_by_region_day  1 partition par region      -> sessions, parties, achats, crashs, CA
  metrics_by_region_hour  1 partition par (region, jour) -> joueurs connectes, latence
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from uuid import UUID

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingest"))
from db import get_session  # noqa: E402

REGIONS = ["EU", "NA", "ASIA", "SA", "OCE"]


def json_default(obj):
    """json.dumps ne sait pas serialiser ces types renvoyes par le driver :
    on les convertit explicitement (sinon TypeError: not JSON serializable)."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()                      # '2026-11-22'
    if isinstance(obj, Decimal):
        return float(obj)                           # montant en euros
    if isinstance(obj, UUID):
        return str(obj)
    raise TypeError(f"Type non serialisable : {type(obj).__name__}")


def load_manifest() -> dict:
    """Periode et decalages horaires ecrits par seed.py (valeurs par defaut sinon)."""
    path = ROOT / "output" / "seed_manifest.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"start_date": "2026-11-02", "end_date": "2026-11-22",
            "utc_offsets": {"EU": 1, "NA": -5, "ASIA": 8, "SA": -3, "OCE": 10}}


def region_stats(session, region: str, start: date, end: date, utc_offset: int) -> dict:
    players = list(session.execute(
        "SELECT player_id, platform FROM players_by_region WHERE region = %s", (region,)))
    counters = list(session.execute(
        "SELECT day, sessions, matches, purchases, crashes, revenue_cents FROM counters_by_region_day "
        "WHERE region = %s AND day >= %s AND day <= %s", (region, start, end)))

    # Courbes horaires : une partition (region, jour) par jour de la periode
    hours = []
    day = start
    while day <= end:
        hours += list(session.execute(
            "SELECT day, hour, players_online, avg_latency_ms, p95_latency_ms "
            "FROM metrics_by_region_hour WHERE region = %s AND day = %s", (region, day)))
        day += timedelta(days=1)

    # Latence moyenne ponderee par le nombre de joueurs connectes (une heure
    # avec 30 joueurs compte plus qu'une heure avec 1 joueur).
    weighted = [(h.avg_latency_ms, h.players_online) for h in hours if h.avg_latency_ms is not None]
    total_weight = sum(w for _, w in weighted) or 1
    peak = max(hours, key=lambda h: h.players_online)

    totals = Counter()
    for row in counters:
        for col in ("sessions", "matches", "purchases", "crashes", "revenue_cents"):
            totals[col] += getattr(row, col) or 0

    return {
        "region": region,
        "players": len(players),
        "players_by_platform": dict(Counter(p.platform for p in players)),
        "sessions": totals["sessions"],
        "matches": totals["matches"],
        "purchases": totals["purchases"],
        "crashes": totals["crashes"],
        "crash_rate_per_match": round(totals["crashes"] / totals["matches"], 4) if totals["matches"] else None,
        "revenue_eur": Decimal(totals["revenue_cents"]) / 100,
        "avg_latency_ms": round(sum(lat * w for lat, w in weighted) / total_weight, 1),
        "median_hourly_p95_latency_ms": round(median(h.p95_latency_ms for h in hours
                                                     if h.p95_latency_ms is not None), 1),
        "peak_players_online": peak.players_online,
        # le driver renvoie les colonnes "date" en cassandra.util.Date : .date()
        # les convertit en datetime.date, que json_default sait serialiser
        "peak_at_utc": datetime.combine(peak.day.date(), datetime.min.time()) + timedelta(hours=peak.hour),
        "peak_hour_local": (peak.hour + utc_offset) % 24,
        "daily": [{"day": r.day.date(), "sessions": r.sessions, "matches": r.matches,
                   "purchases": r.purchases, "crashes": r.crashes}
                  for r in sorted(counters, key=lambda r: r.day.date())],
    }


def main(argv=None) -> int:
    manifest = load_manifest()
    parser = argparse.ArgumentParser(description="Exporte les statistiques par region en JSON.")
    parser.add_argument("--start", type=date.fromisoformat, default=date.fromisoformat(manifest["start_date"]))
    parser.add_argument("--end", type=date.fromisoformat, default=date.fromisoformat(manifest["end_date"]))
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "stats_regions.json")
    parser.add_argument("--contact-points", default=None)
    args = parser.parse_args(argv)

    session = get_session(contact_points=args.contact_points)
    regions = [region_stats(session, r, args.start, args.end, manifest["utc_offsets"][r]) for r in REGIONS]
    session.cluster.shutdown()

    report = {
        "generated_at": datetime.now().replace(microsecond=0),
        "period": {"start": args.start, "end": args.end},
        "totals": {
            "players": sum(r["players"] for r in regions),
            "sessions": sum(r["sessions"] for r in regions),
            "matches": sum(r["matches"] for r in regions),
            "revenue_eur": sum(r["revenue_eur"] for r in regions),
        },
        "regions": regions,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, default=json_default, indent=2, ensure_ascii=False)
    json.loads(text)                                  # auto-verification : JSON relisible
    args.output.write_text(text, encoding="utf-8")
    size = f"{len(text):,}".replace(",", " ")
    print(f"Export ecrit : output/{args.output.name} ({size} octets, {len(regions)} regions)")
    for r in regions:
        print(f"  {r['region']:<5} {r['players']:>4} joueurs  {r['matches']:>5} parties  "
              f"latence {r['avg_latency_ms']:>6.1f} ms  CA {r['revenue_eur']:>8.2f} EUR  "
              f"pic {r['peak_players_online']} joueurs a {r['peak_hour_local']}h locale")
    return 0


if __name__ == "__main__":
    sys.exit(main())

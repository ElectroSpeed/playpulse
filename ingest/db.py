"""Connexion a Cassandra partagee par les scripts (seed, export, stream, API web).

Le cluster Docker publie les deux noeuds sur la machine hote :
    noeud 1 -> 127.0.0.1:9042      noeud 2 -> 127.0.0.1:9043
On donne les deux comme points de contact : si un noeud est arrete, le driver
se connecte a l'autre (demonstration de la haute disponibilite).

Variables d'environnement (facultatives) :
    PLAYPULSE_CONTACT_POINTS="127.0.0.1:9042,127.0.0.1:9043"
"""
from __future__ import annotations

import os

import pandas as pd
from cassandra import ConsistencyLevel
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, Session
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

DEFAULT_CONTACT_POINTS = "127.0.0.1:9042,127.0.0.1:9043"
DEFAULT_KEYSPACE = "playpulse"
LOCAL_DC = "dc1"


def parse_contact_points(raw: str | None = None) -> list[tuple[str, int]]:
    """Transforme "h1:p1,h2:p2" en [("h1", p1), ("h2", p2)]."""
    raw = raw or os.environ.get("PLAYPULSE_CONTACT_POINTS", DEFAULT_CONTACT_POINTS)
    points = []
    for item in raw.split(","):
        host, _, port = item.strip().partition(":")
        points.append((host, int(port or 9042)))
    return points


def get_session(keyspace: str | None = DEFAULT_KEYSPACE,
                contact_points: str | None = None,
                consistency: str = "ONE") -> Session:
    """Ouvre une session Cassandra sur le keyspace demande.

    - TokenAwarePolicy : chaque requete part directement vers un noeud qui
      possede la partition visee (pas de saut supplementaire via un coordinateur).
    - consistency : niveau de coherence par defaut (ONE, QUORUM, ALL...).
    """
    profile = ExecutionProfile(
        load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=LOCAL_DC)),
        consistency_level=ConsistencyLevel.name_to_value[consistency.upper()],
        request_timeout=30,
    )
    cluster = Cluster(contact_points=parse_contact_points(contact_points),
                      execution_profiles={EXEC_PROFILE_DEFAULT: profile},
                      connect_timeout=10)
    return cluster.connect(keyspace)


def rows_to_df(result) -> pd.DataFrame:
    """Convertit le resultat d'un SELECT (lignes "namedtuple") en DataFrame."""
    rows = list(result)
    if rows:
        return pd.DataFrame(rows)
    return pd.DataFrame(columns=list(getattr(result, "column_names", None) or []))

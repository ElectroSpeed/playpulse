# PlayPulse — Note de cadrage (jalon intermédiaire)

**Projet Python & Cassandra, M1 Expert IT, La Horde / École de Turing (UC D43)**
Auteur : Thomas ESPOSITO (projet réalisé seul) · Dépôt : [github.com/ElectroSpeed/playpulse](https://github.com/ElectroSpeed/playpulse)

## 1. Membres et rôles

Projet réalisé seul : Thomas ESPOSITO prend en charge tous les rôles demandés par le sujet :
- modèle CQL ;
- cluster ;
- ingestion ;
- analyse ;
- carte ;
- machine learning.

## 2. Requêtes du studio (démarche query-first)

| # | Requête, écrite en clair |
|---|---|
| Q1 | Afficher le profil d'un joueur à partir de son identifiant |
| Q2 | Afficher l'historique d'un joueur pour un jour donné, du plus récent au plus ancien |
| Q3 | Afficher ce qu'un joueur a fait entre deux instants d'une journée |
| Q4 | Afficher les N derniers événements d'un joueur pour un jour donné |
| Q5 | Conserver des logs de debug d'un joueur pendant une durée limitée (expiration automatique) |
| Q6 | Tracer la courbe horaire des joueurs connectés et de la latence (moyenne, p95) d'une région pour un jour |
| Q7 | Compter les sessions, parties, achats, crashs et le chiffre d'affaires par région et par jour, sur une période |
| Q8 | Lister les joueurs d'une région, éventuellement d'une plateforme |

## 3. Schéma Cassandra

Keyspace `playpulse` : `NetworkTopologyStrategy` avec `{'dc1': 2}`.
- Chaque ligne est stockée sur les 2 nœuds.
- La stratégie tient compte des datacenters et racks annoncés par le snitch, et permettrait d'ajouter un datacenter par zone géographique.

| Table | Clé de partition | Clé de clustering | Requêtes servies | Justification |
|---|---|---|---|---|
| `players` | `player_id` | — | Q1 | Une partition par joueur, lecture directe |
| `events_by_player_day` | `(player_id, day)` | `event_ts DESC` | Q2, Q3, Q4, Q5 | Le jour borne la taille de la partition, l'UUID répartit les écritures. L'ordre décroissant sert « les N derniers » (`LIMIT`) et les plages temporelles |
| `metrics_by_region_hour` | `(region, day)` | `hour ASC` | Q6 | 24 lignes par partition, la courbe d'une journée en une seule lecture |
| `counters_by_region_day` | `region` | `day DESC` | Q7 | Table de compteurs dédiée (pas de mélange avec des colonnes normales), une période en une seule lecture |
| `players_by_region` | `region` | `platform, player_id` | Q8 | Évite `ALLOW FILTERING` sur `players`. Écrite avec `players` dans un `BATCH` logged |

Aucune requête du modèle n'utilise `ALLOW FILTERING`.

**Requête non servie** : « tous les événements d'une région sur un mois ». Si le besoin existait, on ajouterait une table `((region, day, bucket), event_ts, player_id)`, jamais une partition `region` seule.

## 4. État des livrables du jalon

| Livrable | Fichier | État |
|---|---|---|
| Première version du seed (joueurs et événements) | `ingest/seed.py` | Paramétrable (`--players 300 --days 21 --seed 42`). Insertion par requêtes préparées et `execute_concurrent_with_args` |
| Cluster de 2 nœuds | `docker-compose.yml`, `scripts/cluster.sh` | Nœud seed et nœud 2 (démarre après le seed grâce au healthcheck). Le script attend 2 nœuds `UN` puis applique le schéma |
| Schéma | `cql/schema.cql` | Keyspace RF = 2 et 5 tables, chacune commentée avec la requête qu'elle sert |

## 5. Suite prévue

| Période | Travail |
|---|---|
| Après le jalon | Réalisme du seed : pics de 18h à 23h en heure locale, latence par région, décrocheurs |
| Puis | Palette de requêtes CQL et démonstration de la réplication (ONE contre QUORUM) |
| Ensuite | Notebook d'analyse, carte Folium, export JSON, puis notebook de churn (annexe B) |
| Fin novembre | README, préparation de la soutenance, diaporama, bonus Flask |

Le planning détaillé se trouve dans `docs/planification.md`.

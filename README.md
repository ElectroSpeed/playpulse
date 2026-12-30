# PlayPulse — stocker et analyser la télémétrie d'un jeu en ligne

Projet Python & Cassandra — Mastère Expert IT, Applications intelligentes et Big Data (M1), La Horde / École de Turing.
Projet de data sciences, UC D43.

PlayPulse remplace les fichiers de logs d'un studio de jeu par un **cluster Apache Cassandra de 2 nœuds**.
Le projet simule la télémétrie de 300 joueurs pendant 21 jours, puis l'**analyse** en Python (pandas, Jupyter, Folium).
Il **prédit l'abandon des joueurs** (churn) avec scikit-learn et se termine par une recommandation au studio.

| Partie du sujet | Livrable |
|---|---|
| §3.1 Génération des données | [`ingest/seed.py`](ingest/seed.py) |
| §3.2 Cassandra / CQL | [`cql/schema.cql`](cql/schema.cql), [`cql/queries.cql`](cql/queries.cql), [`docker-compose.yml`](docker-compose.yml), [`scripts/cluster.sh`](scripts/cluster.sh) |
| §3.3 Analyse de données | [`notebooks/01_analyse.ipynb`](notebooks/01_analyse.ipynb), [`ingest/export_json.py`](ingest/export_json.py), [`output/carte_regions.html`](output/carte_regions.html) |
| §3.4 Machine learning | [`notebooks/02_churn.ipynb`](notebooks/02_churn.ipynb) |
| Soutenance | [`PlayPulse_presentation.pptx`](docs/diaporama/PlayPulse_presentation.pptx) ([PDF](docs/diaporama/PlayPulse_presentation.pdf)), [`docs/soutenance.md`](docs/soutenance.md) : réponses aux 10 questions, fichier et ligne à montrer |

## Sommaire

1. [Équipe et rôles](#équipe-et-rôles)
2. [Structure du dépôt](#structure-du-dépôt)
3. [Installation](#installation)
4. [Lancement du cluster](#lancement-du-cluster)
5. [Ordre d'exécution des scripts](#ordre-dexécution-des-scripts)
6. [Captures d'écran](#captures-décran)
7. [Modèle de données query-first](#modèle-de-données-query-first)
8. [Réalisme du seed](#réalisme-du-seed)
9. [Requêtes CQL, réplication et cohérence](#requêtes-cql-réplication-et-cohérence)
10. [Résultats de l'analyse](#résultats-de-lanalyse)
11. [Modèle de churn et recommandation](#modèle-de-churn-et-recommandation)
12. [Reproductibilité](#reproductibilité)
13. [Bonus : API Flask et tableau de bord](#bonus--api-flask-et-tableau-de-bord)
14. [Comparaison avec MongoDB](#comparaison-avec-mongodb)
15. [Difficultés et axes d'amélioration](#difficultés-et-axes-damélioration)
16. [Usage de l'IA générative](#usage-de-lia-générative)

---

## Équipe et rôles

Auteur : **Thomas ESPOSITO** (GitHub : ElectroSpeed). Le projet est **individuel** : la consigne a changé après la publication du sujet, et le document (v5), qui parle encore de binômes, n'a pas été mis à jour. L'auteur prend donc en charge les six rôles.
Le dépôt a été produit avec Claude Code, surtout pendant une session de travail principale les 26 et 27 novembre, puis repris le 28 décembre (voir [Usage de l'IA générative](#usage-de-lia-générative)). Les commits sont donc rapprochés dans le temps, et ils ont tous le même auteur, ce qui est normal pour un projet individuel.

| Rôle demandé par le sujet | Responsable | Fichiers principaux |
|---|---|---|
| Modèle CQL (query-first, clés, requêtes) | Thomas ESPOSITO | `cql/schema.cql`, `cql/queries.cql` |
| Cluster (Docker, réplication, cohérence) | Thomas ESPOSITO | `docker-compose.yml`, `scripts/cluster.sh`, `scripts/replication_demo.sh` |
| Ingestion (génération, insertion) | Thomas ESPOSITO | `ingest/seed.py`, `ingest/db.py`, `tests/test_seed.py` |
| Analyse (pandas, graphiques, export JSON) | Thomas ESPOSITO | `notebooks/01_analyse.ipynb`, `ingest/export_json.py` |
| Carte (Folium) | Thomas ESPOSITO | `notebooks/01_analyse.ipynb` §6, `output/carte_regions.html` |
| Machine learning (churn) | Thomas ESPOSITO | `notebooks/02_churn.ipynb` |
| Bonus : API Flask et tableau de bord | Thomas ESPOSITO | `web/app.py`, `web/templates/dashboard.html`, `tests/test_api.py` |

## Structure du dépôt

```
playpulse/
├── README.md                     ce document
├── CLAUDE.md                     contexte pour reprendre le projet avec Claude Code
├── docker-compose.yml            cluster Cassandra 5.0 : cassandra1 (seed) + cassandra2
├── requirements.txt              dépendances Python, versions figées
├── scripts/
│   ├── cluster.sh                démarre le cluster, attend 2 nœuds UN, nodetool status, applique le schéma
│   ├── run_queries.sh            exécute cql/queries.cql dans cqlsh (démonstration)
│   ├── run_queries.py            idem, chaque requête suivie de son résultat -> docs/queries_output.md
│   ├── replication_demo.sh       arrêt d'un nœud : lecture/écriture en ONE puis en QUORUM
│   ├── setup.ps1                 installation de l'environnement (Windows)
│   └── build_docs.py             génère les PDF (note de cadrage, diaporama)
├── cql/
│   ├── schema.cql                keyspace (NetworkTopologyStrategy, RF = 2) et 5 tables commentées
│   └── queries.cql               palette de requêtes commentées (plage, LIMIT, TTL, compteurs, BATCH, ALLOW FILTERING)
├── ingest/
│   ├── seed.py                   §3.1 : génère la télémétrie et l'insère (requêtes préparées, asynchrone)
│   ├── export_json.py            §3.3 : statistiques par région -> output/stats_regions.json
│   └── db.py                     connexion Cassandra commune aux scripts
├── notebooks/
│   ├── 01_analyse.ipynb          §3.3 : qualité, indicateurs, 9 graphiques commentés, carte, JSON (exécuté)
│   └── 02_churn.ipynb            §3.4 : features, cible, baseline, régression logistique, recommandation (exécuté)
├── output/
│   ├── carte_regions.html        carte Folium (joueurs actifs + latence)
│   ├── stats_regions.json        export JSON valide
│   ├── seed_manifest.json        paramètres du jeu de données (période, graine...)
│   ├── churn_model.joblib        modèle entraîné
│   └── churn_scores.csv          risque de churn des joueurs
├── web/
│   ├── app.py                    bonus : API Flask (2 routes du sujet) + tableau de bord
│   └── templates/dashboard.html  tableau de bord Chart.js
├── tests/
│   ├── test_seed.py              13 tests du générateur (reproductibilité et réalisme)
│   └── test_api.py               9 tests de l'API (ignorés si le cluster est arrêté)
└── docs/
    ├── soutenance.md             réponses aux 10 questions du jury, plan de la démonstration
    ├── planification.md          planning prévisionnel (Gantt), déroulé réel, découpage en sessions IA
    ├── note_de_cadrage.md / .pdf jalon du 13/11 (2 pages)
    ├── diaporama/                support du 4 janvier : PlayPulse_presentation.pptx et .pdf ; version HTML de novembre : PlayPulse_soutenance
    ├── queries_output.md         sortie commentée de queries.cql
    ├── queries_output.txt        sortie brute de cqlsh
    ├── replication_demo_output.txt
    ├── validation/               journaux de la validation complète depuis zéro
    └── img/                      graphiques et captures d'écran
```

## Installation

**Prérequis** : Docker Desktop (environ 3 Go de RAM libres pour 2 nœuds), Git Bash (pour les scripts `.sh` sous Windows)
et Python 3.12.

```powershell
git clone https://github.com/ElectroSpeed/playpulse.git playpulse
cd playpulse
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
.\.venv\Scripts\Activate.ps1
```

`scripts/setup.ps1` crée le `.venv`, installe `requirements.txt`, vérifie Docker et télécharge l'image `cassandra:5.0.9`. Pour le faire à la main : `python -m venv .venv`, puis `.\.venv\Scripts\Activate.ps1` et `pip install -r requirements.txt`.

> Python 3.12 a supprimé le module `asyncore` dont le driver Cassandra a besoin sous Windows.
> `requirements.txt` installe donc `pyasyncore`, qui le remplace. Gardez le projet dans un chemin court
> (par exemple `C:\Users\<vous>\Projets\playpulse`) : Windows refuse de charger les extensions du driver
> quand le chemin dépasse 260 caractères.

## Lancement du cluster

Depuis **Git Bash**, à la racine du dépôt :

```bash
./scripts/cluster.sh
```

Le script :
1. lance `docker compose up -d` : le nœud 2 ne démarre qu'une fois le nœud seed *healthy* (`depends_on` + `healthcheck`) ;
2. **attend vraiment les 2 nœuds**, en vérifiant en boucle `nodetool status` (2 lignes `UN`) puis que cqlsh répond sur chaque nœud ;
3. affiche `nodetool status` et `nodetool describecluster` ;
4. applique `cql/schema.cql`.

Résultat attendu : **2 nœuds `UN` (Up/Normal)**, chacun possédant 100 % des données (RF = 2).

Autres commandes : `./scripts/cluster.sh status | schema | cqlsh | stop | reset` (`reset` supprime aussi les volumes).
Les ports CQL sont publiés sur `127.0.0.1:9042` (nœud 1) et `127.0.0.1:9043` (nœud 2).

## Ordre d'exécution des scripts

Depuis la racine du dépôt, avec l'environnement virtuel activé :

| # | Commande | Rôle | Durée |
|---|---|---|---|
| 1 | `./scripts/cluster.sh` (Git Bash) | cluster 2 nœuds et schéma | 2 à 3 min au premier lancement |
| 2 | `python ingest/seed.py --reset` | génère et insère 300 joueurs × 21 jours | environ 10 s |
| 3 | `./scripts/run_queries.sh` ou `python scripts/run_queries.py` | palette de requêtes CQL | quelques secondes |
| 4 | `./scripts/replication_demo.sh` (option `quick`) | arrêt d'un nœud, ONE contre QUORUM | environ 3 min (1 min en `quick`) |
| 5 | `jupyter nbconvert --to notebook --execute --inplace notebooks/01_analyse.ipynb` | analyse, graphiques, carte, export JSON | environ 30 s |
| 6 | `jupyter nbconvert --to notebook --execute --inplace notebooks/02_churn.ipynb` | modèle de churn | environ 15 s |
| 7 | `python ingest/export_json.py` puis `python -m json.tool output/stats_regions.json` | export seul et vérification | 1 s |
| 8 | `python -m pytest -q` | 22 tests : générateur (sans Cassandra) et API | 5 s |
| 9 | `python web/app.py` puis http://127.0.0.1:5000 | bonus : API et tableau de bord | — |

- **`--reset` est indispensable pour rejouer le seed** : il vide les tables avant d'insérer. Sans lui, les compteurs s'additionneraient, car un `UPDATE n = n + x` n'est pas idempotent. Le script prévient s'il trouve déjà des compteurs.
- `python ingest/seed.py --dry-run` génère et affiche les statistiques sans toucher à Cassandra.
- Autres paramètres : `--players`, `--days`, `--start AAAA-MM-JJ`, `--seed`, `--churn-share`, `--consistency`, `--concurrency`.
- **Connexion** : les notebooks et les scripts lisent `PLAYPULSE_CONTACT_POINTS` (par défaut `127.0.0.1:9042,127.0.0.1:9043`). Si le cluster n'est pas démarré, la première cellule s'arrête avec un message qui indique quoi lancer.
- On peut aussi ouvrir les notebooks dans Jupyter Lab (`jupyter lab`) avec l'environnement virtuel activé.

## Captures d'écran

Les quatre captures « terminal » sont des rendus des sorties réelles enregistrées dans [`docs/validation/`](docs/validation/) et [`docs/replication_demo_output.txt`](docs/replication_demo_output.txt). La carte est une capture du fichier HTML ouvert dans un navigateur, les graphiques sont ceux du notebook.

| Cluster : 2 nœuds UN | Seed : temps d'insertion et statistiques |
|---|---|
| ![nodetool status](docs/img/capture_cluster.png) | ![seed](docs/img/capture_seed.png) |

| Réplication : nœud arrêté, ONE contre QUORUM | Carte Folium |
|---|---|
| ![réplication](docs/img/capture_replication.png) | ![carte](docs/img/carte_regions.png) |

| Pics horaires en heure locale (G2) | Joueurs actifs par jour (G1) |
|---|---|
| ![G2](docs/img/g2_pics_horaires_local.png) | ![G1](docs/img/g1_dau.png) |

| Matrices de confusion | Coefficients du modèle |
|---|---|
| ![confusion](docs/img/churn_matrices_confusion.png) | ![coefficients](docs/img/churn_coefficients.png) |

## Modèle de données query-first

On part des **requêtes du studio**, puis on crée les tables qui y répondent en lisant **une seule partition**, sans `ALLOW FILTERING`.

| # | Requête du studio (en clair) | Table | Clé de partition | Clé de clustering |
|---|---|---|---|---|
| Q1 | Afficher le profil d'un joueur | `players` | `player_id` | — |
| Q2 | Afficher l'historique d'un joueur pour un jour donné | `events_by_player_day` | `(player_id, day)` | `event_ts DESC` |
| Q3 | Afficher ce qu'un joueur a fait entre deux instants d'une journée | `events_by_player_day` | `(player_id, day)` | plage sur `event_ts` |
| Q4 | Afficher les N derniers événements d'un joueur pour un jour donné (au-delà, on lit les jours précédents un par un) | `events_by_player_day` | `(player_id, day)` | `LIMIT N` (tri DESC) |
| Q5 | Garder les logs de debug d'un joueur quelques jours seulement | `events_by_player_day` | `(player_id, day)` | `USING TTL` |
| Q6 | Tracer la courbe horaire des joueurs connectés et de la latence (moyenne, p95) d'une région un jour donné | `metrics_by_region_hour` | `(region, day)` | `hour ASC` |
| Q7 | Compter les parties, achats, crashs et le chiffre d'affaires par région et par jour, sur une période | `counters_by_region_day` (compteurs) | `region` | `day DESC` |
| Q8 | Lister les joueurs d'une région, éventuellement d'une plateforme | `players_by_region` | `region` | `platform, player_id` |

- **4 tables répondent aux besoins du studio** : `players`, `events_by_player_day`, `metrics_by_region_hour` et `counters_by_region_day`. La 5e, `players_by_region`, est la table demandée au §3.2.4 pour **éviter `ALLOW FILTERING`** sur `players`. Elle sert aussi de cible au `BATCH` logged entre tables et à charger les joueurs région par région dans les notebooks.
- **`(player_id, day)` est une partition composite.** Le jour borne la taille de la partition : sans lui, un joueur actif accumulerait ses événements à l'infini. `player_id` répartit les écritures sur tout l'anneau. Une partition par région, ou par jour seul, serait une *hot partition* sans limite de taille.
- **`event_ts DESC`** : les N derniers événements correspondent aux N premières lignes, et une plage horaire est une tranche contiguë de la partition.
- **Compteurs dans une table dédiée** : Cassandra interdit de mélanger colonnes `counter` et colonnes normales hors clé. Un compteur s'incrémente sans lecture préalable. Il n'accepte ni `INSERT` ni TTL. S'il est groupé dans un batch, ce doit être un `BEGIN COUNTER BATCH`, car un batch logged le refuse.
- **Keyspace** : `NetworkTopologyStrategy` avec `{'dc1': 2}`. `dc1` est exactement le nom affiché par `nodetool status`. Chaque ligne existe sur les 2 nœuds. C'est la stratégie recommandée en production : elle connaît datacenters et racks, et permettrait d'ajouter un datacenter par zone géographique. `SimpleStrategy` ignore la topologie.
- **Requête non servie : « tous les événements d'une région sur un mois ».** Il faudrait lire chaque (joueur, jour) de la région. Si ce besoin devenait fréquent, on ajouterait `events_by_region_day` avec `PRIMARY KEY ((region, day, bucket), event_ts, player_id)`, jamais une partition `region` seule. Le détail est en fin de `schema.cql`.
- **Pas de type défini par l'utilisateur (UDT).** Le §3.2.2 parle de « tables et types ». Les types natifs suffisent ici : `uuid`, `text`, `date`, `timestamp`, `int`, `double`, `decimal` et `counter`. Aucune donnée du sujet n'est un groupe de champs toujours lus ensemble, et plusieurs champs servent de clé (`region`, `day`, `platform`). Un UDT ne peut entrer dans une clé que s'il est `frozen`, c'est-à-dire réécrit en bloc à chaque modification : il compliquerait le modèle sans servir aucune requête.

## Réalisme du seed

`ingest/seed.py` est autonome et paramétrable. Valeurs par défaut : `--players 300 --days 21 --start 2026-11-02 --seed 42`.
Les horodatages sont stockés **en UTC** ; **`day` est le jour UTC** de l'événement.

**Volumes produits (graine 42)**

| Élément | Volume |
|---|---|
| Joueurs | 300 |
| Période | 21 jours, du 02/11 au 22/11/2026 (3 semaines complètes) |
| Sessions | 5 050 |
| Événements | **37 263** (5 050 login, 13 586 match_start, 13 289 match_end, 288 purchase, 297 crash, 4 753 logout) |
| Métriques horaires | 2 520 lignes |
| Compteurs | 105 lignes |
| Insertion | environ 7,6 s |

**Ce qui rend les données réalistes, et où le trouver dans le code**

| Exigence | Implémentation | Résultat mesuré |
|---|---|---|
| Pics horaires | L'heure de début est tirée dans l'heure **locale** du joueur (`HOURLY_WEIGHTS_*`), puis convertie en UTC (`generate_sessions`). Simplification : un décalage fixe par région, sans heure d'été (EU +1, NA −5, SA −3, ASIA +8, OCE +10). | 59 à 64 % des sessions entre 18h et minuit, heure locale, pic à 20h-22h dans **les 5 régions** (G2) |
| Week-end | `WEEKDAY_FACTOR`, plus des après-midi plus actifs le week-end | samedi 318 sessions, dimanche 290, contre 199 à 241 en semaine |
| Régions inégales | `REGIONS[...]["share"]` | EU 44 %, NA 27 %, ASIA 14 %, SA 9 %, OCE 5 % |
| Latence par région | Loi normale par région (`random.gauss`) + surcoût mobile + pics de lag | moyenne EU 48 ms → OCE 131 ms ; écart-type global 36 ms |
| Sessions cohérentes | `simulate_session` : login → 1 à N parties (`match_start` puis `match_end`) → logout. Un crash coupe la session. | 100 % des sessions commencent par login ; les sessions sans logout sont exactement les 297 sessions crashées |
| Durée et score plausibles | Durée selon le mode de jeu (quick 7 min, ranked 21 min...) ; score selon le niveau du joueur et la durée | partie : moyenne 1 036 s, médiane 1 117 s |
| Crashs | probabilité par partie : mobile 4,5 %, PC 1,2 %, console 0,8 % | mobile 4,3 % des parties contre 1 % |
| Achats rares | 1 à 2,5 % de chances après une partie ; `amount_eur` rempli **uniquement** pour un achat | 288 achats, un pour 47 parties |
| Décrocheurs | 20 % de décrocheurs programmés, dont l'activité **baisse progressivement** puis s'arrête à des jours variés (`activity_factor`). Les crashs et le lag peuvent aussi faire décrocher (`apply_frustration`) : 17 joueurs après un crash, 4 après du lag. | **26 %** des joueurs s'arrêtent avant la fin ; DAU −23 % entre la 1re et la 3e semaine |
| Bruit (churn non trivial) | Fidèles qui arrêtent d'un coup (6) ou font une pause (13), décrocheurs qui reviennent (8), inscrits pendant la période (28, dont 5 dans les 5 derniers jours) | le modèle plafonne à 84 % d'exactitude, sans fuite |
| Anomalies à nettoyer | 0,2 % de latences absentes, 0,25 % de valeurs sentinelles 9 999 ms (timeout) | traitées dans le notebook 01, section 3 |
| Reproductibilité | `random.Random(seed)` et `numpy.random.default_rng(seed)` ; UUID tirés du générateur, et non `uuid4()` ; date de début fixe | même commande, mêmes données, mêmes UUID |

- **`segment` (fidèle, occasionnel, décrocheur)** est stocké dans `players` comme le demande le §3.1, mais il ne sert qu'à la génération. Le notebook de churn charge les joueurs depuis `players_by_region`, qui ne contient pas `segment`, et un `assert` vérifie qu'il n'est pas une feature.
- **Insertion** :
  - requêtes préparées (`session.prepare`) ;
  - `execute_concurrent_with_args`, avec 64 requêtes en vol ;
  - un petit `BATCH LOGGED` par joueur pour écrire `players` et `players_by_region` ensemble ;
  - les colonnes sans objet sont envoyées en `UNSET`, donc sans *tombstone*.

  Le script affiche le temps d'insertion par table, puis les statistiques descriptives : moyenne, écart-type, min, max et médiane de la latence et de la durée des parties, et le nombre d'événements par type.

## Requêtes CQL, réplication et cohérence

[`cql/queries.cql`](cql/queries.cql) est commenté section par section. Sa sortie se trouve dans [`docs/queries_output.md`](docs/queries_output.md).

| Exigence du sujet | Section de `queries.cql` |
|---|---|
| Lecture par clé composite (joueur, jour) | §2 |
| Plage temporelle `event_ts >= … AND event_ts < …` | §3 |
| Clustering order : N derniers avec `LIMIT`, ordre inversé avec `ORDER BY ASC` | §4 |
| `USING TTL` + vérification par `TTL()` et `WRITETIME()`, explication des tombstones | §5 |
| Compteurs : `UPDATE … SET n = n + 1`, puis plusieurs compteurs groupés dans un `BEGIN COUNTER BATCH` | §7 |
| `BATCH` logged entre deux tables, `BATCH` sur une seule partition, quand ne pas l'utiliser | §9 |
| Une requête `ALLOW FILTERING` expliquée (scan complet), puis la table qui l'évite (et l'alternative index SAI) | §10 |

**Réplication** ([`scripts/replication_demo.sh`](scripts/replication_demo.sh), sortie dans [`docs/replication_demo_output.txt`](docs/replication_demo_output.txt))

1. `nodetool getendpoints` : la partition (joueur, jour) est sur les **2 nœuds**.
2. Nœud 2 arrêté : lecture en **`CONSISTENCY ONE` → OK** (44 lignes), car la réplique du nœud 1 suffit.
3. Lecture en **`CONSISTENCY QUORUM` → `Unavailable`** (`required_replicas: 2, alive_replicas: 1`). Une **écriture en QUORUM** échoue de la même façon.
4. Écriture en ONE pendant la panne : acceptée. Le nœud 1 garde un *hint* et le rejoue au retour du nœud 2.
5. Preuve : on arrête le nœud 1 et on lit **sur le nœud 2 seul**. Les données du seed **et** la ligne écrite pendant sa panne sont présentes.

**Pourquoi QUORUM échoue.** Avec RF = 2, QUORUM = ⌊2/2⌋ + 1 = **2 répliques**. Avec un nœud arrêté, la condition est impossible à remplir. Cassandra refuse plutôt que de garantir une cohérence qu'il ne peut pas assurer : c'est le comportement attendu, pas un défaut à corriger.
- ONE privilégie la **disponibilité**.
- QUORUM garantit la **cohérence**, car W + R > RF. Avec RF = 2, il ne tolère aucune panne ; il faudrait RF = 3 pour garder QUORUM avec un nœud tombé.

## Résultats de l'analyse

Détail et graphiques commentés : [`notebooks/01_analyse.ipynb`](notebooks/01_analyse.ipynb). Chargement : 6 300 partitions (joueur, jour) lues en parallèle, en 3 s environ.

| Indicateur | Valeur |
|---|---|
| Joueurs actifs par jour (DAU) | 141 en moyenne ; 160 → 139 → 123 sur les 3 semaines ; +18 % le week-end |
| Durée moyenne de session | 50,1 min (médiane 45,2 min), 2,7 parties |
| Rétention J+1 / J+7 | **63,2 % / 53,8 %** ; J+7 : EU 56 %, ASIA 57 %, NA 52 %, SA 50 %, **OCE 36 %** (la latence n'explique pas tout : l'ASIA retient autant que l'EU) |
| Taux de crash par partie | **mobile 4,30 %**, console 1,08 %, PC 0,95 % |
| Latence moyenne (p95) | EU 48 (75) ms, NA 62 (93), ASIA 87 (120), SA 109 (151), **OCE 131 (187)** |
| Chiffre d'affaires | 1 603 EUR, 288 achats |

**Définition de la rétention J+k** : moyenne, sur tous les jours *d* de la période, de la part des joueurs actifs le jour *d* qui sont encore actifs le jour *d + k*.

Neuf graphiques commentés (G1 à G9) ; **G2 montre les pics horaires en heure locale**. La carte Folium est dans [`output/carte_regions.html`](output/carte_regions.html) et l'export JSON dans [`output/stats_regions.json`](output/stats_regions.json), validé par `python -m json.tool`.

**Latence : notebook et JSON ne calculent pas la même moyenne.** Le tableau ci-dessus et le notebook moyennent toutes les mesures valides des événements. Le JSON lit `metrics_by_region_hour` : `avg_latency_ms` y est la moyenne des latences horaires, pondérée par le nombre de joueurs connectés, et `median_hourly_p95_latency_ms` la médiane des p95 horaires. Les moyennes diffèrent d'au plus 0,5 ms (OCE : 131,0 ms dans le notebook, 131,5 ms dans le JSON). Le p95 du JSON est plus bas, car c'est une médiane d'heures (EU : 70 ms contre 75 ms).

## Modèle de churn et recommandation

[`notebooks/02_churn.ipynb`](notebooks/02_churn.ipynb) suit les 10 étapes de l'annexe B.

- **Cible** : `churn = 1` si aucune session pendant les 5 derniers jours (18/11 → 22/11). Taux : 26,4 % (78 joueurs sur 295).
  - Ce ne sont pas exactement les 78 joueurs que le seed fait s'arrêter (« 26 % », section Réalisme du seed) : **67 sont dans les deux groupes**.
  - 7 décrocheurs qui reviennent et 4 fidèles qui s'arrêtent pendant la fenêtre ont encore joué : churn = 0.
  - À l'inverse, 11 occasionnels n'ont simplement pas joué pendant ces 5 jours : churn = 1.
  - Les 5 inscrits des 5 derniers jours sont exclus, d'où 295 joueurs et non 300.
- **Features (9)** :
  - sessions, jours depuis la dernière session, durée moyenne ;
  - part des sessions sur la dernière semaine, taux de crash, achats ;
  - latence moyenne, ancienneté, mobile.

  Elles sont calculées **uniquement avant la coupure du 18/11** : la récence se mesure à cette date, pour éviter toute fuite de données. Les 5 joueurs inscrits pendant les 5 derniers jours sont exclus.
- **Protocole** : séparation train/test **stratifiée** (graine 42, 25 % en test).

| Modèle (test : 74 joueurs, 20 churners) | Exactitude | Précision | Rappel | F1 |
|---|---|---|---|---|
| `DummyClassifier(most_frequent)` | 73,0 % | 0 | 0 | 0 |
| Règle « ≥ 4 jours sans session » | 81,1 % | 63,6 % | 70,0 % | 0,667 (AUC 0,87 pour la récence seule) |
| **`LogisticRegression` + `StandardScaler` (Pipeline)** | **83,8 %** | **66,7 %** | **80,0 %** | **0,727** (AUC 0,86) |

- **Le rappel est la métrique clé pour le studio** : rater un joueur qui part coûte plus cher que relancer à tort un joueur qui serait resté.
- **Le modèle ne classe pas mieux que la récence seule** (AUC 0,857 contre 0,874). Il sert à obtenir une probabilité par joueur et une explication, que la règle ne donne pas.
- **Seuil de campagne : 0,6**, choisi sur une date de validation antérieure (features avant le 13/11, cible du 13 au 17/11, joueurs du train seulement). Le jeu de test ne sert pas à ce choix.
- **Fuite de données démontrée** : avec des features qui voient les 5 derniers jours, l'AUC monte à 0,998 ; avec `segment`, le F1 passe de 0,73 à 0,80. Ces deux modèles sont entraînés pour la démonstration, puis jetés.
- **Limite principale, mesurée dans le notebook** : 46 des 78 churners n'avaient déjà plus joué depuis plus de 5 jours avant la coupure, ce sont des cas faciles. Sur les seuls **joueurs encore actifs**, le modèle repère plus de départs que la règle au seuil de 0,5, mais il est nettement moins bon, et la récence seule classe aussi bien (8 churners seulement : écart non concluant).

| Joueurs encore actifs avant la coupure | Rappel | Précision | F1 | AUC |
|---|---|---|---|---|
| Test (59 joueurs, 8 churners), régression logistique | 0,50 | 0,44 | 0,47 | 0,70 |
| Test, règle de récence | 0,25 | 0,29 | 0,27 | 0,76 |
| Validation croisée 10 × 5 sur les 231 joueurs actifs | 0,60 | 0,22 | 0,32 | 0,65 |

- **Facteurs principaux (coefficients standardisés)** :
  - récence (+1,35) ;
  - achats (−0,56, protecteur) ;
  - nombre de sessions (+0,38 : à récence égale, un joueur très actif qui s'arrête net décroche franchement) ;
  - ancienneté (−0,32) ;
  - **taux de crash (+0,30)**.

  Les autres coefficients sont faibles et instables : colinéarité, 221 joueurs d'entraînement.
- **Recommandation** (une page, en fin de notebook) :
  - cibler les 9 joueurs encore actifs dont le risque dépasse 0,6, puis les risques moyens. La répartition régionale de ces 9 joueurs est trop faible pour conclure ;
  - les relancer sous 24 h avec une récompense peu coûteuse, adaptée à un modèle imprécis ;
  - réserver une offre payante (2 €) aux 4 payeurs dont le gain espéré est positif : 8 € dépensés, +17 € espérés. L'envoyer aux 9 joueurs à risque élevé ferait perdre 16 €. Hypothèses : taux de sauvetage de 25 %, **mesuré sur un autre jeu, jamais sur PlayPulse**, et valeur d'un joueur = 3 × sa dépense sur 16 jours. Un seul joueur porte 69 % du gain ;
  - compenser automatiquement après un crash et stabiliser le client mobile (source : analyse G6 et coefficient du taux de crash) ;
  - améliorer la latence en SA et en OCE (source : analyse G5 et G7, pas le modèle) ;
  - mesurer l'effet par un test A/B ;
  - **limites** : performance modeste sur les joueurs actifs, données simulées, petit échantillon, biais, RGPD.

## Reproductibilité

- **Données** : `python ingest/seed.py --reset` produit exactement le même jeu à chaque fois. La graine fixe `random` et `numpy` ; les UUID et la date de début (2026-11-02) sont fixés. `output/seed_manifest.json` garde les paramètres utilisés, relus par les notebooks.
- **Modèle** : graine 42 pour la séparation train/test, la validation croisée et la régression logistique.
- **Environnement** : versions Python figées (`requirements.txt`) ; image `cassandra:5.0.9` ; mémoire bornée (`MAX_HEAP_SIZE=768M`, `HEAP_NEWSIZE=128M`).
- **Scripts** : les `.sh` sont forcés en fins de ligne LF (`.gitattributes`) pour tourner sous Windows comme dans les conteneurs Linux.
- **Vérification** : `python -m pytest -q` lance 22 tests. 13 contrôlent la reproductibilité et le réalisme du générateur, 9 vérifient l'API : même probabilité de churn que le notebook, nouvel inscrit non noté, erreurs 400/404, région « NA » préservée, risque à un jour donné, probabilité corrigée et dépense, rapport du modèle. La validation complète, partie de zéro (volumes Docker supprimés), est décrite dans `docs/soutenance.md`.

## Bonus : API Flask et tableau de bord

```powershell
python web/app.py
```

Le serveur écoute sur http://127.0.0.1:5000 (machine locale uniquement). Le cluster doit tourner et le notebook `02_churn` avoir été exécuté une fois, car il écrit `output/churn_model.joblib`.

| Route | Rôle | Lecture Cassandra |
|---|---|---|
| `GET /api/regions/<region>/metrics?day=AAAA-MM-JJ` | courbe horaire du jour (joueurs connectés, latence moyenne et p95, heure UTC et locale) et compteurs de toute la période | 1 partition `(region, day)` + 1 partition `region` |
| `GET /api/players/<player_id>/churn-risk` | probabilité de churn sur les 5 prochains jours, niveau de risque, features et contribution de chaque facteur | 1 partition `players` + 16 partitions `(player_id, day)` |
| `GET /api/players/at-risk?limit=500&region=EU&day=AAAA-MM-JJ` | joueurs encore actifs, du plus au moins à risque (région et jour facultatifs) | jour par défaut : fichier `output/churn_scores.csv` ; autre jour : 5 partitions `players_by_region` + 16 partitions `(player_id, day)` par joueur |
| `GET /api/churn/summary?day=AAAA-MM-JJ` | nombre de joueurs par niveau de risque (faible, moyen, élevé), au total et par région | comme la ligne précédente |
| `GET /api/churn/model` | évaluation du modèle : comparaison à la règle, seuils, fuite démontrée | — (fichier `output/churn_report.json`, écrit par le notebook 02) |
| `GET /api/regions` | synthèse des 5 régions (joueurs, latence, crashs, chiffre d'affaires) pour les comparer | — (fichier `output/stats_regions.json`) |
| `GET /api/cluster` | état des nœuds vu par le driver, facteur de réplication du keyspace | — (métadonnées du driver, aucune requête CQL) |
| `GET /carte` | la carte Folium, affichée dans l'onglet « Carte des régions » | — (fichier `output/carte_regions.html`) |
| `GET /` | tableau de bord Chart.js : vue d'ensemble, joueurs et churn, modèle et campagne, carte | via les routes ci-dessus |

Exemples :

```powershell
curl "http://127.0.0.1:5000/api/regions/OCE/metrics?day=2026-11-21"
curl "http://127.0.0.1:5000/api/players/b6d1f6bb-f48f-409c-89a2-24410ac4de85/churn-risk"
```

- **Calcul en direct** : l'API recalcule les features du joueur avec les mêmes règles que le notebook. Un test vérifie que la probabilité obtenue est identique à celle du notebook, à 0,001 près, pour au moins 30 des 40 premiers joueurs. Ne sont pas comparés les joueurs sans aucune session sur la fenêtre : leur latence manquante est remplacée par la moyenne de la région, alors que le notebook prend la médiane.
- **Tableau de bord** : les écarts sont en vert quand ils sont une amélioration et en rouge quand ils sont une dégradation ; au survol, les valeurs s'affichent dans un bandeau au-dessus du graphique, sans rien masquer. La vue d'ensemble compare le jour choisi à la veille (même route, partition de la veille), montre la tendance sur 21 jours avec une moyenne mobile sur 7 jours et compare les 5 régions. La fiche d'un joueur ajoute son activité jour par jour sur la fenêtre observée, tirée des 16 partitions déjà lues pour les features.
- **Modèle et campagne** : cette page passe du score à la décision. Quatre curseurs règlent les hypothèses (coût, taux de sauvetage, valeur, risque minimal) ; le gain espéré, la courbe et la liste à cibler se recalculent aussitôt. Aux réglages de départ, on retrouve les chiffres du notebook (section 9 bis). Le bas de page montre les preuves : modèle face à la règle, seuil choisi sur la validation, fuite démontrée.
- **Score et probabilité** : `churn_probability` est le score du modèle, gonflé par `class_weight="balanced"` (43 % en moyenne sur le test, pour 27 % de départs observés). `corrected_probability` le ramène au taux réel et sert aux calculs en euros. Le classement des joueurs ne change pas.
- **Risque à un jour donné** : `churn-risk`, `at-risk` et `churn/summary` acceptent `?day=` du 17/11 au 22/11. Les features sont prises sur les 16 jours qui précèdent ce jour, comme dans le notebook. Sans `day`, ce sont les scores du notebook au 22/11. Un jour recalculé est gardé en mémoire par l'API. Avant le 17/11, la réponse est une erreur 400, car il manque de l'historique.
- **Nouveaux joueurs** : un joueur inscrit pendant les 5 derniers jours n'est pas noté (`"risk_level": "nouveau joueur"`), comme dans le notebook.
- **Connexion internet** : le tableau de bord fonctionne sans internet, car Chart.js 4.4.1 (licence MIT) est inclus dans `web/static/`. Seules la police Inter (remplacée par Segoe UI) et la carte ont besoin du réseau : la capture `docs/img/carte_regions.png` sert de plan B.
- **Erreurs** : une entrée invalide renvoie un JSON d'erreur clair. Région inconnue : 404. Date mal formée ou hors période : 400. Identifiant qui n'est pas un UUID : 400.

![Tableau de bord PlayPulse](docs/img/dashboard.png)

![Page Modèle et campagne](docs/img/dashboard_campagne.png)

## Comparaison avec MongoDB

| Critère | Cassandra (choisi) | MongoDB |
|---|---|---|
| Écritures massives de séries temporelles | Excellent : écriture séquentielle (commit log + memtable), aucun maître | Bon, mais un primaire unique par shard reçoit toutes les écritures |
| Haute disponibilité | Sans maître : chaque nœud accepte les écritures, la cohérence se règle par requête (ONE, QUORUM) | Replica set : si le primaire tombe, une élection a lieu et les écritures s'interrompent quelques secondes |
| Modèle de requêtes | Imposé par la clé : une table par requête, pas de jointure ni d'agrégat libre | Requêtes ad hoc, index secondaires, pipeline d'agrégation : plus souple pour l'exploration |
| Expiration des données | TTL par ligne ou par colonne, natif | Index TTL sur un champ date |
| Pour PlayPulse | Ingestion de millions d'événements par jour, multi-région, lectures connues à l'avance | Pertinent pour un back-office analytique aux requêtes changeantes |

Conclusion : Cassandra convient à l'ingestion et aux lectures connues, MongoDB serait plus confortable pour l'exploration.
L'analyse se fait ici en pandas après lecture ciblée des partitions.

## Difficultés et axes d'amélioration

**Difficultés**
- **Accès aux 2 nœuds depuis Windows.** Le driver découvrait le nœud 2 à une adresse Docker interne, injoignable depuis Windows. Correction : chaque nœud annonce `127.0.0.1` avec son propre port (9042 et 9043, via `broadcast_rpc_address` et `native_transport_port`), ce qui permet de lire même si un nœud tombe.
- **Python 3.12 et le driver.** `asyncore` a disparu : il est remplacé par `pyasyncore`. Les chemins Windows trop longs empêchent aussi le chargement des extensions du driver.
- **Rendre le churn prédictible sans le rendre trivial.** Il a fallu ajouter du bruit (fidèles qui arrêtent, décrocheurs qui reviennent) et un mécanisme de frustration lié aux crashs et au lag, pour éviter un modèle à 99 %.
- **L'index SAI se construit en arrière-plan.** Une requête lancée juste après sa création échoue (`INDEX_NOT_AVAILABLE`).

**Améliorations possibles**
- Ingestion en flux (Kafka puis Cassandra) et table `events_by_region_day` pour les besoins par région.
- `metrics_by_region_hour` calculée en continu (Spark Structured Streaming).
- Modèle ré-entraîné chaque mois sur de vraies données, avec un seuil choisi selon le coût d'une relance, et un test A/B pour mesurer l'effet réel.
- RF = 3 sur 3 nœuds pour tolérer une panne même en QUORUM.

## Usage de l'IA générative

Déclaration demandée par le sujet (§4) : les outils, leurs usages, et ce qui a été vérifié ou modifié.

**Outil.** Claude Code (Anthropic), un agent de programmation qui lit et écrit les fichiers et lance les commandes. Modèles utilisés : Claude Opus 5.5 en novembre 2026, Claude Opus 5.6 en décembre 2026. Les commits produits avec l'IA portent la mention `Co-Authored-By: Claude`.

**Usages.** Tout le contenu du dépôt a été écrit par l'IA, à partir de mes consignes.

| Domaine | Ce que l'IA a produit |
|---|---|
| Cassandra | le modèle query-first, `schema.cql`, `queries.cql`, `docker-compose.yml` et les scripts du cluster |
| Python | `seed.py`, l'export JSON, les tests, l'API Flask et le tableau de bord |
| Analyse et churn | les deux notebooks, les graphiques, la carte, le modèle et la recommandation |
| Documentation | ce README, `docs/`, la note de cadrage, les diaporamas et le texte à dire |
| Contrôle | l'exécution de la chaîne complète, les tests et deux revues par un agent indépendant |

**Ma part.**
- J'ai donné les consignes (celles de novembre sont dans [`docs/planification.md`](docs/planification.md), partie B) et fixé les règles reprises dans [`CLAUDE.md`](CLAUDE.md) : un code simple de niveau M1, aucun `ALLOW FILTERING` dans le modèle, aucune fuite de données dans le churn, un historique Git honnête.
- J'ai testé le tableau de bord, la carte et le diaporama à l'écran, fin novembre et en décembre, puis demandé les corrections.
- J'ai fait relire le notebook de churn d'après un de mes oraux sur un autre projet (Nitro Barons).

**Ce que j'ai vérifié, et ce qui a été modifié à ma demande.** Je n'ai pas réécrit de code à la main (état au 30/12/2026) : l'IA a appliqué les corrections. Mes tests ont porté sur l'interface et ont fait corriger :
- des info-bulles qui cachaient les données des graphiques, remplacées par un bandeau de lecture ;
- l'absence de vert et de rouge pour distinguer une amélioration d'une dégradation ;
- la carte, qui se dézoomait jusqu'à laisser du vide ;
- la liste des joueurs à risque, qui était incomplète, et le choix du jour et de la région, qui manquait sur cette page ;
- des problèmes d'espacement et d'alignement, et une refonte de décembre que j'ai refusée pour garder la structure d'origine (commit `7bf591e`) ;
- le 30/12, une passe UX : j'ai choisi des comptes TikTok de design (UX Dose, UX Snacks, David Mraz, SETTIGATION) et l'IA en a appliqué les conseils utiles : six tailles de texte au lieu de seize, moins de cadres et de répétitions, recherche d'un joueur par pseudo, navigation avec libellés sur mobile ;
- le même jour, un nouvel habillage : j'ai demandé de reprendre la construction d'ArcaRent, une autre de mes applications (fond blanc, blocs à filet fin avec un bandeau d'en-tête, chiffres dans un seul bloc). L'IA a lu son code et l'a appliquée au tableau de bord, à la carte et au diaporama.

**Ce qui a été vérifié par des exécutions**, lancées par l'IA et rejouables : 22 tests automatiques, deux validations complètes depuis zéro ([`docs/validation/`](docs/validation/)), et la comparaison des scores de l'API avec ceux du notebook.

**Erreurs de l'IA trouvées puis corrigées.** Les principales, avec le détail dans [`docs/soutenance.md`](docs/soutenance.md) (question 10) :
- le notebook affirmait que le modèle de churn battait la règle simple sur toutes les métriques ; c'est faux pour l'AUC (0,857 contre 0,874) ;
- les scores du modèle étaient lus comme des probabilités, alors qu'ils sont trop élevés (43 % annoncés, 27 % observés) ;
- le premier jeu de données rendait le churn trop facile à prédire ;
- le nœud 2 du cluster était injoignable depuis Windows.

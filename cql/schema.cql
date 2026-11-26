-- ===========================================================================
-- PlayPulse - schema Cassandra (modelisation "query-first")
--
-- Demarche : on part des REQUETES du studio, puis on cree une table par
-- requete (ou groupe de requetes) pour que chaque lecture touche UNE partition,
-- sans ALLOW FILTERING. La donnee est donc volontairement denormalisee.
--
--   Q1  Profil d'un joueur a partir de son id ............ players
--   Q2  Joueurs d'une region (et d'une plateforme) ........ players_by_region
--   Q3  Historique d'un joueur pour un jour donne ......... events_by_player_day
--   Q4  Evenements d'un joueur entre deux instants ........ events_by_player_day
--   Q5  Les N derniers evenements d'un joueur ............. events_by_player_day
--   Q6  Courbe horaire joueurs connectes + latence ........ metrics_by_region_hour
--   Q7  Parties / achats / crashs / CA par region et jour . counters_by_region_day
--   Q8  Session en cours d'un joueur (expire seule) ....... active_sessions
--
-- Application : ./scripts/cluster.sh (ou cqlsh -f cql/schema.cql)
-- Le script est idempotent (IF NOT EXISTS) : on peut le rejouer sans risque.
-- ===========================================================================


-- ---------------------------------------------------------------------------
-- Keyspace
-- NetworkTopologyStrategy + RF = 2 dans le datacenter "dc1" :
--   * chaque ligne est stockee sur les 2 noeuds -> si un noeud tombe, toutes
--     les donnees restent lisibles (en CONSISTENCY ONE) ;
--   * c'est la strategie recommandee en production : elle tient compte des
--     datacenters et des racks annonces par le GossipingPropertyFileSnitch ;
--   * elle permettra d'ajouter plus tard un datacenter par zone geographique
--     (ex. 'dc_eu': 3, 'dc_asia': 3) sans changer de strategie.
--   SimpleStrategy ignore la topologie : acceptable en dev, deconseillee en prod.
-- Avec RF = 2 : QUORUM = floor(2/2) + 1 = 2 replicas -> QUORUM exige les 2 noeuds.
-- ---------------------------------------------------------------------------
CREATE KEYSPACE IF NOT EXISTS playpulse
  WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 2}
  AND durable_writes = true;

USE playpulse;


-- ---------------------------------------------------------------------------
-- Q1 - players : profil d'un joueur
--   SELECT * FROM players WHERE player_id = ?;
-- Cle de partition : player_id (UUID) -> repartition uniforme sur l'anneau,
-- une partition = un joueur (une seule ligne, lecture en O(1)).
-- "segment" est la verite terrain du simulateur (fidele / occasionnel /
-- decrocheur) : utile pour verifier le seed, INTERDIT comme feature ML.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS players (
    player_id    uuid,
    pseudo       text,
    country      text,
    region       text,       -- EU, NA, SA, ASIA, OCE
    platform     text,       -- PC, mobile, console
    signup_date  date,
    segment      text,       -- generation uniquement (jamais une feature)
    PRIMARY KEY (player_id)
);


-- ---------------------------------------------------------------------------
-- Q2 - players_by_region : joueurs d'une region, filtrables par plateforme
--   SELECT * FROM players_by_region WHERE region = 'OCE';
--   SELECT * FROM players_by_region WHERE region = 'OCE' AND platform = 'mobile';
-- Table de denormalisation de "players" : elle evite le
--   SELECT * FROM players WHERE region = ... ALLOW FILTERING  (scan complet).
-- Partition = region (5 partitions) ; clustering = platform puis player_id :
-- les joueurs sont tries par plateforme, donc filtrer sur la plateforme est un
-- simple "prefixe" de la cle de clustering (lecture contigue sur disque).
-- Taille : ~45 % des joueurs en EU. OK jusqu'a ~100 000 joueurs par region ;
-- au-dela on ajouterait un "bucket" a la partition : ((region, bucket), ...).
-- Ecrite en meme temps que "players" dans un BATCH logged (cf. queries.cql).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS players_by_region (
    region       text,
    platform     text,
    player_id    uuid,
    pseudo       text,
    country      text,
    signup_date  date,
    PRIMARY KEY ((region), platform, player_id)
) WITH CLUSTERING ORDER BY (platform ASC, player_id ASC);


-- ---------------------------------------------------------------------------
-- Q3, Q4, Q5 - events_by_player_day : historique d'un joueur
--   Q3  SELECT * FROM events_by_player_day WHERE player_id = ? AND day = ?;
--   Q4  ... AND event_ts >= ? AND event_ts < ?;          (plage temporelle)
--   Q5  ... LIMIT 10;                                     (N plus recents)
-- Cle de partition COMPOSITE (player_id, day) :
--   * un joueur actif produit des centaines d'evenements par jour : sans le
--     jour, sa partition grossirait sans fin (anti-pattern "partition non
--     bornee"). Le "bucket" journalier borne la taille de chaque partition ;
--   * player_id disperse la charge d'ecriture sur tout le cluster (pas de
--     "hot partition" comme le serait une partition par region ou par jour).
-- Cle de clustering event_ts DESC : les evenements sont tries du plus recent
-- au plus ancien sur disque -> "les N derniers" = lire les N premieres lignes
-- (LIMIT N), et une plage temporelle = une tranche contigue de la partition.
-- Unicite : (player_id, day, event_ts) identifie un evenement ; le generateur
-- garantit des horodatages distincts pour un meme joueur (sessions sequentielles).
-- Colonnes optionnelles (amount_eur, score...) : non renseignees quand elles
-- n'ont pas de sens -> le seed envoie UNSET (pas de null = pas de tombstone).
-- TimeWindowCompactionStrategy : strategie dediee aux series temporelles, elle
-- regroupe les SSTables par fenetre d'un jour (compactions moins couteuses).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events_by_player_day (
    player_id         uuid,
    day               date,        -- jour UTC de l'evenement (bucket)
    event_ts          timestamp,   -- horodatage UTC a la milliseconde
    event_type        text,        -- login, match_start, match_end, purchase, crash, logout
    session_id        uuid,
    game_mode         text,        -- ranked, quick, battle_royale, coop (parties)
    match_duration_s  int,         -- sur match_end
    score             int,         -- sur match_end
    amount_eur        decimal,     -- sur purchase
    latency_ms        int,         -- latence reseau mesuree par le client
    PRIMARY KEY ((player_id, day), event_ts)
) WITH CLUSTERING ORDER BY (event_ts DESC)
  AND compaction = {'class': 'TimeWindowCompactionStrategy',
                    'compaction_window_unit': 'DAYS',
                    'compaction_window_size': 1};


-- ---------------------------------------------------------------------------
-- Q6 - metrics_by_region_hour : supervision serveur
--   SELECT hour, players_online, avg_latency_ms, p95_latency_ms
--   FROM metrics_by_region_hour WHERE region = 'EU' AND day = '2026-11-14';
-- Partition (region, day) : 24 lignes par partition, taille bornee ; une
-- seule lecture renvoie la courbe complete d'une journee pour une region.
-- Clustering hour ASC : courbe dans l'ordre chronologique, et plage
-- d'heures possible (AND hour >= 18 AND hour <= 23).
-- L'heure est stockee en UTC (convention serveur) ; l'analyse la convertit en
-- heure locale de la region pour montrer le pic de 18h-23h.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS metrics_by_region_hour (
    region          text,
    day             date,
    hour            int,       -- 0..23, heure UTC
    players_online  int,       -- joueurs distincts connectes pendant l'heure
    avg_latency_ms  double,
    p95_latency_ms  double,    -- 95e centile : la latence "des moins bien servis"
    PRIMARY KEY ((region, day), hour)
) WITH CLUSTERING ORDER BY (hour ASC);


-- ---------------------------------------------------------------------------
-- Q7 - counters_by_region_day : compteurs metier
--   UPDATE counters_by_region_day SET matches = matches + 1
--   WHERE region = 'EU' AND day = '2026-11-14';
--   SELECT * FROM counters_by_region_day
--   WHERE region = 'EU' AND day >= '2026-11-02' AND day <= '2026-11-22';
-- Table DEDIEE car Cassandra impose qu'une table contenant une colonne
-- "counter" ne contienne QUE des compteurs (en dehors de la cle primaire).
-- Un compteur s'incremente sans lecture prealable (pas de read-before-write)
-- et sans conflit entre ecrivains concurrents.
-- Partition = region, clustering = day DESC : une region tient en une
-- partition de 365 lignes par an -> une seule lecture pour une periode
-- quelconque (tendance sur 7 ou 30 jours), les jours recents en premier.
-- Le chiffre d'affaires est en centimes : un counter est un entier 64 bits.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS counters_by_region_day (
    region         text,
    day            date,
    sessions       counter,
    matches        counter,
    purchases      counter,
    crashes        counter,
    revenue_cents  counter,
    PRIMARY KEY ((region), day)
) WITH CLUSTERING ORDER BY (day DESC);


-- ---------------------------------------------------------------------------
-- Q8 - active_sessions : session en cours d'un joueur (presence)
--   SELECT session_id, started_at, TTL(last_seen) FROM active_sessions
--   WHERE player_id = ?;
-- Usage : support, matchmaking, detection d'une double connexion.
-- Chaque "heartbeat" du client reecrit la ligne avec USING TTL 300 : si le
-- client disparait (crash, perte reseau), la ligne expire seule au bout de
-- 5 minutes -> pas de job de nettoyage a ecrire.
-- default_time_to_live = filet de securite si une ecriture oublie le TTL.
-- Partition = player_id : les expirations restent locales a chaque joueur
-- (pas d'accumulation de tombstones dans une grosse partition partagee).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS active_sessions (
    player_id   uuid,
    session_id  uuid,
    region      text,
    platform    text,
    started_at  timestamp,
    last_seen   timestamp,
    PRIMARY KEY (player_id)
) WITH default_time_to_live = 300;

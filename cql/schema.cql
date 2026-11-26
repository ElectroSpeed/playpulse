-- ===========================================================================
-- PlayPulse - schema Cassandra (modelisation "query-first")
--
-- Demarche : on part des REQUETES du studio, puis on cree une table par
-- requete (ou groupe de requetes) pour que chaque lecture touche UNE partition,
-- sans ALLOW FILTERING. La donnee est donc volontairement denormalisee.
--
--   Q1  Profil d'un joueur a partir de son id ............ players
--   Q2  Historique d'un joueur pour un jour donne ......... events_by_player_day
--   Q3  Evenements d'un joueur entre deux instants d'un jour events_by_player_day
--   Q4  Les N derniers evenements d'un joueur un jour donne events_by_player_day
--   Q5  Logs de debug d'un joueur, qui expirent seuls ..... events_by_player_day (TTL)
--   Q6  Courbe horaire joueurs connectes + latence ........ metrics_by_region_hour
--   Q7  Parties / achats / crashs / CA par region et jour . counters_by_region_day
--   Q8  Joueurs d'une region (et d'une plateforme) ........ players_by_region
--
-- 4 tables repondent aux besoins du studio (players, events_by_player_day,
-- metrics_by_region_hour, counters_by_region_day). La 5e, players_by_region,
-- est la table qui EVITE ALLOW FILTERING sur players (cf. queries.cql, section 10) ;
-- elle sert aussi a charger les joueurs region par region dans les notebooks.
--
-- Conventions : tous les horodatages sont en UTC ; "day" est le jour UTC.
-- Application : ./scripts/cluster.sh (ou cqlsh -f cql/schema.cql)
-- Le script est idempotent (IF NOT EXISTS) : on peut le rejouer sans risque.
-- ===========================================================================


-- ---------------------------------------------------------------------------
-- Keyspace
-- NetworkTopologyStrategy + RF = 2 dans le datacenter "dc1" (nom affiche par
-- "nodetool status" : Datacenter: dc1) :
--   * chaque ligne est stockee sur les 2 noeuds -> si un noeud tombe, toutes
--     les donnees restent lisibles (en CONSISTENCY ONE) ;
--   * c'est la strategie recommandee en production : elle tient compte des
--     datacenters et des racks annonces par le GossipingPropertyFileSnitch ;
--   * elle permettra d'ajouter plus tard un datacenter par zone geographique
--     (ex. 'dc_eu': 2, 'dc_asia': 2) sans changer de strategie.
--   SimpleStrategy ignore la topologie : acceptable en dev, deconseillee en prod.
-- Avec RF = 2 : QUORUM = floor(2/2) + 1 = 2 repliques -> QUORUM exige les 2 noeuds.
-- ---------------------------------------------------------------------------
CREATE KEYSPACE IF NOT EXISTS playpulse
  WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 2}
  AND durable_writes = true;

USE playpulse;


-- ---------------------------------------------------------------------------
-- Q1 - players : profil d'un joueur
--   SELECT * FROM players WHERE player_id = ?;
-- Cle de partition : player_id (UUID) -> repartition uniforme sur l'anneau,
-- une partition = un joueur (une seule ligne, lecture directe).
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
-- Q2 a Q5 - events_by_player_day : historique d'un joueur
--   Q2  SELECT * FROM events_by_player_day WHERE player_id = ? AND day = ?;
--   Q3  ... AND event_ts >= ? AND event_ts < ?;           (plage temporelle)
--   Q4  ... LIMIT 10;                                      (N plus recents du jour)
--   Q5  INSERT ... (event_type = 'debug') USING TTL 600;   (logs qui expirent)
-- (Pour "les N derniers" toutes dates confondues, on lit le jour courant puis
--  les jours precedents jusqu'a avoir N lignes.)
-- Cle de partition COMPOSITE (player_id, day) :
--   * un joueur actif produit des dizaines d'evenements par jour : sans le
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
-- Compaction : strategie par defaut. TimeWindowCompactionStrategy (TWCS) serait
-- interessante pour un flux reel, ecrit dans l'ordre du temps et dont toutes
-- les lignes expirent (TTL) : ce n'est pas le cas ici (historique charge d'un
-- coup par le seed, evenements sans TTL melanges aux logs de debug).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events_by_player_day (
    player_id         uuid,
    day               date,        -- jour UTC de l'evenement (bucket)
    event_ts          timestamp,   -- horodatage UTC a la milliseconde
    event_type        text,        -- login, match_start, match_end, purchase, crash, logout (+ debug)
    session_id        uuid,
    game_mode         text,        -- ranked, quick, battle_royale, coop (parties)
    match_duration_s  int,         -- sur match_end
    score             int,         -- sur match_end
    amount_eur        decimal,     -- sur purchase uniquement
    latency_ms        int,         -- latence reseau mesuree par le client
    PRIMARY KEY ((player_id, day), event_ts)
) WITH CLUSTERING ORDER BY (event_ts DESC);


-- ---------------------------------------------------------------------------
-- Q6 - metrics_by_region_hour : supervision serveur
--   SELECT hour, players_online, avg_latency_ms, p95_latency_ms
--   FROM metrics_by_region_hour WHERE region = 'EU' AND day = '2026-11-14';
-- Partition (region, day) : 24 lignes par partition, taille bornee ; une
-- seule lecture renvoie la courbe complete d'une journee pour une region.
-- Clustering hour ASC : courbe dans l'ordre chronologique, et plage
-- d'heures possible (AND hour >= 17 AND hour <= 22).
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
-- et sans conflit entre ecrivains concurrents. Pas d'INSERT, pas de TTL.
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
-- Q8 - players_by_region : joueurs d'une region, filtrables par plateforme
--   SELECT * FROM players_by_region WHERE region = 'OCE';
--   SELECT * FROM players_by_region WHERE region = 'OCE' AND platform = 'mobile';
-- Copie denormalisee de "players" qui evite le
--   SELECT * FROM players WHERE region = ... ALLOW FILTERING  (scan complet).
-- Partition = region (5 partitions) ; clustering = platform puis player_id :
-- les joueurs sont tries par plateforme, donc filtrer sur la plateforme est un
-- simple "prefixe" de la cle de clustering (lecture contigue sur disque).
-- Taille : ~45 % des joueurs en EU. OK jusqu'a ~100 000 joueurs par region ;
-- au-dela on ajouterait un "bucket" a la partition : ((region, bucket), ...).
-- Ecrite en meme temps que "players" dans un BATCH logged (seed.py, queries.cql).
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
-- Requete NON servie par ce modele (question classique) :
--   "tous les evenements d'une region sur un mois"
-- Les evenements sont partitionnes par (joueur, jour) : il faudrait lire
-- (nb joueurs de la region x 30 jours) partitions. C'est faisable pour une
-- analyse ponctuelle (c'est ce que font les notebooks, en parallele), pas pour
-- une requete interactive. Si le studio en a besoin, on ajoute une table :
--   CREATE TABLE events_by_region_day (
--       region text, day date, bucket int,          -- bucket = heure (0..23)
--       event_ts timestamp, player_id uuid, event_type text, ...
--       PRIMARY KEY ((region, day, bucket), event_ts, player_id)
--   ) WITH CLUSTERING ORDER BY (event_ts DESC, player_id ASC);
--   -> un mois = 30 x 24 partitions bornees, lues en parallele.
-- Jamais "PRIMARY KEY ((region), ...)" : une partition par region grossirait
-- sans fin (des millions d'evenements par jour en EU) et concentrerait toutes
-- les ecritures d'une region sur les memes noeuds (hot partition).
-- Pour les agregats mensuels, les tables metrics_* et counters_* suffisent deja.
-- ---------------------------------------------------------------------------

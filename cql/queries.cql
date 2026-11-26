-- ===========================================================================
-- PlayPulse - palette de requetes CQL commentees
--
-- Execution complete : docker exec -i playpulse-cassandra1 cqlsh -f /tmp/queries.cql
--   (ou ./scripts/run_queries.sh qui copie le fichier et l'execute)
-- Les identifiants ci-dessous viennent du seed par defaut (--seed 42) : les
-- UUID sont tires avec un generateur seede, ils sont donc stables.
--   IronKnight229  598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0  (EU, PC, joueur fidele)
-- Le fichier est rejouable : les donnees de demonstration ajoutees ici
-- (compteur, joueur de test, session TTL) sont retirees ou expirent.
-- ===========================================================================

USE playpulse;
CONSISTENCY ONE;   -- ONE suffit : RF = 2, une seule replique repond


-- ---------------------------------------------------------------------------
-- 1. LECTURE PAR CLE PRIMAIRE SIMPLE (Q1, table players)
--    Une partition = un joueur : lecture directe sur le noeud proprietaire.
-- ---------------------------------------------------------------------------
SELECT player_id, pseudo, country, region, platform, signup_date
FROM players
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0;


-- ---------------------------------------------------------------------------
-- 2. LECTURE PAR CLE COMPOSITE (Q3, table events_by_player_day)
--    La cle de partition est (player_id, day) : il faut fournir LES DEUX
--    composantes pour que Cassandra calcule le token et sache quel noeud
--    interroger. Resultat trie par event_ts DESC (ordre de clustering).
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, match_duration_s, score, latency_ms
FROM events_by_player_day
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0
  AND day = '2026-11-14';


-- ---------------------------------------------------------------------------
-- 3. PLAGE TEMPORELLE SUR LA CLE DE CLUSTERING (Q4)
--    "Qu'a fait ce joueur entre 18h et 21h UTC ?" : dans une partition, les
--    lignes sont stockees triees par event_ts, la plage est donc une tranche
--    contigue lue d'un seul tenant (pas de filtrage ligne a ligne).
--    Les bornes portent sur la colonne de clustering, apres egalite sur
--    toute la cle de partition.
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0
  AND day = '2026-11-14'
  AND event_ts >= '2026-11-14 18:00:00+0000'
  AND event_ts <  '2026-11-14 21:00:00+0000';


-- ---------------------------------------------------------------------------
-- 4. EXPLOITATION DU CLUSTERING ORDER : LES N DERNIERS EVENEMENTS (Q5)
--    CLUSTERING ORDER BY (event_ts DESC) : les plus recents sont en tete de
--    partition. LIMIT 5 lit les 5 premieres lignes et s'arrete : cout
--    constant, quelle que soit la taille de la partition.
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0
  AND day = '2026-11-14'
LIMIT 5;

-- Ordre inverse autorise (lecture de la partition "a l'envers") : les 3
-- PREMIERS evenements de la journee. ORDER BY n'est possible que sur la
-- colonne de clustering, jamais sur une colonne ordinaire.
SELECT event_ts, event_type
FROM events_by_player_day
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0
  AND day = '2026-11-14'
ORDER BY event_ts ASC
LIMIT 3;


-- ---------------------------------------------------------------------------
-- 5. SUPERVISION : COURBE HORAIRE D'UNE REGION (Q6, metrics_by_region_hour)
--    Une partition (region, day) = 24 lignes. Ici le pic du soir europeen :
--    18h-23h heure de Paris (UTC+1) = 17h-22h UTC -> plage sur "hour".
-- ---------------------------------------------------------------------------
SELECT hour, players_online, avg_latency_ms, p95_latency_ms
FROM metrics_by_region_hour
WHERE region = 'EU' AND day = '2026-11-14'
  AND hour >= 17 AND hour <= 22;


-- ---------------------------------------------------------------------------
-- 6. JOUEURS D'UNE REGION / D'UNE PLATEFORME (Q2, players_by_region)
--    platform est la 1re colonne de clustering : la filtrer est un prefixe
--    de la cle de clustering, donc une tranche contigue de la partition.
-- ---------------------------------------------------------------------------
SELECT region, platform, pseudo, country, signup_date
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';


-- ---------------------------------------------------------------------------
-- 7. COMPTEURS (Q7, counters_by_region_day)
--    Lecture d'une periode pour une region : une seule partition, jours
--    tries du plus recent au plus ancien (clustering day DESC).
-- ---------------------------------------------------------------------------
SELECT day, sessions, matches, purchases, crashes, revenue_cents
FROM counters_by_region_day
WHERE region = 'EU' AND day >= '2026-11-16' AND day <= '2026-11-22';

-- Mise a jour d'un compteur : increment atomique cote serveur, sans lecture
-- prealable. Deux serveurs de jeu peuvent incrementer en meme temps sans
-- perdre de mise a jour (contrairement a un "lire puis ecrire n+1").
UPDATE counters_by_region_day
SET matches = matches + 1, purchases = purchases + 1, revenue_cents = revenue_cents + 499
WHERE region = 'EU' AND day = '2026-11-22';

SELECT day, matches, purchases, revenue_cents
FROM counters_by_region_day
WHERE region = 'EU' AND day = '2026-11-22';

-- On annule la demonstration (un compteur se decremente avec "- n").
-- Limites des compteurs : pas d'INSERT, pas de TTL, pas de remise a une
-- valeur precise, et un increment rejoue apres un timeout peut compter
-- deux fois (non idempotent) -> a reserver aux statistiques, pas a la compta.
UPDATE counters_by_region_day
SET matches = matches - 1, purchases = purchases - 1, revenue_cents = revenue_cents - 499
WHERE region = 'EU' AND day = '2026-11-22';


-- ---------------------------------------------------------------------------
-- 8. INSERTION AVEC TTL (Q8, active_sessions)
--    Une session active n'a de sens que tant que le client envoie des
--    "heartbeats". USING TTL 300 : la ligne disparait seule 300 s apres la
--    derniere ecriture si le client se tait (crash, perte de reseau).
-- ---------------------------------------------------------------------------
INSERT INTO active_sessions (player_id, session_id, region, platform, started_at, last_seen)
VALUES (598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0, 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60,
        'EU', 'PC', toTimestamp(now()), toTimestamp(now()))
USING TTL 300;

-- Verification : TTL() renvoie le nombre de secondes restant avant expiration
-- (un peu moins de 300) ; WRITETIME() l'horodatage d'ecriture en microsecondes.
SELECT session_id, region, TTL(last_seen) AS ttl_restant_s, WRITETIME(last_seen) AS ecrit_a_us
FROM active_sessions
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0;

-- Heartbeat : on reecrit last_seen avec un nouveau TTL (le compte a rebours
-- repart de 300 s pour cette colonne). Apres expiration, la ligne n'est plus
-- renvoyee ; physiquement elle devient un tombstone, purge a la compaction
-- apres gc_grace_seconds (10 jours par defaut).
UPDATE active_sessions USING TTL 300
SET last_seen = toTimestamp(now())
WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0;

-- Demonstration courte : TTL de 5 secondes. Relancez ce SELECT apres 5 s :
-- la ligne a disparu (0 rows).
INSERT INTO active_sessions (player_id, session_id, region, platform, started_at, last_seen)
VALUES (00000000-0000-4000-8000-000000000001, 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f61,
        'NA', 'mobile', toTimestamp(now()), toTimestamp(now()))
USING TTL 5;
SELECT player_id, TTL(last_seen) FROM active_sessions
WHERE player_id = 00000000-0000-4000-8000-000000000001;


-- ---------------------------------------------------------------------------
-- 9. BATCH LOGGED : COHERENCE ENTRE TABLES
--    Inscription d'un joueur : il doit apparaitre a la fois dans players et
--    dans players_by_region (table denormalisee). Un BATCH LOGGED garantit
--    l'atomicite "tout ou rien a terme" : le batch est d'abord ecrit dans le
--    batchlog de 2 noeuds ; si le coordinateur tombe en cours de route, un
--    autre noeud rejoue le batch. Pas d'isolation entre partitions (un
--    lecteur peut voir une table a jour avant l'autre pendant un court instant).
--
--    QUAND L'UTILISER : ecrire la MEME donnee dans plusieurs tables
--    denormalisees (ce cas), ou plusieurs lignes d'UNE MEME partition (alors
--    atomique ET isole, et aussi rapide qu'une ecriture simple).
--    QUAND NE PAS L'UTILISER : pour charger en masse des lignes de partitions
--    differentes "pour aller plus vite" : le coordinateur doit tout
--    distribuer, le batchlog double les ecritures -> plus lent et risque de
--    surcharge. Pour le volume, on utilise des ecritures asynchrones
--    concurrentes (execute_concurrent_with_args dans ingest/seed.py).
-- ---------------------------------------------------------------------------
BEGIN BATCH
  INSERT INTO players (player_id, pseudo, country, region, platform, signup_date, segment)
  VALUES (00000000-0000-4000-8000-0000000000aa, 'DemoBatch', 'FR', 'EU', 'PC', '2026-11-26', 'occasionnel');
  INSERT INTO players_by_region (region, platform, player_id, pseudo, country, signup_date)
  VALUES ('EU', 'PC', 00000000-0000-4000-8000-0000000000aa, 'DemoBatch', 'FR', '2026-11-26');
APPLY BATCH;

SELECT pseudo, region, platform FROM players WHERE player_id = 00000000-0000-4000-8000-0000000000aa;
SELECT pseudo, region, platform FROM players_by_region
WHERE region = 'EU' AND platform = 'PC' AND player_id = 00000000-0000-4000-8000-0000000000aa;

-- Suppression du joueur de demonstration, elle aussi atomique sur 2 tables.
BEGIN BATCH
  DELETE FROM players WHERE player_id = 00000000-0000-4000-8000-0000000000aa;
  DELETE FROM players_by_region
  WHERE region = 'EU' AND platform = 'PC' AND player_id = 00000000-0000-4000-8000-0000000000aa;
APPLY BATCH;

-- Variante : batch sur une seule partition (meme player_id et meme day).
-- Les 2 lignes sont appliquees ensemble, de facon atomique et isolee.
-- UNLOGGED suffit ici : une seule partition, pas besoin du batchlog.
-- (Les compteurs exigent un batch dedie : BEGIN COUNTER BATCH ... APPLY BATCH.)
BEGIN UNLOGGED BATCH
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:00:00.000+0000',
          'login', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 41);
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:30:00.000+0000',
          'logout', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 39);
APPLY BATCH;
SELECT event_ts, event_type FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';
-- Nettoyage : supprimer la partition entiere (un seul tombstone de partition).
DELETE FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';


-- ---------------------------------------------------------------------------
-- 10. ALLOW FILTERING : LA REQUETE A EVITER
--     Besoin du studio : "les joueurs mobiles d'Oceanie" (cible d'une
--     campagne). Sur la table players, region et platform ne font pas partie
--     de la cle primaire. Sans ALLOW FILTERING, Cassandra refuse :
--       SELECT * FROM players WHERE region = 'OCE' AND platform = 'mobile';
--       -> InvalidRequest: "Cannot execute this query as it might involve
--          data filtering and thus may have unpredictable performance.
--          If you want to execute this query despite the performance
--          unpredictability, use ALLOW FILTERING"
--
--     Avec ALLOW FILTERING, la requete fonctionne... en lisant TOUTES les
--     partitions de la table sur TOUS les noeuds, puis en jetant les lignes
--     qui ne correspondent pas : ici 300 lignes lues pour en garder ~6.
--     Le cout croit avec la taille de la table, pas avec la taille du
--     resultat : avec des millions de joueurs -> timeouts, charge sur tout
--     le cluster, latence imprevisible. Interdit en production.
-- ---------------------------------------------------------------------------
SELECT pseudo, region, platform
FROM players
WHERE region = 'OCE' AND platform = 'mobile'
ALLOW FILTERING;

-- Pire encore sur la table d'evenements (des millions de lignes par jour) :
--   SELECT * FROM events_by_player_day WHERE event_type = 'purchase' ALLOW FILTERING;
-- -> scanne TOUS les evenements de TOUS les joueurs pour trouver les achats.

-- SOLUTION 1 (retenue) : une table construite pour la requete.
-- players_by_region a pour partition la region et pour 1re colonne de
-- clustering la plateforme : on lit UNE partition, une tranche contigue.
SELECT pseudo, region, platform
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';

-- Pour les achats : on ne scanne pas les evenements, on lit les compteurs
-- (purchases, revenue_cents) de counters_by_region_day ; si le detail est
-- necessaire, on ajouterait une table purchases_by_day :
--   PRIMARY KEY ((day), event_ts, player_id)   -- peu de lignes par jour

-- SOLUTION 2 (alternative) : un index secondaire SAI (Cassandra 5).
-- Il evite ALLOW FILTERING sans nouvelle table, mais une requete par index
-- sans cle de partition interroge quand meme tous les noeuds (scatter-
-- gather) : acceptable pour une requete occasionnelle sur une petite table,
-- moins performant qu'une table dediee pour une requete frequente.
-- L'index se construit en arriere-plan : tant qu'il n'est pas pret, la
-- requete echoue (INDEX_NOT_AVAILABLE). A executer a la main, en 3 temps :
--   CREATE INDEX IF NOT EXISTS players_platform_sai ON players (platform) USING 'sai';
--   CREATE INDEX IF NOT EXISTS players_region_sai   ON players (region)   USING 'sai';
--   -- (quelques secondes plus tard)
--   SELECT pseudo, region, platform FROM players WHERE region = 'OCE' AND platform = 'mobile';
--   DROP INDEX IF EXISTS players_platform_sai;   -- retour au schema de reference
--   DROP INDEX IF EXISTS players_region_sai;
-- Resultat verifie : voir docs/sai_index_demo.txt.


-- ---------------------------------------------------------------------------
-- 11. NIVEAUX DE COHERENCE (detail dans scripts/replication_demo.sh)
--     RF = 2. QUORUM = 2 repliques : avec un noeud arrete, ONE repond,
--     QUORUM echoue ("Cannot achieve consistency level QUORUM").
-- ---------------------------------------------------------------------------
CONSISTENCY QUORUM;
SELECT pseudo, region FROM players WHERE player_id = 598336e3-75d6-4ed4-ab1f-a9f2d10bd1d0;
CONSISTENCY ONE;

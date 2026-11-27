-- ===========================================================================
-- PlayPulse - palette de requetes CQL commentees
--
-- Execution : ./scripts/run_queries.sh            (cqlsh, sortie brute)
--             python scripts/run_queries.py       (chaque requete + son resultat,
--                                                   ecrit dans docs/queries_output.md)
-- Les identifiants viennent du seed par defaut (--seed 42) : les UUID sont tires
-- avec un generateur seede, ils sont donc stables d'une execution a l'autre.
--   LuckyViper947  b6d1f6bb-f48f-409c-89a2-24410ac4de85  (EU, PC, joueur fidele)
-- Le fichier est rejouable : les donnees de demonstration ajoutees ici sont
-- retirees (joueur de test), remises a zero (compteurs, par decrement) ou
-- expirent seules (logs de debug), et elles sont datees hors de la periode
-- analysee (02/11 -> 22/11).
-- ===========================================================================

USE playpulse;
CONSISTENCY ONE;   -- ONE suffit : RF = 2, une replique repond (voir section 11)


-- ---------------------------------------------------------------------------
-- 1. LECTURE PAR CLE PRIMAIRE (Q1, table players)
--    Une partition = un joueur : lecture directe sur un noeud proprietaire.
-- ---------------------------------------------------------------------------
SELECT player_id, pseudo, country, region, platform, signup_date
FROM players
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85;


-- ---------------------------------------------------------------------------
-- 2. LECTURE PAR CLE COMPOSITE (Q2, table events_by_player_day)
--    La cle de partition est (player_id, day) : il faut fournir LES DEUX
--    composantes pour que Cassandra calcule le token et sache quel noeud
--    interroger. Resultat trie par event_ts DESC (ordre de clustering).
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, match_duration_s, score, latency_ms
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14';


-- ---------------------------------------------------------------------------
-- 3. PLAGE TEMPORELLE SUR LA CLE DE CLUSTERING (Q3)
--    "Qu'a fait ce joueur entre 18h et 21h UTC ?" : dans une partition, les
--    lignes sont stockees triees par event_ts, la plage est donc une tranche
--    contigue lue d'un seul tenant (aucun filtrage ligne a ligne).
--    Les bornes portent sur la colonne de clustering, apres egalite sur
--    toute la cle de partition.
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
  AND event_ts >= '2026-11-14 18:00:00+0000'
  AND event_ts <  '2026-11-14 21:00:00+0000';


-- ---------------------------------------------------------------------------
-- 4. EXPLOITATION DU CLUSTERING ORDER : LES N DERNIERS EVENEMENTS D'UN JOUR (Q4)
--    CLUSTERING ORDER BY (event_ts DESC) : les plus recents sont en tete de
--    partition. LIMIT 5 lit les 5 premieres lignes et s'arrete : cout
--    constant, quelle que soit la taille de la partition.
--    La partition est (joueur, jour) : pour "les N derniers" toutes dates
--    confondues, l'application lit le jour courant, puis la veille, etc.,
--    jusqu'a avoir N lignes (une session qui passe minuit UTC est a cheval
--    sur deux partitions).
-- ---------------------------------------------------------------------------
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
LIMIT 5;

-- Ordre inverse autorise (lecture de la partition "a l'envers") : les 3
-- PREMIERS evenements de la journee. ORDER BY n'est possible que sur la
-- colonne de clustering, jamais sur une colonne ordinaire.
SELECT event_ts, event_type
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
ORDER BY event_ts ASC
LIMIT 3;


-- ---------------------------------------------------------------------------
-- 5. INSERTION AVEC TTL : LOGS DE DEBUG QUI EXPIRENT (Q5)
--    Le client envoie des logs de debug (trace d'un lag). Utiles quelques
--    jours pour le support, inutiles ensuite : USING TTL les fait disparaitre
--    seuls, sans job de nettoyage. Ici 600 s (10 min) pour la demonstration ;
--    en production on mettrait 7 jours (604800 s).
-- ---------------------------------------------------------------------------
INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (b6d1f6bb-f48f-409c-89a2-24410ac4de85, '2026-11-26', '2026-11-26 20:15:00.000+0000',
        'debug', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60, 412)
USING TTL 600;

-- Verification : TTL() = secondes restantes avant expiration (un peu moins de
-- 600) ; WRITETIME() = horodatage de l'ecriture, en microsecondes.
SELECT event_ts, event_type, latency_ms, TTL(latency_ms) AS ttl_restant_s,
       WRITETIME(latency_ms) AS ecrit_a_us
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85 AND day = '2026-11-26';

-- Demonstration courte : TTL de 5 secondes. Le SELECT qui suit cible
-- exactement cette ligne (cle complete) : il renvoie 1 ligne avec un TTL de
-- 5 s au plus. Relancez-le a la main apres 5 s : 0 rows, la ligne a expire.
INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (b6d1f6bb-f48f-409c-89a2-24410ac4de85, '2026-11-26', '2026-11-26 20:16:00.000+0000',
        'debug', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60, 388)
USING TTL 5;
SELECT event_ts, TTL(latency_ms) AS ttl_restant_s FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85 AND day = '2026-11-26'
  AND event_ts = '2026-11-26 20:16:00.000+0000';

-- A l'expiration : la ligne n'est plus renvoyee par les lectures. Sur disque,
-- elle devient un TOMBSTONE (marqueur de suppression), conserve
-- gc_grace_seconds (10 jours par defaut) pour que la suppression atteigne
-- toutes les repliques, puis purge lors d'une compaction.
-- Limite : beaucoup de tombstones dans une meme partition ralentissent ses
-- lectures -> ici chaque partition (joueur, jour) reste petite.


-- ---------------------------------------------------------------------------
-- 6. SUPERVISION : COURBE HORAIRE D'UNE REGION (Q6, metrics_by_region_hour)
--    Une partition (region, day) = 24 lignes. Ici le pic du soir europeen :
--    18h-23h heure de Paris (UTC+1) = 17h-22h UTC -> plage sur "hour".
-- ---------------------------------------------------------------------------
SELECT hour, players_online, avg_latency_ms, p95_latency_ms
FROM metrics_by_region_hour
WHERE region = 'EU' AND day = '2026-11-14'
  AND hour >= 17 AND hour <= 22;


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
-- perdre de mise a jour (contrairement a un "lire n puis ecrire n+1").
-- On travaille sur le 23/11, hors de la periode analysee.
UPDATE counters_by_region_day
SET matches = matches + 1, purchases = purchases + 1, revenue_cents = revenue_cents + 499
WHERE region = 'EU' AND day = '2026-11-23';

SELECT day, matches, purchases, revenue_cents
FROM counters_by_region_day
WHERE region = 'EU' AND day = '2026-11-23';

-- Un UPDATE de compteur s'execute tres bien seul (ci-dessus, et dans seed.py).
-- Pour en GROUPER plusieurs, il faut un BEGIN COUNTER BATCH : un batch normal
-- (logged) refuse les compteurs ("Cannot include a counter statement in a
-- logged batch"), car un increment n'est pas idempotent et le batchlog
-- pourrait le rejouer et compter deux fois.
BEGIN COUNTER BATCH
  UPDATE counters_by_region_day SET matches = matches + 2 WHERE region = 'EU' AND day = '2026-11-23';
  UPDATE counters_by_region_day SET matches = matches + 1 WHERE region = 'NA' AND day = '2026-11-23';
APPLY BATCH;

SELECT region, day, matches FROM counters_by_region_day WHERE region = 'EU' AND day = '2026-11-23';
SELECT region, day, matches FROM counters_by_region_day WHERE region = 'NA' AND day = '2026-11-23';

-- Remise a zero de la demonstration : un compteur ne se remet pas a une
-- valeur precise, on le DECREMENTE du meme montant (le fichier reste
-- rejouable). On evite DELETE : Cassandra deconseille de re-incrementer un
-- compteur supprime (les nouveaux increments peuvent etre ignores).
-- Autres limites : pas d'INSERT, pas de TTL, pas d'index -> statistiques.
BEGIN COUNTER BATCH
  UPDATE counters_by_region_day SET matches = matches - 3, purchases = purchases - 1,
         revenue_cents = revenue_cents - 499 WHERE region = 'EU' AND day = '2026-11-23';
  UPDATE counters_by_region_day SET matches = matches - 1 WHERE region = 'NA' AND day = '2026-11-23';
APPLY BATCH;


-- ---------------------------------------------------------------------------
-- 8. JOUEURS D'UNE REGION / D'UNE PLATEFORME (Q8, players_by_region)
--    platform est la 1re colonne de clustering : la filtrer est un prefixe
--    de la cle de clustering, donc une tranche contigue de la partition.
-- ---------------------------------------------------------------------------
SELECT region, platform, pseudo, country, signup_date
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';


-- ---------------------------------------------------------------------------
-- 9. BATCH LOGGED : COHERENCE ENTRE TABLES
--    Inscription d'un joueur : il doit apparaitre a la fois dans players et
--    dans players_by_region (table denormalisee). Un BATCH LOGGED garantit
--    l'atomicite "tout ou rien, a terme" : le batch est d'abord ecrit dans le
--    batchlog de 2 noeuds ; si le coordinateur tombe en cours de route, un
--    autre noeud le rejoue. Pas d'isolation entre partitions : un lecteur
--    peut voir une table a jour avant l'autre pendant un court instant.
--
--    QUAND L'UTILISER : ecrire la MEME donnee dans plusieurs tables
--    denormalisees (ce cas), ou plusieurs lignes d'UNE MEME partition (alors
--    atomique ET isole ; Cassandra saute le batchlog, c'est aussi rapide
--    qu'une ecriture simple).
--    QUAND NE PAS L'UTILISER : pour charger en masse des lignes de partitions
--    differentes "pour aller plus vite". C'est un anti-pattern : le
--    coordinateur doit tout recevoir puis tout redistribuer, le batchlog
--    double les ecritures -> plus lent, et risque de surcharge (warning au-dela
--    de 5 Ko, refus au-dela de 50 Ko). Pour le volume, ingest/seed.py utilise
--    des ecritures asynchrones concurrentes (execute_concurrent_with_args).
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

-- Batch sur UNE SEULE partition (meme player_id, meme day) : les 2 lignes de
-- la session sont appliquees ensemble, de facon atomique et isolee.
BEGIN BATCH
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:00:00.000+0000',
          'login', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 41);
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:30:00.000+0000',
          'logout', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 39);
APPLY BATCH;
SELECT event_ts, event_type FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';

-- Nettoyage du joueur de demonstration, lui aussi atomique sur 2 tables,
-- puis de sa partition d'evenements (un seul tombstone de partition).
BEGIN BATCH
  DELETE FROM players WHERE player_id = 00000000-0000-4000-8000-0000000000aa;
  DELETE FROM players_by_region
  WHERE region = 'EU' AND platform = 'PC' AND player_id = 00000000-0000-4000-8000-0000000000aa;
APPLY BATCH;
DELETE FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';


-- ---------------------------------------------------------------------------
-- 10. ALLOW FILTERING : LA REQUETE A EVITER
--     Besoin du studio : "les joueurs mobiles d'Oceanie" (cible d'une
--     campagne). Dans la table players, region et platform ne font pas partie
--     de la cle primaire. Sans ALLOW FILTERING, Cassandra refuse la requete :
--       InvalidRequest: "Cannot execute this query as it might involve data
--       filtering and thus may have unpredictable performance..."
--
--     Avec ALLOW FILTERING, elle fonctionne... en lisant TOUTES les partitions
--     de la table sur TOUS les noeuds (scan complet), puis en jetant les lignes
--     qui ne correspondent pas : ici 300 lignes lues pour en garder 6.
--     Le cout croit avec la taille de la TABLE, pas avec celle du resultat :
--     avec des millions de joueurs -> timeouts, charge sur tout le cluster,
--     latence imprevisible. Meme probleme, en pire, sur la table d'evenements
--     (filtrer event_type = 'purchase' scannerait tous les evenements).
-- ---------------------------------------------------------------------------
SELECT pseudo, region, platform
FROM players
WHERE region = 'OCE' AND platform = 'mobile'
ALLOW FILTERING;

-- SOLUTION RETENUE : une table construite pour la requete (Q8).
-- players_by_region a pour partition la region et pour 1re colonne de
-- clustering la plateforme : on lit UNE partition, une tranche contigue.
SELECT pseudo, region, platform
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';

-- Alternative : un index secondaire SAI (Cassandra 5). Il evite ALLOW FILTERING
-- sans nouvelle table, mais une requete par index SANS cle de partition
-- interroge quand meme tous les noeuds (scatter-gather) : acceptable pour une
-- requete occasionnelle sur une petite table, moins bon qu'une table dediee
-- pour une requete frequente. L'index se construit en arriere-plan (requete
-- refusee avec INDEX_NOT_AVAILABLE tant qu'il n'est pas pret), donc a la main :
--   CREATE INDEX IF NOT EXISTS players_platform_sai ON players (platform) USING 'sai';
--   CREATE INDEX IF NOT EXISTS players_region_sai   ON players (region)   USING 'sai';
--   SELECT pseudo, region, platform FROM players WHERE region = 'OCE' AND platform = 'mobile';
--   DROP INDEX IF EXISTS players_platform_sai;
--   DROP INDEX IF EXISTS players_region_sai;
-- Pour les achats : on lit les compteurs (purchases, revenue_cents) de
-- counters_by_region_day ; pour le detail, une table purchases_by_region_day
-- (PRIMARY KEY ((region, day), event_ts, player_id)) : les achats sont rares
-- (au plus une dizaine par jour en EU ici), la partition reste petite.


-- ---------------------------------------------------------------------------
-- 11. NIVEAUX DE COHERENCE (demonstration complete : scripts/replication_demo.sh)
--     RF = 2, QUORUM = 2 repliques. Les 2 noeuds sont en ligne : QUORUM repond.
--     Avec un noeud arrete, ONE repond toujours, QUORUM echoue en lecture comme
--     en ecriture ("Cannot achieve consistency level QUORUM") : c'est le
--     comportement attendu, Cassandra refuse plutot que de mentir sur la coherence.
-- ---------------------------------------------------------------------------
CONSISTENCY QUORUM;
SELECT pseudo, region FROM players WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85;
CONSISTENCY ONE;

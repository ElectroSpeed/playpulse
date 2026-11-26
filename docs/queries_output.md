# Sortie de cql/queries.cql

Genere par `python scripts/run_queries.py` (chaque requete est suivie de son resultat).

```sql
CONSISTENCY ONE;   -- ONE suffit : RF = 2, une replique repond (voir section 11)


-- ---------------------------------------------------------------------------
-- 1. LECTURE PAR CLE PRIMAIRE (Q1, table players)
--    Une partition = un joueur : lecture directe sur un noeud proprietaire.
-- ---------------------------------------------------------------------------
SELECT player_id, pseudo, country, region, platform, signup_date
FROM players
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85;
```
```text
Consistency level set to ONE.
```

> ---------------------------------------------------------------------------
> 2. LECTURE PAR CLE COMPOSITE (Q2, table events_by_player_day)
> La cle de partition est (player_id, day) : il faut fournir LES DEUX
> composantes pour que Cassandra calcule le token et sache quel noeud
> interroger. Resultat trie par event_ts DESC (ordre de clustering).
> ---------------------------------------------------------------------------

```sql
SELECT event_ts, event_type, game_mode, match_duration_s, score, latency_ms
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14';
```
```text
event_ts                   | event_type  | game_mode     | match_duration_s | score | latency_ms
---------------------------+-------------+---------------+------------------+-------+-----------
2026-11-14 23:45:48.011000 | match_start | ranked        | null             | null  | 10        
2026-11-14 23:44:04.315000 | login       | null          | null             | null  | 35        
2026-11-14 23:25:04.359000 | logout      | null          | null             | null  | 38        
2026-11-14 23:24:07.983000 | match_end   | battle_royale | 1098             | 1533  | 43        
2026-11-14 23:05:49.473000 | match_start | battle_royale | null             | null  | 51        
2026-11-14 23:03:46.571000 | match_end   | ranked        | 1016             | 3041  | 37        
2026-11-14 22:46:50.804000 | match_start | ranked        | null             | null  | 39        
2026-11-14 22:46:08.683000 | login       | null          | null             | null  | 43        
2026-11-14 22:28:49.313000 | logout      | null          | null             | null  | 27        
2026-11-14 22:27:35.760000 | match_end   | ranked        | 1078             | 2585  | 20        
2026-11-14 22:09:37.467000 | match_start | ranked        | null             | null  | 19        
2026-11-14 22:08:40.868000 | match_end   | battle_royale | 1342             | 2749  | 28        
2026-11-14 21:46:18.115000 | match_start | battle_royale | null             | null  | 11        
2026-11-14 21:45:29.982000 | match_end   | ranked        | 1307             | 2378  | 5         
2026-11-14 21:23:42.709000 | match_start | ranked        | null             | null  | 5         
2026-11-14 21:22:59.060000 | match_end   | ranked        | 1428             | 2713  | 12        
2026-11-14 20:59:11.312000 | match_start | ranked        | null             | null  | 21        
2026-11-14 20:58:15.150000 | match_end   | quick         | 431              | 1278  | 21        
2026-11-14 20:51:04.595000 | match_start | quick         | null             | null  | 16        
2026-11-14 20:49:15.694000 | login       | null          | null             | null  | 15        
2026-11-14 19:08:56.115000 | logout      | null          | null             | null  | 22        
2026-11-14 19:07:59.833000 | match_end   | ranked        | 973              | 2319  | 10        
2026-11-14 18:51:47.089000 | match_start | ranked        | null             | null  | 9         
2026-11-14 18:50:54.865000 | match_end   | battle_royale | 1446             | 2364  | 20        
2026-11-14 18:26:49.123000 | match_start | battle_royale | null             | null  | 9         
2026-11-14 18:25:18.549000 | match_end   | battle_royale | 1018             | 1647  | 18        
2026-11-14 18:08:20.478000 | match_start | battle_royale | null             | null  | 28        
2026-11-14 18:06:41.852000 | login       | null          | null             | null  | 23        
2026-11-14 15:33:50.326000 | logout      | null          | null             | null  | 68        
2026-11-14 15:32:44.159000 | match_end   | ranked        | 1266             | 4439  | 38        
2026-11-14 15:11:38.290000 | match_start | ranked        | null             | null  | 34        
2026-11-14 15:10:52.179000 | match_end   | quick         | 388              | 1233  | 22        
2026-11-14 15:04:24.571000 | match_start | quick         | null             | null  | 29        
2026-11-14 15:02:56.404000 | match_end   | ranked        | 1215             | 2874  | 88        
2026-11-14 14:42:41.563000 | match_start | ranked        | null             | null  | 34        
2026-11-14 14:40:19.843000 | match_end   | ranked        | 1347             | 4069  | 40        
2026-11-14 14:17:52.935000 | match_start | ranked        | null             | null  | 34        
2026-11-14 14:16:32.594000 | match_end   | quick         | 453              | 1347  | 35        
2026-11-14 14:08:59.553000 | match_start | quick         | null             | null  | 51        
2026-11-14 14:07:19.853000 | login       | null          | null             | null  | 31        
2026-11-14 09:23:17.855000 | logout      | null          | null             | null  | 42        
2026-11-14 09:22:32.206000 | match_end   | quick         | 278              | 719   | 40        
2026-11-14 09:17:53.499000 | match_start | quick         | null             | null  | 40        
2026-11-14 09:16:33.966000 | login       | null          | null             | null  | 41        

(44 rows)
```

> ---------------------------------------------------------------------------
> 3. PLAGE TEMPORELLE SUR LA CLE DE CLUSTERING (Q3)
> "Qu'a fait ce joueur entre 18h et 21h UTC ?" : dans une partition, les
> lignes sont stockees triees par event_ts, la plage est donc une tranche
> contigue lue d'un seul tenant (aucun filtrage ligne a ligne).
> Les bornes portent sur la colonne de clustering, apres egalite sur
> toute la cle de partition.
> ---------------------------------------------------------------------------

```sql
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
  AND event_ts >= '2026-11-14 18:00:00+0000'
  AND event_ts <  '2026-11-14 21:00:00+0000';
```
```text
event_ts                   | event_type  | game_mode     | score
---------------------------+-------------+---------------+------
2026-11-14 20:59:11.312000 | match_start | ranked        | null 
2026-11-14 20:58:15.150000 | match_end   | quick         | 1278 
2026-11-14 20:51:04.595000 | match_start | quick         | null 
2026-11-14 20:49:15.694000 | login       | null          | null 
2026-11-14 19:08:56.115000 | logout      | null          | null 
2026-11-14 19:07:59.833000 | match_end   | ranked        | 2319 
2026-11-14 18:51:47.089000 | match_start | ranked        | null 
2026-11-14 18:50:54.865000 | match_end   | battle_royale | 2364 
2026-11-14 18:26:49.123000 | match_start | battle_royale | null 
2026-11-14 18:25:18.549000 | match_end   | battle_royale | 1647 
2026-11-14 18:08:20.478000 | match_start | battle_royale | null 
2026-11-14 18:06:41.852000 | login       | null          | null 

(12 rows)
```

> ---------------------------------------------------------------------------
> 4. EXPLOITATION DU CLUSTERING ORDER : LES N DERNIERS EVENEMENTS (Q4)
> CLUSTERING ORDER BY (event_ts DESC) : les plus recents sont en tete de
> partition. LIMIT 5 lit les 5 premieres lignes et s'arrete : cout
> constant, quelle que soit la taille de la partition.
> ---------------------------------------------------------------------------

```sql
SELECT event_ts, event_type, game_mode, score
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
LIMIT 5;
```
```text
event_ts                   | event_type  | game_mode     | score
---------------------------+-------------+---------------+------
2026-11-14 23:45:48.011000 | match_start | ranked        | null 
2026-11-14 23:44:04.315000 | login       | null          | null 
2026-11-14 23:25:04.359000 | logout      | null          | null 
2026-11-14 23:24:07.983000 | match_end   | battle_royale | 1533 
2026-11-14 23:05:49.473000 | match_start | battle_royale | null 

(5 rows)
```

> Ordre inverse autorise (lecture de la partition "a l'envers") : les 3
> PREMIERS evenements de la journee. ORDER BY n'est possible que sur la
> colonne de clustering, jamais sur une colonne ordinaire.

```sql
SELECT event_ts, event_type
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85
  AND day = '2026-11-14'
ORDER BY event_ts ASC
LIMIT 3;
```
```text
event_ts                   | event_type 
---------------------------+------------
2026-11-14 09:16:33.966000 | login      
2026-11-14 09:17:53.499000 | match_start
2026-11-14 09:22:32.206000 | match_end  

(3 rows)
```

> ---------------------------------------------------------------------------
> 5. INSERTION AVEC TTL : LOGS DE DEBUG QUI EXPIRENT (Q5)
> Le client envoie des logs de debug (trace d'un lag). Utiles quelques
> jours pour le support, inutiles ensuite : USING TTL les fait disparaitre
> seuls, sans job de nettoyage. Ici 600 s (10 min) pour la demonstration ;
> en production on mettrait 7 jours (604800 s).
> ---------------------------------------------------------------------------

```sql
INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (b6d1f6bb-f48f-409c-89a2-24410ac4de85, '2026-11-26', '2026-11-26 20:15:00.000+0000',
        'debug', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60, 412)
USING TTL 600;
```
```text
(ok)
```

> Verification : TTL() = secondes restantes avant expiration (un peu moins de
> 600) ; WRITETIME() = horodatage de l'ecriture, en microsecondes.

```sql
SELECT event_ts, event_type, latency_ms, TTL(latency_ms) AS ttl_restant_s,
       WRITETIME(latency_ms) AS ecrit_a_us
FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85 AND day = '2026-11-26';
```
```text
event_ts            | event_type | latency_ms | ttl_restant_s | ecrit_a_us      
--------------------+------------+------------+---------------+-----------------
2026-11-26 20:16:00 | debug      | 388        | 2             | 1795732044310034
2026-11-26 20:15:00 | debug      | 412        | 600           | 1795732047119951

(2 rows)
```

> Demonstration courte : TTL de 5 secondes. Relancez ce SELECT apres 5 s :
> la ligne a disparu (0 rows).

```sql
INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (b6d1f6bb-f48f-409c-89a2-24410ac4de85, '2026-11-26', '2026-11-26 20:16:00.000+0000',
        'debug', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60, 388)
USING TTL 5;
```
```text
(ok)
```

```sql
SELECT event_ts, TTL(latency_ms) AS ttl_restant_s FROM events_by_player_day
WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85 AND day = '2026-11-26';
```
```text
event_ts            | ttl_restant_s
--------------------+--------------
2026-11-26 20:16:00 | 5            
2026-11-26 20:15:00 | 600          

(2 rows)
```

> A l'expiration : la ligne n'est plus renvoyee par les lectures. Sur disque,
> elle devient un TOMBSTONE (marqueur de suppression), conserve
> gc_grace_seconds (10 jours par defaut) pour que la suppression atteigne
> toutes les repliques, puis purge a la compaction. Avec TWCS, une fenetre
> dont toutes les lignes ont expire est supprimee d'un bloc.
> Limite : beaucoup de tombstones dans une meme partition ralentissent ses
> lectures -> ici chaque partition (joueur, jour) reste petite.
> ---------------------------------------------------------------------------
> 6. SUPERVISION : COURBE HORAIRE D'UNE REGION (Q6, metrics_by_region_hour)
> Une partition (region, day) = 24 lignes. Ici le pic du soir europeen :
> 18h-23h heure de Paris (UTC+1) = 17h-22h UTC -> plage sur "hour".
> ---------------------------------------------------------------------------

```sql
SELECT hour, players_online, avg_latency_ms, p95_latency_ms
FROM metrics_by_region_hour
WHERE region = 'EU' AND day = '2026-11-14'
  AND hour >= 17 AND hour <= 22;
```
```text
hour | players_online | avg_latency_ms | p95_latency_ms
-----+----------------+----------------+---------------
17   | 19             | 45.73          | 73.95         
18   | 21             | 44.62          | 67.6          
19   | 25             | 43.91          | 64.0          
20   | 24             | 47.47          | 70.1          
21   | 28             | 47.33          | 70.0          
22   | 21             | 45.75          | 73.8          

(6 rows)
```

> ---------------------------------------------------------------------------
> 7. COMPTEURS (Q7, counters_by_region_day)
> Lecture d'une periode pour une region : une seule partition, jours
> tries du plus recent au plus ancien (clustering day DESC).
> ---------------------------------------------------------------------------

```sql
SELECT day, sessions, matches, purchases, crashes, revenue_cents
FROM counters_by_region_day
WHERE region = 'EU' AND day >= '2026-11-16' AND day <= '2026-11-22';
```
```text
day        | sessions | matches | purchases | crashes | revenue_cents
-----------+----------+---------+-----------+---------+--------------
2026-11-22 | 130      | 365     | 5         | 5       | 2395         
2026-11-21 | 136      | 388     | 11        | 4       | 5689         
2026-11-20 | 91       | 225     | 9         | 3       | 2691         
2026-11-19 | 75       | 202     | 8         | 4       | 6692         
2026-11-18 | 103      | 281     | 8         | 7       | 3292         
2026-11-17 | 84       | 229     | 5         | 7       | 5295         
2026-11-16 | 75       | 213     | 2         | 7       | 598          

(7 rows)
```

> Mise a jour d'un compteur : increment atomique cote serveur, sans lecture
> prealable. Deux serveurs de jeu peuvent incrementer en meme temps sans
> perdre de mise a jour (contrairement a un "lire n puis ecrire n+1").
> On travaille sur le 23/11, hors de la periode analysee.

```sql
UPDATE counters_by_region_day
SET matches = matches + 1, purchases = purchases + 1, revenue_cents = revenue_cents + 499
WHERE region = 'EU' AND day = '2026-11-23';
```
```text
(ok)
```

```sql
SELECT day, matches, purchases, revenue_cents
FROM counters_by_region_day
WHERE region = 'EU' AND day = '2026-11-23';
```
```text
day        | matches | purchases | revenue_cents
-----------+---------+-----------+--------------
2026-11-23 | 1       | 1         | 499          

(1 rows)
```

> Plusieurs compteurs d'un coup : BEGIN COUNTER BATCH. Un UPDATE de compteur
> est REFUSE dans un BATCH normal ("Cannot include a counter statement in a
> logged batch") : un increment n'est pas idempotent, le batchlog pourrait le
> rejouer et compter deux fois. Le COUNTER BATCH n'utilise donc pas de batchlog.

```sql
BEGIN COUNTER BATCH
  UPDATE counters_by_region_day SET matches = matches + 2 WHERE region = 'EU' AND day = '2026-11-23';
  UPDATE counters_by_region_day SET matches = matches + 1 WHERE region = 'NA' AND day = '2026-11-23';
APPLY BATCH;
```
```text
(ok)
```

```sql
SELECT region, day, matches FROM counters_by_region_day WHERE region = 'EU' AND day = '2026-11-23';
```
```text
region | day        | matches
-------+------------+--------
EU     | 2026-11-23 | 6      

(1 rows)
```

```sql
SELECT region, day, matches FROM counters_by_region_day WHERE region = 'NA' AND day = '2026-11-23';
```
```text
region | day        | matches
-------+------------+--------
NA     | 2026-11-23 | 1      

(1 rows)
```

> Nettoyage : un compteur ne se remet pas a une valeur precise et ne se
> "re-insere" pas ; on supprime la ligne (DELETE). Autres limites : pas
> d'INSERT, pas de TTL, pas d'index -> a reserver aux statistiques.

```sql
DELETE FROM counters_by_region_day WHERE region = 'EU' AND day = '2026-11-23';
```
```text
(ok)
```

```sql
DELETE FROM counters_by_region_day WHERE region = 'NA' AND day = '2026-11-23';
```
```text
(ok)
```

> ---------------------------------------------------------------------------
> 8. JOUEURS D'UNE REGION / D'UNE PLATEFORME (Q8, players_by_region)
> platform est la 1re colonne de clustering : la filtrer est un prefixe
> de la cle de clustering, donc une tranche contigue de la partition.
> ---------------------------------------------------------------------------

```sql
SELECT region, platform, pseudo, country, signup_date
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';
```
```text
region | platform | pseudo         | country | signup_date
-------+----------+----------------+---------+------------
OCE    | mobile   | LuckyWizard238 | AU      | 2026-10-31 
OCE    | mobile   | RapidNinja944  | AU      | 2023-12-13 
OCE    | mobile   | BraveLynx987   | AU      | 2026-08-05 
OCE    | mobile   | MightyComet325 | AU      | 2026-01-06 
OCE    | mobile   | SilentNinja617 | AU      | 2026-11-15 
OCE    | mobile   | GoldenShark639 | AU      | 2026-05-18 

(6 rows)
```

> ---------------------------------------------------------------------------
> 9. BATCH LOGGED : COHERENCE ENTRE TABLES
> Inscription d'un joueur : il doit apparaitre a la fois dans players et
> dans players_by_region (table denormalisee). Un BATCH LOGGED garantit
> l'atomicite "tout ou rien, a terme" : le batch est d'abord ecrit dans le
> batchlog de 2 noeuds ; si le coordinateur tombe en cours de route, un
> autre noeud le rejoue. Pas d'isolation entre partitions : un lecteur
> peut voir une table a jour avant l'autre pendant un court instant.
> QUAND L'UTILISER : ecrire la MEME donnee dans plusieurs tables
> denormalisees (ce cas), ou plusieurs lignes d'UNE MEME partition (alors
> atomique ET isole ; Cassandra saute le batchlog, c'est aussi rapide
> qu'une ecriture simple).
> QUAND NE PAS L'UTILISER : pour charger en masse des lignes de partitions
> differentes "pour aller plus vite". C'est un anti-pattern : le
> coordinateur doit tout recevoir puis tout redistribuer, le batchlog
> double les ecritures -> plus lent, et risque de surcharge (warning au-dela
> de 5 Ko, refus au-dela de 50 Ko). Pour le volume, ingest/seed.py utilise
> des ecritures asynchrones concurrentes (execute_concurrent_with_args).
> ---------------------------------------------------------------------------

```sql
BEGIN BATCH
  INSERT INTO players (player_id, pseudo, country, region, platform, signup_date, segment)
  VALUES (00000000-0000-4000-8000-0000000000aa, 'DemoBatch', 'FR', 'EU', 'PC', '2026-11-26', 'occasionnel');
  INSERT INTO players_by_region (region, platform, player_id, pseudo, country, signup_date)
  VALUES ('EU', 'PC', 00000000-0000-4000-8000-0000000000aa, 'DemoBatch', 'FR', '2026-11-26');
APPLY BATCH;
```
```text
(ok)
```

```sql
SELECT pseudo, region, platform FROM players WHERE player_id = 00000000-0000-4000-8000-0000000000aa;
```
```text
pseudo    | region | platform
----------+--------+---------
DemoBatch | EU     | PC      

(1 rows)
```

```sql
SELECT pseudo, region, platform FROM players_by_region
WHERE region = 'EU' AND platform = 'PC' AND player_id = 00000000-0000-4000-8000-0000000000aa;
```
```text
pseudo    | region | platform
----------+--------+---------
DemoBatch | EU     | PC      

(1 rows)
```

> Batch sur UNE SEULE partition (meme player_id, meme day) : les 2 lignes de
> la session sont appliquees ensemble, de facon atomique et isolee.

```sql
BEGIN BATCH
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:00:00.000+0000',
          'login', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 41);
  INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
  VALUES (00000000-0000-4000-8000-0000000000aa, '2026-11-26', '2026-11-26 20:30:00.000+0000',
          'logout', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f62, 39);
APPLY BATCH;
```
```text
(ok)
```

```sql
SELECT event_ts, event_type FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';
```
```text
event_ts            | event_type
--------------------+-----------
2026-11-26 20:30:00 | logout    
2026-11-26 20:00:00 | login     

(2 rows)
```

> Nettoyage du joueur de demonstration, lui aussi atomique sur 2 tables,
> puis de sa partition d'evenements (un seul tombstone de partition).

```sql
BEGIN BATCH
  DELETE FROM players WHERE player_id = 00000000-0000-4000-8000-0000000000aa;
  DELETE FROM players_by_region
  WHERE region = 'EU' AND platform = 'PC' AND player_id = 00000000-0000-4000-8000-0000000000aa;
APPLY BATCH;
```
```text
(ok)
```

```sql
DELETE FROM events_by_player_day
WHERE player_id = 00000000-0000-4000-8000-0000000000aa AND day = '2026-11-26';
```
```text
(ok)
```

> ---------------------------------------------------------------------------
> 10. ALLOW FILTERING : LA REQUETE A EVITER
> Besoin du studio : "les joueurs mobiles d'Oceanie" (cible d'une
> campagne). Dans la table players, region et platform ne font pas partie
> de la cle primaire. Sans ALLOW FILTERING, Cassandra refuse la requete :
> InvalidRequest: "Cannot execute this query as it might involve data
> filtering and thus may have unpredictable performance..."
> Avec ALLOW FILTERING, elle fonctionne... en lisant TOUTES les partitions
> de la table sur TOUS les noeuds (scan complet), puis en jetant les lignes
> qui ne correspondent pas : ici 300 lignes lues pour en garder 6.
> Le cout croit avec la taille de la TABLE, pas avec celle du resultat :
> avec des millions de joueurs -> timeouts, charge sur tout le cluster,
> latence imprevisible. Meme probleme, en pire, sur la table d'evenements
> (filtrer event_type = 'purchase' scannerait tous les evenements).
> ---------------------------------------------------------------------------

```sql
SELECT pseudo, region, platform
FROM players
WHERE region = 'OCE' AND platform = 'mobile'
ALLOW FILTERING;
```
```text
pseudo         | region | platform
---------------+--------+---------
GoldenShark639 | OCE    | mobile  
SilentNinja617 | OCE    | mobile  
LuckyWizard238 | OCE    | mobile  
RapidNinja944  | OCE    | mobile  
MightyComet325 | OCE    | mobile  
BraveLynx987   | OCE    | mobile  

(6 rows)
```

> SOLUTION RETENUE : une table construite pour la requete (Q8).
> players_by_region a pour partition la region et pour 1re colonne de
> clustering la plateforme : on lit UNE partition, une tranche contigue.

```sql
SELECT pseudo, region, platform
FROM players_by_region
WHERE region = 'OCE' AND platform = 'mobile';
```
```text
pseudo         | region | platform
---------------+--------+---------
LuckyWizard238 | OCE    | mobile  
RapidNinja944  | OCE    | mobile  
BraveLynx987   | OCE    | mobile  
MightyComet325 | OCE    | mobile  
SilentNinja617 | OCE    | mobile  
GoldenShark639 | OCE    | mobile  

(6 rows)
```

> Alternative : un index secondaire SAI (Cassandra 5). Il evite ALLOW FILTERING
> sans nouvelle table, mais une requete par index SANS cle de partition
> interroge quand meme tous les noeuds (scatter-gather) : acceptable pour une
> requete occasionnelle sur une petite table, moins bon qu'une table dediee
> pour une requete frequente. L'index se construit en arriere-plan (requete
> refusee avec INDEX_NOT_AVAILABLE tant qu'il n'est pas pret), donc a la main :
> CREATE INDEX IF NOT EXISTS players_platform_sai ON players (platform) USING 'sai';
> CREATE INDEX IF NOT EXISTS players_region_sai   ON players (region)   USING 'sai';
> SELECT pseudo, region, platform FROM players WHERE region = 'OCE' AND platform = 'mobile';
> DROP INDEX IF EXISTS players_platform_sai;
> DROP INDEX IF EXISTS players_region_sai;
> Pour les achats : on lit les compteurs (purchases, revenue_cents) de
> counters_by_region_day ; pour le detail, une table purchases_by_day
> (PRIMARY KEY ((day), event_ts, player_id)).
> ---------------------------------------------------------------------------
> 11. NIVEAUX DE COHERENCE (demonstration complete : scripts/replication_demo.sh)
> RF = 2, QUORUM = 2 repliques. Les 2 noeuds sont en ligne : QUORUM repond.
> Avec un noeud arrete, ONE repond toujours, QUORUM echoue en lecture comme
> en ecriture ("Cannot achieve consistency level QUORUM") : c'est le
> comportement attendu, Cassandra refuse plutot que de mentir sur la coherence.
> ---------------------------------------------------------------------------

```sql
CONSISTENCY QUORUM;
```
```text
Consistency level set to QUORUM.
```

```sql
SELECT pseudo, region FROM players WHERE player_id = b6d1f6bb-f48f-409c-89a2-24410ac4de85;
```
```text
pseudo        | region
--------------+-------
LuckyViper947 | EU    

(1 rows)
```

```sql
CONSISTENCY ONE;
```
```text
Consistency level set to ONE.
```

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
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de;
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
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de
  AND day = '2026-11-14';
```
```text
event_ts                   | event_type  | game_mode | match_duration_s | score | latency_ms
---------------------------+-------------+-----------+------------------+-------+-----------
2026-11-14 21:54:29.078000 | logout      | null      | null             | null  | 125       
2026-11-14 21:53:33.972000 | match_end   | ranked    | 1222             | 669   | 22        
2026-11-14 21:33:11.585000 | match_start | ranked    | null             | null  | 35        
2026-11-14 21:31:46.860000 | match_end   | ranked    | 1176             | 1095  | 39        
2026-11-14 21:12:11.134000 | match_start | ranked    | null             | null  | 40        
2026-11-14 21:11:15.431000 | login       | null      | null             | null  | 29        
2026-11-14 19:44:54.831000 | logout      | null      | null             | null  | 29        
2026-11-14 19:44:17.533000 | match_end   | quick     | 456              | 792   | 32        
2026-11-14 19:36:41.719000 | match_start | quick     | null             | null  | 43        
2026-11-14 19:35:44.107000 | match_end   | quick     | 547              | 605   | 29        
2026-11-14 19:26:36.577000 | match_start | quick     | null             | null  | 40        
2026-11-14 19:25:56.243000 | login       | null      | null             | null  | 30        
2026-11-14 18:26:22.423000 | logout      | null      | null             | null  | 47        
2026-11-14 18:25:43.671000 | match_end   | coop      | 1589             | 981   | 36        
2026-11-14 17:59:14.930000 | match_start | coop      | null             | null  | 44        
2026-11-14 17:58:06.504000 | match_end   | ranked    | 855              | 1718  | 48        
2026-11-14 17:43:52.331000 | match_start | ranked    | null             | null  | 42        
2026-11-14 17:41:58.407000 | match_end   | coop      | 1248             | 735   | 45        
2026-11-14 17:21:09.609000 | match_start | coop      | null             | null  | 58        
2026-11-14 17:20:20.410000 | login       | null      | null             | null  | 56        
2026-11-14 16:54:17.185000 | logout      | null      | null             | null  | 33        
2026-11-14 16:53:38.282000 | match_end   | quick     | 549              | 696   | 47        
2026-11-14 16:44:28.773000 | match_start | quick     | null             | null  | 40        
2026-11-14 16:43:33.409000 | match_end   | quick     | 574              | 350   | 47        
2026-11-14 16:33:59.160000 | match_start | quick     | null             | null  | 38        
2026-11-14 16:33:06.864000 | match_end   | quick     | 503              | 578   | 41        
2026-11-14 16:24:43.967000 | match_start | quick     | null             | null  | 89        
2026-11-14 16:23:45.776000 | match_end   | coop      | 1780             | 2644  | 33        
2026-11-14 15:54:06.091000 | match_start | coop      | null             | null  | 39        
2026-11-14 15:52:23.418000 | login       | null      | null             | null  | 33        
2026-11-14 14:56:28.682000 | logout      | null      | null             | null  | 44        
2026-11-14 14:55:19.266000 | match_end   | ranked    | 1415             | 2154  | 47        
2026-11-14 14:31:44.851000 | match_start | ranked    | null             | null  | 40        
2026-11-14 14:29:52.808000 | match_end   | coop      | 1139             | 700   | 48        
2026-11-14 14:10:53.812000 | match_start | coop      | null             | null  | 52        
2026-11-14 14:09:25.040000 | login       | null      | null             | null  | 55        
2026-11-14 03:03:58.698000 | logout      | null      | null             | null  | 25        
2026-11-14 03:02:56.735000 | match_end   | quick     | 468              | 683   | 32        
2026-11-14 02:55:08.036000 | match_start | quick     | null             | null  | 20        
2026-11-14 02:53:35.769000 | match_end   | ranked    | 1386             | 2338  | 29        
2026-11-14 02:30:30.010000 | match_start | ranked    | null             | null  | 15        
2026-11-14 02:29:57.211000 | login       | null      | null             | null  | 20        

(42 rows)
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
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de
  AND day = '2026-11-14'
  AND event_ts >= '2026-11-14 18:00:00+0000'
  AND event_ts <  '2026-11-14 21:00:00+0000';
```
```text
event_ts                   | event_type  | game_mode | score
---------------------------+-------------+-----------+------
2026-11-14 19:44:54.831000 | logout      | null      | null 
2026-11-14 19:44:17.533000 | match_end   | quick     | 792  
2026-11-14 19:36:41.719000 | match_start | quick     | null 
2026-11-14 19:35:44.107000 | match_end   | quick     | 605  
2026-11-14 19:26:36.577000 | match_start | quick     | null 
2026-11-14 19:25:56.243000 | login       | null      | null 
2026-11-14 18:26:22.423000 | logout      | null      | null 
2026-11-14 18:25:43.671000 | match_end   | coop      | 981  

(8 rows)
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
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de
  AND day = '2026-11-14'
LIMIT 5;
```
```text
event_ts                   | event_type  | game_mode | score
---------------------------+-------------+-----------+------
2026-11-14 21:54:29.078000 | logout      | null      | null 
2026-11-14 21:53:33.972000 | match_end   | ranked    | 669  
2026-11-14 21:33:11.585000 | match_start | ranked    | null 
2026-11-14 21:31:46.860000 | match_end   | ranked    | 1095 
2026-11-14 21:12:11.134000 | match_start | ranked    | null 

(5 rows)
```

> Ordre inverse autorise (lecture de la partition "a l'envers") : les 3
> PREMIERS evenements de la journee. ORDER BY n'est possible que sur la
> colonne de clustering, jamais sur une colonne ordinaire.

```sql
SELECT event_ts, event_type
FROM events_by_player_day
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de
  AND day = '2026-11-14'
ORDER BY event_ts ASC
LIMIT 3;
```
```text
event_ts                   | event_type 
---------------------------+------------
2026-11-14 02:29:57.211000 | login      
2026-11-14 02:30:30.010000 | match_start
2026-11-14 02:53:35.769000 | match_end  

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
VALUES (c01f36bf-3e6d-458b-b367-c28de1b294de, '2026-11-26', '2026-11-26 20:15:00.000+0000',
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
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de AND day = '2026-11-26';
```
```text
event_ts            | event_type | latency_ms | ttl_restant_s | ecrit_a_us      
--------------------+------------+------------+---------------+-----------------
2026-11-26 20:15:00 | debug      | 412        | 600           | 1795729795592724

(1 rows)
```

> Demonstration courte : TTL de 5 secondes. Relancez ce SELECT apres 5 s :
> la ligne a disparu (0 rows).

```sql
INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (c01f36bf-3e6d-458b-b367-c28de1b294de, '2026-11-26', '2026-11-26 20:16:00.000+0000',
        'debug', 0b5c1d2e-3f40-4a51-8b62-7c83d94e5f60, 388)
USING TTL 5;
```
```text
(ok)
```

```sql
SELECT event_ts, TTL(latency_ms) AS ttl_restant_s FROM events_by_player_day
WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de AND day = '2026-11-26';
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
17   | 19             | 48.45          | 68.85         
18   | 28             | 48.85          | 74.9          
19   | 25             | 43.98          | 67.0          
20   | 25             | 43.02          | 66.4          
21   | 25             | 49.31          | 85.6          
22   | 14             | 43.16          | 67.0          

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
2026-11-22 | 125      | 357     | 11        | 8       | 3289         
2026-11-21 | 154      | 441     | 12        | 10      | 10788        
2026-11-20 | 104      | 272     | 3         | 5       | 3297         
2026-11-19 | 96       | 279     | 5         | 4       | 1495         
2026-11-18 | 102      | 285     | 9         | 1       | 2491         
2026-11-17 | 94       | 254     | 6         | 6       | 5694         
2026-11-16 | 92       | 274     | 2         | 6       | 598          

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
EU     | 2026-11-23 | 3      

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
OCE    | mobile   | LuckyWizard238 | AU      | 2026-11-03 
OCE    | mobile   | RapidNinja944  | AU      | 2025-12-15 
OCE    | mobile   | BraveLynx987   | AU      | 2025-11-16 
OCE    | mobile   | MightyComet325 | AU      | 2026-06-04 
OCE    | mobile   | SilentNinja617 | AU      | 2023-11-03 
OCE    | mobile   | GoldenShark639 | AU      | 2026-08-18 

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
SELECT pseudo, region FROM players WHERE player_id = c01f36bf-3e6d-458b-b367-c28de1b294de;
```
```text
pseudo        | region
--------------+-------
WildWizard625 | EU    

(1 rows)
```

```sql
CONSISTENCY ONE;
```
```text
Consistency level set to ONE.
```

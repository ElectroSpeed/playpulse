# Préparation de la soutenance PlayPulse

Durée : 15 min, soit 8 à 10 min de présentation puis 5 à 7 min de démonstration.
Ce document contient :
1. le déroulé de la démonstration ;
2. une réponse à chacune des 10 questions de l'annexe C.3, avec **le fichier et la ligne à montrer** ;
3. une explication courte de chaque fichier ;
4. les autres questions probables.

Les numéros de ligne correspondent à la version rendue. Après une modification, relancez `grep -n` pour les retrouver.

---

## 1. Démonstration (5 à 7 min)

Avant la soutenance : ouvrir Docker Desktop, un terminal Git Bash à la racine du dépôt et Jupyter Lab. Lancer `./scripts/cluster.sh` une première fois, car le démarrage à froid prend 2 min 30.

| Temps | Action | Ce qu'on montre |
|---|---|---|
| 0:00 | `./scripts/cluster.sh` (déjà démarré : `./scripts/cluster.sh status`) | 2 lignes **UN** et `Datacenter: dc1`, le même nom que dans `schema.cql:42` |
| 0:45 | `python ingest/seed.py --reset` | temps d'insertion par table, statistiques (moyenne, écart-type, min, max, médiane), événements par type |
| 1:30 | `./scripts/cluster.sh cqlsh`, puis 3 ou 4 requêtes de `cql/queries.cql` | clé composite (§2), plage temporelle (§3), `LIMIT` (§4), `USING TTL` puis `TTL()` (§5) |
| 3:00 | `./scripts/replication_demo.sh quick` | nœud arrêté : ONE répond, QUORUM échoue en lecture **et** en écriture |
| 4:30 | Jupyter : `01_analyse.ipynb`, graphique G2, puis `output/carte_regions.html` | pics du soir en heure locale, carte (taille = actifs, couleur = latence) |
| 5:30 | Jupyter : `02_churn.ipynb`, tableau des résultats et coefficients | le modèle bat la baseline, rappel 0,80 |

**Plan B** si Docker est lent : les sorties sont déjà enregistrées dans `docs/validation/`, `docs/queries_output.md` et `docs/replication_demo_output.txt`, et les notebooks sont rendus exécutés.

---

## 2. Les 10 questions de l'annexe C.3

### Q1. « Montrez-moi la requête à laquelle répond cette table. Pourquoi cette clé de partition, et pas une autre ? »

**À montrer** : `cql/schema.cql:8-15` (liste des 8 requêtes et de leur table), puis la table `events_by_player_day` en `cql/schema.cql:91-103`.

**Réponse.** La table répond à « l'historique d'un joueur pour un jour », lu par `WHERE player_id = ? AND day = ?`.
- **Pourquoi `(player_id, day)`**, pour deux raisons :
  1. **Taille bornée** : un joueur actif génère des dizaines d'événements par jour. Avec `player_id` seul, sa partition grandirait sans fin, d'où le « bucket » journalier.
  2. **Répartition** : `player_id` est un UUID, ses tokens sont uniformes sur l'anneau. Les écritures se répartissent sur les 2 nœuds, sans *hot partition*.
- **Pourquoi pas une autre clé** :
  - `region` concentrerait 45 % des écritures (EU) sur une seule partition géante ;
  - `day` seul mettrait tous les événements du jour dans une partition ;
  - `event_type` n'a que 6 valeurs, donc 6 partitions énormes.
- Les autres tables suivent la même logique :
  - `metrics_by_region_hour` : partition `(region, day)`, 24 lignes (`schema.cql:127`) ;
  - `counters_by_region_day` : partition `region`, 365 lignes par an (`schema.cql:154`) ;
  - `players_by_region` : partition `region` (`schema.cql:178`).

### Q2. « Que se passe-t-il si je demande tous les événements d'une région sur un mois avec votre modèle ? »

**À montrer** : `cql/schema.cql:183-198`.

**Réponse.** Ce modèle ne sert pas cette requête directement : `region` ne fait pas partie de la clé de `events_by_player_day`.
- **Avec ALLOW FILTERING** : ce serait un scan complet du cluster, donc interdit.
- **La seule façon propre** : lire `players_by_region` (1 partition), puis chaque partition `(joueur, jour)` de la région, soit par exemple 133 × 30 = 3 990 lectures en parallèle. C'est ce que font les notebooks (6 300 partitions en 3 s), mais c'est réservé à une analyse ponctuelle, pas à une requête interactive.
- **Si le besoin devient fréquent**, on ajoute `events_by_region_day` avec `PRIMARY KEY ((region, day, bucket), event_ts, player_id)` : le bucket correspond à l'heure, et un mois fait 30 × 24 partitions bornées.
- **Jamais `((region), …)`** : la partition grossirait sans limite (des millions de lignes par jour en EU).
- **Pour des agrégats mensuels**, les tables `counters_by_region_day` (une seule lecture par région) et `metrics_by_region_hour` suffisent déjà.

### Q3. « Quelle est la différence entre la clé de partition et la clé de clustering ? Montrez-le sur votre table. »

**À montrer** : `cql/schema.cql:102-103`, puis `cql/queries.cql:41-55` (plage) et `57-66` (LIMIT).

**Réponse.** Dans `PRIMARY KEY ((player_id, day), event_ts)` :
- **Clé de partition `(player_id, day)`** : elle est hachée (Murmur3) en un token, qui décide **sur quel nœud** est stockée la donnée. Il faut donner **toutes** ses colonnes en égalité, sinon Cassandra ne sait pas quel nœud interroger.
- **Clé de clustering `event_ts`** : elle décide **l'ordre des lignes à l'intérieur** de la partition, ici `DESC`, du plus récent au plus ancien.
  - On peut faire des plages (`event_ts >= … AND event_ts < …`) : c'est une tranche contiguë sur le disque.
  - `LIMIT 5` renvoie les 5 plus récents en ne lisant que 5 lignes.
  - `ORDER BY event_ts ASC` lit la partition à l'envers.
  - On ne peut **pas** filtrer sur une colonne ordinaire comme `event_type` sans `ALLOW FILTERING`.

### Q4. « Arrêtez un nœud. La lecture fonctionne-t-elle en ONE ? et en QUORUM ? Pourquoi ? »

**À montrer** : lancer `./scripts/replication_demo.sh quick` (étapes en `scripts/replication_demo.sh:71-99`) ; le keyspace en `cql/schema.cql:41-43` ; la sortie complète dans `docs/replication_demo_output.txt`.

**Réponse.**
- **RF = 2** : chaque ligne existe sur les **2** nœuds. `nodetool getendpoints` affiche les 2 adresses.
- **ONE fonctionne** : il suffit qu'**une** réplique réponde. Le nœud restant possède 100 % des données (colonne « Owns 100 % » de `nodetool status`).
- **QUORUM échoue** : il faut ⌊RF/2⌋ + 1 = **2** répliques, et il n'en reste qu'une. Cassandra renvoie `Unavailable (required_replicas: 2, alive_replicas: 1)`, aussi bien en lecture qu'en **écriture**. C'est voulu : Cassandra refuse plutôt que de garantir une cohérence qu'il ne peut pas assurer.
- **Écriture en ONE pendant la panne** : le nœud vivant garde un *hint* et le rejoue au retour du nœud 2 (hinted handoff). Le script le prouve à l'étape 7 : il arrête le nœud 1, puis retrouve la ligne sur le nœud 2 seul.
- **Le compromis** : ONE choisit la disponibilité ; QUORUM en lecture et en écriture garantit de lire la dernière écriture (W + R = 4 > RF = 2). Avec RF = 2, QUORUM ne tolère aucune panne ; il faudrait **RF = 3** pour garder QUORUM avec un nœud tombé.

### Q5. « Pourquoi avez-vous mis un TTL ici ? Que devient la donnée après expiration ? »

**À montrer** : `cql/queries.cql:80-115`.

**Réponse.**
- **Pourquoi** : les logs de debug du client servent quelques jours au support, puis ne valent plus rien. `USING TTL 600` (7 jours en production) les fait disparaître seuls, sans job de nettoyage. `TTL(colonne)` renvoie les secondes restantes et `WRITETIME()` la date d'écriture. Avec `USING TTL 5`, la ligne a disparu au second `SELECT`, 5 s plus tard.
- **Après expiration** :
  - la ligne n'est plus renvoyée par les lectures ;
  - sur disque, elle devient un **tombstone**, conservé `gc_grace_seconds` (10 jours par défaut) pour que la suppression atteigne toutes les répliques, y compris un nœud qui était éteint ;
  - la compaction la purge ensuite ;
  - avec TimeWindowCompactionStrategy (`schema.cql:104-106`), une fenêtre dont tout a expiré est supprimée d'un bloc.
- **Piège** : beaucoup de tombstones dans **une même** partition ralentissent ses lectures. Ici les partitions `(joueur, jour)` restent petites.

### Q6. « Pourquoi une table dédiée pour les compteurs ? Peut-on mélanger compteurs et colonnes normales ? »

**À montrer** : `cql/schema.cql:133-155` et `cql/queries.cql:128-166`.

**Réponse.**
- **Non, on ne peut pas mélanger** : Cassandra impose qu'une table contenant une colonne `counter` ne contienne **que** des compteurs, en dehors de la clé primaire. C'est pour cela que `counters_by_region_day` est à part.
- **Ce qu'apporte un compteur** : l'incrément se fait côté serveur (`SET matches = matches + 1`), sans lecture préalable ni conflit entre deux serveurs de jeu qui incrémentent en même temps.
- **Ses limites** :
  - pas d'`INSERT`, pas de TTL, pas de remise à une valeur précise : on ne peut que supprimer la ligne ;
  - pas d'index ;
  - il doit passer par un `BEGIN COUNTER BATCH` (`queries.cql:152`), jamais par un batch normal ;
  - **pas idempotent** : un incrément rejoué après un timeout compte deux fois. C'est aussi pour cela que `seed.py --reset` vide les tables avant de rejouer (`ingest/seed.py:613-618`).
- **Usage** : des statistiques, pas de la comptabilité.

### Q7. « Votre requête avec ALLOW FILTERING : pourquoi est-elle dangereuse en production, et comment l'avez-vous évitée ? »

**À montrer** : `cql/queries.cql:233-275`.

**Réponse.**
- **Le besoin** : `SELECT … FROM players WHERE region = 'OCE' AND platform = 'mobile' ALLOW FILTERING`. Ni `region` ni `platform` ne font partie de la clé, donc Cassandra doit **lire toutes les partitions de la table sur tous les nœuds**, puis jeter ce qui ne correspond pas : 300 lignes lues pour en garder 6.
- **Pourquoi c'est dangereux** : le coût croît avec la taille de la **table**, pas avec celle du résultat. Avec des millions de joueurs, on obtient des timeouts et une charge sur tout le cluster.
- **Solution retenue** : la table `players_by_region`, avec `PRIMARY KEY ((region), platform, player_id)` (`schema.cql:171-179`). On lit **une** partition, et `platform` est la 1re colonne de clustering, donc un simple préfixe.
- **Alternative** : un index SAI (Cassandra 5), commenté en `queries.cql:260-272`. Il évite `ALLOW FILTERING`, mais interroge quand même tous les nœuds : il convient à une requête occasionnelle.

### Q8. « Comment votre seed.py crée-t-il les pics du soir et les décrocheurs ? Montrez-le dans le code. » (à chaque membre)

**Pics du soir**
1. `ingest/seed.py:131-142` : poids horaires en **heure locale**. La ligne 135 (« 18h-23h PIC DU SOIR ») porte les poids les plus forts.
2. `ingest/seed.py:144` : multiplicateur par jour, qui rend le week-end plus actif.
3. `ingest/seed.py:410-425` : nombre de sessions du jour selon une loi de Poisson ; l'heure est tirée avec ces poids, puis **convertie en UTC** (`start_utc = local_start - offset`, ligne 425).
4. **Résultat** : 59 à 64 % des sessions démarrent entre 18h et 23h locales dans chacune des 5 régions (graphique G2 de `01_analyse.ipynb`).

**Décrocheurs**
1. `ingest/seed.py:246-248` : exactement 20 % de décrocheurs, tirés avec une probabilité plus forte en SA et en OCE et sur mobile.
2. `ingest/seed.py:266-271` : chaque décrocheur reçoit un jour de début de baisse et un jour d'arrêt, à des dates variées. 15 % d'entre eux reviennent ensuite.
3. `ingest/seed.py:282-300` (`activity_factor`) : le multiplicateur d'activité vaut 1, puis **baisse linéairement**, puis vaut 0.
4. `ingest/seed.py:438-456` (`apply_frustration`) : après chaque crash (8 %) ou session très laggée (3 %), un joueur peut commencer à décrocher.
5. **Bruit** (lignes 106-112) : fidèles qui arrêtent ou font une pause, nouveaux inscrits.
6. **Résultat** : 26 % des joueurs s'arrêtent avant la fin, et les joueurs actifs par jour baissent de 23 % en 3 semaines.

### Q9. « Votre modèle fait-il mieux que la baseline ? Sur quelle métrique, et pourquoi cette métrique pour le studio ? »

**À montrer** : `notebooks/02_churn.ipynb`, section 8 (tableau et matrices de confusion), puis le tableau des seuils.

**Réponse.** Oui. Sur 74 joueurs de test, dont 20 churners :
- `DummyClassifier` : 73 % d'exactitude, mais **rappel 0** (il ne trouve aucun churner) ;
- règle « ≥ 4 jours sans session » : rappel 0,70, F1 0,67 ;
- **régression logistique** : rappel **0,80** (16 churners sur 20), précision 0,67, F1 **0,73**, AUC 0,86.

**La métrique clé est le rappel.** Rater un joueur qui part, c'est un joueur et ses revenus perdus. Relancer à tort un joueur qui serait resté ne coûte qu'un bonus. L'exactitude trompe : la baseline atteint 73 % sans rien détecter.

Le seuil se règle selon le budget : à 0,7, la précision monte à 86 % et le rappel descend à 60 %.

**Pas de fuite de données** :
- les features sont calculées avant le 18/11 et la cible porte sur les 5 jours suivants ;
- `segment` est absent, et un `assert` le vérifie ;
- l'exactitude reste à 84 %, loin des 99 % qui signaleraient une fuite.

### Q10. « Quelle partie avez-vous faite avec l'IA générative, et qu'avez-vous dû corriger ? »

**À montrer** : la section « Usage de l'IA générative » du README et les commits `Co-Authored-By: Claude`.

**Réponse (à personnaliser avec ce que vous avez réellement vérifié).** Claude Code a produit une première version de la plupart des fichiers. Voici les problèmes **réellement rencontrés et corrigés** pendant le projet, que vous pouvez citer :
1. **Driver Cassandra sous Windows** :
   - les extensions ne se chargeaient pas, car le chemin du projet était trop long : projet déplacé dans `C:\Users\…\Projets\playpulse` ;
   - Python 3.12 n'a plus `asyncore` : ajout de `pyasyncore`.
2. **Nœud 2 injoignable depuis Windows** : le driver découvrait une adresse Docker interne. Chaque nœud annonce désormais `127.0.0.1` avec son port (`docker-compose.yml:35`, `44`, `63`).
3. **Churn trop simple, puis incohérent.**
   - Sans bruit, « décrocheur » et « churn » étaient synonymes : ajout de fidèles qui arrêtent et de décrocheurs qui reviennent.
   - Ensuite, la latence sortait avec un coefficient négatif. Le simulateur ne la reliait pas aux départs : ajout du mécanisme de frustration (`apply_frustration`), vérifié sur 6 graines.
4. **Index SAI pas prêt** juste après sa création (`INDEX_NOT_AVAILABLE`) : il est passé en commentaire, à exécuter en plusieurs temps.
5. **Démo de réplication** : `nodetool listpendinghints` n'affichait pas le hint écrit. La preuve se fait désormais par une lecture sur le nœud 2 seul.
6. **Carte** : le fond CartoDB exige désormais une clé d'API, remplacé par Esri. Les étiquettes affichaient « 81.0 » au lieu de « 81 ».
7. **Avertissements pandas 3** (`dayofweek` déprécié) et mise en forme des tableaux de résultats.

---

## 3. Rôle de chaque fichier

| Fichier | Rôle | À savoir expliquer |
|---|---|---|
| `docker-compose.yml` | 2 conteneurs Cassandra 5.0.9, réseau, volumes | seed node, `depends_on` + `healthcheck` (le nœud 2 attend le 1), heap limité (lignes 29-30), ports 9042 et 9043 |
| `scripts/cluster.sh` | démarre, attend, `nodetool status`, applique le schéma | boucle sur le nombre de nœuds `UN` puis cqlsh (lignes 44-58), `MSYS_NO_PATHCONV` pour Git Bash |
| `scripts/replication_demo.sh` | arrêt d'un nœud, ONE contre QUORUM, hinted handoff | pourquoi QUORUM = 2 avec RF = 2 |
| `scripts/run_queries.sh` / `.py` | exécutent `queries.cql` (brut ou documenté) | découpage des requêtes, niveau de cohérence |
| `cql/schema.cql` | keyspace et 5 tables, chaque table avec sa requête | NetworkTopologyStrategy, clés, TWCS, compteurs |
| `cql/queries.cql` | palette de requêtes commentées | les 11 sections |
| `ingest/seed.py` | génération réaliste et insertion | sections 1 à 9 : paramètres, joueurs, sessions, agrégats, insertion, statistiques |
| `ingest/db.py` | connexion partagée | TokenAwarePolicy : la requête va directement au nœud qui a la donnée |
| `ingest/export_json.py` | statistiques par région en JSON | `json_default` pour les `date`, `Decimal` et `UUID` (ligne 30) |
| `notebooks/01_analyse.ipynb` | qualité, indicateurs, 9 graphiques, carte, JSON | `load_partitions` (lectures concurrentes), définition de la rétention |
| `notebooks/02_churn.ipynb` | annexe B, étapes 1 à 10 | coupure du 18/11, `build_features`, stratification, rappel |
| `tests/test_seed.py` | 13 tests du générateur | reproductibilité, pic local, sessions cohérentes |
| `output/` | carte, JSON, manifeste, modèle, scores | `seed_manifest.json` relu par les notebooks |

## 4. Autres questions probables

- **Pourquoi `NetworkTopologyStrategy` avec 1 seul datacenter ?** C'est la stratégie recommandée en production. Elle utilise les datacenters et racks annoncés par le snitch, et permet d'ajouter un datacenter par zone (`'dc_eu': 2, 'dc_asia': 2`) sans migration.
- **Pourquoi `execute_concurrent_with_args` plutôt qu'un gros BATCH ?** Un batch multi-partitions passe par un seul coordinateur et par le batchlog : il est plus lent et risque de surcharger. Les écritures concurrentes vont directement aux bons nœuds, avec 64 requêtes en vol (`seed.py:550`).
- **Pourquoi des requêtes préparées ?** Le CQL est analysé une seule fois, puis on n'envoie que les valeurs : c'est plus rapide et protège de l'injection (`seed.py:567`).
- **Pourquoi `UNSET` plutôt que `null` ?** Écrire `null` crée un tombstone. `UNSET` n'écrit rien (`seed.py:577`).
- **Pourquoi la reproductibilité est-elle garantie ?** Deux générateurs initialisés avec `--seed` (`seed.py:728-729`), des UUID tirés de ce générateur (`seed.py:202`), et une date de début fixe.
- **Pourquoi le jour UTC dans `day` ?** C'est la convention serveur, unique pour toutes les régions. L'analyse reconvertit en heure locale.
- **Pourquoi `class_weight="balanced"` ?** Les churners sont minoritaires (26 %). On leur donne plus de poids pour augmenter le rappel.
- **Pourquoi standardiser ?** La régression logistique est sensible à l'échelle, et les coefficients deviennent comparables (effet d'un écart-type).

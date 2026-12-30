# Préparation de la soutenance PlayPulse

Durée : 15 min, soit 8 à 10 min de présentation puis 5 à 7 min de démonstration.
Ce document contient :
1. le déroulé de la démonstration ;
2. une réponse à chacune des 10 questions de l'annexe C.3 (présente dans la première version du sujet, retirée de celle de décembre), avec **le fichier et la ligne à montrer** ;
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
| 1:30 | `./scripts/cluster.sh cqlsh`, puis 3 ou 4 requêtes de `cql/queries.cql` | clé composite (§2), plage temporelle (§3), `LIMIT` (§4), `USING TTL 5` puis `TTL()`, relancé 5 s plus tard : 0 ligne (§5) |
| 3:00 | `./scripts/replication_demo.sh quick` | nœud arrêté : ONE répond, QUORUM échoue en lecture **et** en écriture |
| 4:30 | Jupyter : `01_analyse.ipynb`, graphique G2, puis `output/carte_regions.html` | pics du soir en heure locale, carte (taille = actifs, couleur = latence) |
| 5:30 | Jupyter : `02_churn.ipynb`, tableau des résultats, joueurs actifs, coefficients | le modèle bat la baseline ; sa limite honnête sur les joueurs actifs |
| 6:30 | Bonus, s'il reste du temps : `python web/app.py`, puis http://127.0.0.1:5000 | onglet « Modèle et campagne » : monter le coût de l'offre et montrer que la liste se réduit ; sinon, vue d'ensemble en direct (région, jour, comparaison à la veille) ; onglet « Joueurs et churn » : clic sur un joueur à risque, qui affiche son activité et ses facteurs ; état des 2 nœuds dans la barre latérale |

**Plan B** si Docker est lent : les sorties sont déjà enregistrées dans `docs/validation/`, `docs/queries_output.md` et `docs/replication_demo_output.txt`, et les notebooks sont rendus exécutés.

**Deux précautions** :
- **`seed.py --reset` exige les 2 nœuds `UN`**, car `TRUNCATE` échoue si un nœud est arrêté. Lancer le seed avant la démo de réplication. Si le jury a fait arrêter un nœud, le redémarrer d'abord (`docker start playpulse-cassandra2`, puis `./scripts/cluster.sh wait`).
- **`./scripts/cluster.sh cqlsh` ouvre un terminal interactif** (`docker exec -it`). Si Git Bash répond « the input device is not a TTY », lancer `winpty docker exec -it playpulse-cassandra1 cqlsh 127.0.0.1 9042 -k playpulse`, ou montrer les requêtes avec `python scripts/run_queries.py`. Ce cas est à tester sur la machine de la démo.

---

## 2. Les 10 questions de l'annexe C.3

### Q1. « Montrez-moi la requête à laquelle répond cette table. Pourquoi cette clé de partition, et pas une autre ? »

**À montrer** : `cql/schema.cql:8-15` (liste des 8 requêtes et de leur table), puis la table `events_by_player_day` en `cql/schema.cql:94-106`.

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

**À montrer** : `cql/schema.cql:105-106`, puis `cql/queries.cql:42-55` (plage) et `58-82` (LIMIT, ORDER BY).

**Réponse.** Dans `PRIMARY KEY ((player_id, day), event_ts)` :
- **Clé de partition `(player_id, day)`** : elle est hachée (Murmur3) en un token, qui décide **sur quel nœud** est stockée la donnée. Il faut donner **toutes** ses colonnes en égalité, sinon Cassandra ne sait pas quel nœud interroger.
- **Clé de clustering `event_ts`** : elle décide **l'ordre des lignes à l'intérieur** de la partition, ici `DESC`, du plus récent au plus ancien.
  - On peut faire des plages (`event_ts >= … AND event_ts < …`) : c'est une tranche contiguë sur le disque.
  - `LIMIT 5` renvoie les 5 plus récents du jour en ne lisant que 5 lignes.
  - `ORDER BY event_ts ASC` lit la partition à l'envers.
  - On ne peut **pas** filtrer sur une colonne ordinaire comme `event_type` sans `ALLOW FILTERING`.
- **Les N derniers toutes dates confondues** : une partition correspond à un jour, donc l'application lit le jour courant, puis la veille, jusqu'à avoir N lignes (`queries.cql:62-65`).

### Q4. « Arrêtez un nœud. La lecture fonctionne-t-elle en ONE ? et en QUORUM ? Pourquoi ? »

**À montrer** : lancer `./scripts/replication_demo.sh quick` (étapes en `scripts/replication_demo.sh:71-98`) ; le keyspace en `cql/schema.cql:41-43` ; la sortie complète dans `docs/replication_demo_output.txt`.

**Réponse.**
- **RF = 2** : chaque ligne existe sur les **2** nœuds. `nodetool getendpoints` affiche les 2 adresses.
- **ONE fonctionne** : il suffit qu'**une** réplique réponde. Le nœud restant possède 100 % des données (colonne « Owns 100 % » de `nodetool status`).
- **QUORUM échoue** : il faut ⌊RF/2⌋ + 1 = **2** répliques, et il n'en reste qu'une. Cassandra renvoie `Unavailable (required_replicas: 2, alive_replicas: 1)`, aussi bien en lecture qu'en **écriture**. C'est voulu : Cassandra refuse plutôt que de garantir une cohérence qu'il ne peut pas assurer.
- **Écriture en ONE pendant la panne** : le nœud vivant garde un *hint* et le rejoue au retour du nœud 2 (hinted handoff). Le script le prouve à l'étape 7 : il arrête le nœud 1, puis retrouve la ligne sur le nœud 2 seul.
- **Le compromis** : ONE choisit la disponibilité ; QUORUM en lecture et en écriture garantit de lire la dernière écriture (W + R = 4 > RF = 2). Avec RF = 2, QUORUM ne tolère aucune panne ; il faudrait **RF = 3** pour garder QUORUM avec un nœud tombé.

### Q5. « Pourquoi avez-vous mis un TTL ici ? Que devient la donnée après expiration ? »

**À montrer** : `cql/queries.cql:85-119`.

**Réponse.**
- **Pourquoi** : les logs de debug du client servent quelques jours au support, puis ne valent plus rien. `USING TTL 600` (7 jours en production) les fait disparaître seuls, sans job de nettoyage. `TTL(colonne)` renvoie les secondes restantes et `WRITETIME()` la date d'écriture.
- **Démonstration** : la ligne écrite avec `USING TTL 5` est relue par un `SELECT` sur sa clé complète (`queries.cql:110-112`). Relancé 5 s plus tard, ce même `SELECT` renvoie 0 ligne.
- **Après expiration** :
  - la ligne n'est plus renvoyée par les lectures ;
  - sur disque, elle devient un **tombstone**, conservé `gc_grace_seconds` (10 jours par défaut) pour que la suppression atteigne toutes les répliques, y compris un nœud qui était éteint ;
  - une compaction la purge ensuite.
- **Piège** : beaucoup de tombstones dans **une même** partition ralentissent ses lectures. Ici les partitions `(joueur, jour)` restent petites.
- **Et TWCS ?** TimeWindowCompactionStrategy est intéressante pour un flux écrit dans l'ordre du temps et entièrement soumis à un TTL. Ce n'est pas notre cas : le seed charge l'historique d'un coup, et les logs de debug sont mélangés à des événements sans TTL. La table garde donc la compaction par défaut (`schema.cql:87-92`).

### Q6. « Pourquoi une table dédiée pour les compteurs ? Peut-on mélanger compteurs et colonnes normales ? »

**À montrer** : `cql/schema.cql:132-155` et `cql/queries.cql:134-177`.

**Réponse.**
- **Non, on ne peut pas mélanger** : Cassandra impose qu'une table contenant une colonne `counter` ne contienne **que** des compteurs, en dehors de la clé primaire. C'est pour cela que `counters_by_region_day` est à part.
- **Ce qu'apporte un compteur** : l'incrément se fait côté serveur (`SET matches = matches + 1`, `queries.cql:146-148`), sans lecture préalable ni conflit entre deux serveurs de jeu qui incrémentent en même temps.
- **Ses limites** :
  - pas d'`INSERT`, pas de TTL, pas de remise à une valeur précise : on remet la démonstration à zéro par décrément (`queries.cql:172-176`) ;
  - pas d'index ;
  - un `UPDATE` de compteur s'exécute seul, mais s'il est **groupé** dans un batch, ce doit être un `BEGIN COUNTER BATCH` (`queries.cql:159`) : un batch logged le refuse ;
  - **pas idempotent** : un incrément rejoué après un timeout compte deux fois. C'est aussi pour cela que `seed.py --reset` vide les tables avant de rejouer (`ingest/seed.py:615-620`).
- **Usage** : des statistiques, pas de la comptabilité.

### Q7. « Votre requête avec ALLOW FILTERING : pourquoi est-elle dangereuse en production, et comment l'avez-vous évitée ? »

**À montrer** : `cql/queries.cql:245-287`.

**Réponse.**
- **Le besoin** : `SELECT … FROM players WHERE region = 'OCE' AND platform = 'mobile' ALLOW FILTERING`. Ni `region` ni `platform` ne font partie de la clé, donc Cassandra doit **lire toutes les partitions de la table sur tous les nœuds**, puis jeter ce qui ne correspond pas : 300 lignes lues pour en garder 6.
- **Pourquoi c'est dangereux** : le coût croît avec la taille de la **table**, pas avec celle du résultat. Avec des millions de joueurs, on obtient des timeouts et une charge sur tout le cluster.
- **Solution retenue** : la table `players_by_region`, avec `PRIMARY KEY ((region), platform, player_id)` (`schema.cql:171-179`). On lit **une** partition, et `platform` est la 1re colonne de clustering, donc un simple préfixe.
- **Alternative** : un index SAI (Cassandra 5), commenté en `queries.cql:272-282`. Il évite `ALLOW FILTERING`, mais interroge quand même tous les nœuds : il convient à une requête occasionnelle.

### Q8. « Comment votre seed.py crée-t-il les pics du soir et les décrocheurs ? Montrez-le dans le code. » (à chaque membre)

**Pics du soir**
1. `ingest/seed.py:133-144` : poids horaires en **heure locale**. La ligne 137 (« 18h-23h PIC DU SOIR ») porte les poids les plus forts.
2. `ingest/seed.py:146` : multiplicateur par jour, qui rend le week-end plus actif.
3. `ingest/seed.py:414-427` : nombre de sessions du jour selon une loi de Poisson ; l'heure est tirée avec ces poids, puis **convertie en UTC** (`start_utc = local_start - offset`, ligne 427).
4. **Simplification assumée** : un décalage horaire fixe par région, sans heure d'été (`seed.py:46-48`).
5. **Résultat** : 59 à 64 % des sessions démarrent entre 18h et minuit locales dans chacune des 5 régions (graphique G2 de `01_analyse.ipynb`).

**Décrocheurs**
1. `ingest/seed.py:246-250` : exactement 20 % de décrocheurs, tirés avec une probabilité plus forte en SA et en OCE et sur mobile.
2. `ingest/seed.py:268-273` : chaque décrocheur reçoit un jour de début de baisse et un jour d'arrêt, à des dates variées. 15 % d'entre eux reviennent ensuite.
3. `ingest/seed.py:284-303` (`activity_factor`) : le multiplicateur d'activité vaut 1, puis **baisse linéairement**, puis vaut 0.
4. `ingest/seed.py:440-455` (`apply_frustration`) : après chaque crash (8 %) ou session très laggée (3 %), un joueur peut commencer à décrocher.
5. **Bruit** (lignes 108-114) : fidèles qui arrêtent ou font une pause, nouveaux inscrits.
6. **Résultat** : 26 % des joueurs s'arrêtent avant la fin, et les joueurs actifs par jour baissent de 23 % en 3 semaines.

### Q9. « Votre modèle fait-il mieux que la baseline ? Sur quelle métrique, et pourquoi cette métrique pour le studio ? »

**À montrer** : `notebooks/02_churn.ipynb`, section 8 (tableau, matrices de confusion), puis la sous-section « Et sur les joueurs encore actifs ? ».

**Réponse.** Oui. Sur 74 joueurs de test, dont 20 churners :
- `DummyClassifier` : 73 % d'exactitude, mais **rappel 0** (il ne trouve aucun churner) ;
- règle « ≥ 4 jours sans session » : rappel 0,70, F1 0,67 ;
- **régression logistique** : rappel **0,80** (16 churners sur 20), précision 0,67, F1 **0,73**, AUC 0,86.

**À dire aussi, avant le jury** : pour *classer* les joueurs, la récence seule fait aussi bien (AUC 0,874 contre 0,857). Le modèle garde deux avantages : une probabilité par joueur, indispensable pour chiffrer une campagne, et une explication facteur par facteur.

**La métrique clé est le rappel.** Rater un joueur qui part, c'est un joueur et ses revenus perdus. Relancer à tort un joueur qui serait resté ne coûte qu'un bonus. L'exactitude trompe : la baseline atteint 73 % sans rien détecter.

**Limite à dire avant qu'on la demande.**
- 46 des 78 churners avaient déjà arrêté de jouer plus de 5 jours avant la coupure : ce sont des cas faciles.
- Sur les **joueurs encore actifs**, le modèle repère 4 départs sur 8, la règle 2 (F1 0,47 contre 0,27). Mais la récence seule classe aussi bien (AUC 0,76 contre 0,70), et le modèle est modeste : F1 de 0,32 et AUC de 0,65 en validation croisée répétée.
- Il sert donc à **prioriser** une action peu coûteuse, pas à décider seul.

**Pas de fuite de données** :
- les features restent identiques quand on supprime tous les événements postérieurs à la coupure (`assert_frame_equal`) ;
- `segment` n'entre jamais dans le modèle, et un `assert` le vérifie ;
- la fuite est **démontrée** : un modèle qui voit les 5 derniers jours atteint une AUC de 0,998, contre 0,857 pour le nôtre. Il est jeté aussitôt ;
- l'exactitude reste à 84 %, loin des 99 % qui signaleraient une fuite.

### Q10. « Quelle partie avez-vous faite avec l'IA générative, et qu'avez-vous dû corriger ? »

**À montrer** : la section « Usage de l'IA générative » du README et les commits `Co-Authored-By: Claude`.

**Réponse.** Tout le contenu du dépôt a été produit par Claude Code : code, documentation, note de cadrage et diaporama. Ma part, ce sont les consignes données à l'IA et les règles fixées au départ (`docs/planification.md`, partie B, et `CLAUDE.md`). Les problèmes ci-dessous ont été **réellement rencontrés** pendant les exécutions et les revues, puis corrigés par l'IA. Il faut savoir expliquer chacun d'eux. Si vous vérifiez ou modifiez vous-même un fichier d'ici le rendu, ajoutez-le ici et dans le README.
1. **Driver Cassandra sous Windows** :
   - les extensions ne se chargeaient pas, car le chemin du projet était trop long : projet déplacé dans `C:\Users\…\Projets\playpulse` ;
   - Python 3.12 n'a plus `asyncore` : ajout de `pyasyncore`.
2. **Nœud 2 injoignable depuis Windows** : le driver découvrait une adresse Docker interne. Chaque nœud annonce désormais `127.0.0.1` avec son port (`docker-compose.yml:35`, `44`, `63`).
3. **Churn trop simple, puis incohérent.**
   - Sans bruit, « décrocheur » et « churn » étaient synonymes : ajout de fidèles qui arrêtent et de décrocheurs qui reviennent.
   - Ensuite, la latence sortait avec un coefficient négatif. Le simulateur ne la reliait pas aux départs : ajout du mécanisme de frustration (`apply_frustration`), vérifié sur 6 graines.
4. **Corrections issues de la revue indépendante.**
   - Le script `run_queries.py` sautait une requête quand une ligne finissait par un commentaire.
   - La démo TTL annonçait « 0 rows » alors que le `SELECT` relisait toute la partition.
   - Les compteurs de démonstration étaient supprimés puis ré-incrémentés, ce que Cassandra déconseille : ils sont désormais remis à zéro par décrément.
   - TWCS était présenté comme utile alors qu'il ne l'était pas ici.
   - Le notebook affirmait que la rétention « suit la latence », alors que l'ASIA contredit cette lecture.
   - L'évaluation du churn était flatteuse : ajout de la mesure sur les joueurs encore actifs.
5. **Index SAI pas prêt** juste après sa création (`INDEX_NOT_AVAILABLE`) : il est passé en commentaire, à exécuter en plusieurs temps.
6. **Démo de réplication** : `nodetool listpendinghints` n'affichait pas le hint écrit. La preuve se fait désormais par une lecture sur le nœud 2 seul.
7. **Affirmation fausse dans le notebook de churn** (reprise de décembre) : il disait que le modèle bat la règle « sur toutes les métriques », sans avoir calculé l'AUC de la règle. Une fois calculée, elle est meilleure (0,874 contre 0,857). Le texte est corrigé.
8. **Scores pris pour des probabilités** (reprise de décembre) : `class_weight="balanced"` les gonfle (43 % annoncés, 27 % observés sur le test). Ils sont corrigés avant tout calcul en euros.
9. **Carte** : le fond CartoDB exige désormais une clé d'API, remplacé par Esri.

---

## 3. Rôle de chaque fichier

| Fichier | Rôle | À savoir expliquer |
|---|---|---|
| `docker-compose.yml` | 2 conteneurs Cassandra 5.0.9, réseau, volumes | seed node, `depends_on` + `healthcheck` (le nœud 2 attend le 1), heap limité (lignes 29-30), ports 9042 et 9043 |
| `scripts/cluster.sh` | démarre, attend, `nodetool status`, applique le schéma | boucle sur le nombre de nœuds `UN` puis cqlsh (lignes 44-58), `MSYS_NO_PATHCONV` pour Git Bash |
| `scripts/replication_demo.sh` | arrêt d'un nœud, ONE contre QUORUM, hinted handoff | pourquoi QUORUM = 2 avec RF = 2 |
| `scripts/run_queries.sh` / `.py` | exécutent `queries.cql` (brut ou documenté) | découpage des requêtes, niveau de cohérence |
| `cql/schema.cql` | keyspace et 5 tables, chaque table avec sa requête | NetworkTopologyStrategy, clés, compteurs |
| `cql/queries.cql` | palette de requêtes commentées | les 11 sections |
| `ingest/seed.py` | génération réaliste et insertion | sections 1 à 9 : paramètres, joueurs, sessions, agrégats, insertion, statistiques |
| `ingest/db.py` | connexion partagée (scripts et API) | TokenAwarePolicy : la requête va directement au nœud qui a la donnée |
| `ingest/export_json.py` | statistiques par région en JSON | `json_default` pour les `date`, `Decimal` et `UUID` (ligne 30) |
| `notebooks/01_analyse.ipynb` | qualité, indicateurs, 9 graphiques, carte, JSON | `load_partitions` (lectures concurrentes), définition de la rétention |
| `notebooks/02_churn.ipynb` | annexe B, étapes 1 à 10 | coupure du 18/11, `build_features`, date de validation, fuite démontrée, rappel, joueurs actifs, gain espéré |
| `tests/test_seed.py` | 13 tests du générateur | reproductibilité, pic local, sessions cohérentes |
| `tests/test_api.py` | 9 tests de l'API (ignorés si le cluster est arrêté) | même score que le notebook, erreurs 400/404, piège « NA » de pandas |
| `web/app.py` | bonus : API Flask (2 routes du sujet, plus des routes de lecture pour le tableau de bord) | requêtes préparées par partition, features recalculées comme dans le notebook, `keep_default_na=False` |
| `web/templates/dashboard.html` | tableau de bord Chart.js (4 vues : vue d'ensemble, joueurs et churn, modèle et campagne, carte) | appels `fetch` vers l'API, axes secondaires, mise en évidence du jour choisi, moyenne mobile sur 7 jours |
| `output/` | carte, JSON, manifeste, modèle, scores | `seed_manifest.json` relu par les notebooks |

## 4. Autres questions probables

- **Pourquoi `NetworkTopologyStrategy` avec 1 seul datacenter ?** C'est la stratégie recommandée en production. Elle utilise les datacenters et racks annoncés par le snitch, et permet d'ajouter un datacenter par zone (`'dc_eu': 2, 'dc_asia': 2`) sans migration.
- **Pourquoi `execute_concurrent_with_args` plutôt qu'un gros BATCH ?** Un batch multi-partitions passe par un seul coordinateur et par le batchlog : il est plus lent et risque de surcharger. Les écritures concurrentes vont directement aux bons nœuds, avec 64 requêtes en vol (`seed.py:552`).
- **Pourquoi des requêtes préparées ?** Le CQL est analysé une seule fois, puis on n'envoie que les valeurs : c'est plus rapide et protège de l'injection (`seed.py:569`).
- **Pourquoi `UNSET` plutôt que `null` ?** Écrire `null` crée un tombstone. `UNSET` n'écrit rien (`seed.py:579`).
- **Pourquoi la reproductibilité est-elle garantie ?** Deux générateurs initialisés avec `--seed` (`seed.py:730-731`), des UUID tirés de ce générateur (`seed.py:204`), et une date de début fixe.
- **Pourquoi le jour UTC dans `day` ?** C'est la convention serveur, unique pour toutes les régions. L'analyse reconvertit en heure locale.
- **Pourquoi `class_weight="balanced"` ?** Les churners sont minoritaires (26 %). On leur donne plus de poids pour augmenter le rappel. Contrepartie : le score est gonflé. On le corrige avec le rapport churners / non-churners du train.
- **Pourquoi le seuil de 0,6 ?** C'est le meilleur F1 sur la date de validation (13/11), sans regarder le test. La courbe est plate (0,46 à 0,52) : le choix est raisonnable, pas gravé dans le marbre.
- **D'où vient le taux de sauvetage de 25 % ?** D'un test A/B sur un autre jeu, Nitro Barons. Sur PlayPulse, il n'est pas mesuré : c'est l'hypothèse la plus fragile, et la première chose à tester. L'offre reste rentable tant qu'il dépasse 8 %.
- **Pourquoi ne pas envoyer l'offre aux joueurs les plus à risque ?** Sur les 9, un seul a dépensé quelque chose. À 2 € l'offre, on perdrait 16 €. Pour eux : une relance gratuite.
- **Comment calculez-vous la rétention J+7 ?** Voir la définition dans `01_analyse.ipynb` : elle précise le jour de départ et les joueurs comptés.
- **Pourquoi le coefficient des achats est-il négatif (−0,56) ?** Un joueur qui a acheté part moins souvent, à autres facteurs égaux. C'est une corrélation, pas une preuve que faire acheter retient.
- **Pourquoi standardiser ?** La régression logistique est sensible à l'échelle, et les coefficients deviennent comparables (effet d'un écart-type).
- **Pourquoi `keep_default_na=False` dans l'API ?** Sinon, pandas lit la chaîne « NA » (Amérique du Nord) comme une valeur manquante : l'API renvoyait `NaN`, ce qui n'est pas du JSON valide. Bug trouvé en testant le tableau de bord, puis couvert par un test.
- **Le modèle est-il utilisable tel quel ?** Non. Il est utile pour prioriser une relance peu coûteuse, mais modeste sur les joueurs encore actifs (F1 0,32 en validation croisée). Il faudrait le ré-entraîner sur de vraies données et le mesurer par un test A/B.

# Planification et usage de l'IA

Ce document répond à deux questions :
1. **Comment le travail se planifie sur le calendrier réel du projet** (du 2 novembre au 4 décembre 2026) ?
2. **Combien de sessions d'IA générative ont servi, et comment découper le travail en plusieurs sessions** ?

Il distingue clairement trois choses :
- **A. le planning prévisionnel** : ce qu'aurait donné une réalisation étalée sur les 5 semaines, tâche par tâche. C'est une reconstitution, rattachée au commit qui a réellement produit chaque livrable ;
- **B. le déroulé réel** : une session de travail principale avec Claude Code les 26 et 27 novembre, telle que l'historique Git l'enregistre, puis deux sessions complémentaires le 27 novembre ;
- **C. le découpage en plusieurs sessions d'IA**, à suivre pour refaire le projet en étapes contrôlées.

---

## A. Planning prévisionnel sur le calendrier du sujet

Contraintes du calendrier :
- semaine de cours du 2 au 6/11, avec un suivi chaque jour ;
- jalon (note de cadrage, dépôt, `docker-compose.yml`, `schema.cql`, `seed.py` v1) le **13/11** ;
- période en entreprise du 9 au 27/11 : le travail se fait le soir et le week-end ;
- semaine de cours du 30/11 au 4/12, puis rendu et soutenance le **4/12**.

```mermaid
gantt
    title PlayPulse - planning prévisionnel (reconstitué)
    dateFormat YYYY-MM-DD
    axisFormat %d/%m
    section Cadrage (§3.2)
    Lecture du sujet, liste des 8 requêtes      :a1, 2026-11-02, 1d
    Modèle query-first et schema.cql            :a2, 2026-11-03, 2d
    docker-compose 2 nœuds et cluster.sh        :a3, 2026-11-04, 3d
    section Génération (§3.1)
    seed.py v1 (joueurs, sessions)              :b1, 2026-11-06, 3d
    Note de cadrage (jalon)                     :milestone, m1, 2026-11-13, 0d
    Réalisme (pics locaux, latence, décrocheurs) :b2, 2026-11-10, 5d
    Insertion préparée et asynchrone, tests     :b3, 2026-11-14, 3d
    section Requêtes CQL (§3.2)
    queries.cql (palette complète)              :c1, 2026-11-16, 3d
    Démo réplication ONE / QUORUM               :c2, 2026-11-18, 2d
    section Analyse (§3.3)
    Chargement, qualité, indicateurs            :d1, 2026-11-19, 4d
    Graphiques commentés, carte, export JSON    :d2, 2026-11-22, 3d
    section Churn (§3.4)
    Features, cible sans fuite, baseline        :e1, 2026-11-24, 3d
    Modèle, évaluation, recommandation          :e2, 2026-11-26, 3d
    section Finalisation
    README, soutenance.md, diaporama            :f1, 2026-11-29, 3d
    Validation depuis zéro et revue             :f2, 2026-12-01, 2d
    Bonus API Flask et tableau de bord          :f3, 2026-12-02, 2d
    Rendu et soutenance                         :milestone, m2, 2026-12-04, 0d
```

| Période | Tâches | Livrables | Charge estimée | Commit qui l'a produit |
|---|---|---|---|---|
| 2 au 6/11 (cours) | Lecture du sujet, 8 requêtes, modèle query-first, cluster 2 nœuds | `schema.cql`, `docker-compose.yml`, `cluster.sh` | 8 h | `498d587` |
| 6 au 13/11 | `seed.py` v1, note de cadrage | `seed.py`, note de cadrage (jalon du 13/11) | 6 h | `76b2154` |
| 10 au 17/11 | Réalisme du seed, bruit, frustration, tests | `seed.py` final, `tests/test_seed.py` | 8 h | `0e45e68`, `0187aba` |
| 16 au 20/11 | Palette CQL, démo de réplication | `queries.cql`, `replication_demo.sh`, `run_queries.*` | 6 h | `87fc0b9`, `d7b2909` |
| 19 au 24/11 | Notebook d'analyse, carte, export JSON | `01_analyse.ipynb`, `carte_regions.html`, `stats_regions.json` | 8 h | `ad26a76`, `d7b2909` |
| 24 au 28/11 | Notebook de churn, recommandation | `02_churn.ipynb`, `churn_model.joblib` | 7 h | `c81fd19`, `8ca8a2d` |
| 29/11 au 2/12 | README, préparation de l'oral, diaporama | `README.md`, `docs/soutenance.md`, diaporama | 5 h | `a5393dc`, `27282ba`, `ae5d98d` |
| 1 au 2/12 | Validation complète depuis zéro, revue, corrections | `docs/validation/` | 4 h | `4fdd1d9`, `e32091b`, `e2f33ba`, `36af956` |
| 2 au 3/12 | Bonus | `web/app.py`, `dashboard.html`, `tests/test_api.py` | 4 h | `249511c`, `a3dcca3` |
| **Total** | | | **≈ 56 h** | |

---

## B. Déroulé réel

Le projet a été produit avec **Claude Code** (Anthropic), en suivant le sujet puis une checklist de pièges établie à l'avance.

| Élément | Nombre | Détail |
|---|---|---|
| Conversation d'audit du sujet | 1 | Avant de coder : vérification que le PDF ne contient pas de piège caché, repérage des points délicats (numérotation de l'annexe A, QUORUM avec RF = 2, COUNTER BATCH, fuite de données), rédaction d'une checklist de contrôle |
| Session de travail principale | 1 | Du 26/11 vers 21 h 40 au 27/11 vers 2 h 50, interrompue une fois par la limite d'utilisation (reprise à 2 h 30) |
| Consignes de travail (« coups ») dans cette session | 5 | Voir le tableau suivant |
| Revues par un agent indépendant | 2 | Revue 1 : environ 60 chiffres vérifiés, 18 remarques. Revue 2 : 14 remarques sur 17 corrigées, 3 en partie, 8 nouvelles, toutes corrigées ensuite |
| Validations complètes depuis zéro | 2 | Volumes Docker supprimés, puis toute la chaîne : `docs/validation/` |
| Sessions complémentaires | 2 | Le 27/11 au matin : note de cadrage, diaporama, `CLAUDE.md`, `scripts/setup.ps1` et `scripts/build_docs.py` (commit `9fc0061`). Le 27/11 l'après-midi, sur un autre poste : vérification du dépôt contre les pièges du sujet, puis corrections de la documentation (nombre de tests, latence, UDT, déclaration d'IA, précautions de démonstration) |

| # | Consigne donnée à l'IA | Résultat | Commits |
|---|---|---|---|
| 1 | Réaliser le sujet en entier, avec revues | Architecture, cluster 2 nœuds, schéma, seed v1, requêtes, démo de réplication | `498d587` à `87fc0b9` |
| 2 | Auditer l'existant contre la checklist des pièges, puis corriger | Tableau OK / à corriger, choix « 4 tables + `players_by_region` », projet solo | (audit, pas de commit) |
| 3 | Tout faire soi-même : dépôt, corrections, analyse, churn | Seed réaliste, CQL corrigé, export JSON, deux notebooks exécutés | `0e45e68` à `c81fd19` |
| 4 | Reprendre : README, validation, soutenance, revue | README, validation depuis zéro, `soutenance.md`, revue 1 et corrections, diaporama | `a5393dc` à `e2f33ba` |
| 5 | Terminer la liste : bonus, revue finale | API Flask et tableau de bord, revue 2 et corrections, tableau C.1 | `249511c` à `36af956` |

Ce qui a été corrigé suite aux vérifications (détail dans `docs/soutenance.md`, Q10) :
- **driver Cassandra sous Windows** : chemins trop longs, `asyncore` absent de Python 3.12, adresse du nœud 2 injoignable ;
- **simulateur trop simple pour le churn** : churn trivial, puis coefficient de latence incohérent ;
- **`run_queries.py`** : une requête sautée ;
- **démo TTL** : résultat annoncé faux ;
- **compteurs** : supprimés puis ré-incrémentés ;
- **TWCS** : présenté comme utile alors qu'il ne l'était pas ici ;
- **notebook d'analyse** : conclusion sur la latence trop forte ;
- **notebook de churn** : évaluation trop flatteuse ;
- **API** : piège pandas sur la région « NA ».

---

## C. Découpage en plusieurs sessions d'IA

Pour refaire le projet en plusieurs fois, avec un contrôle humain entre chaque étape, **7 sessions** suffisent. La dernière est une revue indépendante.

| Session | Objectif | Ce qu'on fournit à l'IA | Contrôle avant de passer à la suite | Livrables |
|---|---|---|---|---|
| 1. Cadrage | Requêtes du studio, modèle query-first, cluster | Le sujet ; la liste des pièges CQL | `nodetool status` affiche 2 UN, le schéma s'applique, chaque table a sa requête | `schema.cql`, `docker-compose.yml`, `cluster.sh` |
| 2. Génération | Seed réaliste et reproductible | Les exigences du §3.1 | Pic de 18h à 23h en heure locale par région, 20 à 30 % de décrocheurs, même graine donc mêmes UUID (tests) | `seed.py`, `test_seed.py` |
| 3. Requêtes | Palette CQL et démonstration de réplication | Le schéma, les exigences du §3.2.4 | Chaque requête tourne ; un nœud arrêté, ONE répond et QUORUM échoue | `queries.cql`, `replication_demo.sh` |
| 4. Analyse | Notebook d'analyse, carte, JSON | Le schéma, les indicateurs du §3.3 | Lecture partition par partition, chiffres cités dans chaque commentaire, `json.tool` passe | `01_analyse.ipynb`, carte, JSON |
| 5. Churn | Notebook de l'annexe B | Les features disponibles, l'annexe B | Pas de fuite (features figées à la coupure), exactitude bien en dessous de 99 %, baseline comparée | `02_churn.ipynb` |
| 6. Documentation | README, préparation de l'oral, diaporama | Les sorties réelles | Chaque chiffre du README se retrouve dans les sorties | `README.md`, `soutenance.md`, diaporama |
| 7. Revue | Agent indépendant avec les grilles C.1 et C.2 | Le dépôt complet | Toutes les remarques corrigées, puis validation depuis zéro | corrections, `docs/validation/` |

À chaque fin de session, un commit, ce qui donne un historique lisible étape par étape. Les vérifications humaines notées dans le README (section « Usage de l'IA générative ») complètent ce tableau.

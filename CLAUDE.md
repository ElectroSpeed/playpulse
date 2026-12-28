# CLAUDE.md : contexte du projet PlayPulse

Ce fichier est lu automatiquement par Claude Code. Il donne le contexte nécessaire pour reprendre le projet sur un autre poste ou avec un autre compte.

## Le projet en bref

- **Sujet** : « Projet Python & Cassandra : PlayPulse », M1 Expert IT, La Horde / École de Turing, UC D43.
- **Contenu** : simuler la télémétrie d'un jeu en ligne, la stocker dans un cluster Cassandra de 2 nœuds, l'analyser (pandas, Folium), puis prédire le churn (scikit-learn) et recommander des actions au studio.
- **Auteur** : Thomas ESPOSITO (GitHub ElectroSpeed). Projet **individuel** : la consigne a changé, mais le sujet v5 parle encore de binômes. Tout le contenu du dépôt a été produit avec Claude Code, et le README le déclare.
- **Échéance** : rendu final et soutenance de 15 minutes le **lundi 4 janvier 2027** (version du sujet téléchargée le 21/12/2026 ; la précédente disait le 4 décembre). Le jalon du 13/11 (note de cadrage) se trouve dans `docs/note_de_cadrage.md` et `.pdf`.
- **Numérotation** : toujours celle du corps du sujet (§3.1 seed, §3.2 CQL, §3.3 analyse, §3.4 churn, §3.5 bonus). L'annexe A du sujet est décalée d'un cran : ne pas la recopier.

## Où trouver quoi

| Besoin | Fichier |
|---|---|
| Vue d'ensemble, installation, ordre d'exécution, résultats | `README.md` |
| Réponses aux 10 questions du jury, fichier et ligne à montrer, déroulé de la démonstration | `docs/soutenance.md` |
| Planning prévisionnel (Gantt), déroulé réel, découpage en sessions IA | `docs/planification.md` |
| Note de cadrage (jalon du 13/11) | `docs/note_de_cadrage.md` et `.pdf` |
| Diaporama : sources HTML éditables, version HTML et PDF | `docs/diaporama/` (régénérer avec `python scripts/build_docs.py`) |
| **Support de la soutenance du 4/01** : PowerPoint, texte à dire dans les notes | `docs/diaporama/PlayPulse_presentation.pptx` |
| Preuves de la validation complète depuis zéro | `docs/validation/`, `docs/queries_output.md`, `docs/replication_demo_output.txt` |

## Commandes

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1    # .venv + dépendances + image Docker
.\.venv\Scripts\Activate.ps1
```
```bash
./scripts/cluster.sh                 # Git Bash : 2 nœuds UN puis schéma (environ 2 min 30 à froid)
python ingest/seed.py --reset        # données reproductibles (graine 42, 37 263 événements)
python scripts/run_queries.py        # palette CQL -> docs/queries_output.md
./scripts/replication_demo.sh quick  # nœud arrêté : ONE OK, QUORUM refusé
jupyter nbconvert --to notebook --execute --inplace notebooks/01_analyse.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/02_churn.ipynb
python ingest/export_json.py && python -m json.tool output/stats_regions.json
python -m pytest -q                  # 22 tests (générateur + API)
python web/app.py                    # bonus : http://127.0.0.1:5000
python scripts/build_docs.py         # PDF de la note de cadrage et du diaporama
```

## État au 27/11/2026

**Terminé et validé**
- §3.1 à §3.5 complets, avec le bonus Flask et le tableau de bord.
- Deux validations complètes depuis zéro (volumes Docker supprimés).
- Deux revues indépendantes avec les grilles C.1 et C.2. Toutes les remarques corrigeables ont été corrigées.

**Reste à faire par l'étudiant**
1. Ajouter dans le README, section « Usage de l'IA générative », paragraphe « Ce qui a été vérifié ou modifié par moi », chaque vérification ou retouche faite à la main, avec son commit. Il n'y en a aucune au 27/11 : ne jamais en inventer.
   Ajouter aussi l'URL du dépôt GitHub, à la place de `<url-du-depot>` dans le README et dans l'en-tête de la note de cadrage.
2. Relire chaque fichier et commiter ses propres vérifications et ajustements d'ici le 4/01.
3. S'entraîner aux 10 questions de `docs/soutenance.md`, en les faisant poser une par une.

## Règles du projet (fixées par l'étudiant au départ)

- **Code** : simple, lisible, niveau M1, sans abstraction inutile. Les commentaires expliquent le **pourquoi**. Commentaires du code en ASCII (sans accents), documentation en français accentué.
- **Commits** : au fil du travail, avec des messages clairs. **Ne jamais modifier les dates ni les auteurs des commits.** La section « Usage de l'IA générative » du README doit rester honnête.
- **Cassandra** :
  - chaque lecture fixe toute la clé de partition ;
  - aucun `ALLOW FILTERING`, sauf la requête de démonstration de `queries.cql` §10 ;
  - RF = 2 sur le datacenter `dc1`, à garder.
- **Churn** :
  - features calculées uniquement avant la coupure ;
  - `segment` est interdit comme feature, un `assert` le vérifie ;
  - une exactitude de 99 % ou plus signale une fuite de données ;
  - `segment` et la fenêtre de 21 jours ne servent que dans la démonstration de fuite (modèles jetés) ;
  - tout seuil se choisit sur la date de validation (13/11), jamais sur le test ;
  - tout gain en euros est donné avec son hypothèse.
- **Exactitude des textes** : après toute modification du seed ou des notebooks, vérifier que les chiffres cités dans le README, les notebooks, `soutenance.md` et le diaporama correspondent encore aux sorties.

## Pièges déjà rencontrés (et résolus)

- **Chemin trop long sous Windows** : les DLL du driver Cassandra ne se chargent plus. Garder le projet dans un chemin court, par exemple `C:\Users\<vous>\Projets\playpulse`.
- **Python 3.12** n'a plus `asyncore` : `pyasyncore` (dans `requirements.txt`) le remplace.
- **Accès aux 2 nœuds depuis Windows** : chaque nœud annonce `127.0.0.1` avec son port, 9042 et 9043 (`docker-compose.yml`).
- **Kernel Jupyter** : activer le `.venv` avant `jupyter`, sinon le kernel utilise un autre Python.
- **Compteurs non idempotents** : toujours `seed.py --reset` avant de rejouer le seed. La démonstration remet les compteurs à zéro par décrément, jamais par `DELETE`.
- **Démonstration TTL** : ne pas lancer `run_queries.sh` et `run_queries.py` en même temps ni à moins de 5 s d'intervalle, sinon une ligne avec un TTL de 5 s apparaît encore.
- **pandas** lit la chaîne « NA » (Amérique du Nord) comme une valeur manquante : `keep_default_na=False`.
- **Index SAI** : il n'est pas interrogeable juste après sa création (`INDEX_NOT_AVAILABLE`).
- **PDF** : l'impression headless ne charge pas les polices Google. Le diaporama a des polices de repli Windows (Bahnschrift, Segoe UI).
- **Fond de carte** : CartoDB exige désormais une clé d'API, on utilise Esri.

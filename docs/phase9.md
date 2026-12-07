# Analyse intelligente · Phase 9

## Démarrage sous PowerShell

Exécuter les commandes depuis la racine du projet. Conserver le fichier `.env` local avec `DATABASE_URL`, `REDIS_URL` et `JWT_SECRET` configurés. Le service web utilise `.venv`, l’expérimentation `.venv-ml` et le traitement asynchrone `.venv-worker`.

```powershell
docker compose up -d --wait postgres redis
.\.venv\Scripts\python.exe -m venv .venv-worker
.\.venv-worker\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-worker.txt
.\.venv-worker\Scripts\python.exe -m pip check
.\.venv-worker\Scripts\python.exe -m worker.run verify-models
```

La migration `0003` ajoute à `reviews` la date UTC, deux versions de modèles, une génération de reprise et un index. Elle ajoute les règles d’alerte et les alertes individuelles. La table `alerts` reste utilisée pour les hausses de taux. Examiner le SQL de migration et cibler explicitement la base souhaitée avant la montée.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade 0002:0003 --sql
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m alembic upgrade head
```

Définir `REVIEW_ANALYZER=worker.ml_analyzer:analyze` dans `.env` pour activer la file d’analyse. Après l’activation, les avis déjà en attente deviennent éligibles. Les commandes suivantes s’exécutent dans **trois terminaux**.

```powershell
# Application
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Dispatcher
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run dispatch

# Worker Windows
.\.venv-worker\Scripts\python.exe -m dotenv run -- .\.venv-worker\Scripts\python.exe -m worker.run work
```

En alternative au Worker Windows, lancer le Worker Linux. Garder le Dispatcher local actif sur la même base et Redis. Les artefacts sont montés en lecture seule. La construction de l’image installe les dépendances et le démarrage charge les fichiers locaux.

```powershell
docker compose --profile analysis up -d --build worker
docker compose --profile analysis logs worker
```

## Modèles et reprise

Les chemins `REVIEW_SENTIMENT_MODEL` et `REVIEW_THEMES_MODEL` acceptent un répertoire ou son fichier `pipeline.joblib`. Le manifeste `manifest.json` doit être présent dans le même répertoire. Les valeurs par défaut ciblent `ml/artifacts/adaptation/pseudo-v1/combined/` et `ml/artifacts/themes/pseudo-v1/`. Pour Docker, utiliser les variables `DOCKER_REVIEW_SENTIMENT_MODEL` et `DOCKER_REVIEW_THEMES_MODEL` avec des chemins Linux sous `/srv/avisscope/ml/artifacts`.

Le Worker vérifie la version majeure/mineure de Python, les versions exactes de NumPy, SciPy, Joblib et scikit-learn, puis l’empreinte SHA-256 du fichier avant désérialisation. Joblib peut exécuter du code à la lecture. Stocker les manifestes et artefacts dans un emplacement contrôlé et y installer uniquement des fichiers de confiance. L’empreinte vérifie l’intégrité par rapport au manifeste local. Redémarrer le Worker après tout changement d’artefact. Un modèle de sentiment indisponible bloque le démarrage de l’analyseur ML. Une erreur sur le modèle des thèmes laisse le sentiment opérationnel sur Gratuit et les tâches Pro suivent la procédure de reprise.

Le Dispatcher retrouve les tâches dues en base. Le Worker dispose de trois tentatives et utilise un bail pour récupérer une exécution interrompue. Le sentiment, la probabilité, les versions, les associations thématiques, les alertes et le statut final sont écrits dans la même transaction. Seul l’import compte dans le quota. Pour relancer les avis en attente ou en échec, commencer par une simulation. Remplacer `42` par l’identifiant de l’organisation souhaitée.

```powershell
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run retry --organization-id 42
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run retry --organization-id 42 --apply
```

La reprise invalide la génération des tâches déjà mises en file pour les avis concernés. Les analyses terminées et les analyses en cours restent inchangées.

## Autorisations et règles

- **Gratuit** · Sentiment binaire et score de la classe prédite.
- **Pro** · Thèmes, alertes et brouillons en plus du sentiment. Les membres consultent les résultats. Les propriétaires et administrateurs configurent les règles, changent le statut des alertes et génèrent ou modifient les brouillons.
- **Alerte individuelle** · Avis prédit négatif, seuil par défaut 75 %, thème facultatif parmi ceux de l’organisation et priorité haute à partir de 90 %. Une alerte individuelle par avis.
- **Hausse** · Compare les prédictions des dernières 24 h d’analyse aux sept jours précédents. Requiert par défaut 20 avis par fenêtre, une hausse d’au moins 10 points, des effectifs attendus d’au moins 5 et une p-value unilatérale au plus égale à 0,01 pour un test de deux proportions. Le déclenchement est vérifié après une nouvelle prédiction négative, avec au plus une alerte par organisation et par jour UTC. La vérification répétée et les imports historiques groupés peuvent affecter l’interprétation.
- **Réponse** · Suggestion française locale contextualisée. La régénération propose une autre formulation et conserve le texte modifié déjà enregistré. La copie laisse à l’utilisateur la décision de l’utiliser.

Le score binaire est une sortie du modèle expérimental. Un avis neutre ou mixte reçoit une prédiction positive ou négative. Les performances sur pseudo-labels restent expérimentales et la validation humaine indépendante reste à effectuer. Le taux positif divise le nombre d’avis prédits positifs par le nombre d’avis analysés dans le périmètre filtré. Un avis pouvant avoir plusieurs thèmes, la somme des parts par thème peut dépasser 100 %.

L’adaptateur associe l’étiquette technique `qualite` de l’artefact au thème `qualité` en base. Les associations sont enregistrées uniquement avec les thèmes présents dans l’organisation.

## Validation locale

Suivre les [tests sur PostgreSQL et Redis isolés](../README.md#tests) ou le [scénario dans le navigateur](demonstration.md). Le [guide utilisateur](guide-utilisateur.md) présente les pages disponibles et leurs permissions.

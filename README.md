# AvisScope

AvisScope est un projet académique de Master 1 à l’ENSAM Casablanca. Il centralise les avis clients en français et aide les entreprises à repérer les problèmes récurrents. Il comprend les organisations et leurs rôles, le catalogue, les invitations, les clés API, l’import et la déduplication, l’analyse locale asynchrone, le dashboard, les alertes Pro, les brouillons de réponse et les exports CSV/XLSX.

- [Architecture et flux](docs/architecture.md) · [Schéma PostgreSQL](docs/database.md)
- [Guide utilisateur](docs/guide-utilisateur.md) · [Démonstration de 8 minutes](docs/demonstration.md)
- [Déploiement du Worker et analyse](docs/phase9.md) · [Protocole et résultats ML](docs/machine-learning.md)
- [Permissions et sécurité](docs/permissions.md) · [Import CSV et API](docs/review-imports.md)

## Architecture et dossiers

FastAPI fournit l’interface web Jinja2 avec Bootstrap et Chart.js, ainsi que l’API REST. PostgreSQL stocke les données via SQLAlchemy et Alembic. Un Dispatcher publie les tâches dans Redis et RQ les exécute dans le Worker, qui charge les pipelines scikit-learn locaux. Bootstrap et Chart.js sont livrés avec leurs licences dans `app/static/vendor/`.

| Dossier | Rôle |
|---|---|
| `app/` | Routes web et REST, services, modèles, templates et ressources statiques |
| `worker/` | Dispatcher, file RQ, analyse et relance |
| `alembic/` | Migrations PostgreSQL |
| `ml/` | Entraînement, évaluation, inférence et données/artefacts locaux exclus de Git |
| `tests/`, `ml/tests/` | Suites applicative et ML |
| `docs/`, `examples/`, `scripts/` | Documentation, jeux fictifs de démonstration et utilitaires locaux |

## Démarrage sous Windows

Prérequis · Python 3.12 x64, PowerShell et Docker Desktop en mode conteneurs Linux. Les ports de développement par défaut sont 5432, 6379 et 8000 sur localhost. Les profils de démonstration et de test utilisent des ports et des volumes séparés.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m venv .venv-worker
.\.venv-worker\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-worker.txt
.\.venv\Scripts\python.exe scripts/init_dev_env.py
docker compose up -d --no-recreate --wait postgres redis
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m scripts.check_services
```

Le script préserve tout fichier `.env` existant et crée des secrets locaux au premier lancement. `DATABASE_URL` et `REDIS_URL` déterminent les services utilisés. PostgreSQL a un délai de connexion de cinq secondes par défaut, configurable via `connect_timeout` dans l’URL. `APP_ENV=development` autorise les cookies de session sur HTTP local. Les paramètres JWT, SMTP et chemins des modèles sont documentés dans `.env.example`. Vérifier la base ciblée avant d’appliquer les migrations ou d’activer le traitement.

Les deux modèles locaux, chacun accompagné de son `manifest.json`, sont attendus dans `ml/artifacts/adaptation/pseudo-v1/combined/` et `ml/artifacts/themes/pseudo-v1/`. Les chemins se configurent avec `REVIEW_SENTIMENT_MODEL` et `REVIEW_THEMES_MODEL`.

```powershell
.\.venv-worker\Scripts\python.exe -m dotenv run -- .\.venv-worker\Scripts\python.exe -m worker.run verify-models
```

Dans `.env`, définir `REVIEW_ANALYZER=worker.ml_analyzer:analyze` pour traiter les avis. Lancer chaque commande dans son terminal.

```powershell
# FastAPI
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Dispatcher
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run dispatch
# Worker Windows
.\.venv-worker\Scripts\python.exe -m dotenv run -- .\.venv-worker\Scripts\python.exe -m worker.run work
```

Le Worker Linux est disponible avec `docker compose --profile analysis up -d --build worker`. Conserver le Dispatcher local. L’image charge les artefacts montés en lecture seule. Après installation des dépendances et disponibilité des artefacts, l’interface principale, l’API et le traitement s’utilisent sans Internet. La page Swagger de FastAPI utilise ses ressources CDN. `docker compose stop postgres redis` conserve les volumes.

## API REST et export

Ouvrir [Swagger](http://127.0.0.1:8000/docs), puis **Authorize** avec une clé créée depuis l’organisation active.

| Méthode et chemin | Utilisation |
|---|---|
| `GET /api/v1/identity` | Vérifier le périmètre de la clé |
| `POST /api/v1/reviews` | Envoyer `{"text":"Livraison rapide"}` |
| `POST /api/v1/reviews/batch` | Envoyer `{"reviews":[{"text":"Livraison rapide"}]}`, jusqu’à 1 000 avis |
| `GET /api/v1/reviews/{id}` | Consulter le statut, le sentiment, la probabilité et le code d’échec éventuel |

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/identity -Headers @{Authorization = "Bearer $env:AVISSCOPE_API_KEY"}
```

Depuis [Avis clients](http://127.0.0.1:8000/organization/reviews), choisir **Tous** ou **Filtrés** puis CSV ou XLSX. Le CSV utilise UTF-8 avec BOM, le séparateur point-virgule et des dates ISO UTC. Le XLSX conserve la probabilité comme nombre. Les deux formats protègent les champs textuels contre leur interprétation comme formules. L’export ignore la pagination de la liste. Les thèmes et la dernière suggestion ou son texte modifié sont réservés au plan Pro.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/init_dev_env.py --profile test
docker compose --env-file .env.test -p avisscope-final-test up -d --wait postgres redis
$env:AVISSCOPE_RUN_INTEGRATION = "1"
$env:AVISSCOPE_TEST_MODELS = "1"
$testRun = ".venv-worker/final-$([guid]::NewGuid().ToString('N'))"
.\.venv-worker\Scripts\python.exe -m dotenv -f .env.test run -- .\.venv-worker\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp $testRun
.\.venv-ml\Scripts\python.exe -m unittest discover -s ml/tests -p '*_checks.py'
```

La suite complète crée des bases propres sur le PostgreSQL de test et utilise des files Redis dédiées. Installer l’[environnement ML CPU](docs/ml-environment.md) avant la dernière commande. Lors de la validation finale, 94 tests applicatifs et 20 tests ML ont réussi. Le parcours de soutenance a également été exécuté dans Edge avec les requêtes externes bloquées.

## Limites

Le sentiment est une prédiction binaire. La validation humaine indépendante du corpus commercial et le calcul de l’accord humain restent à réaliser. L’alerte de volume utilise la date d’analyse et peut donc réagir à un lot historique traité en une seule fois. Les réponses proposées restent des brouillons. Le changement de plan relève d’un opérateur local. Les exécutions sans SMTP utilisent un lien d’invitation à partager manuellement.

# AvisScope

AvisScope est un projet de Master 1 à l’ENSAM Casablanca consacré à l’analyse d’avis clients en français. Le socle propose un espace personnel, la gestion des organisations et du catalogue, les invitations et les clés API. 

## Démarrage local sous Windows

Depuis le dossier du projet, avec Python 3.12 disponible dans PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
.\.venv\Scripts\python.exe scripts/init_dev_env.py
docker compose pull postgres redis
docker compose up -d --no-recreate --wait postgres redis
docker compose ps
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m scripts.check_services
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --reload
```

- Page d’accueil à l’adresse `http://127.0.0.1:8000/`.
- Vérification HTTP à l’adresse `http://127.0.0.1:8000/health`. La réponse attendue est `{"status":"ok"}`.

Docker Desktop doit utiliser les conteneurs Linux. PostgreSQL 17.12 publie son port sur 127.0.0.1:5432 et Redis 7.4.12 sur 127.0.0.1:6379. Chaque service utilise un volume nommé. Vérifiez que ces ports et le port web 8000 sont libres. En cas de conflit, adaptez le port du service et l’URL correspondante dans votre configuration locale.

Le script crée un fichier .env ignoré par Git avec des secrets aléatoires et préserve tout fichier existant. Compose y lit la configuration des conteneurs. Uvicorn charge le même fichier avec l’option --env-file. Les commandes ponctuelles utilisent python-dotenv. Le serveur web tourne dans PowerShell. Pour arrêter les deux services en conservant leurs volumes, utilisez docker compose stop postgres redis.

La page d’accueil et la vérification du démarrage restent disponibles avec un serveur Uvicorn lancé sans configuration.

## Base PostgreSQL

Le [schéma et son diagramme](docs/database.md) décrivent les relations, le périmètre des requêtes et les quotas. La configuration attend `DATABASE_URL` dans l’environnement du processus uniquement pour les opérations connectées. Le format est indiqué dans `.env.example`. PowerShell ne charge pas automatiquement ce fichier.

Pour afficher le SQL PostgreSQL de la migration sans serveur, exécuter cette commande.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

Pour vérifier la révision appliquée à la base locale.

```powershell
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m alembic current
```

## Démonstration SaaS

Ouvrez la page [Inscription](http://127.0.0.1:8000/register) et créez un compte pour accéder au tableau de bord de votre organisation. Déconnectez-vous depuis la navigation et reconnectez-vous sur la page [Connexion](http://127.0.0.1:8000/login). [Mon espace](http://127.0.0.1:8000/account) permet de consulter vos organisations.

En développement sans SMTP_HOST, l’écran de confirmation d’une invitation affiche le lien et confirme l’absence d’envoi. Invitez une seconde adresse, connectez l’invité avec cette adresse, puis ouvrez le lien et acceptez l’invitation.

Pour passer l’organisation 1 au plan Pro, l’opérateur peut lancer la commande ci-dessous depuis une session PowerShell configurée pour PostgreSQL. Remplacez `1` par l’identifiant réel.

```powershell
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m app.services.demo_plan 1 pro
```

Pour tester une clé API créée dans l’interface, affectez la valeur à `$env:AVISSCOPE_API_KEY` pour la session en cours et interrogez l’identité de l’intégration.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/identity -Headers @{Authorization = "Bearer $env:AVISSCOPE_API_KEY"}
```

En production, paramétrez HTTPS, un `JWT_SECRET` stable, `PUBLIC_BASE_URL` et les variables SMTP documentées dans `.env.example`. Le détail des rôles, sessions et restrictions figure dans [docs/permissions.md](docs/permissions.md).

## Tableau de bord

La connexion ouvre le [tableau de bord](http://127.0.0.1:8000/organization/dashboard) lorsqu’une organisation est active. Si plusieurs organisations sont disponibles, sélectionnez-en une depuis **Mon espace**. Tous les membres de l’organisation active ont accès au tableau de bord.

Les filtres de période, marque, magasin et produit s’appliquent aux avis et aux graphiques. Les dates de début et de fin sont inclusives, en UTC, sur la date de publication. La vue initiale couvre tout l’historique. L’évolution regroupe les périodes qui contiennent des avis par jour, par mois ou par année selon l’étendue des données.

Le total couvre tous les statuts dans le périmètre sélectionné. Les avis analysés doivent être terminés et avoir un sentiment et une probabilité enregistrés. Les avis en attente correspondent au statut `pending`. Le quota utilisé et restant reflète le mois UTC courant de l’organisation, indépendamment des filtres.

La section **Sentiments** affiche un état vide jusqu’aux premières analyses réelles. Le schéma actuel accepte positif et négatif. Le neutre est présenté comme indisponible. Chart.js est chargé uniquement sur le tableau de bord et les valeurs restent consultables dans des tableaux si le script est indisponible.

## Importer des avis

Depuis l’organisation active, ouvrez [Importations](http://127.0.0.1:8000/organization/reviews/import). Téléchargez le modèle ou choisissez le fichier [examples/avis_demo.csv](examples/avis_demo.csv) dans l’organisation TechStore. Vérifiez que la marque **TechStore Electronics**, le magasin **Casablanca Centre** et le produit **Smartphone X1** existent avec ces noms exacts. Après l’envoi, vérifiez le résultat, l’historique et le quota. Ouvrez [Avis](http://127.0.0.1:8000/organization/reviews) pour voir le statut des avis. Un second import du même fichier compte les avis déjà présents comme doublons.

Le fichier de démonstration contient 30 avis fictifs réservés aux tests de l’application. L’import est manuel. Le format, les champs facultatifs, la déduplication et les règles de quota sont détaillés dans [docs/review-imports.md](docs/review-imports.md).

### API REST

Les routes ci-dessous sont décrites dans [Swagger](http://127.0.0.1:8000/docs). Utilisez **Authorize** avec une clé API créée dans l’organisation cible.

| Route | Corps ou réponse |
|---|---|
| `POST /api/v1/reviews` | Un objet avis, par exemple `{"text":"Livraison rapide"}`. |
| `POST /api/v1/reviews/batch` | Un objet `{"reviews": [...]}` de 1 à 1 000 avis. |
| `GET /api/v1/reviews/{review_id}` | Statut, sentiment, probabilité et code d’échec éventuel. |

Les deux POST renvoient 200 avec l’identifiant d’import, les compteurs, les identifiants nouvellement créés et les erreurs par avis. Un corps JSON invalide reçoit 422 avant toute importation, une clé absente ou invalide reçoit 401 et une lecture hors organisation reçoit 404.

### Dispatcher et worker

Après le démarrage de PostgreSQL et Redis et l’application des migrations, lancez les deux commandes dans des terminaux PowerShell distincts, depuis la racine du projet.

```powershell
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run dispatch
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m worker.run work
```

Le dispatcher interroge PostgreSQL toutes les cinq secondes. Ajoutez `--once` pour un seul passage ou pour vider la file actuelle côté worker. Sous Windows, RQ utilise `SimpleWorker` et exécute les tâches dans le processus du worker. Quand REVIEW_ANALYZER est vide, les avis restent en attente d’analyse.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Pour inclure les tests d’intégration, démarrez PostgreSQL et Redis et exécutez les commandes suivantes dans PowerShell.

```powershell
$env:AVISSCOPE_RUN_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m dotenv run -- .\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:AVISSCOPE_RUN_INTEGRATION
```

La suite crée des bases locales vides nommées avisscope_test_<identifiant>. Les migrations montent, reviennent à la révision de base puis remontent dans ces bases avant les tests. Le compte PostgreSQL doit avoir le droit CREATEDB. Les bases de test sont conservées après chaque passage. Redis est vérifié avec un PING authentifié et des files RQ nommées pour les tests. Les invitations utilisent le mode sans SMTP.


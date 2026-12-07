# Soutenance AvisScope · 8 minutes

## Préparation dans un projet isolé

Installer préalablement les environnements de [démarrage](../README.md), puis vérifier que les ports localhost 55440, 56390 et 8019 sont disponibles. Le projet Compose `avisscope-demo` a ses propres volumes et son propre fichier ignoré `.env.demo`. Utiliser ce projet et un nouveau compte de soutenance. Le fichier [avis_soutenance.csv](../examples/avis_soutenance.csv) contient dix avis fictifs pour tester l’application.

```powershell
.\.venv\Scripts\python.exe scripts/init_dev_env.py --profile demo
docker compose --env-file .env.demo -p avisscope-demo up -d --wait postgres redis
.\.venv\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv-worker\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv-worker\Scripts\python.exe -m worker.run verify-models
```

Lancer les trois commandes dans des terminaux distincts.

```powershell
.\.venv\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8019
.\.venv\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv\Scripts\python.exe -m worker.run dispatch
.\.venv-worker\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv-worker\Scripts\python.exe -m worker.run work
```

Créer un compte à l’adresse [Inscription](http://127.0.0.1:8019/register). Depuis [Clés API](http://127.0.0.1:8019/organization/api-keys), générer une clé dédiée et la saisir dans la commande ci-dessous sans l’afficher. La commande identifie l’organisation de cette clé sur le serveur de soutenance, puis lui attribue Pro.

```powershell
$demoKey = Read-Host -AsSecureString "Clé API de soutenance"
$rawKey = [pscredential]::new("api", $demoKey).GetNetworkCredential().Password
$demoOrg = (Invoke-RestMethod http://127.0.0.1:8019/api/v1/identity -Headers @{Authorization = "Bearer $rawKey"}).organization_id
Remove-Variable demoKey, rawKey
.\.venv\Scripts\python.exe -m dotenv -f .env.demo run -- .\.venv\Scripts\python.exe -m app.services.demo_plan $demoOrg pro
```

Dans [Organisation](http://127.0.0.1:8019/organization), créer la marque **Atelier Démo**, puis le magasin **Casablanca Démo** et le produit **Casque Horizon**, tous deux rattachés à cette marque. Dans [Alertes](http://127.0.0.1:8019/organization/alerts), activer les alertes négatives et régler le seuil à 75 % avant l’import.

## Scénario

| Temps | Manipulation et résultat à observer |
|---|---|
| 0–1 min | Se connecter. Présenter le nom de l’organisation, le plan Pro et le tableau de bord vide. |
| 1–2 min | Montrer le catalogue puis importer le CSV depuis [Importations](http://127.0.0.1:8019/organization/reviews/import). Observer les compteurs et l’historique. |
| 2–3 min | Montrer le Dispatcher et le Worker. Actualiser [Avis clients](http://127.0.0.1:8019/organization/reviews) jusqu’à la fin des analyses. |
| 3–5 min | Revenir au [dashboard](http://127.0.0.1:8019/organization/dashboard). Expliquer le taux positif, les quatre thèmes et les filtres. Préciser que les avis neutres ou mixtes reçoivent une classe binaire. |
| 5–6 min | Ouvrir une alerte individuelle, présenter le score de la prédiction et marquer l’alerte comme lue. Les dix avis servent à illustrer l’alerte individuelle. |
| 6–7 min | Depuis l’avis signalé, générer une réponse, modifier le brouillon, l’enregistrer, le régénérer et copier le texte. |
| 7–8 min | Filtrer les avis puis télécharger le CSV filtré et le XLSX complet. Vérifier les accents, les colonnes et le nombre de lignes. |

## Vérifications complémentaires

- Réimporter le fichier dans la même organisation pour vérifier la déduplication et l’absence de consommation de quota supplémentaire.
- Ouvrir les pages à 390 px et à 1366 px. Vérifier la navigation mobile, les filtres, le repli des tableaux et les graphiques.
- Se déconnecter, vérifier le refus d’accès aux avis, puis se reconnecter à une seconde organisation pour constater que ses exports ne contiennent aucun avis de la première.
- Avec une organisation Gratuit, afficher les exports sans colonnes Pro et constater le refus d’accès aux alertes.
- Pour refaire la séquence initiale avec des compteurs vides, créer un autre compte de soutenance et reproduire le petit catalogue. Les identifiants externes du CSV restent uniques par organisation.
- Si SMTP est disponible, vérifier la livraison avec une adresse de test autorisée. En mode local, vérifier le lien d’invitation et l’indication d’absence d’envoi.

Les [commandes de test automatisé](../README.md#tests) utilisent un troisième projet Compose dédié. En fin de séance, arrêter les processus web, Dispatcher et Worker avec Ctrl+C. La commande ci-dessous conserve les volumes de soutenance.

```powershell
docker compose --env-file .env.demo -p avisscope-demo stop postgres redis
```

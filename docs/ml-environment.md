# Environnement ML CPU

Chaque commande de cette section s’exécute depuis la racine du projet. L’application conserve son environnement `.venv`. L’expérimentation utilise `.venv-ml`, avec CPython 3.12 x64.

```powershell
.\.venv\Scripts\python.exe -m venv .venv-ml
.\.venv-ml\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-ml.lock.txt
.\.venv-ml\Scripts\python.exe -m pip check
.\.venv-ml\Scripts\python.exe -m ml.check_environment
```

`requirements-ml.txt` liste les dépendances directes. `requirements-ml.lock.txt` fixe aussi les dépendances transitives pour Windows x64 et Python 3.12. `pandas` et `pyarrow` viennent de `datasets`. Matplotlib génère les figures d’évaluation.

## Organisation

La [fiche Allociné](allocine.md) décrit la révision retenue, les résultats mesurés et les commandes de reproduction. Voir aussi le [guide du corpus commercial](commercial-annotation.md) et le [protocole d’entraînement du sentiment](sentiment.md).

Le [dossier de fin de phase 8](phase8.md) documente l’annotation progressive, les commandes d’entraînement commercial et les prérequis d’intégration du Worker.

| Chemin | Rôle |
|---|---|
| `ml/config/baseline.toml` | Graine initiale, CPU, tailles attendues, classes et familles de modèles |
| `ml/data/raw/` | Copies locales des sources et annotations indépendantes |
| `ml/data/processed/` | Corpus consolidés, partitions figées et listes d’identifiants |
| `ml/templates/` | Gabarits CSV vides versionnés |
| `ml/preprocessing.py` | Normalisation NFC et des espaces, avec conservation des accents et de la ponctuation |
| `ml/train_sentiment.py`, `ml/evaluate.py` | Sélection en validation et évaluation du sentiment sur Allociné |
| `ml/train_themes.py` | Point d’entrée réservé au futur entraînement des thèmes |
| `ml/artifacts/<run_id>/` | Emplacement des futurs modèles et rapports d’expérience |

Chaque future expérience devra enregistrer la graine utilisée par les partitions et estimateurs, les identifiants et empreintes des partitions, la révision du dataset, les versions des dépendances et les paramètres effectifs. Les caches Hugging Face pourront être placés dans `ml/data/cache/`. Le TF-IDF sera ajusté sur la partition d’entraînement.

## Deux annotations indépendantes

Le développement est mené par une seule personne. Le second annotateur reste à organiser. Les gabarits contiennent uniquement les en-têtes.

- `corpus.csv` relie chaque texte à un `review_id` stable, une source et un groupe facultatif de doublons ou quasi-doublons. Les données réelles seront conservées dans `ml/data/raw/`.
- Chaque annotateur reçoit le même corpus et remplit son fichier, `annotations_a.csv` ou `annotations_b.csv`, indépendamment. Les fichiers se rejoignent par `review_id`. Chaque fichier admet au plus une ligne par avis.
- Pour le sentiment, le guide pourra distinguer `positive`, `negative`, `neutral`, `mixed` et `uncertain`. Pour chacun des quatre thèmes, `1` signifie présent, `0` absent et une cellule vide signifie non évalué. Le guide et les règles de traitement des cas incertains seront figés avant l’annotation.
- Calculer ultérieurement l’accord brut et le κ de Cohen sur les paires indépendantes disponibles, pour le sentiment et séparément pour chaque thème. Rapporter le nombre de paires et signaler les catégories dont le κ est indéfini. Conserver l’adjudication et le consensus dans un fichier séparé afin de préserver les deux annotations originales. L’évaluation du modèle binaire documentera ses exclusions et sa couverture.

## Tests applicatifs et intégration isolée

Les 14 tests ignorés par défaut requièrent `AVISSCOPE_RUN_INTEGRATION=1`. Les marqueurs couvrent exactement 7 tests dans `test_integration.py`, 6 dans `test_review_integration.py` et 1 dans `test_dashboard.py`.

Pour les exécuter, utiliser une session PowerShell dédiée avec `DATABASE_URL`, `REDIS_URL` et `JWT_SECRET` configurés pour les tests. Privilégier un PostgreSQL local et un Redis réservés aux tests. Le rôle PostgreSQL doit pouvoir créer des bases. La fixture crée une base `avisscope_test_<uuid>` par module, vérifie son nom, puis y applique la montée et le retour arrière de migration. Les bases temporaires sont conservées par la fixture. Les files RQ de test ont des noms distincts.

```powershell
$env:AVISSCOPE_RUN_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest -q -rs -p no:cacheprovider
```

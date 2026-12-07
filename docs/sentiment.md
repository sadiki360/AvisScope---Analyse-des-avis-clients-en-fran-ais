# Sentiment binaire · expérience CPU sur Allociné

## Reproduire

Depuis la racine du projet, avec la [copie Allociné vérifiée](allocine.md) et l’[environnement ML](ml-environment.md).

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:MPLCONFIGDIR = Join-Path (Get-Location) ".venv-ml"
.\.venv-ml\Scripts\python.exe -m ml.train_sentiment
.\.venv-ml\Scripts\python.exe -m ml.evaluate
.\.venv-ml\Scripts\python.exe -m unittest discover -s ml/tests -p '*_checks.py'
```

L’entraînement refuse de réécrire un dossier d’exécution existant. Pour reproduire dans un nouveau dossier, passer la même option `--run` aux commandes d’entraînement et d’évaluation. Ouvrir avec Joblib uniquement les artefacts produits et contrôlés par le projet.

## Protocole

Le prétraitement décode les entités HTML, retire les balises en préservant leur contenu, remplace les URL par un jeton, normalise les apostrophes et les espaces et passe en minuscules Unicode. Il conserve les accents, les mots de négation, les chiffres et la ponctuation. La variante par mots utilise des unigrammes et bigrammes, y compris les mots d’un caractère et les suites de points d’exclamation ou d’interrogation. La variante par caractères utilise les n-grammes 3–4 à l’intérieur des mots.

Le TF-IDF utilise des valeurs float32 en matrice creuse, avec fréquence sous-linéaire. Les limites sont de 60 000 caractéristiques et une fréquence documentaire minimale de 4 pour les mots, puis 35 000 et 8 pour les caractères. Une seule variante reste en mémoire à la fois. Pour chaque variante, la même matrice train est utilisée pour ajuster les estimateurs et la même matrice validation pour les comparer.

- Référence majoritaire avec `DummyClassifier`.
- Naive Bayes multinomial avec `alpha` égal à 0,1 ou 0,5.
- Régression logistique `liblinear` avec `C` égal à 1 ou 4.
- `LinearSVC` avec `C` égal à 0,5 ou 1.
- CPU, un thread de calcul et graine 42. Seuls les **160 000 avis d’entraînement** servent à l’ajustement. La sélection se fait sur le F1 macro des **20 000 avis de validation**, avec le temps de prédiction en validation comme départage en cas d’égalité exacte.

Le script fige les paramètres et sauvegarde le pipeline ajusté sur train avec son SHA-256 avant l’évaluation. Les temps sont les mesures locales en secondes. Le rapport distingue l’ajustement TF-IDF, la transformation de la validation, l’apprentissage et la prédiction par le classifieur. Le test mesure aussi la prédiction de bout en bout, données brutes comprises.

Le script d’évaluation vérifie les empreintes de l’artefact et de la copie Allociné avant de calculer le test officiel et un sous-ensemble excluant tout texte brut exactement identique à train ou validation. Le sous-ensemble utilise les mêmes prédictions. La détection des quasi-doublons commerciaux est indépendante de ce protocole.

Les rapports incluent l’accuracy, précision/rappel/F1 macro, les valeurs par classe, le support et les matrices de confusion. Pour les modèles qui exposent `predict_proba`, ils incluent le score de Brier pour la classe positive, la log-loss, les classes de fiabilité et l’ECE à dix intervalles de largeur égale. Les scores bruts de `LinearSVC` ne participent à aucune mesure de calibration.

## Artefacts générés

Le dossier par défaut est `ml/artifacts/sentiment/baseline-42/`. Il contient `validation.json` pour les 13 configurations, `test.json`, `pipeline.joblib` et trois figures PNG. `validation.json` conserve également les indices train, organisés par label, et le SHA-256 de chacun des cinq textes contradictoires. Leur texte brut reste dans Allociné. Les rapports et le pipeline restent hors de Git.

## Résultats mesurés

### Validation

| Meilleure configuration de chaque famille | Accuracy | Précision macro | Rappel macro | F1 macro | Ajustement classifieur (s) | Prédiction classifieur (s) |
|---|---:|---:|---:|---:|---:|---:|
| Majoritaire | 0,4898 | 0,2449 | 0,5000 | 0,328769 | 0,031 | 0,002 |
| Naive Bayes, mots, α=0,1 | 0,9238 | 0,9238 | 0,9239 | 0,923825 | 0,243 | 0,036 |
| Régression logistique, mots, C=4 | 0,9436 | 0,9436 | 0,9437 | 0,943590 | 17,694 | 0,032 |
| LinearSVC, mots, C=0,5 | 0,9432 | 0,9431 | 0,9433 | 0,943140 | 10,905 | 0,023 |

Les F1 de la meilleure variante de caractères et du modèle retenu sont respectivement 0,927241 et 0,943590. L’ajustement TF-IDF a pris 118,19 s pour les mots et 223,73 s pour les caractères. La transformation des 20 000 textes de validation par mots a pris 11,30 s. Le pipeline retenu occupe 1 196 793 octets. LinearSVC s’ajuste plus vite à fonctionnalités identiques. La régression logistique conserve l’avantage en F1 de validation et fournit des probabilités.

### Test du pipeline figé

| Périmètre | Avis | Accuracy | Précision macro | Rappel macro | F1 macro |
|---|---:|---:|---:|---:|---:|
| Officiel | 20 000 | 0,945200 | 0,945050 | 0,945194 | 0,945118 |
| Sans chevauchement exact | 19 962 | 0,945096 | 0,944945 | 0,945090 | 0,945013 |

Le sous-ensemble complémentaire exclut 38 lignes. La prédiction du test officiel a pris 6,68 s, texte brut compris. Le calcul séparé des probabilités a pris 7,12 s. Le F1 est de 0,947242 pour le négatif et 0,942994 pour le positif. La matrice officielle, dans l’ordre négatif puis positif, est `[[9839, 569], [527, 9065]]`.

Pour le modèle retenu, le Brier et l’ECE sont respectivement 0,04320 et 0,01995 en validation, puis 0,04139 et 0,02092 sur le test officiel. Aucun recalibrage n’a été ajusté. Ces mesures concernent les critiques de films.

### Cinq textes contradictoires dans train

Indices à partir de zéro dans la partition officielle. Tous les avis ont été conservés.

| Préfixe SHA-256 du texte brut | Indices label 0 | Indices label 1 |
|---|---|---|
| `56d6d5935215` | 541, 9539, 34880 | 134717 |
| `4aae46050e15` | 99939 | 39597 |
| `3c31285eb0a1` | 47962 | 140686 |
| `48b3f8392fb7` | 60977 | 69551, 113311, 119669 |
| `0652e7bee74e` | 67368, 128580 | 120177 |

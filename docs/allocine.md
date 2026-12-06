# Allociné · acquisition et exploration

Source officielle [Hugging Face · tblard/allocine](https://huggingface.co/datasets/tblard/allocine), figée à la [révision a4654f4896408912913a62ace89614879a549287](https://huggingface.co/datasets/tblard/allocine/tree/a4654f4896408912913a62ace89614879a549287). Le corpus contient des critiques de films en français. La fiche indique une licence [MIT](https://opensource.org/license/mit/) et crédite Théophile Blard. Pour toute redistribution couverte par cette licence, conserver la mention de copyright et le texte de la licence. Les critiques restent dans les dossiers locaux ignorés par Git. Pour le rapport académique, citer [Théophile Blard, French sentiment analysis with BERT (2020)](https://github.com/TheophileBlard/french-sentiment-analysis-with-bert).

## Reproduire

Depuis la racine du projet, avec l’[environnement ML CPU](ml-environment.md).

```powershell
.\.venv-ml\Scripts\python.exe -m ml.download_allocine
.\.venv-ml\Scripts\python.exe -m ml.explore_allocine
.\.venv-ml\Scripts\python.exe -m unittest discover -s ml/tests -p '*_checks.py'
```

Le premier script lit la révision épinglée dans `ml/config/baseline.toml` et sauvegarde le résultat de `datasets.load_dataset` sous `ml/data/raw/allocine/`. Le manifeste enregistre la provenance, la version de `datasets` et l’inventaire SHA-256. Une copie locale conforme est réutilisée hors ligne. Une copie invalide déclenche une erreur et reste en place. Le cache Hugging Face utilise par défaut `ml/data/cache/huggingface/`.

Le rapport est écrit dans `ml/artifacts/allocine/statistics.json`. Il contient deux extraits locaux de l’entraînement, un par classe, choisis au plus près de la longueur médiane de leur classe. En cas d’égalité, le premier indice de la partition est retenu. Aucun extrait de validation ou de test n’est exporté.

## Résultats observés

Le schéma vérifié contient `review` de type chaîne et `label` de type `ClassLabel`. `0 = neg` (négatif), `1 = pos` (positif). Il n’y a aucune valeur manquante, aucun texte vide ou composé uniquement d’espaces, et aucun label hors schéma.

| Partition | Avis | Négatifs | Positifs | Doublons de texte | Doublons texte + label |
|---|---:|---:|---:|---:|---:|
| Train | 160 000 | 79 413 | 80 587 | 539 | 534 |
| Validation | 20 000 | 10 204 | 9 796 | 52 | 52 |
| Test | 20 000 | 10 408 | 9 592 | 72 | 72 |

| Partition | Min. | Max. | Moyenne | Médiane |
|---|---:|---:|---:|---:|
| Train | 3 | 2 000 | 542,49 | 389 |
| Validation | 3 | 2 000 | 548,91 | 389 |
| Test | 3 | 2 000 | 549,02 | 395 |

Longueurs en caractères Unicode Python, calculées sur les textes non nuls. Les doublons sont les occurrences excédentaires après la première occurrence d’une même clé. La comparaison utilise le texte brut, avec sa casse, ses accents et ses espaces.

Les intersections entre partitions contiennent **28 textes distincts** entre train et validation, **24** entre train et test et **15** entre validation et test. **11 textes** apparaissent dans les trois partitions. L’écart entre les deux décomptes de doublons dans train révèle **5 textes** portant les deux labels. La copie publiée totalise **100 025 avis négatifs et 99 975 positifs**, alors que le résumé de la fiche annonce 100 000 par classe. Les longueurs maximales observées atteignent 2 000 caractères dans les trois partitions.

Les partitions et leur ordre ont été préservés. Ces constats seront à prendre en compte pour interpréter les futures mesures. Le test officiel restera réservé à l’évaluation finale. Une éventuelle analyse de sensibilité au chevauchement sera documentée séparément.

## Taille et durée mesurées

- Copie locale, manifeste inclus · **114 475 682 octets** (environ **109,2 Mio**), hors cache Hugging Face.
- Premier appel à `load_dataset` · **12,818 s** pour récupérer les données et construire les partitions Arrow. La durée réseau seule n’a pas été mesurée.
- Sauvegarde locale et calcul des empreintes · **1,239 s**.

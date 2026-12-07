# Phase 8 · expérience commerciale avec pseudo-labels

## Annotation et audit humain

Les 425 avis commerciaux ont été lus individuellement par l’assistant IA. Chaque décision utilise le sens de l’avis dans son ensemble, y compris les concessions, la négation et les aspects distincts. Le modèle Allociné, la note en étoiles et la référence lexicale n’ont pas fourni les cibles d’entraînement. L’assistant a renseigné le sentiment et chacun des quatre thèmes. L’indicateur `needs_review` signale une difficulté qualitative de lecture ou de classement. Il ne s’agit pas d’une probabilité.

Les pseudo-labels se trouvent dans `ml/data/raw/commercial/annotations_pseudo_v1.csv` avec la provenance `codex_semantic_pseudo_v1`. Les fichiers humains `annotations_a.csv` et `annotations_b.csv` sont distincts et n’ont été ni utilisés ni modifiés pendant cette expérience. Aucun accord inter-annotateurs humain n’a été mesuré.

| Sentiment pseudo-annoté | Train | Validation | Test | Total |
|---|---:|---:|---:|---:|
| Positif | 71 | 15 | 13 | 99 |
| Négatif | 130 | 29 | 31 | 190 |
| Neutre | 10 | 0 | 0 | 10 |
| Mixte | 86 | 20 | 20 | 126 |

Les labels de thèmes apparaissent 59 fois pour livraison, 100 pour prix, 304 pour qualité et 124 pour service. Vingt avis ne portent aucun thème. Quarante et un avis ont été signalés à revoir, dont huit du test.

L’audit a sélectionné **40 avis** du test sans modifier la partition d’origine. La sélection est reproductible avec la graine 42 et stratifiée selon la source et le sentiment pseudo-annoté, en incluant chaque strate observée. Elle couvre 28 avis produits, 11 d’assurance et 1 de restauration. Elle contient 20 pseudo-négatifs, 8 pseudo-positifs et 12 pseudo-mixtes. Aucun avis du test n’a reçu de pseudo-label neutre, donc cet échantillon ne couvre pas une strate pseudo-neutre. Une personne peut toujours identifier des neutres lors de sa propre relecture. Le faible effectif de restauration ne permet aucune conclusion par secteur.

Pour la relecture, ouvrir **uniquement** `ml/data/raw/commercial/audit_pseudo_v1/human_review_test.csv`. Le texte et les identifiants y figurent avec les champs d’annotation vides. Le fichier d’audit contenant les pseudo-labels agrégés, et les prédictions, doivent rester hors de vue pendant la saisie. Indiquer `positive`, `negative`, `neutral` ou `mixed` et `0` ou `1` pour chacun des quatre thèmes. Conserver les identifiants, textes, sources, ordre des lignes et l’encodage UTF-8. Après avoir complété les 40 fiches, lancer :

```powershell
.\.venv-ml\Scripts\python.exe -m ml.evaluate_pseudo_audit --human-review ml/data/raw/commercial/audit_pseudo_v1/human_review_test.csv
```

Ce rapport séparé évalue les pipelines figés sur la relecture et exploite uniquement les sentiments binaires pour le sentiment. Il ne produit actuellement aucun score humain. La relecture par une personne reste une référence humaine unique, sur un sous-ensemble stratifié par des pseudo-labels, et ne constitue pas une mesure d’accord entre deux personnes ni une estimation non biaisée sur le test complet.

## Adaptation du sentiment

Les trois stratégies sont celles décrites dans [phase8.md](phase8.md). Aucun texte commercial de test n’a été utilisé pour ajuster le TF-IDF, le classifieur ou ses hyperparamètres. Les 44 avis binaires de validation ont servi au choix. Les trois modèles ont ensuite prédit les mêmes 44 avis binaires du test. Les 20 avis mixtes du test restent en dehors de cette métrique. La classification du neutre et du mixte n’est pas validée.

| Stratégie | F1 macro validation | Accuracy test | F1 macro test | Brier test |
|---|---:|---:|---:|---:|
| Référence Allociné | 0,89524 | 0,81818 | 0,79048 | 0,12980 |
| Commercial seul | 0,58095 | 0,84091 | 0,76506 | 0,12893 |
| Combiné | 0,92530 | 0,93182 | 0,91619 | 0,06559 |

Ces valeurs quantifient l’accord avec les pseudo-labels. Le meilleur F1 macro en validation revient au combiné, avec `C=1` et un rapport de masse de poids commercial/Allociné de 0,5. Son Brier est également le plus bas du test pseudo-annoté. Cela ne vérifie pas la calibration par rapport à des annotations humaines. L’accuracy du modèle commercial seul masque un F1 macro inférieur à celui de la référence sur ce test binaire de 44 avis.

## Thèmes

Les quatre thèmes ont satisfait les minima d’entraînement et de validation. Les seuils, dans l’ordre livraison, prix, qualité, service, sont **0,2 · 0,3 · 0,7 · 0,3**. Les deux stratégies ont été comparées sur les mêmes 64 avis du test pseudo-annoté.

| Référence | F1 micro | F1 macro | Livraison | Prix | Qualité | Service |
|---|---:|---:|---:|---:|---:|---:|
| Pipeline TF-IDF + OneVsRest | 0,80663 | 0,78155 | 0,80000 | 0,68966 | 0,87059 | 0,76596 |
| Mots-clés | 0,57143 | 0,64670 | 0,81818 | 0,86667 | 0,23529 | 0,66667 |

La référence lexicale reste devant pour livraison et prix sur ce test. Le pipeline a un meilleur rappel micro et un meilleur F1 global. Les effectifs par thème, la précision, le rappel et les matrices de confusion sont conservés dans le rapport JSON.

## Commandes et artefacts

Depuis la racine du projet, utiliser des dossiers vides pour une nouvelle exécution. Les noms ci-dessous identifient l’exécution conservée.

```powershell
$labels = "ml/data/raw/commercial/annotations_pseudo_v1.csv"
.\.venv-ml\Scripts\python.exe -m ml.audit_pseudo_labels
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment train --annotations $labels --output ml/artifacts/adaptation/pseudo-v1
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment evaluate --annotations $labels --output ml/artifacts/adaptation/pseudo-v1
.\.venv-ml\Scripts\python.exe -m ml.train_themes train --annotations $labels --output ml/artifacts/themes/pseudo-v1
.\.venv-ml\Scripts\python.exe -m ml.train_themes evaluate --annotations $labels --output ml/artifacts/themes/pseudo-v1
.\.venv-ml\Scripts\python.exe -m ml.report_pseudo_experiments
.\.venv-ml\Scripts\python.exe -m ml.predict_themes --run ml/artifacts/themes/pseudo-v1
```

Les modèles sentiment se trouvent sous `ml/artifacts/adaptation/pseudo-v1/{commercial,combined}/`. Les thèmes sont sous `ml/artifacts/themes/pseudo-v1/`. Le rapport consolidé et les graphiques sont sous `ml/artifacts/phase8/pseudo-v1/`. La copie Allociné d’origine est conservée. Les empreintes, seuils, versions et métadonnées de séparation sont vérifiés ou enregistrés dans les rapports. Les données et artefacts restent exclus de Git.

En phase 9, les pipelines combiné et multithématique sont des **candidats expérimentaux** à charger depuis des artefacts locaux de confiance avec l’environnement ML verrouillé. L’inférence hors ligne existe déjà. Un test humain distinct reste requis pour interpréter les scores commerciaux et décider de l’usage en conditions réelles. Le modèle de référence et le contrat du Worker restent intacts.

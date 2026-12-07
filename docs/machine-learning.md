# Machine Learning · protocole et résultats

Le sentiment utilise un classifieur **positif/négatif**. Les thèmes livraison, prix, qualité et service sont indépendants. Le Worker utilise le modèle **combiné** pour le sentiment et le pipeline OneVsRest pour les thèmes.

| Données | Usage |
|---|---|
| [Allociné](allocine.md) | Critiques de films officielles. Train 160 000, validation 20 000, test 20 000. La révision est figée. |
| [Corpus commercial](commercial-annotation.md) | 425 avis de produits et services dans des partitions distinctes et figées. |
| [Pseudo-labels](pseudo-labels.md) | Annotation sémantique textuelle par IA, y compris négations et concessions. Quatre sentiments de référence et quatre thèmes. Les cas ambigus ont été signalés. |

Le [prétraitement NLP](sentiment.md) normalise l’Unicode, les espaces et les apostrophes, décode les entités HTML et préserve les négations. Le TF-IDF est ajusté sur le train, avec comparaison de variantes mots et caractères sur Allociné. Les baselines comprennent un classifieur majoritaire, Naive Bayes et LinearSVC. La régression logistique retenue produit des scores pour les deux classes. Pour l’adaptation de domaine, le projet compare la référence Allociné, le modèle commercial et le modèle combiné, avec sélection sur validation. Le modèle multithématique compare OneVsRest et des règles lexicales.

| Expérience | Jeu de test | Résultat mesuré |
|---|---|---|
| Référence Allociné | 20 000 critiques officielles | Accuracy 94,52 %, F1 macro 0,94512 |
| Référence Allociné sur le domaine commercial | 44 avis binaires pseudo-annotés | Accuracy 81,82 %, F1 macro 0,79048 |
| Commercial seul | Mêmes 44 avis | Accuracy 84,09 %, F1 macro 0,76506 |
| Combiné | Mêmes 44 avis | Accuracy **93,18 %**, F1 macro 0,91619 |
| OneVsRest thèmes | 64 avis pseudo-annotés | F1 micro **0,80663** |
| Référence lexicale thèmes | Mêmes 64 avis | F1 micro 0,57143 |

Les chiffres commerciaux mesurent l’accord avec des pseudo-labels. Les jeux de test ne servent pas à régler les paramètres. Les avis neutres et mixtes sont exclus des scores binaires commerciaux et reçoivent en production l’une des deux classes. Les probabilités sont des scores du modèle. L’audit humain de 40 avis reste à effectuer. Aucun coefficient κ de Cohen ni score sur annotations humaines indépendantes n’est disponible.

## Reproduction et chargement

Installer l’[environnement ML CPU](ml-environment.md) et vérifier la [copie Allociné](allocine.md). La reproduction commerciale exige les partitions et pseudo-labels locaux décrits dans [phase8.md](phase8.md) et [pseudo-labels.md](pseudo-labels.md). Les commandes suivantes créent des dossiers distincts de ceux utilisés en démonstration.

```powershell
$run = "reproduction-$([guid]::NewGuid().ToString('N'))"
$reference = "ml/artifacts/sentiment/$run"
$adaptation = "ml/artifacts/adaptation/$run"
$themes = "ml/artifacts/themes/$run"
$labels = "ml/data/raw/commercial/annotations_pseudo_v1.csv"
.\.venv-ml\Scripts\python.exe -m ml.train_sentiment --run $reference
.\.venv-ml\Scripts\python.exe -m ml.evaluate --run $reference
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment train --annotations $labels --reference $reference --output $adaptation
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment evaluate --annotations $labels --reference $reference --output $adaptation
.\.venv-ml\Scripts\python.exe -m ml.train_themes train --annotations $labels --output $themes
.\.venv-ml\Scripts\python.exe -m ml.train_themes evaluate --annotations $labels --output $themes
```

Pour utiliser les modèles de démonstration existants, aucun réentraînement n’est requis. Suivre [la configuration du Worker](phase9.md) et lancer `worker.run verify-models` dans `.venv-worker`. Un modèle Joblib doit provenir d’un emplacement local de confiance et être accompagné de son manifeste.

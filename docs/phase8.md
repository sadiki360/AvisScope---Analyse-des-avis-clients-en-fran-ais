# Phase 8 · annotation, adaptation et préparation de l’intégration

Le [rapport de l’expérience commerciale sur pseudo-labels](pseudo-labels.md) documente les modèles désormais entraînés à titre expérimental et l’état de la validation humaine. Les étapes ci-dessous décrivent le protocole initial fondé sur des annotations humaines.

## 8.3 · Annoter progressivement

Le [guide d’annotation](commercial-annotation.md) décrit les sources, les quatre sentiments et les règles multithématiques. Le corpus local contient 425 avis, avec 297 avis train, 64 validation et 64 test. Les annotations sont à 0/425 pour les deux fichiers lors de la livraison de cet outil.

```powershell
.\.venv-ml\Scripts\python.exe -m ml.commercial_annotations --annotator a
.\.venv-ml\Scripts\python.exe -m ml.commercial_annotations --annotator a --status
.\.venv-ml\Scripts\python.exe -m ml.commercial_annotations --annotator a --id IDENTIFIANT
```

L’interface ne montre que l’identifiant et le texte. Choisir `p`, `n`, `z` ou `m` pour le sentiment, puis un ou plusieurs des quatre numéros de thème, ou `0` si aucun thème ne s’applique. Entrée au champ sentiment passe à l’avis suivant. `exit` ou Ctrl+C quitte la session. Chaque fiche terminée remplace atomiquement le CSV de l’annotateur et s’affiche dans le compteur. Une nouvelle session reprend les fiches incomplètes. Utiliser une seule session par fichier et fermer tout tableur qui le verrouille avant d’écrire.

Le second annotateur doit travailler indépendamment dans le fichier `b` après accord sur l’accès aux sources. Aucun système de suggestions automatiques n’est activé. La référence lexicale de la section 8.7 ne touche pas aux CSV. Quand les deux fichiers humains sont terminés, lancer la commande suivante avant adjudication.

```powershell
.\.venv-ml\Scripts\python.exe -m ml.annotation_agreement
```

Le résultat indique combien de paires sont disponibles, leur accord brut et le κ de Cohen. Les valeurs manquantes ou le κ non défini sont affichés sous forme de `null`. Un éventuel consensus se conserve dans un fichier distinct passé ensuite via `--annotations`. Les commandes prennent par défaut `annotations_a.csv`, dont les résultats seront à décrire comme provenant d’une seule annotatrice tant que l’accord indépendant n’aura pas été mesuré.

## 8.6 · Adaptation de domaine

```powershell
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment train
.\.venv-ml\Scripts\python.exe -m ml.adapt_sentiment evaluate
```

L’entraînement compare le pipeline Allociné figé, une régression logistique TF-IDF commerciale et une régression combinée. Le modèle combiné utilise 20 000 critiques Allociné tirées du train officiel (10 000 par classe, graine 42), avec une masse de poids commerciale égale à 0,5, 1 ou 2 fois celle des films. La grille compare aussi `C=1` et `C=4`. Le TF-IDF de chaque candidat est ajusté sur son jeu d’entraînement. Les meilleurs candidats par stratégie et le gagnant selon le F1 macro sont figés en validation avant l’évaluation.

Le rapport test évalue les trois stratégies sur les mêmes identifiants commerciaux admissibles. Il enregistre accuracy, précision, rappel, F1 macro et par classe, matrices, Brier, log-loss, ECE et identifiants des erreurs. Les contrôles exigent chaque sentiment renseigné dans la partition utilisée et au moins 10 exemples par classe binaire dans train, puis 5 par classe dans validation et test. Ces minima servent à empêcher les calculs dégénérés. Ils ne garantissent pas une estimation précise.

Les avis humains neutres, mixtes ou incertains sont comptés séparément et exclus de l’évaluation binaire. Une sortie binaire à faible probabilité ne crée aucune étiquette neutre. Il faudra mesurer les effectifs et la couverture avant de décider d’une classification multiclasse et traiter séparément une éventuelle modification du schéma.

## 8.7 · Thèmes

```powershell
.\.venv-ml\Scripts\python.exe -m ml.train_themes train
.\.venv-ml\Scripts\python.exe -m ml.train_themes evaluate
.\.venv-ml\Scripts\python.exe -m ml.predict_themes --keywords
```

Le pipeline multisétiquette associe TF-IDF, MultiLabelBinarizer et OneVsRestClassifier avec régression logistique. Un avis dont les quatre champs sont explicitement à zéro est inclus. Chaque thème doit disposer au minimum de 10 positifs et 10 négatifs dans train et de 5 de chaque dans validation. Les thèmes insuffisants restent explicitement indisponibles. Le seuil de chaque thème est figé en validation sur une grille de 0,1 à 0,9 au meilleur F1. Les rapports comparent les mêmes thèmes et avis pour le pipeline et les mots-clés, avec précision, rappel et F1 micro/macro ainsi que le support et la matrice de chaque thème.

Avant annotation, seule la référence lexicale est démo-testable. Par exemple, « Le produit est de bonne qualité, mais la livraison était trop lente » déclenche `qualité` et `livraison`. Les mots-clés signalent des notions et ne résolvent pas le contexte linguistique. Après entraînement, lancer `ml.predict_themes` sans option pour charger l’artefact local.

Les scripts figent les empreintes du corpus, des partitions et des annotations d’entraînement/validation. Les annotations du test peuvent être complétées après la sélection. Leur empreinte est enregistrée séparément lors de l’évaluation, qui ne sélectionne aucun hyperparamètre.

## 8.8 · Résultats disponibles et prérequis de la phase 9

Le seul artefact destiné à une future intégration à ce stade est le [pipeline de référence Allociné](sentiment.md), dont les résultats sur les critiques de films sont documentés. Sa comparaison, ses matrices et ses courbes de fiabilité figurent dans `ml/artifacts/sentiment/baseline-42/`. Le corpus commercial ne fournit encore aucune métrique, et aucun nouveau modèle commercial n’a été créé.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
.\.venv-ml\Scripts\python.exe -m ml.report_phase8
.\.venv-ml\Scripts\python.exe -m ml.predict_sentiment
.\.venv-ml\Scripts\python.exe -m unittest discover -s ml/tests -p '*_checks.py'
```

Le rapport local `ml/artifacts/phase8/summary.json` regroupe les résultats et métadonnées disponibles. Le manifeste d’origine ne consignait pas l’heure d’entraînement. Le rapport laisse ce champ vide et conserve séparément la date de modification observée de l’artefact. Les nouveaux manifestes enregistrent l’horodatage à la sauvegarde après entraînement, la provenance, les versions, les hyperparamètres, les classes ou thèmes et la somme SHA-256.

L’interface Python `ml.inference.Inference` est indépendante des services. `predict(text)` retourne un objet pouvant être sérialisé avec `dataclasses.asdict`. L’objet contient `sentiment`, `probabilities`, `themes` et `model_version`. Pour les thèmes, `None` signifie qu’aucun modèle n’est chargé, et `[]` signifie qu’un modèle chargé n’a détecté aucun des thèmes qu’il prend en charge. Les sentiments restent `positive` ou `negative` avec le modèle de référence.

**Avant la phase 9**, prévoir un environnement d’inférence avec le même Python et les versions verrouillées de scikit-learn, NumPy, SciPy et joblib. Le `.venv` applicatif actuel ne contient pas ces quatre bibliothèques. La prédiction hors ligne a été vérifiée dans `.venv-ml`. Pour le futur worker, prévoir un essai de démarrage et de chargement avec ces versions dans son environnement cible, un contrôle SHA-256 sur l’artefact local de confiance et un adaptateur vers `AnalysisResult`. Le SHA-256 vérifie l’intégrité par rapport au manifeste, qui doit lui aussi provenir d’une source de confiance. Le contrat actuel du worker accepte un sentiment binaire et sa probabilité. La persistance des thèmes devra conserver les contrôles de plan et d’organisation. Les services actuels restent inchangés.

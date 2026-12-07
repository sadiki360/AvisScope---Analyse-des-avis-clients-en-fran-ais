# Corpus commercial · protocole d’annotation AvisScope

## Sources et usage

Le corpus local contient 425 avis français réels : 300 avis produits, 120 avis sur des services d’assurance et 5 avis de restauration. Il est destiné au travail académique local. Aucun avis synthétique ni étiquette de sentiment ou de thème n’a été ajouté.

| Source | Provenance et conditions publiées |
|---|---|
| Produits | [Échantillon multilingue MARC](https://huggingface.co/datasets/mgb-dx-meetup/product-reviews/tree/cb7f336db3519b9ce33ca2dcd11cf0e306f56dea), dérivé des avis Amazon. L’éditeur d’origine décrit un usage limité à la recherche académique, sans republication, usage commercial ni réidentification. [Conditions MARC](https://github.com/awslabs/open-data-docs/blob/main/docs/amazon-reviews-ml/README.md#license) et [article de référence](https://aclanthology.org/2020.emnlp-main.369/). |
| Services | [Insurance Reviews France, copie FrancophonIA](https://huggingface.co/datasets/FrancophonIA/Insurance_Reviews_France/tree/b1f47faa2d78d5555926346336ff04d9a7e020a0). La [publication Kaggle d’origine](https://www.kaggle.com/datasets/fedi1996/insurance-reviews-france) indique CC0 dans ses métadonnées. Les avis proviennent d’opinion-assurance.fr. La fiche Kaggle ne documente pas la chaîne des droits texte par texte. |
| Restauration | [Lot d’essai officiel SemEval 2016 ABSA](https://alt.qcri.org/semeval2016/task5/index.php?id=data-and-tools), emprunté à titre de petit complément. Les phrases sont regroupées par avis. Les annotations SemEval sont écartées. Les auteurs décrivent une licence non commerciale et sans redistribution. [Apidianaki et al. (2016)](https://aclanthology.org/L16-1179/). |

Le corpus et le cache sont exclus de Git. Le CSV d’annotation présente le texte et un identifiant pseudonymisé, tandis que les notes en étoiles sont conservées dans `sampling.csv`. Les noms de prestataires, les identifiants de contributeurs et les titres ne sont pas importés comme champs. Un filtre écarte les textes avec des URL ou des motifs correspondant à des emails, téléphones ou identifiants numériques longs. Une revue des données personnelles pouvant rester dans le texte libre est à effectuer avant de donner accès à une deuxième personne. Chaque annotateur doit disposer d’un accès compatible avec les conditions de la source.

## Préparation et partitions

```powershell
.\.venv-ml\Scripts\python.exe -m ml.prepare_commercial
.\.venv-ml\Scripts\python.exe -m ml.prepare_commercial --verify
```

Le script fige les révisions, répartit les 300 avis produits à raison de 60 par note source de 1 à 5 et diversifie les catégories, longueurs et marqueurs de contraste. Les étoiles et les marqueurs servent à l’échantillonnage. La présence réelle des sentiments et des thèmes sera mesurée après annotation humaine. Les avis d’assurance sont diversifiés par prestataire, avec au plus six avis par prestataire.

La déduplication compare les textes normalisés et rejette les paires dont la similarité de Jaccard sur des ensembles de fragments de cinq caractères atteint 0,82. Cette heuristique détecte des reprises textuelles proches. Les reformulations sémantiques peuvent lui échapper. Le partitionnement déterministe vise 70/15/15 dans chaque source avec la graine 42 et conserve tous les avis d’un même produit ou prestataire dans une seule partition. Le manifeste consigne la répartition et les indices lexicaux thèmes/contraste. La colonne `partition` est tenue à part pendant l’annotation.

Le contrôle du corpus final a relevé zéro valeur obligatoire manquante, zéro doublon normalisé et zéro quasi-doublon au seuil retenu. Les avis vont de 25 à 1 804 caractères normalisés.

| Partition | Produits | Assurance | Restauration | Total |
|---|---:|---:|---:|---:|
| Entraînement | 210 | 84 | 3 | 297 |
| Validation | 45 | 18 | 1 | 64 |
| Test | 45 | 18 | 1 | 64 |

SemEval fournit un identifiant d’avis pour ce lot, sans identifiant d’établissement exploité ici. Les partitions de restauration sont donc disjointes par avis. Le faible effectif de cette source ne permet pas de tirer des conclusions par secteur.

## Guide pour les deux annotations indépendantes

Le [mode opératoire de l’interface locale](phase8.md) décrit l’enregistrement progressif et la reprise de session.

Chacun lit le même texte et remplit uniquement son propre fichier `annotations_a.csv` ou `annotations_b.csv`. Laisser la note en étoiles, les partitions et l’autre fichier hors de vue. Se limiter au contenu du texte. En cas de doute, utiliser `notes` pour expliciter le raisonnement. Ne pas mettre d’informations personnelles dans les notes.

| Sentiment | Règle | Exemple construit pour le guide |
|---|---|---|
| `positive` | Appréciation clairement favorable à propos de l’expérience. | « La conseillère a corrigé la facture dans la journée. » |
| `negative` | Insatisfaction clairement exprimée. | « Le câble s’est rompu dès la première utilisation. » |
| `neutral` | Description factuelle sans appréciation discernable. | « Le contrat couvre deux personnes à partir du 1er juin. » |
| `mixed` | Appréciations positive et négative distinctes et réellement exprimées. | « L’écran est excellent, mais le colis est arrivé avec une semaine de retard. » |
| `uncertain` | Texte insuffisant, ambigu ou sarcasme impossible à trancher. | « Super… comme la dernière fois. » |

Une appréciation favorable suivie d’un détail factuel peut rester positive. Une négation change le sens de l’aspect visé. Dans « Pas de retard, mais le suivi est difficile à lire », le suivi et la ponctualité peuvent porter des appréciations différentes selon leur formulation.

Pour chaque thème, utiliser `1` si présent et `0` si absent. Une cellule vide représente un champ non évalué. Plusieurs thèmes peuvent valoir `1` pour le même avis.

- **Livraison** · expédition, transport, retrait, retard ou emballage de transport. Un délai de réponse du support relève du service.
- **Prix** · prix, tarif, promotion, frais ou rapport qualité-prix.
- **Qualité** · fiabilité ou adéquation du bien ou de la prestation. La facilité à joindre un interlocuteur relève du service.
- **Service** · contact, conseil, support, SAV ou gestion d’un dossier et des réclamations.

Dans « Trop cher, mais le technicien a réglé la panne le jour même », annoter prix et service. Annoter aussi qualité si le contexte met en cause la fiabilité du bien ou de la prestation, et livraison seulement si le texte évoque l’acheminement ou le retrait. Les exemples du guide ne font pas partie du corpus.

## Mesurer l’accord après annotation

```powershell
.\.venv-ml\Scripts\python.exe -m ml.annotation_agreement
```

L’accord brut et le κ de Cohen sont calculés sur les paires renseignées pour chaque champ. Le rapport indique les effectifs et utilise `null` lorsque le κ est indéfini. Mesurer l’accord avant toute adjudication, puis conserver le consensus séparément. Les deux fichiers ne contiennent actuellement que des identifiants et des cellules d’annotation vides. Le deuxième annotateur reste à organiser.

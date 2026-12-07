# Architecture AvisScope

## Composants et communication

```mermaid
flowchart LR
    browser[Navigateur] -->|Cookies et formulaires CSRF| web[FastAPI · Jinja2]
    client[Intégration REST] -->|Clé API| web
    web --> routes[Routes et dépendances]
    routes --> services[Services métier et permissions]
    services --> models[Modèles SQLAlchemy]
    models --> database[(PostgreSQL)]
    dispatcher[Dispatcher] -->|Recherche des avis éligibles| database
    dispatcher -->|Publie des tâches JSON| redis[(Redis · RQ)]
    worker[Worker CPU] -->|Consomme| redis
    worker -->|Lit et persiste| database
    artifacts[Artefacts Joblib et manifestes locaux] --> worker
    assets[Bootstrap et Chart.js locaux] --> browser
```

PostgreSQL est la source de vérité pour les avis, quotas, analyses, alertes et réponses. Redis transporte les tâches. Le Worker n’a pas à connaître les sessions navigateur ni les clés API. Alembic versionne le [schéma et ses relations](database.md). Les plans déterminent les fonctionnalités accessibles, tandis que les rôles déterminent les permissions d’écriture.

## Importation et analyse

```mermaid
sequenceDiagram
    participant C as CSV ou API
    participant F as FastAPI
    participant P as PostgreSQL
    participant D as Dispatcher
    participant R as Redis
    participant W as Worker
    C->>F: Soumettre des avis
    F->>P: Valider catalogue, dédupliquer, réserver le quota et enregistrer
    P-->>F: Avis pending et historique
    F-->>C: Compteurs et résultats d’import
    loop Toutes les cinq secondes
        D->>P: Lire les avis dus
        D->>R: Enfiler avec organisation, avis et génération
    end
    R->>W: Traiter l’avis
    W->>P: Acquérir le bail et lire le plan
    W->>W: Prédire avec les modèles locaux
    alt Analyse réussie
        W->>P: Sauvegarder résultats, alertes et statut completed
    else Échec ou interruption
        W->>P: Reprogrammer selon la tentative ou marquer failed
    end
    F->>P: Filtrer, agréger ou exporter les avis autorisés
```

Les transactions d’import et d’analyse sont distinctes. La première comptabilise seulement les nouvelles lignes. La seconde persiste le résultat et les associations dans le périmètre de l’organisation. Une génération et un bail préviennent les écritures concurrentes ou périmées. Les exports réutilisent les filtres des pages et parcourent les résultats par lots. Le fichier est construit sur disque temporaire avant le téléchargement. Le XLSX répartit les lignes sur plusieurs feuilles si nécessaire.

## Pipeline Machine Learning

```mermaid
flowchart LR
    allocine[Allociné · partitions officielles] --> prep[Prétraitement NLP]
    commercial[Avis commerciaux · pseudo-labels et partitions gelées] --> prep
    prep --> tfidf[TF-IDF ajusté sur train]
    tfidf --> binary[Régression logistique binaire]
    tfidf --> themes[OneVsRest · régressions logistiques]
    binary --> selection[Sélection et seuils en validation]
    themes --> selection
    selection --> artifacts[Joblib et manifestes SHA-256]
    artifacts --> assessment[Évaluation sur les partitions de test]
    artifacts --> worker[Inférence Worker hors ligne]
```

Le parcours expérimental et les limites des mesures sont décrits dans [le dossier ML](machine-learning.md).

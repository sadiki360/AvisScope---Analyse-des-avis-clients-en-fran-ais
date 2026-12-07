# Base de données AvisScope

## Diagramme entité-relation

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : rejoint
    ORGANIZATIONS ||--o{ MEMBERSHIPS : regroupe
    ORGANIZATIONS ||--o{ BRANDS : possede
    BRANDS ||--o{ STORES : regroupe
    BRANDS ||--o{ PRODUCTS : reference
    ORGANIZATIONS ||--o{ REVIEWS : collecte
    ORGANIZATIONS ||--o{ REVIEW_IMPORTS : historise
    BRANDS o|--o{ REVIEWS : concerne
    STORES o|--o{ REVIEWS : concerne
    PRODUCTS o|--o{ REVIEWS : concerne
    ORGANIZATIONS ||--o{ THEMES : configure
    REVIEWS ||--o{ REVIEW_THEMES : recoit
    THEMES ||--o{ REVIEW_THEMES : classe
    ORGANIZATIONS ||--o{ ALERTS : recoit
    ORGANIZATIONS ||--o| ALERT_RULES : configure
    THEMES o|--o{ ALERT_RULES : cible
    ORGANIZATIONS ||--o{ REVIEW_ALERTS : recoit
    REVIEWS ||--o| REVIEW_ALERTS : declenche
    REVIEWS ||--o{ RESPONSES : suscite
    MEMBERSHIPS o|--o{ RESPONSES : valide
    ORGANIZATIONS ||--o{ API_KEYS : gere
    ORGANIZATIONS ||--o{ INVITATIONS : envoie
    ORGANIZATIONS ||--o{ USAGE_RECORDS : comptabilise
```

| Table | Contenu et règles |
|---|---|
| `users` | Identité globale, nom, e-mail unique sans distinction de casse, hachage du mot de passe et création. |
| `organizations` | Nom, plan `free` ou `pro`, création. |
| `memberships` | Une ligne par organisation et utilisateur. Rôles `owner`, `admin` et `member`. |
| `brands` | Marques nommées et uniques par organisation. |
| `stores` | Points de vente rattachés à une marque de la même organisation. |
| `products` | Produits rattachés à une marque de la même organisation. |
| `reviews` | Texte, source, publication, importation, empreinte unique par organisation, sentiment, probabilité, date d’analyse, versions des modèles et statut. Un magasin ou un produit exige une marque correspondante. La recherche française utilise `search_vector` et son index GIN. Les reprises utilisent une génération et un bail. |
| `review_imports` | Historique par organisation et source, avec la date et les compteurs de nouveaux avis, de rejets et de doublons. |
| `themes` | Thèmes configurables, uniques par nom et par organisation. |
| `review_themes` | Association unique entre un avis et un thème de la même organisation, avec score facultatif. |
| `alerts` | Fenêtre temporelle, taux observé et de référence, volume, valeur p, indicateur de significativité et statut. |
| `alert_rules` | Seuil de prédiction, thème facultatif de la même organisation, activation des alertes et volume minimal. |
| `review_alerts` | Alerte individuelle unique dans l’organisation pour un avis, avec motif, priorité, statut et date. |
| `responses` | Proposition, version modifiée, statut, auteur et dates. Une réponse validée ou envoyée exige une validation par un membre de l’organisation. Une adhésion qui sert d’historique de validation est protégée contre la suppression individuelle. |
| `api_keys` | Libellé, empreinte unique, statut et dates de création, d’utilisation et de révocation. |
| `invitations` | E-mail, rôle `admin` ou `member`, empreinte unique du jeton, expiration et statut. |
| `usage_records` | Compteur par organisation et mois, identifié par le premier jour du mois UTC. |

## Périmètre des requêtes et des transactions

- Les clés étrangères composites interdisent les références entre organisations. Côté application, utiliser `organization_query` pour les lectures des tables rattachées à une organisation. Obtenir l’identifiant depuis un contexte autorisé et l’inclure aussi dans chaque écriture, jointure et export. Les utilisateurs et organisations sont accessibles via leurs adhésions. Le filtrage des lectures relève de l’application.
- Les horodatages PostgreSQL utilisent `TIMESTAMP WITH TIME ZONE` et la session utilise UTC. Fournir des dates avec fuseau lors des futurs imports.
- À la création d’une organisation, appeler `seed_default_themes` dans la même transaction pour insérer livraison, prix, qualité et service. L’appel est idempotent.
- `reserve_monthly_reviews` applique les plafonds de 1 000 avis pour `free` et 50 000 pour `pro`. Le verrou sur l’organisation coordonne les changements de plan et l’upsert conditionnel protège le compteur mensuel. Dans le futur import, insérer les avis avec déduplication, compter les lignes effectivement insérées, puis réserver ce nombre dans la même transaction. Ignorer la réservation lorsque le compte vaut zéro. Annuler la transaction entière si le quota est dépassé.
- Conserver un hachage de mot de passe adapté à l’authentification et des empreintes cryptographiques hexadécimales de 64 caractères pour les clés et jetons. Les valeurs brutes restent hors des tables.

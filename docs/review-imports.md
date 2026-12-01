# Importation et analyse des avis

## Règles d’import

Le navigateur accepte des CSV séparés par des virgules, en UTF-8 avec ou sans BOM, de 1 Mio et 1 000 lignes d’avis au maximum. L’import REST accepte un avis ou un objet `{"reviews": [...]}` jusqu’à 1 000 avis et 2 Mio. Le navigateur signale les erreurs par numéro de ligne physique. L’API numérote les avis à partir de 1.

| Champ | Règle |
|---|---|
| `text` | Obligatoire, 1 à 10 000 caractères après suppression des espaces en bordure. |
| `published_at` | Facultatif. Date ISO `AAAA-MM-JJ` interprétée à minuit UTC, ou horodatage ISO avec fuseau. À défaut, l’heure d’import est enregistrée. |
| `brand` | Facultatif. Nom exact d’une marque de l’organisation. |
| `store`, `product` | Facultatifs. Noms exacts de la marque indiquée. Une référence ambiguë est rejetée. |
| `external_id` | Facultatif, 200 caractères maximum. Identifiant stable et unique à l’échelle de l’organisation, sensible à la casse. |

Les propriétaires et administrateurs peuvent importer par CSV. Tous les membres peuvent consulter les avis, l’historique et le quota de leur organisation. Les intégrations REST utilisent une clé API active et héritent de son organisation. Une requête portant sur l’identifiant d’un avis d’une autre organisation renvoie 404.

On calcule le SHA-256 sur le JSON compact UTF-8 d’un tableau. Avec un identifiant externe, le tableau contient `["external-v1", identifiant]`. L’identifiant est normalisé en Unicode NFC et ses espaces en bordure sont supprimés. Les sources CSV et API partagent cet espace d’identifiants. Sans identifiant, le tableau contient `["content-v1", texte, date, marque, magasin, produit]`. Le texte est normalisé en NFC, sans distinction de casse et avec des espaces consécutifs réduits à un seul. La date est convertie en UTC au format ISO, ou représentée par `null` lorsque le champ est absent. Les trois références sont les identifiants internes du catalogue ou `null`.

Le verrou par organisation et la contrainte unique `(organization_id, fingerprint)` protègent les imports concurrents. Seules les nouvelles lignes valides consomment le quota du mois UTC. Si le quota restant ne suffit pas au lot de nouveaux avis, toutes ces insertions sont annulées et comptées comme rejetées. Les doublons et les erreurs restent comptabilisés dans l’historique de l’import. Une erreur système annule la transaction, qui regroupe les avis, le quota et l’historique.

## Dispatcher et worker

PostgreSQL porte les états `pending`, `processing`, `completed` et `failed`. Le dispatcher recherche les avis à traiter et publie dans RQ avec un identifiant unique par avis, organisation et tentative. Une panne Redis laisse les avis récupérables dans PostgreSQL. Le worker verrouille l’avis et vérifie sa génération pour éviter qu’une ancienne tâche écrase le résultat d’une nouvelle tentative.

Le worker accorde jusqu’à trois tentatives avec reprise différée et récupère les analyses interrompues à l’expiration de leur réservation de deux minutes. En l’absence de `REVIEW_ANALYZER`, il laisse l’avis à l’état `pending`, avec le sentiment et la probabilité vides. Les avis en attente redeviennent éligibles lorsque le dispatcher et le worker redémarrent avec l’analyseur configuré.

Un futur analyseur se branche via `REVIEW_ANALYZER=module:fonction`. Il reçoit le texte et retourne un `worker.analysis.AnalysisResult` contenant un sentiment `positive` ou `negative` et une probabilité entre 0 et 1. Cette interface couvre le sentiment. Le traitement des thèmes pourra être ajouté avec ses contrôles de plan.

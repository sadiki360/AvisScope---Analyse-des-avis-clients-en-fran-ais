# Permissions et sécurité SaaS

L’organisation active est inscrite dans le JWT. Chaque route d’organisation vérifie l’adhésion actuelle en base avant de lire ou de modifier des données. Les écritures administratives revérifient le rôle après verrouillage de l’organisation. Le choix d’une organisation dans « Mon espace » est limité aux adhésions de l’utilisateur. Les clés étrangères composites de PostgreSQL préservent l’isolation des relations.

| Action | Propriétaire | Administrateur | Membre |
|---|---|---|---|
| Consulter l’organisation, le catalogue, les membres et le plan | Oui | Oui | Oui |
| Créer, renommer ou supprimer des marques, magasins et produits | Oui | Oui | |
| Inviter un membre | Oui | Oui | |
| Inviter un administrateur ou modifier les rôles admin/membre | Oui | | |
| Retirer un membre | Oui | Oui | |
| Retirer un administrateur | Oui | | |
| Lister, créer ou révoquer les clés API | Oui | Oui | |
| Importer des avis par CSV | Oui | Oui | |
| Consulter les avis, les imports et le quota | Oui | Oui | Oui |
| Changer le plan depuis le web | | | |

Le propriétaire conserve son rôle et son adhésion. L’historique de validation des réponses peut empêcher la suppression d’une adhésion référencée. Le plan Gratuit autorise une marque et 1 000 avis par mois avec analyse du sentiment. Le plan Pro autorise plusieurs marques, 50 000 avis par mois, les thèmes, les alertes et les réponses proposées. Les droits sont centralisés dans `app/services/plans.py`. Les futurs traitements d’avis devront appeler ces contrôles au moment d’utiliser les fonctionnalités du plan.

## Sessions et formulaires

- Les mots de passe sont hachés avec Argon2id. L’inscription crée le compte, l’organisation gratuite, l’adhésion et les thèmes par défaut dans une seule transaction.
- Le JWT signé expire au bout d’une heure. Les cookies sont `HttpOnly`, `SameSite=Lax` et utilisent `Secure` et le préfixe `__Host-` hors du mode développement. La déconnexion efface les cookies du navigateur. Un JWT déjà copié reste valide jusqu’à son expiration.
- Chaque opération web POST vérifie un jeton CSRF. Avant connexion, le formulaire le compare à un cookie propre au site. Après connexion, il le compare à la valeur signée dans le JWT. La sélection d’une autre organisation renouvelle le JWT et le jeton CSRF.
- Pour un déploiement public, configurer HTTPS et des limites de débit en amont pour les formulaires d’authentification et d’invitation. Ces limites ne sont pas intégrées à cette version.

## Invitations et clés API

Les jetons d’invitation et les clés API sont générés avec 256 bits d’aléa et enregistrés sous forme d’empreinte SHA-256. Une invitation expire sous 48 heures. Pour l’accepter, l’invité se connecte avec l’adresse invitée, puis ouvre le lien et valide le formulaire. Si nécessaire, il s’inscrit d’abord. L’acceptation verrouille l’invitation et la consomme dans la transaction qui ajoute l’adhésion. Une adhésion existante garde son rôle.

Avec SMTP, l’application utilise STARTTLS ou TLS implicite selon la configuration et indique si le serveur a accepté le message. En développement sans SMTP, elle affiche un lien à remettre à l’invité et indique qu’aucun e-mail n’a été envoyé. En cas d’échec SMTP après enregistrement, l’invitation peut rester en attente jusqu’à son expiration.

Une clé complète est affichée à la création uniquement. Les intégrations passent la clé dans `Authorization: Bearer <clé>`. L’organisation est déterminée par la clé active. La route `GET /api/v1/identity` permet de vérifier l’association et met à jour la dernière utilisation.

## Opérateur de démonstration

Une personne disposant de l’accès local à la configuration et à PostgreSQL peut sélectionner un plan avec `python -m app.services.demo_plan ID_ORGANISATION pro` ou `free`. Le retour au plan Gratuit est refusé si l’organisation a plusieurs marques. Aucun paiement ni changement de plan depuis le web.

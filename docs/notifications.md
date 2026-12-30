# Mettre en marche WhatsApp et les e-mails

Toutes les valeurs ci-dessous se saisissent dans **Vercel > projet > Settings > Environment Variables** (environnement
Production). Un **redéploiement** est nécessaire pour qu'elles soient prises en compte. Ne les écris jamais dans un fichier
envoyé sur GitHub.

L'état de chaque canal se lit dans **Admin > Paramètres du site > Notifications**, avec un bouton de test.

## Ce qui est envoyé

| Événement | Boutique | Client |
| --- | --- | --- |
| Nouvelle commande sur le site | WhatsApp + e-mail | WhatsApp + e-mail |
| Commande modifiée ou annulée par le client | WhatsApp + e-mail | WhatsApp + e-mail |
| Statut changé dans l'administration | - | WhatsApp + e-mail |
| Commande saisie par la boutique | - | WhatsApp + e-mail (si une adresse est donnée) |

Le changement de statut ne prévient le client que si la case « Prévenir le client » est cochée. Sur WhatsApp, il faut aussi
que le client ait coché « J'accepte de recevoir le suivi… » à la commande ; son choix est gardé avec la commande (date,
numéro, texte accepté). Les commandes d'avant cette case suivent l'ancienne règle (information affichée à la commande).

Si Meta est momentanément indisponible, le message est renvoyé jusqu'à 4 fois (après environ 1, 5, 30 et 120 minutes). Il
n'y a pas de programme permanent sur Vercel : les renvois partent quand l'administration est ouverte, quand un message
arrive, ou une fois par jour (`CRON_SECRET` doit être défini). Un refus définitif n'est jamais renvoyé.

## Crédits clients

| Événement | Boutique | Client |
| --- | --- | --- |
| Demande faite à la commande ou depuis le compte client | e-mail | - |
| Crédit accordé ou refusé, paiement reçu, nouvelles dates | - | site, e-mail, WhatsApp |
| Échéance proche ou en retard (une fois par jour) | e-mail récapitulatif | site, e-mail, WhatsApp |
| Message écrit dans la fiche du crédit | - | site, e-mail |
| Campagne lancée dans **Admin > Crédits > Relances** | - | site, e-mail, WhatsApp, au choix |

- Les notifications du site n'existent que pour les clients qui ont un compte.
- WhatsApp a besoin des six nouveaux modèles `wmarket_credit_…` : envoie-les à Meta avec le bouton des modèles, puis attends leur accord.
- Peuvent demander un crédit en ligne : les clients livrés dans une ville ouverte (Kelibia par défaut, voir **Réglages**) et ceux de la liste **Admin > Crédits > Clients autorisés**.
- Une campagne écrit une fois à chaque client, avec le bilan de ses propres crédits (modèle WhatsApp `wmarket_credit_bilan`) ou un message libre. Si la page est fermée pendant l'envoi, il se reprend dans « Dernières campagnes », sans écrire deux fois au même client.
- Un client sans e-mail ni compte se relance avec le bouton WhatsApp de sa ligne : le message est prêt, il reste à l'envoyer.
- Les délais des rappels se règlent dans **Admin > Crédits > Réglages**. Ils partent avec la tâche quotidienne (`CRON_SECRET` doit être défini).

## Répondre aux clients sur WhatsApp

Les messages écrits par les clients au numéro d'envoi arrivent dans **Admin > WhatsApp**. Tu réponds depuis cette page, et le
suivi de commande envoyé automatiquement y apparaît aussi, avec l'état de chaque message (envoyé, reçu, lu, non remis).

- WhatsApp autorise une réponse libre pendant **24 h** après le dernier message du client. Ensuite, la page propose d'envoyer
  une question au sujet de sa commande ; dès que le client répond, la discussion s'ouvre de nouveau.
- Les photos, messages vocaux et documents reçus s'ouvrent depuis la page pendant **7 jours** (4 Mo maximum).
- La boutique est prévenue par WhatsApp et par e-mail au premier message non lu d'une conversation.
- Un message écrit à un **autre** numéro (par exemple celui affiché en bas du site) n'arrive pas ici.

L'onglet contient aussi l'**historique** de tous les messages, les **statistiques**, les **modèles** et la **configuration**.

## Gérer les commandes depuis ton téléphone

Dans **Admin > WhatsApp > Configuration**, saisis les numéros autorisés (vide = personne). Depuis l'un d'eux, écris au numéro
de la boutique :

| Message | Effet | Possible depuis |
| --- | --- | --- |
| `CONFIRMER WM-123456` | confirme et réserve le stock | En attente |
| `REFUSER WM-123456` | annule et remet le stock en vente | En attente, Confirmée, En préparation |
| `PREPARATION WM-123456` | passe en préparation | Confirmée |
| `EXPEDIER WM-123456` | passe en expédiée | Confirmée, En préparation |
| `STATUT WM-123456` | donne le statut, le client et le total | tous |

Le site répond à chaque commande et prévient le client. La même commande écrite depuis un autre numéro est ignorée et notée
dans le journal d'activité. Le téléphone autorisé doit être **différent** du numéro de la boutique : on ne s'écrit pas à soi-même.

## Données personnelles

- La durée de conservation des messages se choisit dans **WhatsApp > Configuration** (vide = pas de suppression).
- Un super admin peut supprimer une conversation si un client le demande. Ses commandes restent.
- Le journal technique des événements de Meta est effacé après 30 jours.

## E-mail (Gmail)

1. Active la validation en deux étapes sur le compte Google, puis crée un mot de passe d'application :
   https://myaccount.google.com/apppasswords
2. Variables :

| Variable | Valeur |
| --- | --- |
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `587` |
| `SMTP_USER` | l'adresse Gmail de la boutique |
| `SMTP_PASSWORD` | le mot de passe d'application (16 lettres) |
| `ORDER_ALERT_EMAILS` | adresses qui reçoivent les alertes (facultatif) |

## WhatsApp (API officielle de Meta)

Il faut **deux numéros** : celui qui envoie (rattaché à l'API) et celui qui reçoit les alertes (ton WhatsApp habituel).
Numéro d'envoi choisi : **+216 26 500 936**, celui affiché sur le site. `WHATSAPP_ALERT_PHONES` doit donc être un **autre**
numéro.

### Garder le numéro dans l'application du téléphone (Coexistence)

C'est la solution à choisir : le numéro reste dans WhatsApp Business, et le site voit aussi les messages.

- Meta n'ouvre ce parcours (« Embedded Signup ») qu'à ses partenaires **Solution Partner** ou **Tech Provider**. Il faut donc
  passer par un fournisseur qui le propose et te laisse utiliser l'API de Meta directement, ou devenir Tech Provider.
  Demande-lui de confirmer que ton numéro tunisien est accepté : la documentation de Meta ne le précise pas.
- Application WhatsApp Business **2.24.17 ou plus**, à jour ; sauvegarde d'abord les discussions.
- **Ne supprime pas** le compte WhatsApp du numéro et ne lance pas de migration classique.
- Après la connexion, les appareils liés (WhatsApp Web…) sont déconnectés et doivent être liés de nouveau. Les groupes et les
  appels ne sont pas synchronisés, et les listes de diffusion ne peuvent plus être utilisées.
- **Dans les 24 h**, connecte la réception (étape 6), puis clique sur **WhatsApp > Configuration > Importer les discussions
  du téléphone**. Meta ne l'accepte qu'une fois.
- Une réponse écrite sur le téléphone apparaît dans le site, mais n'ouvre pas la fenêtre de 24 h.

Sans Coexistence, il faudrait retirer le numéro de l'application du téléphone : les discussions seraient perdues et les
réponses ne se feraient plus que depuis le site.

### Réglages

1. Sur https://developers.facebook.com, crée une application avec le produit **WhatsApp**. Dans **API Setup**, ajoute le
   numéro d'envoi, puis note le **Phone number ID** et l'identifiant du compte WhatsApp Business.
2. Dans **Business Settings > System users**, crée un utilisateur système, donne-lui l'application et le compte WhatsApp,
   puis génère un jeton avec les droits `whatsapp_business_messaging` et `whatsapp_business_management`. Regarde la durée
   choisie : si le jeton expire, les envois s'arrêtent et il faut le remplacer.
3. Ajoute un moyen de paiement au compte WhatsApp Business (Meta peut facturer les messages).
4. Variables :

| Variable | Valeur |
| --- | --- |
| `WHATSAPP_TOKEN` | le jeton de l'utilisateur système |
| `WHATSAPP_PHONE_NUMBER_ID` | le Phone number ID |
| `WHATSAPP_BUSINESS_ID` | l'identifiant du compte WhatsApp Business |
| `WHATSAPP_APP_SECRET` | la clé secrète de l'application Meta (**App settings > Basic > App secret**) : sert à recevoir les messages |
| `WHATSAPP_ALERT_PHONES` | ton numéro, ex. `216XXXXXXXX` (plusieurs : séparés par des virgules) |

5. Redéploie, ouvre **Admin > WhatsApp > Modèles** et clique sur **Envoyer à Meta** : les 10 modèles de messages partent en
   validation. Quand ils sont « approuvés », clique sur **Envoyer un test** dans **Configuration**.

6. Dans **WhatsApp > Configuration**, clique sur **Connecter la réception**, puis écris « bonjour » au numéro d'envoi depuis ton téléphone : le
   message doit apparaître dans **Admin > WhatsApp**. Si la connexion échoue, déplie « réglage à la main chez Meta » et
   recopie les deux valeurs. L'application Meta doit être **publiée (mode Live)** pour recevoir les messages des clients.

Dans une commande, « envoyé » signifie que Meta a accepté le message. L'état réel (reçu, lu) se voit dans **Admin > WhatsApp**.

L'adresse du site doit rester `https://www.wmarket.tn` (avec www) : sans www, le site n'a pas de certificat HTTPS et Meta
refuserait l'adresse.

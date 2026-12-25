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

Le changement de statut ne prévient le client que si la case « Prévenir le client » est cochée.

## Répondre aux clients sur WhatsApp

Les messages écrits par les clients au numéro d'envoi arrivent dans **Admin > Messages**. Tu réponds depuis cette page, et le
suivi de commande envoyé automatiquement y apparaît aussi, avec l'état de chaque message (envoyé, reçu, lu, non remis).

- WhatsApp autorise une réponse libre pendant **24 h** après le dernier message du client. Ensuite, la page propose d'envoyer
  une question au sujet de sa commande ; dès que le client répond, la discussion s'ouvre de nouveau.
- Les photos, messages vocaux et documents reçus s'ouvrent depuis la page pendant **7 jours** (4 Mo maximum).
- Si l'e-mail est configuré, la boutique reçoit un e-mail au premier message non lu d'une conversation.
- Un message écrit à un **autre** numéro (par exemple celui affiché en bas du site) n'arrive pas ici.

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

**Avant de le rattacher, attention** : s'il est utilisé dans l'application WhatsApp ou WhatsApp Business, il faut en général y
supprimer le compte WhatsApp de ce numéro. Les discussions et les groupes du téléphone sont alors perdus, et les réponses se font
ensuite depuis **Admin > Messages**. Exporte d'abord les discussions importantes, et fais-le seulement quand le site est publié
et que les variables sont prêtes. La carte SIM doit rester active pour recevoir le code de Meta.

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

5. Redéploie, ouvre **Admin > Paramètres du site > Notifications** et clique sur **Envoyer à Meta** : les 8 modèles de
   messages partent en validation. Quand ils sont « approuvés », clique sur **Envoyer un test**.

6. Sur la même page, clique sur **Connecter la réception**, puis écris « bonjour » au numéro d'envoi depuis ton téléphone : le
   message doit apparaître dans **Admin > Messages**. Si la connexion échoue, déplie « réglage à la main chez Meta » et
   recopie les deux valeurs. L'application Meta doit être **publiée (mode Live)** pour recevoir les messages des clients.

Dans une commande, « envoyé » signifie que Meta a accepté le message. L'état réel (reçu, lu) se voit dans **Admin > Messages**.

L'adresse du site doit rester `https://www.wmarket.tn` (avec www) : sans www, le site n'a pas de certificat HTTPS et Meta
refuserait l'adresse.

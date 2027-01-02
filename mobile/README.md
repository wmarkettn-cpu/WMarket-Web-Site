# Application WMARKET (Android et iPhone)

Le parcours client de wmarket.tn dans une application : catalogue, panier, commande, suivi, favoris, points, crédits, précommandes. Aucune page d'administration.

| Dossier | Rôle |
|---|---|
| `front` | L'application (Expo / React Native). Un seul code donne la version Android et la version iPhone. |
| `back` | Le petit serveur de l'application : https://www.wmarket.tn/mobile. Sans base de données ni mot de passe : il prépare le catalogue et transmet les demandes du client à l'API du site. |

## Lancer sur son ordinateur

```
cd mobile/back
pip install -r requirements-dev.txt
uvicorn main:app --port 8002
pytest

cd mobile/front
npm install
npx expo start
```

Les réglages publics sont dans `front/.env.production`. Pour un essai, les remplacer dans `front/.env.development.local` (jamais publié).

## Publier

- **Serveur** : Vercel le met en ligne avec le site, à chaque envoi sur `main`.
- **Android** : à chaque changement de `mobile/front` sur `main`, GitHub (`.github/workflows/mobile.yml`) fabrique `wmarket.apk` et met à jour la version « application-android ». Le lien de https://www.wmarket.tn/application ne change pas.
  La signature utilise le secret GitHub `ANDROID_KEY`. **Cette clé ne doit jamais être perdue ni publiée** : sans elle, les clients devraient désinstaller l'application pour recevoir une mise à jour.
- **iPhone** : il faut un compte Apple Developer (99 $ par an). Ensuite : `npx eas-cli build --platform ios`, puis `npx eas-cli submit --platform ios`, et mettre l'adresse de l'App Store dans `frontend/src/lib/mobileApps.js`.

Dans Clerk (Native applications), « Native API » doit être activé, sinon personne ne peut se connecter dans l'application.

# Page de liens et QR Code (wmarket.tn/links)

Une page publique légère qui regroupe la boutique et les réseaux de WMARKET, ouverte par un QR Code permanent.
Elle se gère dans **Admin > Liens & QR Code** (permission `settings.manage`, donc super admin).

## Fichiers

| Rôle | Fichier |
| --- | --- |
| Page publique | `frontend/src/links/` (`LinksPage.jsx`, `links.css`, `track.js`, `PlatformIcon.jsx`, `index.html` pour le titre et l'aperçu de partage) |
| Liens de secours si l'API ne répond pas | `frontend/src/links/defaults.json` (un test vérifie qu'ils sont identiques à ceux du serveur) |
| Construction de la page | `frontend/craco.config.js`, `addLinksPage` |
| Administration | `frontend/src/pages/admin/AdminLinks.jsx`, `LinkStats.jsx` |
| Serveur | `backend/digital_links.py`, routes dans `backend/server.py` |
| QR Code, logo, image de partage | `frontend/public/links/` |
| Dessin du QR Code | `docs/qr-code/build_qr.py` |
| Affiche A4 de la boutique | `docs/qr-code/affiche.html`, rendue dans `frontend/public/links/affiche-wmarket.pdf` et `.png` |
| Tests | `backend/tests/test_digital_links.py`, `frontend/src/links/track.test.js` |

La page a son propre fichier JavaScript (65 Ko compressés, contre environ 500 Ko pour la boutique) et ne charge ni Clerk ni la
boutique. `yarn build` produit `build/links/index.html`, que Vercel sert à l'adresse `/links`, comme `/conditions`.

## Routes

| Route | Accès | Rôle |
| --- | --- | --- |
| `GET /api/links` | public | Liens affichés, dans l'ordre (cache Vercel de 30 s) |
| `POST /api/links/event` | public, 300 par minute et par IP | Compte une visite (`view`) ou un clic (`click`) |
| `GET` / `PUT /api/admin/links` | `settings.manage` | Lire / remplacer la liste (`version` : refus 409 si elle a changé entre-temps) |
| `GET /api/admin/links/stats?start=&end=` | `settings.manage` | Statistiques de la période |

Une adresse doit commencer par `https://` et appartenir à la plateforme choisie. « Autre lien » accepte aussi `tel:` et `mailto:`.
Chaque enregistrement est noté dans le journal d'activité.

## QR Code

Il contient `https://www.wmarket.tn/links?qr`. Le `?qr` ouvre la même page et sert seulement à distinguer un scan d'un accès direct.
**Ne jamais changer cette adresse** : elle est imprimée. Modifier les liens ne change pas le QR Code.

- PNG : 2952 × 2952 px (25 cm à 300 dpi). SVG : vectoriel, pour l'imprimeur.
- Correction d'erreur de niveau H (30 %), contraste supérieur à 17:1. Taille minimale conseillée : 2,5 cm.

Affiche : modifier `affiche.html`, puis refaire les deux fichiers avec Chrome, depuis la racine du projet
(`<adresse>` = adresse `file:///` complète de `affiche.html`, chemins de sortie complets sous Windows) :

    chrome --headless=new --no-pdf-header-footer --virtual-time-budget=8000 --print-to-pdf=affiche-wmarket.pdf <adresse>
    chrome --headless=new --hide-scrollbars --window-size=794,1123 --force-device-scale-factor=3.125 --virtual-time-budget=8000 --screenshot=affiche-wmarket.png <adresse>

## Statistiques et vie privée

- Collection `links_stats` : des compteurs par jour, provenance et appareil. Aucune donnée personnelle.
- Visiteurs uniques : empreinte calculée avec une clé aléatoire du jour. Clé et empreintes (`links_visitors`) sont supprimées
  automatiquement après la fin de la journée. Une personne est donc comptée une fois **par jour**.
- Provenance : `?qr`, sinon `?utm_source=nom-de-campagne`, sinon le site d'origine, sinon « Accès direct ».
- Les robots connus ne sont pas comptés. Chaque ouverture ou rechargement de la page compte pour une visite.
- Google Analytics, si `REACT_APP_GA_MEASUREMENT_ID` est défini : consentement refusé d'office sur tout le site, donc aucun cookie ni bandeau.
  Événement envoyé : `links_click` (`link_id`, `traffic_source`).

## Déploiement

Aucune variable d'environnement, aucune dépendance et aucune migration. Les index MongoDB se créent au démarrage.

1. Fusionner la branche `liens-qr-code` dans `main` et l'envoyer sur GitHub : Vercel déploie tout seul.
2. Ouvrir `https://www.wmarket.tn/links`, puis scanner le QR Code avec un Android et un iPhone **avant toute impression**.
3. Vérifier que la visite apparaît dans Admin > Liens & QR Code > Statistiques.
4. Rafraîchir l'aperçu de partage si besoin : https://developers.facebook.com/tools/debug/

Retour arrière : « Instant Rollback » dans Vercel. Les données ajoutées ne gênent pas l'ancienne version.

## Tests

    cd backend && TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest tests/test_digital_links.py
    cd frontend && yarn test --watchAll=false

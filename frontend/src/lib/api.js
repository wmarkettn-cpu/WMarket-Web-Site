import axios from "axios";
import { useAuth } from "@clerk/react";
import { useCallback } from "react";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || "";
export const API = `${BACKEND_URL}/api`;

export const imgUrl = (src) => (src && src.startsWith("/api/") ? `${BACKEND_URL}${src}` : src);
export const tnd = (n) => `${Number(n || 0).toLocaleString("fr-TN", { maximumFractionDigits: 3 })} DT`;

/** What is paid at delivery: the total, less the part paid later (same rule as backend/settlements.py). */
export const cashDue = (o) => Math.round((Number(o.total || 0) - Number(o.credit?.amount || 0)) * 1000) / 1000;

const words = (s) => ` ${(String(s || "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).join(" ")} `;
/** Is this address in one of these towns? Same rule as in_areas (backend/credits.py): the street does not count. */
export const inAreas = (c, areas = []) => areas.some((a) => words(a).trim() && [c.locality, c.delegation, c.city].some((w) => words(w).includes(words(a))));
/** Can this client ask to pay later? `access`: GET /credits/me; `place`: "boutique" when they collect the order at the shop. */
export const mayAskCredit = (access, customer, place) => access.open || (place === "boutique" && access.areas.length > 0) || inAreas(customer, access.areas);

export const STATUS_LABELS = {
  en_attente: "En attente",
  confirmee: "Confirmée",
  en_preparation: "En préparation",
  expediee: "Expédiée",
  livree: "Livrée",
  annulee: "Annulée",
};

// Order progress, in order (a cancelled order leaves this flow)
export const ORDER_FLOW = ["en_attente", "confirmee", "en_preparation", "expediee", "livree"];

/** Full delivery address: street, ville, délégation, code postal and gouvernorat (same as the backend). */
export const addressLine = (c = {}) => {
  const town = [c.postal_code, c.locality].filter(Boolean).join(" ");
  return [c.address, town, c.delegation, c.city ?? c.gouvernorat].filter(Boolean).join(", ");
};

/** A saved address as the `customer` of an order (the order keeps the gouvernorat in `city`). */
export const addressToCustomer = (a) => ({
  full_name: a.full_name, phone: a.phone, city: a.gouvernorat, delegation: a.delegation,
  locality: a.locality, postal_code: a.postal_code, address: a.address, locality_id: a.locality_id ?? null,
});

export const GOUVERNORATS = [
  "Tunis", "Ariana", "Ben Arous", "Manouba", "Nabeul", "Zaghouan", "Bizerte", "Béja", "Jendouba", "Le Kef",
  "Siliana", "Sousse", "Monastir", "Mahdia", "Sfax", "Kairouan", "Kasserine", "Sidi Bouzid", "Gabès",
  "Médenine", "Tataouine", "Gafsa", "Tozeur", "Kébili",
];

export const GENDERS = [["homme", "Homme"], ["femme", "Femme"], ["enfant", "Enfant"], ["unisexe", "Unisexe"]];
// A unisex product also matches the "homme" and "femme" filters
export const matchesGender = (p, g) => !g || p.gender === g || (p.gender === "unisexe" && (g === "homme" || g === "femme"));
export const GENDER_LABELS = Object.fromEntries(GENDERS);
export const DEFAULT_DESCRIPTION = "Produit authentique, jamais porté\nLivraison dans tous les gouvernorats de la Tunisie et paiement à la livraison";

/** Readable API error: plain message, or the fields rejected by validation (422). */
export const apiError = (err, fallback = "Erreur") => {
  const d = err?.response?.data?.detail;
  if (Array.isArray(d)) return `Champ invalide : ${d.map((e) => (e.loc || []).filter((l) => l !== "body").join(".") || e.msg).join(", ")}`;
  return d ? String(d) : fallback;
};

// Loyalty programme: 1 DT spent on eligible products = 1 point, credited at delivery
export const pts = (n) => `${Number(n || 0).toLocaleString("fr-TN")} pt${Math.abs(n) > 1 ? "s" : ""}`;
export const LOYALTY_TX_LABELS = {
  welcome: "Bonus de bienvenue", earn: "Points gagnés", redeem: "Converti en réduction", refund: "Points rendus (annulation)",
  reversal: "Points retirés (annulation)", return: "Points retirés (retour)", adjust: "Correction administrative",
};

// Pre-orders (backend/preorders.py): kept apart from the orders
export const PREORDER_KIND_LABELS = { stock: "Article épuisé", web: "Devis sur lien" };
export const PREORDER_STATUS_LABELS = {
  en_attente: "À traiter", en_cours: "En cours", offre: "Offre envoyée", acceptee: "Offre acceptée", refusee: "Offre refusée",
  convertie: "Commande créée", terminee: "Terminée", annulee: "Annulée",
};
// Same colours as the order statuses
export const PREORDER_TONES = { en_attente: "en_attente", en_cours: "confirmee", offre: "expediee", acceptee: "livree", refusee: "annulee", convertie: "livree", terminee: "livree", annulee: "annulee" };

// Order reviews (EPIC 06): every review is moderated before it is published
export const REVIEW_STATUS_LABELS = { pending: "En attente", approved: "Publié", rejected: "Rejeté" };

// Why the stock of a product changed (backend/stock.py)
export const STOCK_REASON_LABELS = {
  vente: "Vente", annulation: "Annulation", retour: "Retour client", reception: "Réception", inventaire: "Inventaire",
  perte: "Perte / casse", correction: "Correction", creation: "Création du produit",
};

// Expenses of the shop (backend/finance.py)
export const EXPENSE_LABELS = { publicite: "Publicité", emballage: "Emballage", loyer: "Loyer", salaires: "Salaires", transport: "Transport", autre: "Autre" };
export const PAYMENT_LABELS = { especes: "Espèces", carte: "Carte bancaire", virement: "Virement", cheque: "Chèque", mobile: "Paiement mobile", autre: "Autre" };
export const EXPENSE_STATUS_LABELS = { validee: "Validée", en_attente: "En attente", refusee: "Refusée" };

// Client credit (backend/credits.py)
export const CREDIT_STATUS_LABELS = { demande: "En attente", active: "En cours", soldee: "Soldé", refusee: "Refusé", annulee: "Annulé" };
export const CREDIT_TONES = { demande: "en_attente", active: "confirmee", soldee: "livree", refusee: "annulee", annulee: "annulee" };
export const CREDIT_ROW_LABELS = { payee: "Payée", partielle: "Payée en partie", retard: "En retard", a_venir: "À venir" };
export const CREDIT_ROW_TONES = { payee: "livree", partielle: "confirmee", retard: "annulee", a_venir: "en_attente" };
export const CREDIT_DOC_LABELS = { facture: "Facture", contrat: "Contrat signé", identite: "Pièce d'identité", paiement: "Preuve de paiement", autre: "Autre" };

// Supplier purchase orders (backend/purchases.py)
export const PURCHASE_STATUS_LABELS = { brouillon: "Brouillon", commande: "Commandé", recu: "Reçu", cloture: "Clôturé" };
export const OUTSIDE_SALE = "hors_site"; // units sold outside the site, without an order
export const SALE_STATE_LABELS = { vendu: "Vendu", partiel: "Vendu en partie", non_vendu: "Non vendu" };

export const PRODUCT_STATUS_LABELS ={ active: "Actif", inactive: "Inactif", archived: "Archivé" };
export const fmtDate = (iso) => (iso ? new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString("fr-TN", { day: "2-digit", month: "2-digit", year: "numeric" }) : "");
export const fmtDateTime = (iso) => (iso ? new Date(iso).toLocaleString("fr-TN", { dateStyle: "short", timeStyle: "short" }) : "");

// Back-office roles: superadmin > admin > preparateur, service_client > member (permissions come from GET /api/me)
export const ROLE_LABELS = { superadmin: "Super admin", admin: "Admin", preparateur: "Préparateur", service_client: "Service client", member: "Client" };
export const can = (me, permission) => !!me?.permissions?.includes(permission);
export const AUDIT_LABELS = {
  "user.role": "Changement de rôle", "user.block": "Compte suspendu", "user.unblock": "Compte réactivé",
  "user.note": "Note interne", "user.sync": "Profil synchronisé (Clerk)", "user.superadmin_bootstrap": "Super admin (SUPERADMIN_EMAIL)",
  "settings.update": "Paramètres du site", "loyalty.settings": "Règles de fidélité", "carrier.config": "Configuration transporteur", "order.delete": "Commande supprimée", "loyalty.adjust": "Correction de points", "loyalty.account_create": "Compte fidélité créé",
  "product.create": "Produit créé", "product.update": "Produit modifié", "product.status": "Statut produit", "product.delete": "Produit supprimé", "product.announce": "Produit annoncé aux clients",
  "product.import": "Import de produits", "product.analyze": "Photos analysées par l'IA", "purchase.create": "Bon de commande créé", "purchase.update": "Bon de commande modifié",
  "purchase.products": "Produits d'un bon de commande", "purchase.delete": "Bon de commande supprimé", "file.upload": "Image envoyée", "order.create": "Commande saisie par l'admin", "order.items": "Articles d'une commande modifiés", "order.status": "Statut commande", "order.note": "Note de commande",
  "order.delivery": "Infos de livraison", "order.returns": "Retour d'articles", "stock.receive": "Réception de stock", "stock.adjust": "Perte ou correction de stock", "stock.inventory": "Inventaire",
  "settlement.settings": "Frais du transporteur", "settlement.create": "Versement enregistré", "settlement.delete": "Versement supprimé", "closing.create": "Produits encaissés (clôture)", "closing.delete": "Clôture annulée", "closing.correction": "Correction de clôture supprimée", "closing.paid": "Clôture payée", "closing.unpaid": "Paiement d'une clôture annulé", "order.discount": "Remise sur une commande", "order.collected": "Encaissement en main propre",
  "expense.create": "Dépense ajoutée", "expense.update": "Dépense modifiée", "expense.decision": "Dépense validée ou refusée", "expense.settings": "Circuit de validation des dépenses", "expense.delete": "Dépense supprimée", "category.create": "Catégorie créée", "category.update": "Catégorie modifiée", "category.delete": "Catégorie supprimée", "promo.create": "Code promo créé", "promo.update": "Code promo modifié", "promo.delete": "Code promo supprimé", "auth.mfa_denied": "Accès refusé (2FA manquante)",
  "credit.create": "Demande de crédit saisie", "credit.attach": "Crédit rattaché à une commande", "credit.detach": "Crédit détaché d'une commande", "credit.accept": "Crédit accordé", "credit.refuse": "Crédit refusé", "credit.plan": "Échéancier modifié", "credit.payment": "Paiement d'un crédit",
  "credit.payment_cancel": "Paiement d'un crédit annulé", "credit.waive": "Remise sur un crédit", "credit.cancel": "Crédit annulé", "credit.delete": "Crédit supprimé", "credit.file_delete": "Document d'un crédit retiré",
  "credit.client": "Fiche client (crédit)", "credit.client_message": "Message à un client (crédits)", "credit.campaign": "Campagne de relance (crédits)", "credit.settings": "Réglages des crédits", "credit.import": "Crédits importés d'un fichier",
  "preorder.create": "Précommande saisie par l'admin", "preorder.status": "Statut de précommande", "preorder.note": "Note de précommande", "preorder.items": "Articles d'une demande de devis", "preorder.pricing": "Tarifs des paniers", "preorder.delete": "Précommande supprimée", "preorder.offer": "Offre envoyée (devis)",
  "whatsapp.command_denied": "Commande WhatsApp refusée (numéro non autorisé)", "whatsapp.delete": "Conversation WhatsApp supprimée",
};
// Today in Tunisia (UTC+1 all year), as YYYY-MM-DD: same rule as the backend for promotion periods
export const todayTn = () => new Date(Date.now() + 3600e3).toISOString().slice(0, 10);

export const DELIVERY_FEE = 8;
export const FREE_DELIVERY_FROM = 500;
/** `point`: the shop or the relay point where the client collects the order, with its own fee. */
export const deliveryFor = (subtotal, point) => (subtotal === 0 || subtotal >= FREE_DELIVERY_FROM ? 0 : point ? point.fee : DELIVERY_FEE);

export function useAuthedApi() {
  const { getToken } = useAuth();
  return useCallback(
    async (method, path, data, config = {}) => {
      const token = await getToken();
      const res = await axios({
        method,
        url: `${API}${path}`,
        data,
        ...config,
        headers: { ...(config.headers || {}), Authorization: `Bearer ${token}` },
      });
      return res.data;
    },
    [getToken]
  );
}

// Transporteur First Delivery: WMARKET-side sending status, and the carrier's own states (kept apart from the order status)
export const SHIPMENT_STATUS_LABELS = { sending: "Envoi en cours", sent: "Envoyée", failed: "Échec", unknown: "Résultat incertain", cancelled: "Annulée" };
export const FD_STATES = {
  0: "En attente", 1: "En cours", 2: "Livré", 3: "Echange", 5: "Retour Expéditeur", 6: "Supprimé", 7: "Rtn client/agence",
  8: "Au magasin", 11: "Rtn dépôt", 20: "A vérifier", 30: "Retour reçu", 31: "Rtn définitif", 100: "Demande d'enlèvement",
  101: "Demande d'enlèvement assignée", 102: "En cours d'enlèvement", 103: "Enlevé", 104: "Demande d'enlèvement annulé",
  201: "Retour assigné", 202: "Retour en cours d'expédition", 203: "Retour enlevé", 204: "Retour Annulé",
};
/** CSS tone of a carrier state: delivered, returned / deleted, or in progress */
export const fdTone = (code) => (code === 2 ? "livree" : [5, 6, 7, 11, 30, 31, 104, 201, 202, 203].includes(code) ? "annulee" : code === 0 ? "en_attente" : "expediee");

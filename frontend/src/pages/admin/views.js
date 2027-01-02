import { can } from "@/lib/api";

// Views inside a back-office tab, shown both as the submenu of AdminNav and as the pills of the page: [key, label, permission needed]
const VIEWS = {
  products: [["products", "Produits", "products.manage"], ["categories", "Catégories", "products.manage"], ["purchases", "Bons de commande", "finance.view"],
    ["stock", "Stock", "stock.manage"], ["stats", "Statistiques", "finance.view"]],
  messages: [["chats", "Conversations"], ["history", "Historique"], ["stats", "Statistiques"], ["templates", "Modèles"], ["config", "Configuration", "settings.manage"]],
  shipping: [["ship", "À expédier"], ["shipments", "Expéditions"], ["pickups", "Enlèvements"], ["search", "Recherche First Delivery"], ["logs", "Journal"],
    ["config", "Configuration", "carrier.config"]],
  credits: [["credits", "Crédits"], ["clients", "Fiches clients"], ["campaigns", "Relances"], ["allowed", "Clients autorisés"], ["stats", "Statistiques"], ["settings", "Réglages"]],
  finance: [["profit", "Bénéfices"], ["expenses", "Dépenses"], ["settlements", "Encaissements"], ["closings", "Clôtures"]],
  links: [["links", "Liens"], ["stats", "Statistiques"], ["qr", "QR Code"]],
  users: [["list", "Utilisateurs"], ["roles", "Rôles et permissions"], ["audit", "Journal d'activité", "users.audit"]],
};

/** The views of a tab this member may open; empty for a tab without submenu. */
export const viewsOf = (tab, me) => (VIEWS[tab] || []).filter(([, , perm]) => !perm || can(me, perm));

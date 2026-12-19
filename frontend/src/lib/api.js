import axios from "axios";
import { useAuth } from "@clerk/react";
import { useCallback } from "react";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || "";
export const API = `${BACKEND_URL}/api`;

export const imgUrl = (src) => (src && src.startsWith("/api/") ? `${BACKEND_URL}${src}` : src);
export const tnd = (n) => `${Number(n || 0).toLocaleString("fr-TN", { maximumFractionDigits: 3 })} DT`;

export const STATUS_LABELS = {
  en_attente: "En attente",
  confirmee: "Confirmée",
  expediee: "Expédiée",
  livree: "Livrée",
  annulee: "Annulée",
};

export const GOUVERNORATS = [
  "Tunis", "Ariana", "Ben Arous", "Manouba", "Nabeul", "Zaghouan", "Bizerte", "Béja", "Jendouba", "Le Kef",
  "Siliana", "Sousse", "Monastir", "Mahdia", "Sfax", "Kairouan", "Kasserine", "Sidi Bouzid", "Gabès",
  "Médenine", "Tataouine", "Gafsa", "Tozeur", "Kébili",
];

export const GENDERS = [["homme", "Homme"], ["femme", "Femme"], ["enfant", "Enfant"]];
export const GENDER_LABELS = Object.fromEntries(GENDERS);
export const GENDER_CATEGORIES = ["chaussures", "mode"];
export const DEFAULT_DESCRIPTION = "Produit authentique, jamais porté\nLivraison dans tous les gouvernorats de la Tunisie et paiement à la livraison";

export const DELIVERY_FEE = 8;
export const FREE_DELIVERY_FROM = 500;
export const deliveryFor = (subtotal) => (subtotal === 0 || subtotal >= FREE_DELIVERY_FROM ? 0 : DELIVERY_FEE);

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
